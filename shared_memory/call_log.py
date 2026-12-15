"""모델 호출 기록 — 누가 실제로 답했고 얼마나 썼는가.

전에는 170번 중 168번이 `auto:hermes` 로만 남았다. 라우터가 무엇을 골랐는지는
응답 머리글(`X-Routed-Via`)에 있었는데 읽지 않고 버렸다. 실제 모델을 모르면
품질이 나쁜 이유도, 어떤 모델을 빼야 하는지도 알 수 없다.

한 줄 = 호출 한 번. `logs/calls/YYYY-MM.jsonl`. **본문은 적지 않는다** —
프롬프트 전문은 프로젝트 보관소(archive)가 따로 갖는다.
받지 못한 값은 0 이 아니라 None 이다(모름과 없음은 다르다).
"""
from __future__ import annotations

import json
import threading
import time
from collections import defaultdict
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "logs" / "calls"
_LOCK = threading.Lock()
FIELDS = ("provider", "requested", "actual", "ok", "secs", "tokens_in", "tokens_out",
          "finish", "purpose", "ref", "dept", "error", "fallbacks", "verify")
# provider "truth_verify" 줄은 모델 호출이 아니라 검증기가 답을 고친 기록이다(bridge/truth_verify.py).
# 횟수·한도·모델 요약에 넣지 않는다.
NOT_CALLS = {"truth_verify"}


def record(row: dict) -> dict:
    out = {"ts": round(time.time(), 1), **{k: row.get(k) for k in FIELDS}}
    if out["error"]:
        out["error"] = " ".join(str(out["error"]).split())[:200]
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        with _LOCK, (DIR / time.strftime("%Y-%m.jsonl")).open("a", encoding="utf-8") as f:
            f.write(json.dumps(out, ensure_ascii=False) + "\n")
    except OSError:
        pass                       # 기록이 안 된다고 일을 멈추지 않는다
    return out


def rows(days: float = 7) -> list[dict]:
    since, out = time.time() - days * 86400, []
    for f in sorted(DIR.glob("*.jsonl")) if DIR.is_dir() else []:
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("ts", 0) >= since:
                out.append(r)
    return out


def used_today(provider: str) -> int:
    """오늘(이 PC 시각) 그 프로바이더를 부른 횟수. 실패도 센다."""
    day = time.strftime("%Y-%m-%d")
    return sum(1 for r in rows(1.1) if r.get("provider") == provider and provider not in NOT_CALLS
               and time.strftime("%Y-%m-%d", time.localtime(r["ts"])) == day)


def summary(days: float = 7) -> dict:
    g: dict[tuple, dict] = defaultdict(lambda: {"calls": 0, "failed": 0, "secs": 0.0,
                                                "tokens_in": 0, "tokens_out": 0, "unknown_tokens": 0})
    rs = [r for r in rows(days) if r.get("provider") not in NOT_CALLS]
    for r in rs:
        x = g[(r.get("provider") or "?", r.get("actual") or r.get("requested") or "?")]
        x["calls"] += 1
        x["failed"] += 0 if r.get("ok") else 1
        x["secs"] += r.get("secs") or 0
        if r.get("ok") and r.get("tokens_out") is None:
            x["unknown_tokens"] += 1
        x["tokens_in"] += r.get("tokens_in") or 0
        x["tokens_out"] += r.get("tokens_out") or 0
    models = [{"provider": k[0], "model": k[1], **v,
               "avg_secs": round(v["secs"] / v["calls"], 1)} for k, v in g.items()]
    for m in models:
        m.pop("secs")
    models.sort(key=lambda m: -m["calls"])
    return {"days": days, "calls": len(rs), "models": models}
