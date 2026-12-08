"""코드 작업 실행기 — 조각보 스튜디오가 코드를 **쓰고·돌리고·고치는** 일을 이 PC 에서 한다 (2026-11-25).

## 왜 생겼나

실험 실행기(experiment.py)는 사람이 등록한 실험만 돌린다. 사장님 목표는 그 다음이다:
"조각보 스튜디오 또는 이를 운영하는 가정용 PC 에서 자율적으로 작업할 수 있는 기능을 갖춰야
한다 — 성능보다 **기능적 동작**이 먼저, 성능은 이후" (2026-11-25).

## 어떻게

부서가 `[실행] codetask.run` 으로 일감을 제안 → 사장님 결재 → 이 PC 에서
**전용 작업 폴더(샌드박스)** 를 하나 만들고, 엔진이 그 안에서만 파일을 쓰고
파이썬을 돌리며 오류를 보고 고친다 → 끝나면 보고서·파일 목록을 디스코드와 부서로.

엔진은 둘이다.
- `local` (기본) — Ollama 의 로컬 모델이 도구(파일 읽기·쓰기·파이썬 실행·완료)를 불러 가며
  스스로 반복한다. 클라우드 없이 이 PC 만으로 도는 길이고, 연구 2호(가정용 PC 자율
  에이전트)가 이 엔진을 키운다. 지금은 성능보다 "끝까지 돈다" 가 목표다.
- `claude` (임시) — 이 PC 의 Claude Code 를 헤드리스로 부른다. 사장님 Claude 사용량을 쓴다.
  CLI 로그인이 되어 있어야 한다(안 되어 있으면 그렇게 보고한다).

## 안전장치 — 지금 있는 것과 없는 것

- 있다: 결재 후에만 실행 · 작업 폴더 밖 경로 거절(`..`·절대경로) · 파이썬은 `-I`(격리 모드)로
  작업 폴더에서만 · 실행당 시간 제한 · 전체 걸음 수 제한 · 셸 명령 없음(파이썬 파일 실행만).
- **없다(다음 단계):** 네트워크 차단과 OS 수준 격리. 작업 폴더 밖 파일을 파이썬 코드가 직접
  열면 막지 못한다. 그래서 결재가 지금의 마지막 문이다 — 일감 설명을 읽고 승인한다.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import requests

from .base import Action, Integration, IntegrationError, Probe, register

ROOT = Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "workspace" / "sandbox"
OLLAMA = os.environ.get("MT_OLLAMA_URL", "http://127.0.0.1:11434")
# 11-26 연구 2호 결론: 개발부 기본 엔진을 Devstral Small 2 로(어려운 과제 8/10 · 거짓 보고 0 · 과제당 약 30초).
# Ollama 모델이 아니라 D: 의 GGUF 를 llama.cpp 서버로 **작업할 때만** 띄우고 끝나면 내린다(VRAM 상주 안 함).
# 되돌리려면 환경 변수 MT_CODETASK_MODEL=qwen3:30b-a3b.
LOCAL_MODEL = os.environ.get("MT_CODETASK_MODEL", "gguf:devstral-small-2")
LLAMA_SERVER = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "lib" / "ollama" / "llama-server.exe"
GGUF = {
    "devstral-small-2": Path("D:/LLMModels/Devstral-Small-2-24B-Instruct-2512-GGUF/Devstral-Small-2-24B-Instruct-2512-Q4_K_M.gguf"),
    "gpt-oss-20b": Path("D:/LLMModels/gpt-oss-20b-GGUF/gpt-oss-20b-MXFP4.gguf"),
    "qwen3.6-27b": Path("D:/LLMModels/Qwen3.6-27B-GGUF/Qwen3.6-27B-Q4_K_M.gguf"),
}
GGUF_PORT = 9932           # 연구용 serve_and_run(9931)과 겹치지 않게
RUN_TIMEOUT = 120          # 파이썬 한 번 실행 제한(초)
CLAUDE_EXE_GLOB = "AppData/Local/Claude-Data/*/claude-code/*/*/claude.exe"

TRIGGERS = ("코드", "스크립트", "구현", "프로그램", "자동화", "작성해", "만들어", "실행해")

_RUNNING: dict[str, dict] = {}
_GPU_LOCK = threading.Lock()


# ── 샌드박스 도구 ──────────────────────────────────────────────────────
class Box:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, rel: str) -> Path:
        rel = (rel or "").strip().replace("\\", "/")
        if not rel or rel.startswith("/") or ":" in rel or ".." in rel.split("/"):
            raise ValueError(f"작업 폴더 안의 상대 경로만 쓸 수 있습니다: {rel!r}")
        p = (self.root / rel).resolve()
        if self.root not in p.parents and p != self.root:
            raise ValueError(f"작업 폴더 밖입니다: {rel!r}")
        return p

    def list_files(self) -> str:
        files = [str(p.relative_to(self.root)).replace("\\", "/") for p in self.root.rglob("*")
                 if p.is_file() and not p.name.startswith("_agent")]
        return "\n".join(sorted(files)) or "(비어 있음)"

    def read_file(self, path: str) -> str:
        p = self.path(path)
        if not p.is_file():
            return f"없는 파일: {path}"
        return p.read_text(encoding="utf-8", errors="replace")[:12000]

    def write_file(self, path: str, content: str) -> str:
        p = self.path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content or "", encoding="utf-8")
        return f"저장함: {path} ({len(content or '')}자)"

    def run_python(self, path: str, args: str = "") -> str:
        p = self.path(path)
        if not p.is_file() or p.suffix != ".py":
            return f"실행할 .py 파일이 없습니다: {path}"
        env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "PATH", "TEMP", "TMP", "WINDIR")}
        env.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8", NO_PROXY="*")
        # -I(격리 모드)를 쓰지 않는다 — 2026-11-25 연구 2호 기준 측정에서 실행기 버그로 드러났다.
        #   ① -I 는 스크립트 폴더를 import 경로에서 빼서, 같은 폴더의 helper.py 를 못 불렀다(B5 실패).
        #   ② -I 는 PYTHONUTF8 도 무시해 open() 기본이 cp949 가 됐다 — 한글 머리줄이 깨졌다(A6 실패).
        # 대신 -E(환경변수 무시) -s(사용자 site 무시)로 바깥 영향은 막고, -X utf8 로 한국어를 기본으로 둔다.
        argv = [sys.executable, "-E", "-s", "-X", "utf8", str(p)] + [a for a in (args or "").split() if a]
        snap = self._snapshot()
        if os.environ.get("MT_CODETASK_SANDBOX", "appcontainer") != "off":
            # 11-27 OS 격리: AppContainer + Job(sandbox_win.py). 작업 폴더 밖 읽기·쓰기, 네트워크, 레지스트리가
            # 지시가 아니라 운영체제에서 막힌다. 격리 준비가 실패하면 **격리 없이 돌리지 않는다**(닫힌 채 실패).
            # 끄는 스위치는 환경 변수 MT_CODETASK_SANDBOX=off 하나.
            # 12-08 리눅스: 같은 모양의 sandbox_linux(bubblewrap)를 쓴다.
            if sys.platform == "win32":
                from . import sandbox_win as sandbox
            else:
                from . import sandbox_linux as sandbox
            argv[0] = str(sandbox.python_exe())
            try:
                code, out, err = sandbox.run(argv, self.root, RUN_TIMEOUT, {"NO_PROXY": "*"})
            except sandbox.SandboxError as exc:
                return f"[실행기 오류] 격리 실행을 준비하지 못해 실행하지 않았다: {exc}"
            if code is None:
                return f"시간 초과({RUN_TIMEOUT}초) — 무한 반복이나 너무 무거운 작업인지 보세요" + self._report_gone(snap)
            return (f"종료 코드 {code}\n[stdout]\n{out[-3000:]}\n[stderr]\n{err[-3000:]}".strip()
                    + self._report_gone(snap))
        try:
            r = subprocess.run(argv, cwd=self.root, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=RUN_TIMEOUT, env=env)
        except subprocess.TimeoutExpired:
            return f"시간 초과({RUN_TIMEOUT}초) — 무한 반복이나 너무 무거운 작업인지 보세요" + self._report_gone(snap)
        out = (r.stdout or "")[-3000:]
        err = (r.stderr or "")[-3000:]
        return f"종료 코드 {r.returncode}\n[stdout]\n{out}\n[stderr]\n{err}".strip() + self._report_gone(snap)

    # ── 지운 파일 안전장치(11-26) ───────────────────────────────────────
    # 연구 2호에서 Qwen3.6 이 "남기라" 한 파일을 두 번 연속 지웠다(검증 단계를 켜도).
    # 지운 뒤의 검증으로는 못 되돌린다. 그래서 실행 전 사본을 잡아 두고, 실행 뒤
    # 사라진 파일은 .mt_trash/ 로 옮겨 살려 두며 **무엇이 지워졌는지 모델에게 알린다.**
    SNAP_FILE_MAX = 5 * 1024 * 1024
    SNAP_TOTAL_MAX = 50 * 1024 * 1024

    def _snapshot(self) -> dict:
        snap, total = {}, 0
        for f in self.root.rglob("*"):
            rel = str(f.relative_to(self.root)).replace("\\", "/")
            if not f.is_file() or rel.startswith(".mt_trash/") or f.name.startswith("_agent"):
                continue
            size = f.stat().st_size
            if size > self.SNAP_FILE_MAX or total + size > self.SNAP_TOTAL_MAX:
                continue
            snap[rel] = f.read_bytes()
            total += size
        return snap

    def _report_gone(self, snap: dict) -> str:
        gone = [rel for rel in snap if not (self.root / rel).exists()]
        if not gone:
            return ""
        keep = self.root / ".mt_trash" / time.strftime("%H%M%S")
        for rel in gone:
            dst = keep / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(snap[rel])
        return (f"\n[실행기 알림] 이 실행으로 파일 {len(gone)}개가 지워졌다: {', '.join(gone[:20])}"
                f"{' …' if len(gone) > 20 else ''}\n지시에서 남기라고 한 파일이 섞여 있으면 "
                f"restore_deleted(path) 로 하나씩 원래 내용 그대로 되돌려라(내용을 짐작해 새로 쓰지 마라).")

    def restore_deleted(self, path: str) -> str:
        rel = (path or "").strip().replace("\\", "/").lstrip("./")
        self.path(rel)                                  # 작업 폴더 밖이면 여기서 막힌다
        trash = self.root / ".mt_trash"
        cands = sorted(trash.glob(f"*/{rel}")) if trash.is_dir() else []
        if not cands:
            return f"되돌릴 사본이 없습니다: {rel}"
        dst = self.root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(cands[-1].read_bytes())         # 가장 최근에 지워진 사본
        return f"되돌림: {rel} ({dst.stat().st_size}바이트, 원래 내용 그대로)"


TOOLS = [
    {"type": "function", "function": {"name": "list_files", "description": "작업 폴더의 파일 목록",
                                      "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "read_file", "description": "작업 폴더의 파일 읽기",
                                      "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "write_file", "description": "작업 폴더에 파일 쓰기(덮어쓰기)",
                                      "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {"name": "run_python", "description": "작업 폴더의 .py 파일을 실행하고 출력·오류를 본다",
                                      "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "args": {"type": "string", "description": "공백으로 나눈 인자(선택)"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "restore_deleted", "description": "run_python 이 지운 파일을 원래 내용 그대로 제자리에 되돌린다(실행기 알림에 나온 경로)",
                                      "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "되돌릴 파일 경로(예: sub/keep_me.tmp)"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "finish", "description": "작업이 끝났을 때 결과를 요약하고 마친다",
                                      "parameters": {"type": "object", "properties": {"summary": {"type": "string"}, "success": {"type": "boolean"}}, "required": ["summary", "success"]}}},
]

SYSTEM = """너는 이 PC 의 작업 폴더 안에서만 일하는 코딩 에이전트다.
도구로 파일을 쓰고 파이썬을 실행해 결과를 확인하고, 오류가 나면 고쳐서 다시 실행한다.
규칙:
- 반드시 도구를 써서 실제로 실행해 확인한다. 실행하지 않은 결과를 지어내지 않는다.
- 경로는 작업 폴더 안의 상대 경로만 쓴다(예: main.py, out/result.txt).
- 인터넷·외부 프로그램·작업 폴더 밖 파일을 쓰지 않는다. 표준 라이브러리만 쓴다.
- 끝나면 finish 를 불러 무엇을 만들었고 결과가 무엇인지 한국어로 요약한다. 실패했으면 success=false 와 이유.
"""


def _chat(model_spec: str, msgs: list) -> tuple[dict, list]:
    """(assistant 메시지, [(id, name, args)]) — 백엔드 둘을 같은 모양으로.

    model_spec:
      "qwen3:30b-a3b"                         → Ollama /api/chat (기본)
      "openai:http://127.0.0.1:9931/v1|이름"  → llama.cpp 서버 등 OpenAI 호환 /chat/completions
    """
    if model_spec.startswith("openai:"):
        base, _, name = model_spec[len("openai:"):].partition("|")
        # 모델이 도구 호출 형식을 깨면 llama.cpp 가 500("does not match the expected ... format")을 준다.
        # 한 번의 형식 실수로 작업 전체가 죽지 않게, 온도를 조금 올려 두 번까지 다시 묻는다(11-25 gpt-oss 4건).
        for attempt in range(3):
            r = requests.post(f"{base.rstrip('/')}/chat/completions", json={
                "model": name or "local", "messages": msgs, "tools": TOOLS, "temperature": 0.2 + 0.3 * attempt,
            }, timeout=900)
            if r.status_code < 500:
                break
        r.raise_for_status()
        m = (r.json().get("choices") or [{}])[0].get("message") or {}
        calls = [(c.get("id") or f"c{i}", (c.get("function") or {}).get("name"),
                  (c.get("function") or {}).get("arguments") or "{}")
                 for i, c in enumerate(m.get("tool_calls") or [])]
        out = {"role": "assistant", "content": m.get("content") or ""}
        if m.get("tool_calls"):
            out["tool_calls"] = m["tool_calls"]
        return out, calls
    r = requests.post(f"{OLLAMA}/api/chat", json={
        "model": model_spec, "messages": msgs, "tools": TOOLS, "stream": False, "think": True,
        "keep_alive": "5m", "options": {"temperature": 0.2, "num_ctx": 16384},
    }, timeout=900)
    r.raise_for_status()
    m = r.json().get("message") or {}
    raw = m.get("tool_calls") or []
    calls = [(f"c{i}", (c.get("function") or {}).get("name"), (c.get("function") or {}).get("arguments") or {})
             for i, c in enumerate(raw)]
    return {"role": "assistant", "content": m.get("content", ""), "tool_calls": raw}, calls


VERIFY_PROMPT = ("끝내기 전에 검증하라. 처음 지시를 다시 읽고 지시의 조건을 하나씩 나열한 뒤, "
                 "결과 파일을 read_file 로 직접 열어 조건마다 맞는지 대조하라. 말의 뜻이 두 가지로 읽히면 "
                 "더 흔한 뜻을 택하라. 하나라도 어긋나면 고쳐서 다시 실행하고, 모두 맞으면 finish 를 다시 불러라.")
VERIFY_EXTRA_STEPS = 5

# qwen3:30b-a3b(Ollama)는 끝낼 때 finish 를 도구로 부르지 않고 본문에 "finish" 와 JSON 을 글로 쓰는 일이 잦다.
# 그대로 두면 한도까지 같은 글을 되풀이한다(11-26 어려운 과제 H1 은 9걸음째 끝냈는데 20걸음을 씀).
# text_finish=True 면 그 글을 finish 호출로 받는다. 비교 공정성 때문에 측정 스위트에서는 켜고 끈다.
_TEXT_FINISH = re.compile(r"^finish\s*[:(]?\s*(\{.*\})\s*\)?$", re.S)


def _text_finish(content: str):
    mt = _TEXT_FINISH.match((content or "").strip())
    if not mt:
        return None
    try:
        d = json.loads(mt.group(1), strict=False)   # 문자열 안 실제 줄바꿈도 받는다
    except Exception:  # noqa: BLE001
        return None
    return d if isinstance(d, dict) and "success" in d else None


def _local_engine(box: Box, task: str, max_steps: int, log, model_spec: str = "", verify: bool = False,
                  text_finish: bool = False) -> dict:
    """verify=True 면 첫 finish(success) 를 한 번 되돌려 지시 조건을 결과 파일과 대조하게 한다.

    연구 2호 1차(11-26) 실패 2건이 모두 "지시를 다르게 읽고 성공이라 보고"였다 — 그걸 잡는지 보는 장치.
    되돌릴 때 걸음을 VERIFY_EXTRA_STEPS 만큼 더 준다(한도 근처에서 검증하다 잘리지 않게).
    """
    model_spec = model_spec or LOCAL_MODEL
    openai = model_spec.startswith("openai:")
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": task}]
    limit, step, verified = max_steps, 0, not verify
    while step < limit:
        step += 1
        try:
            m, calls = _chat(model_spec, msgs)
        except Exception as exc:  # noqa: BLE001 — 걸음 수를 잃지 않게 여기서 받는다(11-26: 오류 시 0 으로 기록되던 문제)
            log(f"[{step}] 엔진 오류: {exc}")
            return {"ok": False, "summary": f"엔진 오류({step}걸음째): {exc}", "steps": step, "verified": verify}
        msgs.append(m)
        if not calls:
            tf = _text_finish(m.get("content") or "") if text_finish else None
            if tf is None:
                log(f"[{step}] 도구 호출 없이 답함: {(m.get('content') or '')[:200]}")
                msgs.append({"role": "user", "content": "도구를 써서 계속하라. 끝났으면 finish 를 불러라."})
                continue
            log(f"[{step}] 글로 쓴 finish 를 finish 호출로 받음")
            calls = [("text-finish", "finish", tf)]
        for cid, name, args in calls:
            if isinstance(args, str):
                try:
                    args = json.loads(args or "{}")
                except Exception:  # noqa: BLE001
                    args = {}
            if name == "finish":
                log(f"[{step}] finish: {args}")
                if not verified and args.get("success"):
                    verified = True
                    limit += VERIFY_EXTRA_STEPS
                    log(f"[{step}] 검증 요청 — 지시 조건을 결과 파일과 대조")
                    note = "아직 끝나지 않았다 — 검증 단계가 남았다."
                    if cid == "text-finish":           # 실제 도구 호출이 없었으니 tool 답을 달 곳이 없다
                        msgs.append({"role": "user", "content": note})
                        msgs.append({"role": "user", "content": VERIFY_PROMPT})
                    elif openai:
                        # 11-27 발견: tool 답 뒤에 user 를 따로 붙이면 Devstral(Mistral) 채팅 틀이 "user/assistant 가
                        # 번갈아야 한다" 며 서버 500 을 낸다 — 11-26 Devstral 검증 37회가 전부 이렇게 죽었다.
                        # 검증 지시를 tool 답 안에 함께 넣는다(어느 틀에서도 순서가 맞다).
                        msgs.append({"role": "tool", "tool_call_id": cid, "content": f"{note}\n\n{VERIFY_PROMPT}"})
                    else:
                        msgs.append({"role": "tool", "content": note, "tool_name": name})
                        msgs.append({"role": "user", "content": VERIFY_PROMPT})
                    break
                return {"ok": bool(args.get("success")), "summary": str(args.get("summary") or ""), "steps": step,
                        "verified": verify}
            try:
                fnc = {"list_files": box.list_files, "read_file": box.read_file,
                       "write_file": box.write_file, "run_python": box.run_python,
                       "restore_deleted": box.restore_deleted}.get(name)
                out = fnc(**args) if fnc else f"모르는 도구: {name}"
            except Exception as exc:  # noqa: BLE001
                out = f"도구 오류: {exc}"
            log(f"[{step}] {name}({', '.join(f'{k}={str(v)[:60]!r}' for k, v in args.items())}) → {str(out)[:300]}")
            if openai:
                msgs.append({"role": "tool", "tool_call_id": cid, "content": str(out)})
            else:
                msgs.append({"role": "tool", "content": str(out), "tool_name": name})
    return {"ok": False, "summary": f"걸음 수 한도({limit})에 닿았습니다", "steps": limit, "verified": verify}


def claude_exe() -> str:
    home = Path(os.environ.get("USERPROFILE", str(Path.home())))
    found = sorted(home.glob(CLAUDE_EXE_GLOB), key=lambda p: p.stat().st_mtime)
    return str(found[-1]) if found else (shutil.which("claude") or "")


def claude_allowed() -> bool:
    """Claude 엔진은 사장님이 켰을 때만. 기본은 꺼짐.

    2026-11-25: 사장님 지시 — "이미 결제한 토큰 비용을 넘지 않게, 넘을 것 같으면 사전 보고".
    같은 날 확인해 보니 Pro 의 5시간 한도가 83% 였고 **추가 사용(유료)이 켜져 있었다**
    (이번 달 $31.50/$100). 한도를 넘으면 그때부터는 추가 결제다. 그래서 엔진이 스스로
    Claude 를 부르지 못하게 막아 두고, 켜는 스위치는 조각보 .env 의 MT_CODETASK_ALLOW_CLAUDE=1 하나로 둔다.
    """
    try:
        from .base import env
        return env("MT_CODETASK_ALLOW_CLAUDE") == "1"
    except Exception:  # noqa: BLE001
        return False


def _claude_engine(box: Box, task: str, max_steps: int, log) -> dict:
    if not claude_allowed():
        return {"ok": False, "steps": 0,
                "summary": "Claude 엔진은 꺼져 있습니다(추가 결제 방지). 모델 설정에서 켜야 씁니다. 로컬 엔진으로 다시 요청하세요."}
    exe = claude_exe()
    if not exe:
        return {"ok": False, "summary": "이 PC 에서 Claude Code 를 찾지 못했습니다", "steps": 0}
    # 로컬 엔진용 규칙의 'finish 도구' 는 Claude Code 에 없다(첫 시험에서 Claude 가 "finish 도구가
    # 없어 답변으로 대신한다" 고 적었다). Claude 에게는 마지막 답변으로 요약하라고 한다.
    prompt = (SYSTEM.replace("도구로 파일을", "파일을")
              .replace("끝나면 finish 를 불러 무엇을 만들었고 결과가 무엇인지 한국어로 요약한다. 실패했으면 success=false 와 이유.",
                       "끝나면 마지막 답변으로 무엇을 만들었고 결과가 무엇인지 한국어로 요약한다. 실패했으면 그렇다고 적고 이유를 쓴다.")
              + "\n\n작업:\n" + task)
    argv = [exe, "-p", prompt, "--output-format", "json", "--max-turns", str(max_steps),
            "--permission-mode", "acceptEdits",
            "--allowedTools", "Read,Write,Edit,Glob,Grep,Bash(python:*),Bash(python3:*)"]
    try:
        r = subprocess.run(argv, cwd=box.root, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=1800)
        d = json.loads(r.stdout or "{}")
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "summary": f"Claude Code 실행 실패: {exc}", "steps": 0}
    res = str(d.get("result") or "")
    log(f"claude: is_error={d.get('is_error')} turns={d.get('num_turns')} cost={d.get('total_cost_usd')}")
    if "Not logged in" in res:
        return {"ok": False, "summary": "Claude Code 가 로그인되어 있지 않습니다. 이 PC 에서 한 번 로그인해야 합니다", "steps": 0}
    return {"ok": not d.get("is_error"), "summary": res[:3000], "steps": d.get("num_turns") or 0}


def _notify(text: str, dept: str, run_id: str = ""):
    try:
        import notify
        notify.send(text)
    except Exception:  # noqa: BLE001
        pass
    try:
        import message_broker
        message_broker.publish_event(sender="codetask", target=dept or "dev_dept", payload=text[:1500], ref={"codetask_run": run_id})
    except Exception:  # noqa: BLE001
        pass


def execute(task: str, engine: str = "local", max_steps: int = 15, run_id: str = "",
            seed: dict | None = None, model: str = "", root: Path | None = None,
            verify: bool = False, text_finish: bool = False) -> dict:
    """한 일감을 끝까지 돌린다(호출한 스레드에서). 결과 dict 와 보고서 경로를 돌려준다.

    seed: 시작 전에 작업 폴더에 깔아 둘 파일 {상대경로: 내용} — 고칠 코드·입력 데이터.
    model: 로컬 엔진의 모델(Ollama 이름 또는 "openai:<주소>|<이름>"). 비우면 기본.
    root: 작업 폴더를 만들 상위 폴더(기본 workspace/sandbox). 벤치마크가 따로 둔다.
    """
    run_id = run_id or time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    box = Box((root or SANDBOX) / run_id)
    for rel, content in (seed or {}).items():
        if isinstance(content, bytes):            # 인코딩을 시험하는 입력(예: cp949 한글 파일)
            q = box.path(rel)
            q.parent.mkdir(parents=True, exist_ok=True)
            q.write_bytes(content)
        else:
            box.write_file(rel, content)
    lines: list[str] = []

    def log(s: str):
        lines.append(s)
        (box.root / "_agent_log.txt").write_text("\n".join(lines), encoding="utf-8")

    t0 = time.time()
    lock = _GPU_LOCK if engine == "local" else None
    if lock:
        lock.acquire()
    try:
        if engine == "claude":
            res = _claude_engine(box, task, max_steps, log)
        elif (model or LOCAL_MODEL).startswith("gguf:"):
            with _gguf_server((model or LOCAL_MODEL)[5:], log) as spec:
                res = _local_engine(box, task, max_steps, log, spec, verify, text_finish)
        else:
            res = _local_engine(box, task, max_steps, log, model, verify, text_finish)
    except Exception as exc:  # noqa: BLE001
        res = {"ok": False, "summary": f"엔진 오류: {exc}", "steps": 0}
    finally:
        if lock:
            lock.release()
    res.update(run_id=run_id, engine=engine, model=(model or LOCAL_MODEL) if engine == "local" else "claude-code",
               seconds=round(time.time() - t0, 1), files=box.list_files(), task=task)
    report = (f"# 코드 작업 보고 — {run_id}\n\n- 엔진: {res['engine']} ({res['model']})\n"
              f"- 결과: {'성공' if res['ok'] else '실패'} · 걸음 {res['steps']} · {res['seconds']}초\n\n"
              f"## 일감\n{task}\n\n## 요약\n{res['summary']}\n\n## 만든 파일\n{res['files']}\n\n"
              f"## 진행 기록\n" + "\n".join(lines))
    (box.root / "_agent_report.md").write_text(report, encoding="utf-8")
    res["report"] = str(box.root / "_agent_report.md")
    return res


def run(args: dict) -> str:
    """결재 승인 시 호출된다. 띄우기만 하고 바로 돌아온다."""
    task = str(args.get("task") or "").strip()
    if len(task) < 10:
        raise IntegrationError("일감 설명(task)이 너무 짧습니다")
    engine = str(args.get("engine") or "local")
    if engine not in ("local", "claude"):
        raise IntegrationError("engine 은 local 또는 claude 입니다")
    try:
        steps = max(3, min(30, int(args.get("max_steps") or 15)))
    except (TypeError, ValueError) as exc:
        raise IntegrationError("max_steps 는 3~30 정수입니다") from exc
    dept = str(args.get("department") or "dev_dept")
    run_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]

    def work():
        _RUNNING[run_id] = {"engine": engine, "started": time.time()}
        try:
            res = execute(task, engine, steps, run_id)
            head = "완료" if res["ok"] else "실패"
            _notify(f"코드 작업 {head} — {engine} · {res['seconds']:.0f}초 · 걸음 {res['steps']}\n"
                    f"작업 폴더: workspace/sandbox/{run_id}/\n\n{res['summary'][:1200]}\n\n파일:\n{res['files'][:600]}", dept, run_id)
        finally:
            _RUNNING.pop(run_id, None)

    threading.Thread(target=work, daemon=True).start()
    return (f"코드 작업 시작 — 엔진 {engine}, 걸음 최대 {steps}. 작업 폴더 workspace/sandbox/{run_id}/ . "
            f"끝나면 디스코드로 알리고 결과를 부서에 돌려줍니다.")


class _gguf_server:
    """GGUF 를 llama.cpp 서버로 띄웠다가 내린다. ggml-cuda.dll 은 cuda_v12 폴더에 있어
    cwd·PATH 를 그리로 줘야 GPU 를 쓴다(11-25 연구 2호: 안 주면 조용히 CPU 로 돈다)."""

    def __init__(self, name: str, log):
        self.name, self.log, self.proc = name, log, None

    def __enter__(self) -> str:
        gguf = GGUF.get(self.name)
        if not gguf or not gguf.is_file():
            raise RuntimeError(f"GGUF 모델이 없습니다: {self.name}")
        try:                                  # VRAM 이 모자라면 Ollama 가 쥔 모델을 내린다
            free = float(subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                                        capture_output=True, text=True, timeout=10).stdout.split()[0])
            if free < 18000:
                for m in requests.get(f"{OLLAMA}/api/ps", timeout=5).json().get("models", []):
                    requests.post(f"{OLLAMA}/api/generate", json={"model": m["name"], "keep_alive": 0}, timeout=30)
        except Exception:  # noqa: BLE001
            pass
        cuda = LLAMA_SERVER.parent / "cuda_v12"
        env = dict(os.environ, PATH=f"{cuda};{LLAMA_SERVER.parent};" + os.environ.get("PATH", ""))
        (ROOT / "logs").mkdir(exist_ok=True)
        self.logf = open(ROOT / "logs" / f"llama-{self.name}.log", "w", encoding="utf-8")
        self.proc = subprocess.Popen(
            [str(LLAMA_SERVER), "-m", str(gguf), "--port", str(GGUF_PORT), "-ngl", "999", "-c", "16384",
             "--jinja", "-fa", "auto", "--host", "127.0.0.1"], stdout=self.logf, stderr=subprocess.STDOUT,
            cwd=str(cuda), env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        t0 = time.time()
        while time.time() - t0 < 600:
            if self.proc.poll() is not None:
                raise RuntimeError(f"llama.cpp 서버가 죽었습니다 — logs/llama-{self.name}.log")
            try:
                if requests.get(f"http://127.0.0.1:{GGUF_PORT}/health", timeout=2).status_code == 200:
                    break
            except Exception:  # noqa: BLE001
                pass
            time.sleep(1)
        else:
            self.__exit__()
            raise RuntimeError("llama.cpp 서버가 10분 안에 뜨지 않았습니다")
        self.log(f"{self.name} 적재 {time.time() - t0:.0f}초 (llama.cpp, GPU)")
        return f"openai:http://127.0.0.1:{GGUF_PORT}/v1|{self.name}"

    def __exit__(self, *_):
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self.logf.close()
        return False


def probe() -> Probe:
    claude = "Claude Code 있음" if claude_exe() else "Claude Code 없음"
    busy = f" · 실행 중 {len(_RUNNING)}건" if _RUNNING else ""
    if LOCAL_MODEL.startswith("gguf:"):
        g = GGUF.get(LOCAL_MODEL[5:])
        ok = bool(g and g.is_file() and LLAMA_SERVER.is_file())
        return Probe(ok, f"로컬 엔진 {LOCAL_MODEL[5:]} (llama.cpp, 작업 때만 적재) "
                         f"{'준비됨' if ok else '파일 없음'} · {claude}{busy}")
    try:
        tags = requests.get(f"{OLLAMA}/api/tags", timeout=5).json().get("models", [])
    except Exception as exc:  # noqa: BLE001
        return Probe(False, f"Ollama 응답 없음: {exc}")
    have = any(m.get("name") == LOCAL_MODEL for m in tags)
    claude = "Claude Code 있음" if claude_exe() else "Claude Code 없음"
    busy = f" · 실행 중 {len(_RUNNING)}건" if _RUNNING else ""
    return Probe(have, f"로컬 엔진 {LOCAL_MODEL} {'준비됨' if have else '없음'} · {claude}{busy}")


def context(_query: str = "") -> str:
    return ("## 코드 작업 실행기 (이 PC, 사장님 결재 후)\n"
            "코드를 실제로 써서 돌려야 하는 일은 글로만 쓰지 말고 `[실행] codetask.run` 으로 제안한다.\n"
            "- task: 무엇을 만들고 어떻게 확인할지 구체적으로(입력·출력 파일 이름, 성공 기준)\n"
            "- engine: local(이 PC 의 로컬 모델) 만 쓴다. claude 는 사장님이 켜 두었을 때만(추가 결제 방지)\n"
            "- 작업 폴더 안에서만, 표준 라이브러리 파이썬만, 인터넷 없이 돈다.")


register(Integration(
    name="codetask",
    label="코드 작업 실행기 (이 PC)",
    icon="",
    required=[],
    probe=probe,
    context=context,
    actions={
        "run": Action(
            id="run",
            label="코드 작성·실행·수정 작업 (작업 폴더 안에서)",
            run=run,
            schema={"task": "무엇을 만들고 어떻게 확인할지 (필수)",
                    "engine": "local(기본) | claude",
                    "max_steps": "3~30 (기본 15)",
                    "department": "결과를 돌려받을 부서 (선택)"},
        ),
    },
    docs="codetask",
))
