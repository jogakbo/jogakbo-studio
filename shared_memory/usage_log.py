"""사용 기록 — 사장님이 화면에서 무엇을 눌렀나 (11-26 사장님 요청).

목적: 어디가 자주 쓰이고 어디가 안 쓰이는지, 어디서 막히는지를 숫자로 보고
화면·서버를 고친다. 나중에 모델 개선(파인튜닝 데이터 고르기)에도 쓴다.

**내용은 적지 않는다.** 대화 본문·지시문·파일 내용은 여기에 없다 — 행위 종류와
대상 id 만 적는다. 대화 본문은 보보(state.db)에 이미 있고, 지우면 휴지통 →
영구 삭제 경로로 함께 사라진다. 영구 삭제 때는 trash 가 scrub(id) 로 여기서도
그 id 가 든 줄을 지운다 — "지운 것은 조각보 서버에 기록이 남지 않는다".

한 줄 = {"ts", "type", "target", "meta"} · 월별 파일 logs/usage/YYYY-MM.jsonl
"""
from __future__ import annotations

import json
import threading
import time
from collections import Counter
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "logs" / "usage"
_LOCK = threading.Lock()
_TYPES = {"tab", "menu", "notif_open", "task_open", "trash", "approve", "reject",
          "chat_new", "chat_open", "chat_send", "project_new", "search", "error_seen"}


def _clean(v, n: int = 80) -> str:
    return str(v or "").replace("\n", " ")[:n]


def record(ev: dict, origin: str = "") -> bool:
    t = _clean(ev.get("type"), 24)
    if t not in _TYPES:
        return False
    meta = ev.get("meta") if isinstance(ev.get("meta"), dict) else {}
    row = {"ts": round(time.time(), 1), "type": t, "target": _clean(ev.get("target")),
           "meta": {_clean(k, 24): _clean(v) for k, v in list(meta.items())[:8]}}
    if origin:
        row["origin"] = _clean(origin, 40)
    DIR.mkdir(parents=True, exist_ok=True)
    with _LOCK, (DIR / time.strftime("%Y-%m.jsonl")).open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return True


def scrub(needle: str) -> int:
    """영구 삭제된 대상의 id 가 든 줄을 모든 월 파일에서 뺀다."""
    if not needle or not DIR.is_dir():
        return 0
    gone = 0
    with _LOCK:
        for f in DIR.glob("*.jsonl"):
            lines = f.read_text(encoding="utf-8").splitlines()
            kept = [x for x in lines if needle not in x]
            if len(kept) != len(lines):
                f.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")
                gone += len(lines) - len(kept)
    return gone


def summary(days: int = 7) -> dict:
    since = time.time() - days * 86400
    by_type: Counter = Counter()
    by_target: Counter = Counter()
    n = 0
    for f in sorted(DIR.glob("*.jsonl")) if DIR.is_dir() else []:
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except Exception:  # noqa: BLE001
                continue
            if r.get("ts", 0) < since:
                continue
            n += 1
            by_type[r.get("type")] += 1
            by_target[f"{r.get('type')}:{r.get('target')}"] += 1
    return {"days": days, "events": n, "by_type": dict(by_type.most_common()),
            "top": by_target.most_common(20)}
