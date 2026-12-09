"""처음 설정(U14). 내려받은 사람이 첫 화면에서 무엇이 준비됐고 무엇이 빠졌는지 한 번에 보게 한다.

화면(SetupModal)이 GET /api/setup 으로 상태를 읽고, POST /api/setup 으로 호칭과 '끝냄'을 저장하고,
POST /api/setup/pull 로 로컬 모델을 받는다. 받는 일은 사람이 버튼을 눌렀을 때만 한다(수 GB 내려받기).

꼭 있어야 하는 것은 '쓸 수 있는 모델 하나'뿐이다. 위키·FreeLLMAPI·Hermes 는 없어도 돈다.
"""
from __future__ import annotations

import json
import re
import shutil
import threading
import time
import urllib.request
from pathlib import Path

import user_profile

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "runtime_config.json"
RECOMMEND = "qwen2.5:7b"        # 7B: 8GB 그래픽카드나 CPU 로도 돈다. 받는 크기 약 4.7GB
RECOMMEND_SIZE = "약 4.7GB"
_EMBED = re.compile(r"embed|bge|nomic|minilm", re.I)

_PULL: dict = {"model": "", "state": "", "done": 0, "total": 0, "error": "", "at": 0.0}
_PULL_LOCK = threading.Lock()


def _config() -> dict:
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(patch: dict) -> dict:
    """호칭(title), 끝냄(done), 첫 실행 말풍선을 봤는가(tour_done)만 받는다."""
    cfg = _config()
    if "title" in patch:
        t = user_profile.clean(patch.get("title") or "")
        if t:
            cfg["user_title"] = t
        else:
            cfg.pop("user_title", None)
    if "done" in patch:
        cfg["setup_done"] = bool(patch.get("done"))
    if "tour_done" in patch:       # 브라우저가 아니라 서버에 둔다 — 다른 브라우저·폰에서 다시 뜨지 않게
        cfg["tour_done"] = bool(patch.get("tour_done"))
    CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


def _ollama() -> dict:
    import agent_dispatcher as d
    if d.OLLAMA_OFF:
        return {"off": True, "installed": False, "running": False, "models": []}
    installed = bool(shutil.which("ollama") or d._ollama_exe())  # noqa: SLF001
    try:
        with urllib.request.urlopen(f"{d.OLLAMA_BASE_URL}/api/tags", timeout=3) as r:
            rows = json.loads(r.read().decode()).get("models", [])
        running = True
    except Exception:  # noqa: BLE001
        rows, running = [], False
    if running:
        installed = True
    models = [m["name"] for m in rows if not _EMBED.search(m.get("name", ""))]
    return {"off": False, "installed": installed, "running": running, "models": models}


def _cloud() -> list[str]:
    """준비된 클라우드·플랜 프로바이더 이름."""
    try:
        import providers
        return [r["label"] for r in providers.catalog()
                if r["id"] not in ("auto", "hermes", "ollama") and r.get("ready")
                and any(m.get("available", True) for m in r.get("models") or [])]
    except Exception:  # noqa: BLE001
        return []


def status(hermes: bool = False, kb: dict | None = None) -> dict:
    """hermes: 보보(Hermes)에 닿는가, kb: 위키 {available, count}. 둘 다 서버가 알고 있어 넘겨받는다."""
    cfg = _config()
    ol = _ollama()
    cloud = _cloud()
    with _PULL_LOCK:
        pull = dict(_PULL)
    return {
        "done": bool(cfg.get("setup_done")),
        "tour_done": bool(cfg.get("tour_done")),
        "title": user_profile.stored(), "default_title": user_profile.DEFAULT,
        "ollama": ol, "recommend": RECOMMEND, "recommend_size": RECOMMEND_SIZE,
        "pull": pull,
        "cloud": cloud,
        "kb": kb or {"available": False, "count": 0},
        "hermes": bool(hermes),
        "ready": bool(ol["models"] or cloud),          # 대화를 시작할 수 있는가
    }


def pull(model: str = "") -> dict:
    """로컬 모델 받기를 시작한다. 이미 받는 중이면 그대로 둔다."""
    import agent_dispatcher as d
    model = (model or RECOMMEND).strip()
    if not re.fullmatch(r"[A-Za-z0-9._:/-]{1,80}", model):
        return {"ok": False, "error": "모델 이름이 올바르지 않습니다"}
    if d.OLLAMA_OFF:
        return {"ok": False, "error": "MT_OLLAMA=off 로 로컬 모델을 끈 상태입니다"}
    with _PULL_LOCK:
        if _PULL["state"] == "pulling":
            return {"ok": True, "pull": dict(_PULL)}
        _PULL.update(model=model, state="pulling", done=0, total=0, error="", at=time.time())
    if not d.ensure_ollama():
        with _PULL_LOCK:
            _PULL.update(state="error", error="Ollama 가 돌고 있지 않습니다. 설치한 뒤 다시 눌러 주세요.")
            return {"ok": False, "pull": dict(_PULL)}
    threading.Thread(target=_pull_run, args=(d.OLLAMA_BASE_URL, model), daemon=True).start()
    with _PULL_LOCK:
        return {"ok": True, "pull": dict(_PULL)}


def _pull_run(base: str, model: str) -> None:
    req = urllib.request.Request(f"{base}/api/pull", data=json.dumps({"model": model, "stream": True}).encode(),
                                 headers={"content-type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            for line in r:
                if not line.strip():
                    continue
                row = json.loads(line)
                if row.get("error"):
                    raise RuntimeError(row["error"])
                with _PULL_LOCK:
                    if row.get("total"):
                        _PULL.update(done=int(row.get("completed") or 0), total=int(row["total"]))
                    _PULL["at"] = time.time()
                if row.get("status") == "success":
                    break
        with _PULL_LOCK:
            _PULL.update(state="done")
        try:                                   # 받은 모델이 상태 줄·모델 목록에 바로 보이게(목록은 60초 캐시)
            import providers
            providers._CACHE.pop("ollama", None)  # noqa: SLF001
        except Exception:  # noqa: BLE001
            pass
    except Exception as e:  # noqa: BLE001
        with _PULL_LOCK:
            _PULL.update(state="error", error=f"받지 못했습니다: {str(e)[:160]}")
