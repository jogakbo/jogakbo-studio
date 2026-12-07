"""프로바이더 — 어디의 어떤 모델에게 시킬 것인가.

화면에서 `프로바이더 → 모델` 을 고르면 여기로 온다. 실행기는 전부 같은 규격이다:

    run(provider, model, messages, ...) -> Result(text, actual, tokens_in, tokens_out, finish)

새 실행기(에이전트·플랜·API)를 붙이는 일은 `_RUN` 에 함수 하나를 더하는 것이다.
실행기는 **글만 돌려준다.** 업로드·PR 같은 바깥 행위는 조각보 결재만 할 수 있고,
그래서 에이전트형 실행기에는 바깥으로 나가는 도구를 주지 않는다.

고르는 순서: 프로젝트 지정 → 부서 지정 → 전체 기본 → 자동.
**사람이 고른 모델은 몰래 바꾸지 않는다.** 막히면 막혔다고 말한다 — 특히 '로컬'
을 고른 일은 어떤 경우에도 밖으로 보내지 않는다.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "runtime_config.json"
TIMEOUT = 300

if str(ROOT / "shared_memory") not in sys.path:
    sys.path.insert(0, str(ROOT / "shared_memory"))
import call_log  # noqa: E402


class ProviderError(RuntimeError):
    pass


@dataclass
class Result:
    text: str
    actual: str = ""                # 실제로 답한 모델. 모르면 빈 문자열
    tokens_in: int | None = None
    tokens_out: int | None = None
    finish: str = ""
    evidence: list[dict] = field(default_factory=list)   # 에이전트가 직접 읽은 글


# cost: free | plan(구독 사용량) | paid(쓴 만큼 낼 수 있음) · leaves_pc: 자료가 밖으로 나가는가
PROVIDERS: dict[str, dict] = {
    "auto":    {"label": "자동", "cost": "free", "leaves_pc": True,
                "note": "일에 맞춰 무료 클라우드를 먼저 쓰고, 막히면 초안만 로컬로 이어 갑니다"},
    "router":  {"label": "FreeLLMAPI", "cost": "free", "leaves_pc": True,
                # keybox: 화면에 키 칸만 낸다(실행은 agent_dispatcher 가 한다 — "key" 를 쓰면 _run_key 로 잘못 묶인다)
                "note": "무료 모델 묶음", "keybox": "FREELLMAPI_KEY"},
    "ollama":  {"label": "로컬", "cost": "free", "leaves_pc": False,
                "note": "이 PC 에서만 돕니다. 인터넷 조회도 하지 않습니다"},
    "gemini":  {"label": "Gemini API", "cost": "paid", "leaves_pc": True, "key": "GEMINI_API_KEY",
                "base": "https://generativelanguage.googleapis.com/v1beta/openai"},
    "openai":  {"label": "OpenAI API", "cost": "paid", "leaves_pc": True, "key": "OPENAI_API_KEY",
                "base": "https://api.openai.com/v1"},
    "xai":     {"label": "Grok API", "cost": "paid", "leaves_pc": True, "key": "XAI_API_KEY",
                "base": "https://api.x.ai/v1"},
    # Anthropic 의 OpenAI 호환 창구. 모델 목록은 자기 방식의 머리말을 요구해서 둘 다 보낸다.
    "anthropic": {"label": "Claude API", "cost": "paid", "leaves_pc": True, "key": "ANTHROPIC_API_KEY",
                  "base": "https://api.anthropic.com/v1"},
    "claude":  {"label": "Claude 플랜", "cost": "plan", "leaves_pc": True, "plan": True,
                "note": "이 PC 의 Claude Code 로 실행합니다"},
    "chatgpt": {"label": "ChatGPT 플랜", "cost": "plan", "leaves_pc": True, "plan": True,
                "note": "ChatGPT 구독 사용량을 씁니다"},
    "hermes":  {"label": "Hermes 에이전트", "cost": "free", "leaves_pc": True, "agent": True,
                "note": "웹을 직접 찾아 읽고 초안을 씁니다. 검토와 대조는 자동 모델이 맡습니다"},
}
CLAUDE_MODELS = ("sonnet", "opus", "haiku")
DEFAULT_PLAN_CAP = 10


# ── 설정 ────────────────────────────────────────────────────────────────
def config() -> dict:
    try:
        d = json.loads(CONFIG.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def save_config(patch: dict) -> dict:
    d = {**config(), **patch}
    fd, tmp = tempfile.mkstemp(dir=str(CONFIG.parent), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG)
    return d


def env(name: str) -> str:
    v = (os.environ.get(name) or "").strip()
    if v:
        return v
    try:
        m = re.search(rf"(?m)^\s*{re.escape(name)}\s*=\s*(.+?)\s*$",
                      (ROOT / ".env").read_text(encoding="utf-8", errors="replace"))
        return m.group(1).strip("'\"") if m else ""
    except OSError:
        return ""


def clean_choice(c) -> dict | None:
    """{"provider","model"} 로 다듬는다. 자동·빈 값은 None, 모르는 이름은 오류."""
    if not isinstance(c, dict):
        return None
    prov = str(c.get("provider") or "").strip()
    if prov in ("", "auto"):
        return None
    if prov not in PROVIDERS:
        raise ProviderError(f"모르는 프로바이더: {prov}")
    return {"provider": prov, "model": str(c.get("model") or "").strip()[:120]}


def choice_for(dept: str = "", project: dict | None = None) -> dict | None:
    """사람이 고른 것. 고르지 않았으면 None(자동)."""
    mc = config().get("model_choice") or {}
    for c in ((project or {}).get("model_choice"), (mc.get("dept") or {}).get(dept), mc.get("default")):
        # "자동" 을 **명시로** 고른 것도 선택이다 — 아래 단계로 넘기지 않는다.
        if isinstance(c, dict) and c.get("provider") == "auto":
            return None
        got = clean_choice(c)
        if got:
            return got
    return None


# 보보(Hermes)는 도구를 쓰는 대화형 에이전트라 OpenAI 호환 창구만 붙일 수 있다.
# 플랜(Claude Code·ChatGPT)은 각자 실행기가 따로 있어 보보의 엔진이 될 수 없다.
BOBO_OK = ("router", "ollama", "gemini", "openai", "xai", "anthropic")


def bobo_choice() -> dict | None:
    c = (config().get("model_choice") or {}).get("bobo")
    return c if isinstance(c, dict) and c.get("provider") in BOBO_OK else None


def bobo_override() -> dict | None:
    """보보 대화 한 번에 쓸 {model, base_url, api_key}. 고르지 않았으면 None(Hermes 설정 그대로).

    고른 것이 지금 못 쓰는 상태면 ProviderError — 다른 모델로 몰래 바꾸지 않는다.
    """
    c = bobo_choice()
    if not c:
        return None
    import agent_dispatcher as d
    prov, model = c["provider"], c.get("model") or ""
    if not model:
        raise ProviderError("보보 모델이 비어 있습니다 — 모델 설정에서 다시 골라 주세요")
    if prov == "router":
        return {"model": model, "base_url": d.ROUTER_BASE_URL, "api_key": d._router_key()}  # noqa: SLF001
    if prov == "ollama":
        return {"model": model, "base_url": d.OLLAMA_BASE_URL.rstrip("/") + "/v1", "api_key": "ollama"}
    meta = PROVIDERS[prov]
    key = env(meta["key"])
    if not key:
        raise ProviderError(f"보보에 고른 {meta['label']} 의 키가 없습니다 (.env {meta['key']})")
    return {"model": model, "base_url": meta["base"], "api_key": key}


def plan_state(provider: str) -> dict:
    p = (config().get("plans") or {}).get(provider) or {}
    return {"enabled": bool(p.get("enabled")), "daily": int(p.get("daily") or DEFAULT_PLAN_CAP),
            "used": call_log.used_today(provider)}


# ── 목록 ────────────────────────────────────────────────────────────────
def _get(url: str, headers: dict | None = None, timeout: float = 6):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


_CACHE: dict[str, tuple[float, dict]] = {}


def _models(name: str) -> dict:
    """{"ready": bool, "why": str, "models": [{id,label,available}]}"""
    import agent_dispatcher as d
    meta = PROVIDERS[name]
    try:
        if name == "auto":
            # 자동이 실제로 어디로 가는지 적는다. 처음 쓰는 사람은 FreeLLMAPI 가 없다.
            if d._router_key() and d._router_alive():  # noqa: SLF001
                return {"ready": True, "why": "", "models": [], "note": "무료 클라우드(FreeLLMAPI)를 먼저 쓰고, 막히면 초안만 로컬로 이어 갑니다"}
            try:
                _get(f"{d.OLLAMA_BASE_URL}/api/tags")
                return {"ready": True, "why": "", "models": [],
                        "note": "지금은 FreeLLMAPI 가 없어 이 PC 의 로컬 모델(Ollama)로 갑니다"}
            except Exception:  # noqa: BLE001
                return {"ready": False, "models": [],
                        "why": "쓸 모델이 없습니다. Ollama 를 설치해 모델을 받거나(ollama pull qwen2.5:7b), 아래에서 API 키·구독을 연결하세요"}
        if name == "router":
            try:
                _get(f"{d.ROUTER_BASE_URL}/models", {"Authorization": f"Bearer {d._router_key()}"})  # noqa: SLF001
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    return {"ready": False, "models": [],
                            "why": "FreeLLMAPI 는 돌고 있지만 키가 맞지 않습니다. FreeLLMAPI 화면의 통합 키(freellmapi-…)를 아래 칸에 넣으세요"}
            except Exception:  # noqa: BLE001
                return {"ready": False, "models": [],
                        "why": "FreeLLMAPI 가 이 PC 에서 돌고 있지 않습니다. 선택 사항입니다: 여러 회사의 무료 사용량 키를 묶어 "
                               "쓰려면 설치하세요(docs/FREELLMAPI.md). 없어도 로컬 모델과 내 API 키·구독으로 씁니다"}
            rows = _get(f"{d.ROUTER_BASE_URL}/models",
                        {"Authorization": f"Bearer {d._router_key()}"})["data"]  # noqa: SLF001
            ms = [{"id": m["id"], "label": m.get("name") or m["id"],
                   "available": bool(m.get("available", True)), "why": m.get("unavailable_reason") or "",
                   "context": m.get("context_length")}
                  for m in rows
                  # `claude-*` 는 Claude 프로그램이 붙을 때 쓰는 **별칭**이고 답은 무료
                  # 모델이 한다. 그대로 보이면 진짜 Claude 로 오해한다.
                  if not m["id"].startswith(("claude-", "auto:")) and m["id"] not in ("auto", "fusion")]
            return {"ready": True, "why": "", "models": sorted(ms, key=lambda m: not m["available"])}
        if name == "ollama":
            try:
                rows = _get(f"{d.OLLAMA_BASE_URL}/api/tags")["models"]
            except Exception:  # noqa: BLE001
                return {"ready": False, "models": [],
                        "why": "Ollama 가 이 PC 에서 돌고 있지 않습니다. https://ollama.com 에서 설치하고 "
                               "모델을 하나 받으세요(예: ollama pull qwen2.5:7b)"}
            if not rows:
                return {"ready": False, "models": [],
                        "why": "Ollama 는 있지만 받은 모델이 없습니다. 예: ollama pull qwen2.5:7b"}
            return {"ready": True, "why": "", "models": [
                {"id": m["name"], "label": f"{m['name']} · {m['size'] / 1e9:.0f}GB" if m.get("size") else m["name"], "available": True}
                for m in rows if not re.search(r"bge|embed|rerank", m["name"])]}
        if meta.get("key"):
            key = env(meta["key"])
            if not key:
                return {"ready": False, "why": f"API 키가 없습니다. 아래 칸에 넣으면 쓸 수 있습니다({meta['key']})", "models": []}
            rows = _get(meta["base"] + "/models", _auth(name, key))["data"]
            ids = [m["id"].removeprefix("models/") for m in rows]
            skip = re.compile(r"embed|tts|image|imagen|veo|audio|whisper|dall|moderation|live|aqa|sora|realtime")
            return {"ready": True, "why": "", "models": [
                {"id": i, "label": i, "available": True} for i in ids if not skip.search(i)]}
        if name == "claude":
            if not claude_exe():
                return {"ready": False, "why": "이 PC 에서 Claude Code 를 찾지 못했습니다", "models": []}
            return {"ready": True, "why": "", "models": [
                {"id": m, "label": f"Claude {m.title()} (최신)", "available": True} for m in CLAUDE_MODELS]}
        if name == "chatgpt":
            import chatgpt_plan
            return chatgpt_plan.models()
        if name == "hermes":
            import hermes_runner
            return hermes_runner.models()
    except Exception as e:  # noqa: BLE001
        return {"ready": False, "why": f"목록을 읽지 못했습니다: {str(e)[:120]}", "models": []}
    return {"ready": False, "why": "지원하지 않습니다", "models": []}


NO_MODEL = ("지금 이 PC 에서 쓸 수 있는 모델이 없습니다. "
            "Ollama 를 설치해 모델을 하나 받거나(예: ollama pull qwen2.5:7b), 모델 설정에서 API 키나 구독 플랜을 연결해 주세요.")


def no_model() -> str:
    """사람이 고를 수 있는 모델이 하나도 준비되지 않았으면 안내 문장(NO_MODEL), 하나라도 있으면 ''.
    처음 설치한 PC 에서 기술 오류 대신 이 문장을 보이려고 쓴다."""
    try:
        for row in catalog():
            if row["id"] in ("auto", "hermes"):
                continue
            if row.get("ready") and any(m.get("available", True) for m in row.get("models") or []):
                return ""
    except Exception:  # noqa: BLE001
        return ""
    return NO_MODEL


def catalog(fresh: bool = False) -> list[dict]:
    out = []
    for name, meta in PROVIDERS.items():
        at, got = _CACHE.get(name, (0.0, {}))
        if fresh or time.time() - at > 60:
            got = _models(name)
            _CACHE[name] = (time.time(), got)
        row = {"id": name, "label": meta["label"], "cost": meta["cost"],
               "leaves_pc": meta["leaves_pc"], "note": meta.get("note", ""), "key": meta.get("key") or meta.get("keybox", ""), **got}
        if meta.get("plan"):
            st = plan_state(name)
            row["plan"] = st
            if row["ready"] and not st["enabled"]:
                row["ready"], row["why"] = False, "꺼져 있습니다 — 켜면 구독 사용량을 씁니다"
        out.append(row)
    return out


# ── 실행 ────────────────────────────────────────────────────────────────
def claude_exe() -> str:
    home = Path(os.environ.get("USERPROFILE", str(Path.home())))
    found = sorted(home.glob("AppData/Local/Claude-Data/*/claude-code/*/*/claude.exe"),
                   key=lambda p: p.stat().st_mtime)
    return str(found[-1]) if found else (shutil.which("claude") or "")


def post_openai(url: str, body: dict, headers: dict, label: str) -> tuple[Result, dict]:
    """OpenAI 형식 호출 하나. (결과, 응답 머리글)"""
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            h = {k.lower(): v for k, v in resp.headers.items()}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise ProviderError(f"{label} HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise ProviderError(f"{label} 연결 실패: {exc.reason}") from exc
    choice = (data.get("choices") or [{}])[0]
    u = data.get("usage") or {}
    res = Result(text=(choice.get("message") or {}).get("content") or "",
                 actual=h.get("x-routed-via") or str(data.get("model") or ""),
                 tokens_in=u.get("prompt_tokens"), tokens_out=u.get("completion_tokens"),
                 finish=str(choice.get("finish_reason") or ""))
    if not res.text:
        raise ProviderError(f"{label}: 빈 응답 (모델이 본문을 내지 않음)")
    return res, h


def stream_openai(url: str, body: dict, headers: dict, label: str, on_text) -> Result:
    """OpenAI 형식 스트리밍 호출. 본문이 늘 때마다 on_text(지금까지의 본문)를 부른다.

    서버가 스트리밍을 안 하고 JSON 한 덩어리로 주면 그대로 읽는다(사랑방, 12-07)."""
    req = urllib.request.Request(
        url, data=json.dumps({**body, "stream": True}).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers}, method="POST")
    parts: list[str] = []
    model = finish = ""
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            h = {k.lower(): v for k, v in resp.headers.items()}
            if "event-stream" not in h.get("content-type", ""):
                data = json.loads(resp.read().decode("utf-8"))
                choice = (data.get("choices") or [{}])[0]
                text = (choice.get("message") or {}).get("content") or ""
                if not text:
                    raise ProviderError(f"{label}: 빈 응답 (모델이 본문을 내지 않음)")
                on_text(text)
                return Result(text=text, actual=h.get("x-routed-via") or str(data.get("model") or ""),
                              finish=str(choice.get("finish_reason") or ""))
            for raw in resp:
                line = raw.decode("utf-8", errors="replace").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    chunk = json.loads(payload)
                except ValueError:
                    continue
                if chunk.get("error"):
                    raise ProviderError(f"{label}: {str(chunk['error'])[:300]}")
                model = model or str(chunk.get("model") or "")
                choice = (chunk.get("choices") or [{}])[0]
                piece = (choice.get("delta") or {}).get("content")
                if piece:
                    parts.append(piece)
                    on_text("".join(parts))
                finish = str(choice.get("finish_reason") or finish or "")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise ProviderError(f"{label} HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise ProviderError(f"{label} 연결 실패: {exc.reason}") from exc
    text = "".join(parts)
    if not text:
        raise ProviderError(f"{label}: 빈 응답 (모델이 본문을 내지 않음)")
    return Result(text=text, actual=h.get("x-routed-via") or model, finish=finish)


def _auth(name: str, key: str) -> dict:
    h = {"Authorization": f"Bearer {key}"}
    if name == "anthropic":
        h.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
    return h


def _run_key(name: str, model: str, messages: list[dict], extra: dict) -> Result:
    meta = PROVIDERS[name]
    key = env(meta["key"])
    if not key:
        raise ProviderError(f"{meta['label']}: .env 에 {meta['key']} 가 없습니다")
    if not model:
        raise ProviderError(f"{meta['label']}: 모델을 고르지 않았습니다")
    return post_openai(meta["base"] + "/chat/completions",
                       {"model": model, "messages": messages, "stream": False, **extra},
                       _auth(name, key), f"{meta['label']}({model})")[0]


def _run_claude(model: str, messages: list[dict], extra: dict) -> Result:
    """이 PC 에 로그인된 공식 Claude Code 를 한 번 부른다. 도구는 하나도 주지 않는다."""
    exe = claude_exe()
    if not exe:
        raise ProviderError("이 PC 에서 Claude Code 를 찾지 못했습니다")
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    user = "\n\n".join(m["content"] for m in messages if m["role"] != "system")
    with tempfile.TemporaryDirectory() as td:
        sysf = Path(td) / "system.md"
        sysf.write_text(system or "한국어로 답한다.", encoding="utf-8")
        # API 키가 환경에 있으면 구독이 아니라 종량 과금으로 나간다. 빼고 부른다.
        e = {k: v for k, v in os.environ.items()
             if not k.startswith(("ANTHROPIC_", "CLAUDE_CODE_", "CLAUDECODE"))}
        r = subprocess.run(
            [exe, "-p", "--output-format", "json", "--max-turns", "1", "--tools", "",
             "--model", model or "sonnet", "--system-prompt-file", str(sysf),
             "--strict-mcp-config", "--setting-sources", ""],
            input=user, cwd=td, env=e, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=900)
    try:
        d = json.loads(r.stdout)
    except ValueError:
        raise ProviderError(f"Claude Code 실행 실패: {(r.stderr or r.stdout)[:200]}") from None
    if d.get("is_error") or not d.get("result"):
        raise ProviderError(f"Claude: {str(d.get('result') or d.get('subtype'))[:200]}")
    u = d.get("usage") or {}
    tin = sum(int(u.get(k) or 0) for k in
              ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return Result(text=d["result"], actual="/".join(d.get("modelUsage") or {}) or model,
                  tokens_in=tin, tokens_out=u.get("output_tokens"), finish="stop")


def _run_chatgpt(model: str, messages: list[dict], extra: dict) -> Result:
    import chatgpt_plan
    return chatgpt_plan.run(model, messages, extra)


def _run_hermes(model: str, messages: list[dict], extra: dict) -> Result:
    import hermes_runner
    return hermes_runner.run(model, messages, extra)


_RUN = {"claude": _run_claude, "chatgpt": _run_chatgpt, "hermes": _run_hermes,
        **{n: (lambda m, ms, ex, n=n: _run_key(n, m, ms, ex))
           for n, v in PROVIDERS.items() if v.get("key")}}


def run(provider: str, model: str, messages: list[dict], extra: dict) -> Result:
    meta = PROVIDERS.get(provider)
    if meta is None or provider not in _RUN:
        raise ProviderError(f"모르는 프로바이더: {provider}")
    if meta.get("plan"):
        st = plan_state(provider)
        if not st["enabled"]:
            raise ProviderError(f"{meta['label']} 은 꺼져 있습니다 — 모델 설정에서 켜야 씁니다")
        if st["used"] >= st["daily"]:
            raise ProviderError(f"{meta['label']} 하루 상한 {st['daily']}번을 다 썼습니다(한도 보호)")
    return _RUN[provider](model, messages, extra)
