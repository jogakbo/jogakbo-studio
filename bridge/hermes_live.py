"""확장 보보(Hermes)가 답을 만드는 동안의 단계 — 게이트웨이 로그(agent.log)에서 읽는다 (2026-12-10).

Hermes 세션 채팅 경로에는 진행을 묻는 API 가 없다. 그래서 화면은 "답을 기다리는 중 · N초" 만 보였고,
그 사이 라우터가 한도에 걸려 다섯 번 다시 시도하거나 로컬 모델로 넘기는 것을 알 길이 없었다.
게이트웨이는 세션마다 [sid] 를 단 줄을 남긴다(12-10 실측):

    plugins.cite-guard: wiki attach: ...                             → 위키 자료 붙이는 중
    agent.conversation_loop: API call failed (attempt 1/5) error_type=RateLimitError → 무료 모델 한도 — 다시 시도 1/5
    agent.chat_completion_helpers: Fallback activated: auto:hermes → qwen3-kb (custom) → qwen3-kb 로 넘김
    agent.tool_executor: tool mcp_jogakbo_kb_search_nodes completed  → 도구 사용: kb_search_nodes
    agent.conversation_loop: API call #1: model=qwen3-kb ... latency=31.9s → qwen3-kb 가 답함(1번째 호출)
    agent.conversation_loop: Turn ended: ...                          → 마무리 중

live(log_path, sid) -> {"active", "hermes": True, "label", "steps": [...], "model", "retries"}
로그는 끝에서 TAIL 바이트만 읽는다(화면이 0.5초마다 묻는다 — 1초 캐시).
"""
from __future__ import annotations

import os
import re
import time

TAIL = 400_000
_CACHE: dict[tuple[str, str], tuple[float, dict]] = {}

_RULES = [
    (re.compile(r"conversation turn:"), lambda m: "질문을 받았습니다"),
    (re.compile(r"cite-guard: wiki attach"), lambda m: "위키 자료 붙이는 중"),
    (re.compile(r"API call failed \(attempt (\d+)/(\d+)\) error_type=(\w+)"),
     lambda m: (f"무료 모델 한도 — 다시 시도 {m.group(1)}/{m.group(2)}" if "RateLimit" in m.group(3)
                else f"모델 호출 실패 — 다시 시도 {m.group(1)}/{m.group(2)}")),
    (re.compile(r"Fallback activated: (\S+) (?:→|->) (\S+)"), lambda m: f"{m.group(2)} 로 넘김"),
    (re.compile(r"tool (?:mcp_jogakbo_)?(\S+) completed"), lambda m: f"도구 사용: {m.group(1)}"),
    (re.compile(r"API call #(\d+): model=(\S+)"), lambda m: f"{m.group(2)} 가 답함({m.group(1)}번째 호출)"),
    (re.compile(r"Turn ended"), lambda m: "마무리 중"),
]
_MODEL = re.compile(r"API call #\d+: model=(\S+)|Fallback activated: \S+ (?:→|->) (\S+)")


def _tail(path: str) -> list[str]:
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - TAIL))
            data = f.read()
    except OSError:
        return []
    return data.decode("utf-8", errors="replace").splitlines()


def parse(lines: list[str], sid: str) -> dict:
    """그 세션의 **마지막 질문** 이후 줄만 본다(같은 대화의 앞 질문 단계가 섞이지 않게)."""
    tag = f"[{sid}]"
    mine = [ln for ln in lines if tag in ln]
    start = max((i for i, ln in enumerate(mine) if "conversation turn:" in ln), default=-1)
    if start < 0:
        return {"active": False, "hermes": True}
    steps, model, retries = [], "", 0
    for ln in mine[start:]:
        for rx, say in _RULES:
            m = rx.search(ln)
            if m:
                s = say(m)
                if not steps or steps[-1] != s:
                    steps.append(s)
                break
        mm = _MODEL.search(ln)
        if mm:
            model = mm.group(1) or mm.group(2) or model
        if "API call failed" in ln:
            retries += 1
    return {"active": True, "hermes": True, "label": steps[-1] if steps else "질문을 받았습니다",
            "steps": steps[-5:], "model": model, "retries": retries}


def live(log_path: str, sid: str) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_\-]{4,80}", sid or ""):
        return {"active": False, "hermes": True}
    key = (log_path, sid)
    at, got = _CACHE.get(key, (0.0, {}))
    if time.time() - at < 1.0:
        return got
    got = parse(_tail(log_path), sid)
    _CACHE[key] = (time.time(), got)
    if len(_CACHE) > 200:
        _CACHE.clear()
    return got
