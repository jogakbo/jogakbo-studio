"""실험 실행기 — 조각보 스튜디오가 **등록된 실험**을 이 PC 에서 돌린다 (2026-11-25).

## 왜 생겼나

조각보 스튜디오의 부서들은 글은 쓸 수 있지만 **실행**은 못 했다. 개발부가 측정 코드를
써 줘도 돌릴 수 없어서, 실측이 필요한 일(조각보 연구 1호 「한국어 토큰 비용
실측」)은 바깥(Claude Code)이 대신 돌렸다. 사장님 질문: "조각보 스튜디오에도 코드나
실험을 돌리는 도구를 쥐어 줄 수 없나?"

## 무엇을 하나 — 그리고 일부러 안 하는 것

- **등록된 실험만** 돌린다. `experiments.json` 에 명령·작업 폴더·인자 범위·시간
  제한을 적어 둔 것만이다. 에이전트가 쓴 임의의 코드나 셸 명령은 돌리지 않는다.
  - 에이전트는 무료·로컬 모델이고, 위키·웹 글을 읽는다. 거기 섞인 지시(프롬프트
    주입)가 이 PC 에서 그대로 실행되면 안 된다. 그래서 "무엇을 돌릴 수 있나" 는
    사람이 정하고, 에이전트는 "언제, 어떤 값으로" 만 고른다.
- **결재를 거친다.** 다른 바깥 행위(PR·업로드)와 같은 `[실행]` 경로다. 실험은 GPU 를
  몇 분~수십 분 쓰므로, 사장님이 게임 중인지 아는 사람만 승인할 수 있어야 한다.
- **기다리지 않는다.** 승인하는 순간 백그라운드로 띄우고 바로 돌아온다. 끝나면
  디스코드로 알리고, 결과 요약을 담당 부서에 이벤트로 돌려준다.
- **GPU 실험은 한 번에 하나.** 두 측정이 겹치면 둘 다 시간이 틀린다.
- **읽기는 결재 없이.** 부서가 「결과 해석」 같은 일을 받으면, 등록된 실험 목록과
  **가장 최근 결과 요약**이 프롬프트에 들어간다. 추측이 아니라 잰 숫자로 쓰게.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from .base import Action, Integration, IntegrationError, Probe, register

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "experiments.json"
RUNS = ROOT / "workspace" / "experiments"

TRIGGERS = ("실험", "측정", "실측", "재측정", "벤치", "benchmark", "토큰 비용", "결과 해석")

_GPU_LOCK = threading.Lock()
_RUNNING: dict[str, dict] = {}


def _load() -> dict:
    try:
        return json.loads(REGISTRY.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except Exception as exc:  # noqa: BLE001
        raise IntegrationError(f"experiments.json 을 읽지 못했습니다: {exc}") from exc


def _check_params(spec: dict, given: dict) -> dict:
    """인자는 등록된 이름·형식·범위 안에서만. 나머지는 버리지 않고 거절한다."""
    allowed = spec.get("params") or {}
    unknown = set(given) - set(allowed)
    if unknown:
        raise IntegrationError(f"등록되지 않은 인자: {', '.join(sorted(unknown))}")
    out = {}
    for name, rule in allowed.items():
        v = given.get(name, rule.get("default"))
        if rule.get("type") == "int":
            try:
                v = int(v)
            except (TypeError, ValueError) as exc:
                raise IntegrationError(f"{name} 는 정수여야 합니다") from exc
            lo, hi = rule.get("min"), rule.get("max")
            if (lo is not None and v < lo) or (hi is not None and v > hi):
                raise IntegrationError(f"{name}={v} 는 허용 범위({lo}~{hi}) 밖입니다")
        elif rule.get("type") == "choice":
            if v not in rule.get("choices", []):
                raise IntegrationError(f"{name}={v} 는 허용값 {rule.get('choices')} 이 아닙니다")
        else:
            raise IntegrationError(f"{name} 의 형식이 등록돼 있지 않습니다")
        out[name] = v
    return out


def _latest_summary(spec: dict) -> tuple[str, str]:
    """(파일 경로, 본문) — 등록된 results_glob 중 가장 최근 것."""
    cwd = Path(spec["cwd"])
    files = sorted(cwd.glob(spec.get("results_glob", "")), key=lambda p: p.stat().st_mtime) \
        if spec.get("results_glob") else []
    if not files:
        return "", ""
    p = files[-1]
    try:
        return str(p), p.read_text(encoding="utf-8")
    except OSError:
        return str(p), ""


def _notify(text: str, dept: str, run_id: str = ""):
    try:
        import notify  # shared_memory (서버가 sys.path 에 넣어 둔다)
        notify.send(text)
    except Exception:  # noqa: BLE001
        pass
    try:
        import message_broker
        message_broker.publish_event(sender="experiment", target=dept or "research_dept", payload=text[:1500], ref={"experiment_run": run_id})
    except Exception:  # noqa: BLE001
        pass


def _worker(run_id: str, name: str, spec: dict, params: dict, dept: str):
    run_dir = RUNS / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable if a == "{python}" else a.format(**params) for a in spec["cmd"]]
    meta = {"id": run_id, "experiment": name, "params": params, "cmd": cmd, "cwd": spec["cwd"],
            "started": time.time(), "status": "running"}
    (run_dir / "run.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    lock = _GPU_LOCK if spec.get("gpu") else None
    if lock and not lock.acquire(blocking=False):
        _notify(f"실험 대기 — {spec['label']}: 다른 GPU 실험이 끝나면 시작합니다", dept, run_id)
        lock.acquire()
    try:
        env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        with (run_dir / "log.txt").open("w", encoding="utf-8") as log:
            try:
                rc = subprocess.run(cmd, cwd=spec["cwd"], stdout=log, stderr=subprocess.STDOUT,
                                    timeout=int(spec.get("timeout", 1800)), env=env).returncode
            except subprocess.TimeoutExpired:
                rc = "timeout"
        meta.update(finished=time.time(), returncode=rc,
                    status="done" if rc == 0 else "failed")
        path, summary = _latest_summary(spec)
        if summary:
            (run_dir / "summary.md").write_text(summary, encoding="utf-8")
        meta["summary_file"] = path
        (run_dir / "run.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        took = (meta["finished"] - meta["started"]) / 60
        if meta["status"] == "done":
            head = "\n".join(summary.splitlines()[:30]) if summary else "(요약 파일 없음)"
            _notify(f"실험 완료 — {spec['label']} ({took:.0f}분)\n결과: {path}\n\n{head}", dept, run_id)
        else:
            tail = (run_dir / "log.txt").read_text(encoding="utf-8", errors="replace")[-800:]
            _notify(f"실험 실패 — {spec['label']} (종료 코드 {rc}, {took:.0f}분)\n로그 끝:\n{tail}", dept, run_id)
    finally:
        _RUNNING.pop(run_id, None)
        if lock:
            lock.release()


def run(args: dict) -> str:
    """결재 승인 시 호출된다. 띄우기만 하고 바로 돌아온다."""
    reg = _load()
    name = str(args.get("experiment") or "").strip()
    if name not in reg:
        raise IntegrationError(f"등록되지 않은 실험: {name or '(없음)'} — 가능한 것: {', '.join(reg) or '없음'}")
    spec = reg[name]
    params = _check_params(spec, dict(args.get("params") or {}))
    run_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    dept = str(args.get("department") or "research_dept")
    t = threading.Thread(target=_worker, args=(run_id, name, spec, params, dept), daemon=True)
    _RUNNING[run_id] = {"experiment": name, "started": time.time()}
    t.start()
    return (f"실험 시작 — {spec['label']} (인자 {params}, 실행 번호 {run_id}). "
            f"끝나면 디스코드로 알리고 결과 요약을 부서에 돌려줍니다. 기록: workspace/experiments/{run_id}/")


def probe() -> Probe:
    reg = _load()
    if not reg:
        return Probe(False, "등록된 실험이 없습니다 (experiments.json)")
    bad = [k for k, v in reg.items() if not Path(v.get("cwd", "")).is_dir()]
    if bad:
        return Probe(False, f"작업 폴더가 없는 실험: {', '.join(bad)}")
    busy = f" · 실행 중 {len(_RUNNING)}건" if _RUNNING else ""
    return Probe(True, f"등록된 실험 {len(reg)}개{busy}")


def context(_query: str = "") -> str:
    """부서 프롬프트에 넣을 사실: 돌릴 수 있는 실험과 가장 최근 결과."""
    reg = _load()
    if not reg:
        return ""
    lines = ["## 이 PC 에서 돌릴 수 있는 실험 (등록된 것만, 사장님 결재 후 실행)"]
    for k, v in reg.items():
        ps = ", ".join(f"{p}({r.get('type')}"
                       + (f" {r.get('min')}~{r.get('max')}" if r.get("type") == "int" else f" {r.get('choices')}")
                       + f", 기본 {r.get('default')})" for p, r in (v.get("params") or {}).items())
        lines.append(f"- `{k}` — {v['label']} · 약 {v.get('minutes', '?')}분 · GPU {'씀' if v.get('gpu') else '안 씀'}"
                     + (f" · 인자: {ps}" if ps else ""))
    # 공식 결과(사람이 확인한 보고서)를 먼저, 그 뒤에 가장 최근 실행 요약을 붙인다.
    # 최근 실행은 시험용 소량 측정일 수 있어 공식 결과로 착각하면 안 된다.
    shown = set()
    for k, v in reg.items():
        canon = Path(v["cwd"]) / v["canonical"] if v.get("canonical") else None
        if canon and canon.is_file() and str(canon) not in shown:
            shown.add(str(canon))
            # 결과 문서는 차수마다 **뒤에** 덧붙는다. 앞 2,500자만 넣던 때에는
            # 연구 2호의 2·3차 표가 부서에 한 번도 보이지 않았다 — 보이지 않는
            # 표를 해석하라고 하면 숫자를 지어낸다. 머리(제목·조건)와 꼬리(최신)를 넣는다.
            text = canon.read_text(encoding="utf-8")
            if len(text) > 6000:
                text = text[:1200] + "\n\n… (중간 생략 — 전체는 위 파일) …\n\n" + text[-4800:]
            lines += ["", f"## 공식 결과 ({canon})", text]
    for k, v in reg.items():
        path, summary = _latest_summary(v)
        if summary and path not in shown:
            shown.add(path)
            lines += ["", f"## 가장 최근 실행 요약 — {v['label']} ({path}) · 시험 실행일 수 있음",
                      summary[:800]]
    lines += ["", "결과를 인용할 때는 위 표의 숫자만 쓴다. 없는 숫자를 만들지 않는다."]
    return "\n".join(lines)


register(Integration(
    name="experiment",
    label="실험 실행기 (이 PC)",
    icon="",
    required=[],
    probe=probe,
    context=context,
    actions={
        "run": Action(
            id="run",
            label="등록된 실험 실행 (GPU 사용 가능)",
            run=run,
            schema={"experiment": "experiments.json 에 등록된 이름 (필수)",
                    "params": "등록된 인자만 {이름: 값} (선택)",
                    "department": "결과를 돌려받을 부서 (선택, 기본 research_dept)"},
        ),
    },
    docs="experiment",
))
