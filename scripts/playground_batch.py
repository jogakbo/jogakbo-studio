"""모델 놀이터 질문 묶음 — 같은 질문을 여러 모델에 던지고 사랑방 비교 표(stats)를 모아 남긴다.

    python scripts/playground_batch.py --local                     # 이 PC 의 Ollama 모델
    python scripts/playground_batch.py --cloud                     # 라우터(FreeLLMAPI)의 무료 모델
    python scripts/playground_batch.py --models ollama:qwen2.5:7b,router:gpt-oss-120b --limit 2

돌아가는 스튜디오 서버(:9000)의 사랑방 API 를 그대로 쓴다. 모델마다 임시 에이전트(이름 '놀이터1'…)를 만들고,
질문마다 방을 만들어(4명씩 나눔) 진행이 끝나기를 기다린 뒤 stats 와 대화 기록을 모은다.
끝나면(실패·중단이어도) 임시 방과 에이전트를 지운다. 기본 에이전트(가람·나래)는 건드리지 않는다.
결과: reports/playground/<시각>-<local|cloud|custom>/ 에 result.json, result.md, q01.md… (대화 기록)

로컬 모델은 GPU 온도 지킴이(logs/gpu_guard.heartbeat)가 살아 있을 때만 돌린다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = ROOT / "scripts" / "playground" / "questions.txt"
OUT = ROOT / "reports" / "playground"
BEAT = ROOT / "logs" / "gpu_guard.heartbeat"
PREFIX = "놀이터"
GROUP = 4                     # 사랑방 한 방의 최대 참가자(sarangbang.MAX_MEMBERS)

# 고르지 않으면 쓰는 모델. 지금 쓸 수 있는 것만 남긴다(사랑방 모델 목록의 available).
LOCAL_DEFAULT = ["qwen2.5:7b", "exaone3.5:7.8b", "llama3.1:8b", "gemma3:12b"]
CLOUD_DEFAULT = ["gemini-3.8-flash", "qwen3.8-27b", "gemma-4-31b-it", "gpt-oss-120b",
                 "glm-4.7-flash", "llama-3.3-70b-fp8-fast", "nemotron-3.5-super-vl", "mistral-small-3.1-24b"]


class Api:
    def __init__(self, base: str):
        self.base = base.rstrip("/")

    def call(self, method: str, path: str, body: dict | None = None, timeout: float = 30):
        data = json.dumps(body or {}).encode("utf-8") if method == "POST" else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            msg = e.read().decode("utf-8", "replace")[:300]
            raise RuntimeError(f"{method} {path} → {e.code} {msg}") from None

    def get(self, path: str, **kw):
        return self.call("GET", path, **kw)

    def post(self, path: str, body: dict | None = None, **kw):
        return self.call("POST", path, body, **kw)


def load_questions(path: Path) -> list[dict]:
    out = []
    for block in path.read_text(encoding="utf-8").split("\n---"):
        lines = [ln for ln in block.strip("-\n").splitlines()]
        tag = re.sub(r"^q\d+\s*", "", ([ln.lstrip("# ").strip() for ln in lines if ln.startswith("#")] or [""])[-1])   # 질문 바로 위 메모
        text = "\n".join(ln for ln in lines if not ln.startswith("#")).strip()
        if text:
            out.append({"id": f"q{len(out) + 1:02d}", "tag": tag, "text": text})
    return out


def available(api: Api) -> dict[str, set[str]]:
    groups = api.get("/api/sarangbang/models?fresh=1", timeout=60)["groups"]
    return {g["id"]: {m["id"] for m in g["models"] if m["available"]} for g in groups if g["ready"]}


def pick(api: Api, mode: str, spec: str, n: int) -> list[tuple[str, str]]:
    have = available(api)
    if spec:
        want = []
        for item in spec.split(","):
            prov, _, model = item.strip().partition(":")
            want.append((prov, model))
        missing = [f"{p}:{m}" for p, m in want if m not in have.get(p, set())]
        if missing:
            print("지금 쓸 수 없는 모델은 뺍니다: " + ", ".join(missing))
        return [(p, m) for p, m in want if m in have.get(p, set())]
    prov, default = ("ollama", LOCAL_DEFAULT) if mode == "local" else ("router", CLOUD_DEFAULT)
    pool = have.get(prov, set())
    chosen = [m for m in default if m in pool]
    return [(prov, m) for m in chosen[:n]]


def gpu_ok() -> bool:
    try:
        return time.time() - BEAT.stat().st_mtime < 300
    except OSError:
        return False


def wait_room(api: Api, rid: str, limit: float) -> tuple[dict, bool]:
    """진행이 끝날 때까지 기다린다. 시간을 넘기면 멈추기를 누르고 False."""
    t0 = time.time()
    time.sleep(3)
    while True:
        v = api.get(f"/api/sarangbang/rooms/{rid}")
        if not v.get("busy"):
            return v, True
        if time.time() - t0 > limit:
            api.post(f"/api/sarangbang/rooms/{rid}/cancel")
            for _ in range(60):
                time.sleep(2)
                v = api.get(f"/api/sarangbang/rooms/{rid}")
                if not v.get("busy"):
                    break
            return v, False
        time.sleep(4)


def transcript(q: dict, v: dict) -> str:
    out = [f"# {q['id']} {q['tag']}", "", "> " + q["text"].replace("\n", "\n> "), ""]
    for m in v.get("messages") or []:
        if m["kind"] == "user":
            continue
        who = m.get("name") or ("시스템" if m["kind"] == "system" else "?")
        extra = []
        if m.get("model"):
            extra.append(m["model"])
        if m.get("sec") is not None:
            extra.append(f"{m['sec']}초")
        if m.get("phase"):
            extra.append(m["phase"])
        out += [f"## {who}" + (f" ({', '.join(extra)})" if extra else ""), "", m["text"].strip(), ""]
    return "\n".join(out)


def total(rows: list[dict]) -> list[dict]:
    """질문 전체를 모델마다 합친 줄."""
    acc: dict[str, dict] = {}
    for r in rows:
        k = r["model"]
        a = acc.setdefault(k, {"model": k, "local": r["local"], "rooms": 0, "said": 0, "chars": 0, "eqs": 0,
                               "wrong": 0, "foreign": 0, "passes": 0, "errors": 0, "stopped": 0,
                               "_sec": [], "_first": [], "served": []})
        a["rooms"] += 1
        for f in ("said", "chars", "eqs", "wrong", "foreign", "passes", "errors", "stopped"):
            a[f] += r.get(f) or 0
        if r.get("avg_sec") is not None:
            a["_sec"].append(r["avg_sec"])
        if r.get("first_sec") is not None:
            a["_first"].append(r["first_sec"])
        for s in r.get("served") or []:
            if s not in a["served"]:
                a["served"].append(s)
    out = []
    for a in acc.values():
        sec, first = a.pop("_sec"), a.pop("_first")
        a["avg_sec"] = round(sum(sec) / len(sec), 1) if sec else None
        a["first_sec"] = round(sum(first) / len(first), 1) if first else None
        a["avg_chars"] = round(a["chars"] / a["said"]) if a["said"] else None
        a["wrong_rate"] = round(a["wrong"] / a["eqs"], 3) if a["eqs"] else None
        out.append(a)
    out.sort(key=lambda a: (a["said"] == 0, a["wrong_rate"] if a["wrong_rate"] is not None else 9, -a["eqs"]))
    return out


def fmt(x) -> str:
    return "—" if x is None else str(x)


def markdown(meta: dict, tot: list[dict], per: list[dict]) -> str:
    out = [f"# 모델 놀이터 결과 {meta['started']}", "",
           f"- 모드: {meta['mode']} · 질문 {meta['questions']}개 · 모델 {len(meta['models'])}개 · 걸린 시간 {meta['minutes']}분",
           "- 기계가 센 것만 적었다. 답이 좋은지는 대화 기록(qNN.md)을 읽고 사람이 본다.",
           "- 계산 = 검산한 식 수 / 틀린 식 수. 틀린 비율이 낮은 순, 같으면 식이 많은 순.", "",
           "| 모델 | 계산(식/틀림) | 말한 수 | 평균 글자 | 첫 답(초) | 평균(초) | 다른 글자 섞임 | 패스 | 오류 | 멈춤 | 답한 곳 |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for a in tot:
        out.append(f"| {a['model']} | {a['eqs']}/{a['wrong']} | {a['said']} | {fmt(a['avg_chars'])} | {fmt(a['first_sec'])} | "
                   f"{fmt(a['avg_sec'])} | {a['foreign']} | {a['passes']} | {a['errors']} | {a['stopped']} | {', '.join(a['served']) or '—'} |")
    out += ["", "## 질문별", ""]
    for p in per:
        flag = "" if p["finished"] else " (시간 초과로 멈춤)"
        out += [f"### {p['id']} {p['tag']}{flag}", "",
                "| 모델 | 계산(식/틀림) | 말한 수 | 첫 답(초) | 오류 |", "|---|---|---|---|---|"]
        for r in p["rows"]:
            out.append(f"| {r['model']} | {r['eqs']}/{r['wrong']} | {r['said']} | {fmt(r['first_sec'])} | {r['errors']} |")
        out.append("")
    return "\n".join(out)


def cleanup(api: Api, rooms: list[str], agents: list[str]) -> None:
    for rid in rooms:
        for _ in range(30):
            try:
                api.post(f"/api/sarangbang/rooms/{rid}/delete")
                break
            except RuntimeError as e:
                if "답하는 중" in str(e):
                    api.post(f"/api/sarangbang/rooms/{rid}/cancel")
                    time.sleep(2)
                    continue
                print(f"방 지우기 실패 {rid}: {e}")
                break
    for aid in agents:
        try:
            api.post(f"/api/sarangbang/agents/{aid}/delete")
        except RuntimeError as e:
            print(f"에이전트 지우기 실패 {aid}: {e}")


def leftovers(api: Api) -> list[str]:
    """지난 실행이 남긴 임시 에이전트(이름이 '놀이터'로 시작하고 기본이 아닌 것)."""
    meta = api.get("/api/sarangbang/meta")
    return [a["id"] for a in meta.get("agents") or [] if a["name"].startswith(PREFIX) and not a.get("default")]


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--local", action="store_true", help="이 PC 의 Ollama 모델")
    g.add_argument("--cloud", action="store_true", help="라우터의 무료 모델")
    ap.add_argument("--models", default="", help="provider:model 을 쉼표로 (예: ollama:qwen2.5:7b,router:gpt-oss-120b)")
    ap.add_argument("-n", type=int, default=8, help="기본 목록에서 쓸 모델 수")
    ap.add_argument("--limit", type=int, default=0, help="앞에서부터 질문 몇 개만")
    ap.add_argument("--questions", default=str(QUESTIONS))
    ap.add_argument("--room-timeout", type=float, default=900, help="방 하나 최대 초")
    ap.add_argument("--base", default="http://127.0.0.1:9000")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    mode = "custom" if a.models else ("local" if a.local else "cloud")
    api = Api(a.base)
    try:
        api.get("/api/sarangbang/meta")
    except Exception as e:  # noqa: BLE001
        print(f"스튜디오 서버에 닿지 않습니다({a.base}): {e}")
        return 2
    old = leftovers(api)
    if old:
        print(f"지난 실행이 남긴 임시 에이전트 {len(old)}명을 지웁니다")
        cleanup(api, [], old)

    models = pick(api, mode, a.models, a.n)
    if not models:
        print("쓸 수 있는 모델이 없습니다")
        return 2
    if any(p == "ollama" for p, _ in models) and not gpu_ok():
        print("GPU 온도 지킴이가 살아 있지 않아 로컬 모델은 돌리지 않습니다(logs/gpu_guard.heartbeat)")
        return 3
    qs = load_questions(Path(a.questions))
    if a.limit:
        qs = qs[:a.limit]
    started = datetime.now()
    out = Path(a.out) / f"{started:%Y%m%d-%H%M}-{mode}"
    out.mkdir(parents=True, exist_ok=True)
    print(f"모델 {len(models)}개: {', '.join(m for _, m in models)}")
    print(f"질문 {len(qs)}개 → {out}")

    agents: list[str] = []
    rooms: list[str] = []
    per: list[dict] = []
    try:
        ids = []
        for i, (prov, model) in enumerate(models, 1):
            ag = api.post("/api/sarangbang/agents", {"name": f"{PREFIX}{i}", "persona": "basic",
                                                     "provider": prov, "model": model})
            agents.append(ag["id"])
            ids.append(ag["id"])
        groups = [ids[i:i + GROUP] for i in range(0, len(ids), GROUP)]
        if len(groups) > 1 and len(groups[-1]) == 1:       # 혼자 남으면 대화가 안 된다 — 앞 방에서 하나 데려온다
            groups[-1].insert(0, groups[-2].pop())
        for q in qs:
            prow = {"id": q["id"], "tag": q["tag"], "rows": [], "finished": True, "rooms": []}
            for gi, grp in enumerate(groups, 1):
                room = api.post("/api/sarangbang/rooms", {"title": f"[{PREFIX}] {q['id']}-{gi}", "members": grp})
                rid = room["id"]
                rooms.append(rid)
                t0 = time.time()
                api.post(f"/api/sarangbang/rooms/{rid}/messages", {"text": q["text"]})
                v, done = wait_room(api, rid, a.room_timeout)
                st = api.get(f"/api/sarangbang/rooms/{rid}/stats")
                prow["rows"] += st["rows"]
                prow["finished"] = prow["finished"] and done
                prow["rooms"].append({"sec": round(time.time() - t0, 1), "finished": done})
                (out / f"{q['id']}-{gi}.md").write_text(transcript(q, v), encoding="utf-8")
                api.post(f"/api/sarangbang/rooms/{rid}/delete")
                rooms.remove(rid)
                print(f"  {q['id']}-{gi}: {round(time.time() - t0)}초{'' if done else ' (시간 초과)'}", flush=True)
            per.append(prow)
            if any(p == "ollama" for p, _ in models) and not gpu_ok():
                print("GPU 온도 지킴이가 멈췄습니다. 여기서 그칩니다")
                break
    finally:
        cleanup(api, rooms, agents)

    rows = [r for p in per for r in p["rows"]]
    tot = total(rows)
    meta = {"started": f"{started:%Y-%m-%d %H:%M}", "mode": mode, "questions": len(per),
            "models": [f"{p}:{m}" for p, m in models],
            "minutes": round((datetime.now() - started).total_seconds() / 60, 1)}
    (out / "result.json").write_text(json.dumps({"meta": meta, "total": tot, "per_question": per},
                                                ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "result.md").write_text(markdown(meta, tot, per), encoding="utf-8")
    print(f"끝: {out / 'result.md'}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
