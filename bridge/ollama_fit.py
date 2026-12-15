"""로컬(Ollama) 모델이 대화에 맞는지, 컨텍스트를 얼마로 열지 (2026-12-10).

전에는 모델 이름 정규식(embed|bge…)만 보고 골랐다. 새 PC 에서 gemma3:12b 로 "너는 누구야" 에 2분이
걸렸고, 기본 컨텍스트(4k 근처)를 넘는 프롬프트는 Ollama 가 **조용히 앞을 잘랐다**(시스템 지시가
먼저 사라진다). 여기서는 /api/show 로 실제 능력과 최대 컨텍스트를 읽고, 이 PC 의 GPU 메모리를 보아
num_ctx 를 8k~16k 로 정한다.

- check(model) → {"chat", "ctx", "size_gb", "warn": [...], "why"} — 모델 설정 목록에 이유로 보인다.
- num_ctx(model) → int — 기본 보보가 /api/chat options.num_ctx 로 보낸다.

결과는 (모델, digest) 로 캐시한다. 모델을 다시 받으면 digest 가 바뀌어 다시 읽는다.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import urllib.request

CTX_MIN = 8192          # 이보다 작으면 "컨텍스트 8k 미만" — 시스템 지시+위키 조각+지난 말이 들어가지 않는다
CTX_MAX = 16384         # 대화에는 이 정도면 넉넉하다. 더 열면 KV 캐시가 GPU 를 넘쳐 느려진다
KV_HEADROOM_GB = 3.0    # 16k 를 열 때 모델 파일 크기 위에 남아야 할 GPU 메모리(12B 급 KV 캐시 실측 근사)

_LOCK = threading.Lock()
_SHOW: dict[tuple[str, str], dict] = {}
_VRAM: list = []        # [값] — None 도 캐시한다(nvidia-smi 가 없는 PC 에서 매번 찾지 않게)


def _base() -> str:
    import agent_dispatcher as d
    return d.OLLAMA_BASE_URL


def _post(url: str, body: dict, timeout: float = 8) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _get(url: str, timeout: float = 6) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def tags() -> list[dict]:
    """받은 모델 목록(/api/tags). 못 읽으면 빈 목록."""
    try:
        return list(_get(f"{_base()}/api/tags").get("models") or [])
    except Exception:  # noqa: BLE001
        return []


def vram_gb() -> float | None:
    """이 PC 에서 가장 큰 GPU 의 메모리(GB). NVIDIA 가 없거나 못 읽으면 None."""
    with _LOCK:
        if _VRAM:
            return _VRAM[0]
    val = None
    exe = shutil.which("nvidia-smi")
    if exe:
        try:
            out = subprocess.run([exe, "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=5,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
            nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", out)]
            val = round(max(nums) / 1024, 1) if nums else None
        except Exception:  # noqa: BLE001
            val = None
    with _LOCK:
        _VRAM[:] = [val]
    return val


def _context_of(info: dict) -> int | None:
    for k, v in (info or {}).items():
        if k.endswith(".context_length") and isinstance(v, (int, float)):
            return int(v)
    return None


def _show(model: str, digest: str = "") -> dict:
    key = (model, digest)
    with _LOCK:
        if key in _SHOW:
            return _SHOW[key]
    d = _post(f"{_base()}/api/show", {"model": model})
    row = {"caps": list(d.get("capabilities") or []), "ctx": _context_of(d.get("model_info") or {})}
    with _LOCK:
        _SHOW[key] = row
    return row


def judge(caps: list[str], ctx: int | None, size_gb: float | None, vram: float | None) -> dict:
    """판정만(입출력 없음 — 시험이 이것을 본다). caps 가 비면 옛 Ollama 라 능력을 모른다고 보고 통과."""
    chat = (not caps) or ("completion" in caps)
    warn: list[str] = []
    if not chat:
        why = "대화용 아님" + (" (임베딩 모델)" if "embedding" in caps else "")
        return {"chat": False, "ctx": ctx, "size_gb": size_gb, "warn": [why], "why": why}
    if ctx and ctx < CTX_MIN:
        warn.append(f"컨텍스트 {ctx // 1024}k — 8k 미만이라 긴 대화·위키 자료가 잘립니다")
    if vram and size_gb and size_gb > vram:
        warn.append(f"이 PC GPU 메모리({vram:.0f}GB)보다 큼 — 느릴 수 있음")
    return {"chat": True, "ctx": ctx, "size_gb": size_gb, "warn": warn, "why": " · ".join(warn)}


def check(model: str, row: dict | None = None) -> dict:
    """모델 하나를 판정한다. row 는 /api/tags 의 그 모델 줄(있으면 다시 읽지 않는다)."""
    if row is None:
        row = next((m for m in tags() if m.get("name") == model), {})
    size_gb = round(row["size"] / 1e9, 1) if row.get("size") else None
    try:
        s = _show(model, str(row.get("digest") or ""))
    except Exception:  # noqa: BLE001 — 못 읽으면 이름만으로(예전 규칙)
        embed = bool(re.search(r"embed|bge|nomic|minilm|rerank", model, re.I))
        s = {"caps": ["embedding"] if embed else [], "ctx": None}
    return judge(s["caps"], s["ctx"], size_gb, vram_gb())


def pick_ctx(model_ctx: int | None, size_gb: float | None, vram: float | None) -> int:
    """판정만. GPU 에 모델+KV 여유가 있으면 16k, 아니면(또는 모르면) 8k. 모델 최대를 넘지 않는다."""
    want = CTX_MAX if (vram and size_gb and size_gb + KV_HEADROOM_GB <= vram) else CTX_MIN
    if model_ctx:
        want = min(want, model_ctx)
    return want


def num_ctx(model: str) -> int:
    row = next((m for m in tags() if m.get("name") == model), {})
    size_gb = round(row["size"] / 1e9, 1) if row.get("size") else None
    try:
        ctx = _show(model, str(row.get("digest") or ""))["ctx"]
    except Exception:  # noqa: BLE001
        ctx = None
    return pick_ctx(ctx, size_gb, vram_gb())


def loaded(model: str) -> bool | None:
    """지금 메모리에 올라와 있는가(/api/ps). 모르면 None."""
    try:
        return any(m.get("name") == model or m.get("model") == model
                   for m in _get(f"{_base()}/api/ps", timeout=3).get("models") or [])
    except Exception:  # noqa: BLE001
        return None
