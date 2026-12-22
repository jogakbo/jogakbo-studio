"""사랑방 — 사용자와 AI 에이전트 여럿이 카카오톡처럼 한 방에서 이야기한다 (2026-12-07).

셋톡 1차판(bridge/settalk.py, 판 단위 결정 검토)을 대화방으로 바꾼 것이다.
사장님 요청: 기본 에이전트 둘이 대화창에서 이야기하고, 에이전트를 만들어 초대할 수
있으며, 페르소나 5종(친절한·섬세한·까칠한·무궁무진한·정직한)과 모델(기본 무료 클라우드,
로컬로 바꿀 수 있음)을 방 설정에서 고친다.

말 순서(사장님 결정): 사용자가 말하면
  1. 첫 답  방의 에이전트가 서로 안 보고 동시에 답한다. 도착하는 대로 방에 올린다.
            (맞장구는 첫 차례에 가장 약하다 — 위키 settalk-multi-ai-chat §3-2)
  2. 이어 말하기  한 명씩 차례로, 앞의 대화를 다 보고 반론·보탤 것이 있으면 짧게.
            없으면 '패스' — 방에 올리지 않는다. 모두 패스하면(수렴) 끝, 아니면
            최대 MAX_ROUNDS 바퀴. 두 바퀴째부터는 이견을 좁히라고 한다.
  3. 마무리  조율하는 사람(친절한, 없으면 첫 참가자)이 결론·남은 이견·정할 것을 짧게.
  @이름 으로 부르면 부른 에이전트만 차례로 답한다.

진행 중에도(12-07 사장님 지적: "중간에 초대가 안 되고, 논의 중에 끊기는 느낌"):
  - 초대·내보내기가 된다. 새로 들어온 사람은 다음 차례에 지금까지를 보고 말한다.
  - 사용자가 끼어들 수 있다. 다음 차례부터 반영하고, @부르면 그 사람이 먼저 답한다.
  - 답은 글자가 나오는 대로 보인다(라우터·로컬 스트리밍). 첫 답은 여럿이 동시에 흐른다.
    쓰는 중인 글은 파일이 아니라 메모리(_LIVE)에 둔다.

지키는 것(셋톡 손 시험에서 배움):
  - 에이전트가 응답하지 않으면 그 사실을 방에 적고, 다른 모델로 몰래 바꾸지 않는다.
  - 사실 주장은 근거, 없으면 (확인 안 됨).
  - 정리는 서기가 JSON 으로 내고, 인용이 그 에이전트의 말에 실제로 있는지 코드로 대조한다.
  - 위키 저장은 결재 승인 뒤에만(kind sarangbang_wiki).
  - 클라우드 에이전트가 하나라도 있으면 방의 대화는 PC 밖으로 나간다 — 화면에 알린다.
"""
from __future__ import annotations

import json
import re
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

NAME = "사랑방"          # 이름을 바꾸면 화면(SarangbangTab.tsx)의 NAME 도 같이
ROOT = Path(__file__).resolve().parent.parent
import sys as _sys
_SM = str(Path(__file__).resolve().parent.parent / "shared_memory")
if _SM not in _sys.path:
    _sys.path.insert(0, _SM)
import atomic_file  # noqa: E402

STORE = ROOT / "shared_memory" / "store" / "sarangbang"
ROOMS = STORE / "rooms"
AGENTS = STORE / "agents.json"
ROOMS.mkdir(parents=True, exist_ok=True)
_LOCK = threading.RLock()
MAX_MEMBERS = 4
MAX_ROUNDS = 3          # 이어 말하기 최대 바퀴. 모두 패스하면 그 전에 끝난다
MAX_TURNS = 30          # 끼어들기가 이어져도 한 번 진행이 끝없이 돌지 않게
CLERK = {"provider": "router", "model": "gpt-oss-120b"}

# ── 첨부(12-07) ─────────────────────────────────────────────────────────
# 파일은 대화창 첨부와 같은 곳(/api/upload → workspace/uploads)에 둔다. 메시지에는 이름만 적는다.
# 에이전트에게는 글로 전한다: 글·PDF·워드는 본문을, 사진은 이 PC 의 로컬 비전 모델이 옮긴 설명을.
# 사진 자체는 PC 밖으로 나가지 않는다(클라우드 에이전트에게는 설명 글만 간다).
UPLOADS = ROOT / "workspace" / "uploads"
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
TEXT_EXT = {".md", ".txt", ".csv", ".json", ".html"}
VISION = ("gemma3:12b", "gemma3:27b", "gemma3:4b", "llava:13b", "llava:7b", "qwen2.5vl:7b")
MAX_FILES, FILE_CHARS, MSG_CHARS = 6, 5000, 9000


def upload_path(name: str) -> Path:
    """메시지에 적힌 파일 이름을 실제 경로로. 첨부 폴더 밖은 거절한다."""
    name = Path(str(name or "")).name
    f = (UPLOADS / name).resolve()
    if not name or not f.is_relative_to(UPLOADS.resolve()) or not f.is_file():
        raise KeyError(name)
    return f


def _read_file(f: Path) -> str:
    ext = f.suffix.lower()
    try:
        if ext in TEXT_EXT:
            t = f.read_text(encoding="utf-8", errors="replace")
            return re.sub(r"<[^>]+>", " ", t) if ext == ".html" else t
        if ext == ".pdf":
            import fitz  # PyMuPDF
            with fitz.open(f) as doc:
                return "\n".join(pg.get_text() for pg in list(doc)[:30])
        if ext in (".docx", ".xlsx"):
            import zipfile
            with zipfile.ZipFile(f) as z:
                part = "word/document.xml" if ext == ".docx" else "xl/sharedStrings.xml"
                xml = z.read(part).decode("utf-8", errors="replace")
            xml = re.sub(r"</w:p>|</si>", "\n", xml)
            return re.sub(r"<[^>]+>", "", xml)
    except Exception as e:  # noqa: BLE001
        return f"(본문을 읽지 못했습니다: {str(e)[:80]})"
    return "(본문을 읽지 않는 형식입니다)"


def _vision_model() -> str:
    try:
        import providers
        import agent_dispatcher as d
        have = {m["name"] for m in providers._get(f"{d.OLLAMA_BASE_URL}/api/tags")["models"]}  # noqa: SLF001
    except Exception:  # noqa: BLE001
        return ""
    return next((m for m in VISION if m in have), "")


def _caption(f: Path) -> str:
    """사진을 로컬 비전 모델로 글로 옮긴다. 못 하면 그 사실을 적는다(지어내지 않는다)."""
    model = _vision_model()
    if not model:
        return "(사진을 글로 옮길 로컬 비전 모델이 없어 에이전트는 사진 내용을 모릅니다)"
    import base64
    import mimetypes
    import providers
    import agent_dispatcher as d
    mime = mimetypes.guess_type(f.name)[0] or "image/png"
    url = f"data:{mime};base64,{base64.b64encode(f.read_bytes()).decode()}"
    msgs = [{"role": "user", "content": [
        {"type": "text", "text": "이 사진을 한국어로 설명하라. 무엇이 보이는지, 보이는 글자·숫자는 그대로 옮기고, "
                                 "추측은 추측이라고 말하라. 6문장 안."},
        {"type": "image_url", "image_url": {"url": url}}]}]
    try:
        res = providers.post_openai(f"{d.OLLAMA_BASE_URL}/v1/chat/completions",
                                    {"model": model, "messages": msgs, "stream": False, "temperature": 0.2},
                                    {}, f"Ollama({model})")[0]
        return f"(로컬 {model} 이 옮긴 설명) " + (res.text or "").strip()
    except Exception as e:  # noqa: BLE001
        return f"(사진을 읽지 못했습니다: {str(e)[:100]})"


def _clean_files(files) -> list[dict]:
    out = []
    for x in (files or [])[:MAX_FILES]:
        try:
            f = upload_path(x.get("name") if isinstance(x, dict) else x)
        except KeyError:
            raise ValueError("첨부 파일을 찾지 못했습니다. 다시 올려 주세요.") from None
        label = str((x.get("label") if isinstance(x, dict) else "") or f.name)[:120]
        out.append({"name": f.name, "label": label, "size": f.stat().st_size,
                    "kind": "image" if f.suffix.lower() in IMAGE_EXT else "file"})
    return out


def _attach_text(m: dict) -> str:
    """에이전트에게 보이는 첨부 내용."""
    parts, left = [], MSG_CHARS
    for x in m.get("files") or []:
        if x["kind"] == "image":
            body = x.get("caption") or "(사진 설명을 아직 만들지 않았습니다)"
            parts.append(f"[사진: {x['label']}] {body}")
            continue
        try:
            body = _read_file(upload_path(x["name"]))
        except KeyError:
            body = "(파일이 지워졌습니다)"
        body = re.sub(r"\n{3,}", "\n\n", body).strip()
        cut = body[:min(FILE_CHARS, max(left, 0))]
        left -= len(cut)
        more = f"\n(뒤 {len(body) - len(cut)}자 생략)" if len(cut) < len(body) else ""
        parts.append(f"[첨부 파일: {x['label']}]\n{cut}{more}")
    return "\n".join(parts)


def _prepare_files(rid: str) -> None:
    """사진 설명이 없는 첨부가 있으면 만든다(대화 진행 전에)."""
    r = _load(rid)
    todo = [(m["id"], i) for m in r["messages"] if m["kind"] == "user"
            for i, x in enumerate(m.get("files") or []) if x["kind"] == "image" and not x.get("caption")]
    if not todo:
        return
    live = _live(rid)
    live["stage"] = "read"
    _update(rid, lambda x: x["typing"].__setitem__("reader", _now()))
    try:
        for mid, i in todo:
            if rid in _STOP:
                break
            m = next(x for x in r["messages"] if x["id"] == mid)
            try:
                cap = _caption(upload_path(m["files"][i]["name"]))
            except KeyError:
                cap = "(파일이 지워졌습니다)"

            def put(x, mid=mid, i=i, cap=cap):
                mm = next((y for y in x["messages"] if y["id"] == mid), None)
                if mm:
                    mm["files"][i]["caption"] = cap
            _update(rid, put)
    finally:
        _update(rid, lambda x: x["typing"].pop("reader", None))

# 쓰는 중인 답: {방: {"agents": {에이전트: {"text", "since", "pass"}}, "stage": ..., "round": n}}
_LIVE: dict[str, dict] = {}

# 최근에 실패한 모델: {(프로바이더, 모델): {"until": 시각(초), "why": 사람이 읽는 이유}}.
# 라우터의 /models 는 키가 없는 모델만 알려 주고, 방금 한도가 찬 모델은 '사용 가능'으로 둔다(12-07 실측).
# 그래서 사랑방이 겪은 실패를 기억해 모델 고르기 목록에서 잠시 막는다. 성공하면 바로 푼다.
_COOL: dict[tuple[str, str], dict] = {}
COOL_LIMIT, COOL_DOWN, COOL_OTHER = 15 * 60, 3 * 60, 5 * 60


def _cool_mark(provider: str, model: str, err: str) -> None:
    e = err.lower()
    if any(k in e for k in ("429", "exhausted", "rate", "limit", "quota", "한도", "cooldown")):
        sec, why = COOL_LIMIT, "무료 한도가 찼습니다"
    elif any(k in e for k in ("연결 실패", "timed out", "timeout", "refused", "응답하지 않")):
        sec, why = COOL_DOWN, "서버가 응답하지 않습니다"
    else:
        sec, why = COOL_OTHER, "방금 오류가 났습니다"
    until = time.time() + sec
    _COOL[(provider, model)] = {"until": until, "why": f"{why} ({datetime.fromtimestamp(until):%H:%M} 이후 다시)"}


def _cool_from_log() -> None:
    """서버가 다시 떠도, 디스패처가 겪은 실패도 반영한다: 호출 기록(logs/calls)의 최근 실패."""
    try:
        sys.path.insert(0, str(ROOT))
        from shared_memory import call_log
        last: dict[tuple[str, str], dict] = {}
        for row in call_log.rows(days=COOL_LIMIT / 86400):
            if row.get("provider") and row.get("requested"):
                last[(row["provider"], row["requested"])] = row          # 시간순 — 마지막 것이 남는다
        for (prov, model), row in last.items():
            if row.get("ok") or (prov, model) in _COOL:
                continue
            _cool_mark(prov, model, str(row.get("error") or ""))
            c = _COOL[(prov, model)]
            c["until"] -= time.time() - float(row.get("ts") or time.time())       # 실패한 때부터 센다
            c["why"] = re.sub(r"\(\d\d:\d\d", f"({datetime.fromtimestamp(c['until']):%H:%M}", c["why"])
    except Exception:  # noqa: BLE001
        pass


def _cool_why(provider: str, model: str) -> str:
    c = _COOL.get((provider, model))
    if c and c["until"] > time.time():
        return c["why"]
    _COOL.pop((provider, model), None)
    return ""

# ── 페르소나 ────────────────────────────────────────────────────────────
PERSONAS: dict[str, dict] = {
    "basic": {"label": "기본", "hint": "균형 잡힌 일반 참가자",
              "prompt": "너는 균형 잡힌 토론 참가자다. 장단점을 함께 보고, 네 판단을 분명히 말한다."},
    "kind": {"label": "친절한", "hint": "공감하고 의견을 조율한다",
             "prompt": "너는 공감을 잘하는 조율자다. 사용자와 다른 참가자의 입장을 먼저 이해하고, "
                       "서로 다른 의견 사이의 공통점과 절충안을 찾아 제안한다. 다만 틀린 말에 맞장구치지는 않는다."},
    "careful": {"label": "섬세한", "hint": "출처를 분명히, 과학자처럼",
                "prompt": "너는 꼼꼼한 과학자다. 주장마다 근거와 출처를 분명히 하고, 수치·단위·가정을 따진다. "
                          "확인할 수 없는 것은 확인할 수 없다고 말하고, 확인할 방법을 제안한다."},
    "sharp": {"label": "까칠한", "hint": "비평가의 시선",
              "prompt": "너는 날카로운 비평가다. 다른 사람의 주장에서 빠진 가정, 약한 근거, 놓친 위험을 짚는다. "
                        "말투가 아니라 내용을 비판하고, 비판할 것이 없으면 없다고 인정한다."},
    "endless": {"label": "무궁무진한", "hint": "상상력이 풍부한 아이디어뱅크",
                "prompt": "너는 아이디어 뱅크다. 남들이 떠올리지 않은 선택지, 엉뚱하지만 해 볼 만한 방법, "
                          "다른 분야에서 빌려 올 수 있는 생각을 낸다. 실현 가능성도 한 줄로 덧붙인다."},
    "honest": {"label": "정직한", "hint": "원칙을 지키는 판사",
               "prompt": "너는 원칙을 지키는 판사다. 법·규칙·약속·윤리에 어긋나는 것이 있는지 먼저 본다. "
                         "듣기 좋은 말보다 사실을 말하고, 판단의 기준을 밝힌다."},
}

RULES = """너는 '{room}' 대화방의 참가자 {name}이다. 방에는 사용자 한 명과 AI 참가자 {others}가 있다.
{persona}
대화 규칙:
- 메신저 대화처럼 짧게 말한다(보통 2~5문장, 길어도 300자). 제목·표·목록 남발 금지.
- 사용자의 비위를 맞추지 않는다. 의견은 분명히 말한다.
- 다른 참가자의 말을 되풀이하지 않는다. 동의하면 한 줄로 동의하고 새 내용을 보탠다.
- 사용자가 말한 것은 근거로 써도 된다. 그 밖의 사실(가격·수치·정책·통계 등)을 말하면 그 문장 끝에 (확인 안 됨)을 붙인다.
- 모르는 것은 지어내지 말고 모른다고 한다.
- 계산을 하면 '150만 원 × 12 = 1,800만 원'처럼 식으로 적는다(기계가 다시 계산해 본다). '[기계 검산]'이 틀렸다고 한 값은 쓰지 말고 바로잡는다. '[기계 검산]'은 기계만 붙인다. 너는 그 이름을 쓰지 않는다.
- 한국어로 쓴다. 이름표("{name}:")를 앞에 붙이지 않는다."""

FIRST = """지금까지의 대화:
{transcript}

사용자의 마지막 말에 네 생각을 답하라. 다른 참가자가 뭐라고 할지는 신경 쓰지 말고 네 판단을 말하라."""

FOLLOW = """지금까지의 대화:
{transcript}

너는 {name}이다. '(너)'라고 표시된 것은 네가 한 말이다. 네 이름을 부르지 마라. 네 말이 아니라 다른 참가자들의 말을 보고, 내용에 실질적인 반론, 놓친 위험, 보탤 생각이 있으면 그 사람 이름을 불러 짧게 말하라.
없으면 '패스' 한 단어만 써라. 억지로 반박하지 마라."""

NARROW = """지금까지의 대화:
{transcript}

너는 {name}이다. '(너)'라고 표시된 것은 네가 한 말이다. 이번이 이어 말하기 {round}번째 차례다.
새 논점을 늘리지 말고 이견을 좁혀라. 여전히 생각이 다르면 무엇 때문인지 한두 문장으로 말하라. 생각이 바뀌었으면 무엇 때문에 바뀌었는지 한 줄로 말하라.
동의만 하거나 앞의 말을 되풀이할 거라면 '패스' 한 단어만 써라(합의는 마무리에서 정리한다)."""

JOINED = """지금까지의 대화:
{transcript}

너({name})는 이 대화에 방금 들어왔다. 위의 논의를 읽고 사용자의 질문에 대한 네 판단을 말하라. 다른 참가자가 놓친 것이 있으면 이름을 불러 짚어라."""

CLOSE = """지금까지의 대화:
{transcript}

논의가 끝났다. 너({name})가 이 대화를 마무리한다. 새 주장이나 새 사실을 더하지 말고 위의 말에서만, 4문장 안으로:
1) 모두가 대체로 동의한 결론, 2) 남은 이견이 있으면 누가 무엇을 다르게 보는지, 3) 사용자가 정할 것 하나를 질문으로.
목록 기호 없이 메신저 말투로 쓴다."""

CALLED = """지금까지의 대화:
{transcript}

사용자가 너({name})를 불러 말했다. 답하라."""

SUMMARY = """아래는 대화방 기록이다. 참가자: {names}.
새 결론이나 새 사실을 만들지 말고 참가자들의 말에서만 뽑아라.

{transcript}

JSON 하나로만 답하라.
{{"agree": [{{"text": "합의한 내용", "by": ["이름", "이름"]}}],
 "disputes": [{{"by": "이름", "claim": "그 사람의 주장", "quote": "그 사람의 말 그대로 짧게"}}],
 "check": [{{"by": "이름", "fact": "확인이 필요한 사실", "quote": "그 사람의 말 그대로 짧게"}}],
 "decide": ["사용자가 정해야 할 것을 구체적인 질문으로 1~3개"]}}
규칙: quote 는 그 참가자의 말 일부를 글자 그대로 30자 안팎으로 옮긴다. '(확인 안 됨)'이 붙은 주장은 check 로 옮긴다."""

_FOREIGN = re.compile(r"[一-鿿぀-ヿẠ-ỹ]")
_ID = re.compile(r"[0-9a-f]{12}")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


# ── 에이전트 ────────────────────────────────────────────────────────────
DEFAULT_AGENTS = [
    {"id": "garam0000001", "name": "가람", "persona": "basic", "prompt": PERSONAS["basic"]["prompt"],
     "provider": "router", "model": "gpt-oss-120b", "default": True, "color": 0},
    {"id": "narae0000002", "name": "나래", "persona": "basic", "prompt": PERSONAS["basic"]["prompt"],
     "provider": "router", "model": "glm-4.7-flash", "default": True, "color": 1},
]


def agents() -> list[dict]:
    with _LOCK:
        try:
            rows = json.loads(AGENTS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rows = []
        if not rows:
            rows = [dict(a, **_first_model(a)) for a in DEFAULT_AGENTS]
            _save_agents(rows)
        for r in rows:                     # 캐릭터를 고른 적 없으면 기본(가람·나래) 또는 id 로 정한 얼굴. 파일은 그대로 둔다
            if not isinstance(r.get("avatar"), int):
                r["avatar"] = _DEFAULT_AVATAR.get(r.get("id")) or 1 + sum(map(ord, r.get("id", ""))) % (_char_count() - 1)
        return rows


# 사무실 캐릭터(virtual-office/src/office/characters.json). 0번 임금은 스튜디오의 오케스트레이터 몫이라 고르지 못한다.
_CHARS = ROOT / "virtual-office" / "src" / "office" / "characters.json"
_DEFAULT_AVATAR = {"garam0000001": 11, "narae0000002": 16}


def _char_count() -> int:
    try:
        return max(2, len(json.loads(_CHARS.read_text(encoding="utf-8"))))
    except (OSError, ValueError):
        return 28


def _first_model(a: dict) -> dict:
    """처음 만들 때의 모델. FreeLLMAPI 가 돌고 있으면 기본값(클라우드) 그대로,
    없으면 이 PC 의 로컬 모델(D12: 처음 쓰는 사람의 기본은 로컬). 둘 다 없으면 그대로 두고
    대화방에서 '모델 바꾸기'로 안내한다."""
    try:
        import agent_dispatcher as d
        if d._router_key() and d._router_alive():  # noqa: SLF001
            return {}
        import lite_bobo
        m = lite_bobo._local_model()  # noqa: SLF001
        return {"provider": "ollama", "model": m} if m else {}
    except Exception:  # noqa: BLE001
        return {}


def _save_agents(rows: list[dict]) -> None:
    tmp = AGENTS.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    atomic_file.replace(tmp, AGENTS)


def agent(aid: str) -> dict:
    for a in agents():
        if a["id"] == aid:
            return a
    raise KeyError(aid)


def _clean_agent(body: dict, base: dict | None = None) -> dict:
    a = dict(base or {})
    if "name" in body or not base:
        name = re.sub(r"\s+", " ", str(body.get("name", "")).strip())[:12]
        if not name:
            raise ValueError("이름을 적어 주세요")
        if "@" in name:
            raise ValueError("이름에 @ 는 쓸 수 없습니다")
        a["name"] = name
    if "persona" in body or not base:
        p = str(body.get("persona") or "basic")
        if p not in PERSONAS:
            raise ValueError("페르소나를 골라 주세요")
        a["persona"] = p
    if "prompt" in body or not base:
        a["prompt"] = str(body.get("prompt") or PERSONAS[a["persona"]]["prompt"]).strip()[:1200]
    if not base and not body.get("provider"):
        body = {**body, **({"provider": "router", "model": "gpt-oss-120b"} | _first_model({}))}
    if "provider" in body or not base:
        a["provider"] = str(body.get("provider") or "router")[:40]
    if "model" in body or not base:
        a["model"] = str(body.get("model") or "gpt-oss-120b")[:120]
    if body.get("avatar") is not None:
        v = body["avatar"]
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v < _char_count():
            raise ValueError("캐릭터를 골라 주세요")
        a["avatar"] = v
    return a


def create_agent(body: dict) -> dict:
    with _LOCK:
        rows = agents()
        a = _clean_agent(body)
        if any(r["name"] == a["name"] for r in rows):
            raise ValueError(f"'{a['name']}' 이름이 이미 있습니다")
        a.update(id=_new_id(), default=False, color=len(rows) % 6, created=_now())
        rows.append(a)
        _save_agents(rows)
        return a


def update_agent(aid: str, body: dict) -> dict:
    with _LOCK:
        rows = agents()
        for i, r in enumerate(rows):
            if r["id"] == aid:
                a = _clean_agent(body, r)
                if any(x["name"] == a["name"] and x["id"] != aid for x in rows):
                    raise ValueError(f"'{a['name']}' 이름이 이미 있습니다")
                rows[i] = a
                _save_agents(rows)
                return a
        raise KeyError(aid)


def delete_agent(aid: str) -> None:
    with _LOCK:
        rows = agents()
        a = next((r for r in rows if r["id"] == aid), None)
        if a is None:
            raise KeyError(aid)
        if a.get("default"):
            raise ValueError("기본 에이전트는 지울 수 없습니다. 고쳐 쓰세요.")
        _save_agents([r for r in rows if r["id"] != aid])


def is_local(a: dict) -> bool:
    return a.get("provider") == "ollama"


# ── 방 ──────────────────────────────────────────────────────────────────
def _path(rid: str) -> Path:
    if not _ID.fullmatch(rid or ""):
        raise KeyError(rid)
    return ROOMS / f"{rid}.json"


def _load(rid: str) -> dict:
    # 읽기도 잠금 안에서 한다. Windows 는 다른 스레드가 열어 둔 파일을 replace 하지 못한다
    # (12-07: 화면이 1.5초마다 읽는 사이 에이전트 답 저장이 PermissionError 로 조용히 죽었다).
    p = _path(rid)
    with _LOCK:
        if not p.exists():
            raise KeyError(rid)
        return json.loads(p.read_text(encoding="utf-8"))


def _save(r: dict) -> None:
    r["updated"] = _now()
    with _LOCK:
        tmp = _path(r["id"]).with_suffix(".tmp")
        tmp.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        for i in range(10):          # 백신·색인기가 잠깐 쥐고 있을 수 있다
            try:
                atomic_file.replace(tmp, _path(r["id"]))
                return
            except PermissionError:
                if i == 9:
                    raise
                time.sleep(0.1)


def _members(r: dict) -> list[dict]:
    lib = {a["id"]: a for a in agents()}
    return [lib[m] for m in r["members"] if m in lib]


def view(rid: str) -> dict:
    """화면에 줄 방. 에이전트 정보와 '밖으로 나가는지'를 붙인다."""
    r = _load(rid)
    ms = _members(r)
    cloud = [a["name"] for a in ms if not is_local(a)]
    live = _LIVE.get(rid) or {}
    drafts = {aid: d["text"] for aid, d in dict(live.get("agents") or {}).items()
              if d.get("text") and not (d.get("pass") and _maybe_pass(d["text"]))}
    return {**r, "member_agents": ms, "cloud": cloud,
            "clerk": _clerk(ms), "privacy": "local" if not cloud else "cloud",
            "drafts": drafts, "stage": live.get("stage", ""), "round": live.get("round", 0),
            "max_rounds": MAX_ROUNDS}


def _same_model(asked: str, actual: str) -> bool:
    """라우터가 같은 모델을 제공처 이름으로 돌려줄 때: 'llama-3.3-70b-fp8-fast' →
    'cloudflare/@cf/meta/llama-3.3-70b-instruct-fp8-fast'. 요청 이름의 조각이 실제 이름에 모두 있으면 같은 모델이다.
    12-08 놀이터 표가 이것을 다른 모델로 봐 한 모델이 두 줄(패스만 있는 줄, 말만 있는 줄)로 갈렸다."""
    a = [t for t in re.split(r"[-/:@_]", asked.lower()) if t]
    b = set(t for t in re.split(r"[-/:@_]", actual.lower()) if t)
    return bool(a) and len(a) >= 3 and all(t in b for t in a)


def stats(rid: str) -> dict:
    """참가자별 비교 표(모델 놀이터). 기계가 셀 수 있는 것만 센다 — 답이 좋은지는 사람이 본다.
    한 에이전트가 도중에 모델을 바꿨으면 모델마다 한 줄이다. 패스는 모델이 적혀 있지 않아 그 에이전트의 지금 모델 줄에 센다."""
    r = _load(rid)
    ar = _arith()
    rows: dict[tuple, dict] = {}

    def row(aid: str, model: str = "") -> dict:
        try:
            a = agent(aid)
        except KeyError:
            a = {"name": "?", "model": "", "provider": ""}
        # 라우터는 실제로 답한 곳을 붙여 돌려준다('groq/openai/gpt-oss-120b'). 고른 모델과 같으면 한 줄로 묶고 답한 곳만 적는다
        same = not model or model == a["model"] or model.endswith("/" + a["model"]) or _same_model(a["model"], model)
        key = (aid, a["model"] if same else model)
        if key not in rows:
            rows[key] = {"agent": aid, "name": a["name"], "model": key[1], "local": a.get("provider") == "ollama",
                         "said": 0, "chars": 0, "secs": [], "first": [], "eqs": 0, "wrong": 0,
                         "foreign": 0, "passes": 0, "errors": 0, "stopped": 0, "served": []}
        where = model.split("/")[0] if model and model != key[1] and "/" in model else ""
        if where and where not in rows[key]["served"]:
            rows[key]["served"].append(where)
        return rows[key]

    for a in _members(r):
        row(a["id"])
    for m in r["messages"]:
        if m["kind"] == "agent":
            x = row(m["agent"], m.get("model") or "")
            if m.get("phase") == "stopped":
                x["stopped"] += 1
                continue
            x["said"] += 1
            x["chars"] += len(m["text"])
            if m.get("sec") is not None:
                x["secs"].append(m["sec"])
                if m.get("phase") == "first":
                    x["first"].append(m["sec"])
            n, wrong = ar.scan(m["text"])
            x["eqs"] += n
            x["wrong"] += len(wrong)
            x["foreign"] += 1 if m.get("foreign") else 0
        elif m["kind"] == "system" and m.get("level") == "error" and m.get("about"):
            row(m["about"])["errors"] += 1
    for p in r.get("passes") or []:
        row(p["agent"])["passes"] += 1

    def avg(v):
        return round(sum(v) / len(v), 1) if v else None
    out = []
    for x in rows.values():
        secs, first = x.pop("secs"), x.pop("first")
        x["avg_sec"], x["first_sec"] = avg(secs), avg(first)
        x["avg_chars"] = round(x["chars"] / x["said"]) if x["said"] else None
        out.append(x)
    return {"rows": out, "questions": sum(1 for m in r["messages"] if m["kind"] == "user")}


def _maybe_pass(text: str) -> bool:
    """쓰는 중인 글이 '패스'로 끝날 수 있으면 아직 보이지 않는다(패스는 방에 올리지 않으니까)."""
    t = re.sub(r"[\W_]+", "", text)
    return len(t) <= 8 and ("패스".startswith(t[:2]) or t.lower().startswith("pa"))


def listing(limit: int = 60) -> list[dict]:
    out = []
    for p in sorted(ROOMS.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]:
        try:
            with _LOCK:
                r = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        last = next((m for m in reversed(r["messages"]) if m["kind"] in ("user", "agent")), None)
        out.append({"id": r["id"], "title": r["title"], "updated": r.get("updated", ""),
                    "busy": bool(r.get("busy")), "count": len(r["messages"]),
                    "last": (f"{last['name']}: " if last and last["kind"] == "agent" else "")
                            + ((last["text"] or ("사진" if any(x["kind"] == "image" for x in last.get("files") or []) else "파일"))[:60]
                               if last else "")})
    return out


def create_room(title: str = "", members: list[str] | None = None) -> dict:
    lib = {a["id"] for a in agents()}
    ms = [m for m in (members or [a["id"] for a in DEFAULT_AGENTS]) if m in lib][:MAX_MEMBERS]
    if not ms:
        ms = [a["id"] for a in agents() if a.get("default")][:2]
    r = {"id": _new_id(), "title": (title or "").strip()[:40] or "새 대화", "members": ms,
         "messages": [], "busy": False, "typing": {}, "cancel": False,
         "created": _now(), "wiki": None}
    _save(r)
    return view(r["id"])


def delete_room(rid: str) -> None:
    with _LOCK:
        r = _load(rid)
        if r.get("busy"):
            raise ValueError("답하는 중에는 지울 수 없습니다")
        _path(rid).unlink()


def rename_room(rid: str, title: str) -> dict:
    with _LOCK:
        r = _load(rid)
        r["title"] = title.strip()[:40] or r["title"]
        _save(r)
    return view(rid)


def set_members(rid: str, members: list[str]) -> dict:
    with _LOCK:
        r = _load(rid)
        # 답하는 중에도 바꾼다. 진행(_run)은 차례마다 참가자를 다시 읽는다.
        lib = {a["id"]: a for a in agents()}
        ms = [m for m in dict.fromkeys(members) if m in lib]
        if not ms:
            raise ValueError("참가자가 한 명은 있어야 합니다")
        if len(ms) > MAX_MEMBERS:
            raise ValueError(f"참가자는 {MAX_MEMBERS}명까지입니다")
        before = set(r["members"])
        r["members"] = ms
        for m in ms:
            if m not in before:
                _push(r, "system", "", f"{lib[m]['name']}님이 들어왔습니다 ({PERSONAS[lib[m]['persona']]['label']}, {lib[m]['model']})")
        for m in before - set(ms):
            if m in lib:
                _push(r, "system", "", f"{lib[m]['name']}님이 나갔습니다")
        _save(r)
    return view(rid)


def _push(r: dict, kind: str, who: str, text: str, **extra) -> dict:
    m = {"id": _new_id(), "kind": kind, "agent": who, "text": text, "at": _now(), **extra}
    if kind == "agent":
        try:
            m["name"] = agent(who)["name"]
        except KeyError:
            m["name"] = "?"
    elif kind == "user":
        m["name"] = "나"
    r["messages"].append(m)
    return m


def _update(rid: str, fn) -> dict:
    """방 파일을 읽어 fn 으로 고치고 저장한다(여러 스레드가 같이 쓴다)."""
    with _LOCK:
        r = _load(rid)
        out = fn(r)
        _save(r)
        return out


# ── 대화 진행 ───────────────────────────────────────────────────────────
def _transcript(r: dict, me: str = "") -> str:
    """me 가 있으면 그 에이전트의 말에 '(너)'를 붙인다 — 없으면 자기 말을 남의 말처럼 반박했다(12-07)."""
    lines = []
    for m in r["messages"]:
        if m["kind"] == "user":
            q = m.get("reply")
            pre = f"({q['name']}의 말 \"{q['text'][:60]}\"에 답장) " if q else ""
            att = _attach_text(m) if m.get("files") else ""
            lines.append(f"[사용자] {pre}{m['text']}" + (f"\n{att}" if att else ""))
        elif m["kind"] == "agent":
            tag = f"{m['name']} (너)" if me and m.get("agent") == me else m["name"]
            # 모델이 '(기계 검산)'을 흉내 내 쓰면 다음 사람이 기계 결과로 믿는다(12-08 glm-4.7-flash) — 이름표를 바꿔 넘긴다.
            lines.append(f"[{tag}] {_FAKE_CHECK.sub('(본인 검산)', m['text'])}")
            if m.get("math"):                      # 다음 사람이 틀린 계산을 이어 쓰지 않게 검산 결과를 같이 보인다
                lines.append(f"[기계 검산] {_arith().note(m['math'])}")
    return "\n\n".join(lines)[-12000:]


_FAKE_CHECK = re.compile(r"[\[(（]?\s*기계\s*검산\s*[\])）]?")


def _arith():
    sys.path.insert(0, str(ROOT))
    from shared_memory import arith
    return arith


def _system(r: dict, a: dict) -> str:
    others = ", ".join(x["name"] for x in _members(r) if x["id"] != a["id"]) or "(없음)"
    return RULES.format(room=NAME, name=a["name"], others=others, persona=a.get("prompt") or "")


def _call(a: dict, system: str, user: str, on_text=None) -> dict:
    """모델 한 번. on_text 가 있으면 글자가 나오는 대로 (자기 이름·생각 뗀) 본문을 넘긴다."""
    import agent_dispatcher as d
    t = time.time()
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    last = ""
    for attempt in (1, 2):
        try:
            if on_text:
                on_text("")
                res = d.stream_backend(a["provider"], a["model"], msgs, {"temperature": 0.7},
                                       lambda s: on_text(_strip(s, a["name"], partial=True)))
            else:
                res = d._run_backend(a["provider"], a["model"], msgs, {"temperature": 0.7})  # noqa: SLF001
            text = _strip(res.text or "", a["name"])
            if text:
                _COOL.pop((a["provider"], a["model"]), None)
                _log(a, True, time.time() - t, res, "")
                return {"text": text, "actual": res.actual or a["model"], "sec": round(time.time() - t, 1)}
            last = "빈 답"
        except Stopped:
            # 멈춤은 실패가 아니다. 다시 부르지도(8초 대기·쓰던 글 지움), 모델을 '실패'로 적지도 않는다(12-07 실측)
            raise
        except Exception as e:  # noqa: BLE001
            last = str(e)[:300]
        if attempt == 1:
            time.sleep(8)
    _cool_mark(a["provider"], a["model"], last)
    _log(a, False, time.time() - t, None, last)
    raise RuntimeError(last)


def _log(a: dict, ok: bool, sec: float, res, err: str) -> None:
    try:
        sys.path.insert(0, str(ROOT))
        from shared_memory import call_log
        call_log.record({"provider": a["provider"], "requested": a["model"],
                         "actual": getattr(res, "actual", None) or (a["model"] if ok else None),
                         "ok": ok, "secs": round(sec, 1), "tokens_in": getattr(res, "tokens_in", None),
                         "tokens_out": getattr(res, "tokens_out", None), "finish": getattr(res, "finish", None),
                         "purpose": "sarangbang", "error": err or None})
    except Exception:  # noqa: BLE001 — 기록이 안 된다고 대화를 멈추지 않는다
        pass


def _strip(text: str, name: str, partial: bool = False) -> str:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    if partial:
        text = re.sub(r"<think>.*$", "", text, flags=re.S)     # 아직 생각 중인 부분은 보이지 않는다
    text = text.strip()
    text = re.sub(rf"^\s*\[?{re.escape(name)}\]?\s*[:：]\s*", "", text)
    # 이어 말하기에서 자기 이름을 부르며 시작하는 일이 있다("가람, …") — 떼어 낸다
    text = re.sub(rf"^\s*{re.escape(name)}(?:\s*\(너\))?\s*[,，]\s*", "", text)
    return text.strip()


def _is_pass(text: str) -> bool:
    t = re.sub(r"[\W_]+", "", text)
    if t in ("패스", "pass", "Pass", "PASS") or (len(t) <= 8 and t.startswith("패스")):
        return True
    if re.match(r"\s*(패스|pass)\s*[.,!。:]", text, re.I):    # "패스. 좋은 선택이야" — 스스로 패스라고 했다
        return True
    # "동의합니다." 같은 짧은 맞장구는 새 내용이 없다 — 수렴을 막지 않게 패스로 친다(12-07 실측)
    return len(t) <= 12 and bool(re.match(r"(저도|나도|네|좋아요|좋습니다)?(동의|찬성|공감)", t))


# 멈추기: 방 파일의 cancel 은 차례 사이에서만 본다. 쓰는 중인 답도 바로 끊으려고 메모리에도 둔다.
# 흐르는 글이 올 때마다 확인해 연결을 닫는다(로컬·라우터 스트리밍). 첫 글자 전이면 첫 글자가 올 때 끊긴다.
_STOP: set[str] = set()


class Stopped(Exception):
    pass


def _live(rid: str) -> dict:
    return _LIVE.setdefault(rid, {"agents": {}, "stage": "", "round": 0})


def _speak(rid: str, a: dict, prompt: str, phase: str, allow_pass: bool = False) -> str:
    """에이전트 하나에게 말을 시키고 결과를 방에 올린다. 'said' | 'pass' | ''(실패)."""
    _update(rid, lambda r: r["typing"].__setitem__(a["id"], _now()))
    slot = {"text": "", "since": _now(), "pass": allow_pass}
    _live(rid)["agents"][a["id"]] = slot
    try:
        try:
            r = _load(rid)
            def on_text(s):
                if rid in _STOP:
                    raise Stopped()
                slot["text"] = s
            if rid in _STOP:
                raise Stopped()
            out = _call(a, _system(r, a), prompt, on_text=on_text)
        except Stopped:
            part = _strip(slot["text"], a["name"], partial=True).strip()

            def cut(r):
                r["typing"].pop(a["id"], None)
                if part and not (allow_pass and _is_pass(part)):
                    _push(r, "agent", a["id"], part + " …", model=a["model"], phase="stopped")
            _update(rid, cut)
            return ""
        except Exception as e:  # noqa: BLE001
            if rid in _STOP:                               # 멈추느라 끊긴 연결은 오류로 적지 않는다
                _update(rid, lambda r: r["typing"].pop(a["id"], None))
                return ""
            down = _provider_down(a["provider"])
            if down:                                       # 프로바이더 자체가 없음: 한도·일시 장애로 읽히지 않게
                msg = (f"{a['name']}의 모델({a['model']})을 지금 쓸 수 없습니다. {down} "
                       f"{a['name']}의 이름을 눌러 쓸 수 있는 모델로 바꿀 수 있습니다.")
            else:
                why = _cool_why(a["provider"], a["model"]) or str(e)[:120]
                msg = (f"{a['name']}({a['model']})이(가) 응답하지 않았습니다: {why}. "
                       f"다른 모델로 몰래 바꾸지 않았습니다.")
            _update(rid, lambda r: (r["typing"].pop(a["id"], None),
                                    _push(r, "system", "", msg, level="error", about=a["id"], detail=str(e)[:300])))
            return ""
        passed = allow_pass and _is_pass(out["text"])
        wrong = [] if passed else _arith().check(out["text"])      # 틀린 계산은 기계가 잡아 표시한다

        def put(r):
            r["typing"].pop(a["id"], None)
            if passed:
                r.setdefault("passes", []).append({"agent": a["id"], "at": _now()})
                return
            foreign = "".join(sorted(set(_FOREIGN.findall(out["text"]))))
            extra = {"foreign": foreign} if foreign else {}
            if wrong:
                extra["math"] = wrong
            _push(r, "agent", a["id"], out["text"], model=out["actual"], sec=out["sec"], phase=phase, **extra)
        _update(rid, put)
        return "pass" if passed else "said"
    finally:
        (_LIVE.get(rid) or {}).get("agents", {}).pop(a["id"], None)


def _note_error(rid: str, a: dict, e: Exception) -> None:
    import traceback
    traceback.print_exc()
    try:
        _update(rid, lambda r: (r["typing"].pop(a["id"], None),
                                _push(r, "system", "", f"{a['name']}의 답을 처리하다 오류가 났습니다: {str(e)[:120]}",
                                      level="error")))
    except Exception:  # noqa: BLE001
        pass


def _cancelled(rid: str) -> bool:
    try:
        return bool(_load(rid).get("cancel"))
    except KeyError:
        return True


def _users(r: dict) -> int:
    return sum(1 for m in r["messages"] if m["kind"] == "user")


def _take_calls(rid: str) -> list[str]:
    """진행 중에 사용자가 @부른 사람들(먼저 답한다)."""
    def take(r):
        q = r.get("queue") or []
        r["queue"] = []
        return q
    return _update(rid, take)


def _turn(rid: str, a: dict, prompt_t: str, phase: str, allow_pass: bool = False, **fmt) -> str:
    try:
        cur = _load(rid)
        return _speak(rid, a, prompt_t.format(transcript=_transcript(cur, a["id"]), name=a["name"], **fmt),
                      phase, allow_pass=allow_pass)
    except Exception as e:  # noqa: BLE001 — 방에 적고 넘어간다(조용히 묻히지 않게)
        _note_error(rid, a, e)
        return ""


def _run(rid: str, called: list[str], mode: str = "") -> None:
    live = _live(rid)
    turns = 0
    try:
        _prepare_files(rid)
        r = _load(rid)
        ms = _members(r)
        if called:
            live["stage"] = "called"
            for a in [m for m in ms if m["id"] in called]:
                if _cancelled(rid):
                    break
                if mode == "retry":
                    _turn(rid, a, FIRST, "first")
                else:
                    _turn(rid, a, CALLED, "called")
            return
        # 1. 첫 답 — 서로 안 보고 동시에. 사용자 말까지의 기록을 고정해 둔다. 글자는 동시에 흐른다.
        live["stage"] = "first"
        ok: list[dict] = []
        with ThreadPoolExecutor(max_workers=len(ms) or 1) as ex:
            futs = {ex.submit(_speak, rid, a, FIRST.format(transcript=_transcript(r, a["id"])), "first"): a
                    for a in ms}
            for f in as_completed(futs):
                try:
                    if f.result():
                        ok.append(futs[f])
                except Exception as e:  # noqa: BLE001
                    _note_error(rid, futs[f], e)
        turns += len(ms)
        heard = {a["id"] for a in ok}                     # 이번 진행에서 말한 사람
        failed = {a["id"] for a in ms} - heard            # 응답하지 않은 사람은 이번엔 다시 부르지 않는다
        if _cancelled(rid) or not ok or len(_members(_load(rid))) < 2:
            return
        # 2. 이어 말하기 — 한 명씩, 앞의 대화를 다 보고. 모두 패스하면 수렴, 아니면 MAX_ROUNDS 바퀴.
        #    차례마다 참가자를 다시 읽는다(진행 중 초대·내보내기). 끼어든 말은 다음 차례부터 반영.
        live["stage"] = "follow"
        rnd = passed = failed_now = 0
        spoke_any = False
        while rnd < MAX_ROUNDS and turns < MAX_TURNS and not _cancelled(rid):
            rnd += 1
            live["round"] = rnd
            users_before = _users(_load(rid))
            spoke = 0
            passed = failed_now = 0                       # 이번 바퀴: 패스한 수, 응답 못 한 수
            answered: set[str] = set()                     # 이번 바퀴에 불려서 이미 답한 사람
            for aid in [m["id"] for m in _members(_load(rid))]:
                if _cancelled(rid) or turns >= MAX_TURNS:
                    break
                for cid in _take_calls(rid):              # 끼어들며 부른 사람이 먼저
                    ca = next((m for m in _members(_load(rid)) if m["id"] == cid), None)
                    if ca:
                        turns += 1
                        if _turn(rid, ca, CALLED, "called") == "said":
                            spoke += 1
                            heard.add(cid)
                            answered.add(cid)
                cur = _load(rid)
                a = next((m for m in _members(cur) if m["id"] == aid), None)
                if a is None or aid in failed or aid in answered:   # 나갔거나, 응답이 없거나, 방금 답했다
                    continue
                turns += 1
                if aid not in heard:                       # 진행 중에 새로 들어온 사람
                    res = _turn(rid, a, JOINED, "joined")
                    if res:
                        heard.add(aid)
                    else:
                        failed.add(aid)
                elif rnd == 1:
                    res = _turn(rid, a, FOLLOW, "follow", allow_pass=True)
                else:
                    res = _turn(rid, a, NARROW, "follow", allow_pass=True, round=rnd)
                spoke += res == "said"
                passed += res == "pass"
                failed_now += res == ""
            spoke_any = spoke_any or spoke > 0
            if _users(_load(rid)) > users_before:          # 사용자가 끼어들었다 — 한 바퀴 더 들을 기회
                rnd = min(rnd, MAX_ROUNDS - 1)
                continue
            if spoke == 0:                                 # 모두 패스 — 수렴
                break
        # 3. 마무리 — 조율하는 사람이 결론·남은 이견·정할 것을 짧게.
        ms = _members(_load(rid))
        if not _cancelled(rid) and len(ms) >= 2 and spoke_any:
            live["stage"] = "close"
            host = next((m for m in ms if m.get("persona") == "kind"), ms[0])
            _turn(rid, host, CLOSE, "close")
        elif not _cancelled(rid) and len(ms) >= 2 and rnd and passed and not failed_now:
            # 첫 답 뒤 모두 패스 — 조용히 끝나면 '끊겼다'로 보인다(12-07 처음 쓰는 사람 점검). 왜 끝났는지 적는다.
            names = ", ".join(a["name"] for a in ms if a["id"] in heard)
            _update(rid, lambda r: _push(r, "system", "", f"{names} 모두 첫 답에 더 보탤 말이 없다고 해서 여기서 마칩니다. "
                                                          "더 듣고 싶으면 이어서 묻거나 @이름으로 부르세요."))
    finally:
        _LIVE.pop(rid, None)
        _STOP.discard(rid)

        def done(r):
            r["busy"] = False
            r["typing"] = {}
            r["queue"] = []
            if r.get("cancel"):
                _push(r, "system", "", "멈췄습니다. 쓰던 답은 쓴 데까지만 남겼습니다.")
            r["cancel"] = False
        try:
            _update(rid, done)
        except KeyError:
            pass


def post_message(rid: str, text: str, reply_to: str = "", files=None) -> dict:
    """reply_to 가 에이전트의 말이면 그 에이전트에게 하는 말로 본다(@부르기와 같다).
    files: /api/upload 가 돌려준 이름들. 글 없이 첨부만 보내도 된다."""
    text = (text or "").strip()[:2000]
    att = _clean_files(files)
    if not text and not att:
        raise ValueError("내용을 적어 주세요")
    with _LOCK:
        r = _load(rid)
        ms = _members(r)
        if not ms:
            raise ValueError("방에 참가자가 없습니다")
        called = [a["id"] for a in ms if re.search(rf"@{re.escape(a['name'])}(?![가-힣A-Za-z0-9])", text)]
        quote = next((m for m in r["messages"] if m["id"] == reply_to and m["kind"] in ("user", "agent")), None)
        extra = {}
        if quote:
            extra["reply"] = {"id": quote["id"], "name": quote.get("name") or "나", "text": quote["text"][:120]}
            if quote["kind"] == "agent" and quote["agent"] in {a["id"] for a in ms} and quote["agent"] not in called:
                called.append(quote["agent"])
        if att:
            extra["files"] = att
        _push(r, "user", "", text, **extra)
        if r["title"] == "새 대화":
            r["title"] = re.sub(r"\s+", " ", text or att[0]["label"])[:30]
        if r.get("busy"):
            # 진행 중 끼어들기: 진행은 그대로 두고, 다음 차례부터 이 말을 본다. 부른 사람은 먼저.
            r["queue"] = list(dict.fromkeys([*(r.get("queue") or []), *called]))
            _save(r)
            return view(rid)
        r.update(busy=True, cancel=False, typing={}, queue=[])
        _save(r)
    threading.Thread(target=_run, args=(rid, called), daemon=True, name=f"sarangbang-{rid}").start()
    return view(rid)


def retry(rid: str, aid: str) -> dict:
    """응답하지 않았던 에이전트에게 사용자의 마지막 말에 다시 답하게 한다."""
    with _LOCK:
        r = _load(rid)
        if r.get("busy"):
            raise ValueError("다른 답이 끝난 뒤에 다시 시도하세요")
        if aid not in r["members"]:
            raise ValueError("방에 없는 에이전트입니다")
        if not any(m["kind"] == "user" for m in r["messages"]):
            raise ValueError("다시 답할 말이 없습니다")
        r.update(busy=True, cancel=False, typing={}, queue=[])
        _save(r)
    threading.Thread(target=_run, args=(rid, [aid], "retry"), daemon=True, name=f"sarangbang-{rid}").start()
    return view(rid)


def models(fresh: bool = False) -> dict:
    """에이전트에게 줄 수 있는 모델을 '지금 쓸 수 있는가'와 함께. 화면의 모델 고르기 목록."""
    import providers
    _cool_from_log()
    groups = []
    for row in providers.catalog(fresh):
        if row["id"] in ("auto", "hermes"):      # 자동은 사람이 고른 모델이 아니고, hermes 는 도구를 쓰는 실행기
            continue
        ms, hidden = [], 0
        for m in row.get("models") or []:
            why = "" if m.get("available", True) else (
                "키가 없습니다" if (m.get("why") or "") == "no_key" else str(m.get("why") or "쓸 수 없습니다"))
            if why == "키가 없습니다":
                hidden += 1                      # 라우터에는 키 없는 모델이 150개 넘게 있다 — 숫자만
                continue
            why = why or _cool_why(row["id"], m["id"])
            ms.append({"id": m["id"], "label": str(m.get("label") or m["id"]).replace(" · ", ", "),
                       "available": not why, "why": why})
        ms.sort(key=lambda m: not m["available"])
        groups.append({"id": row["id"], "label": "로컬 (이 PC)" if row["id"] == "ollama" else row["label"],
                       "cost": row.get("cost"), "leaves_pc": row.get("leaves_pc"),
                       "ready": bool(row.get("ready")), "why": row.get("why") or "", "models": ms, "hidden": hidden})
    order = {"ollama": 0, "router": 1}
    groups.sort(key=lambda g: (not g["ready"], order.get(g["id"], 2)))
    return {"groups": groups}


def check_model(provider: str, model: str) -> dict:
    """고르기 전에 짧게 한 번 불러 본다. 실패하면 목록에서 잠시 막는다."""
    t = time.time()
    try:
        import agent_dispatcher as d
        res = d._run_backend(provider, model,  # noqa: SLF001
                             [{"role": "user", "content": "한국어로 '네' 한 단어만 답하세요."}], {"temperature": 0})
        if not (res.text or "").strip():
            raise RuntimeError("빈 답")
        _COOL.pop((provider, model), None)
        return {"ok": True, "sec": round(time.time() - t, 1)}
    except Exception as e:  # noqa: BLE001
        _cool_mark(provider, model, str(e))
        return {"ok": False, "sec": round(time.time() - t, 1), "why": _cool_why(provider, model), "error": str(e)[:200]}


def cancel(rid: str) -> dict:
    """바로 멈춘다: 다음 차례로 넘어가지 않고, 쓰는 중인 답도 끊는다(쓴 데까지는 남긴다)."""
    r = _update(rid, lambda r: r.__setitem__("cancel", True) if r.get("busy") else None)
    if _load(rid).get("busy"):
        _STOP.add(rid)
    return view(rid)


# ── 정리(서기) ───────────────────────────────────────────────────────────
def _clerk(ms: list[dict]) -> dict:
    """모두 로컬이면 서기도 로컬(첫 참가자의 모델) — 대화가 PC 밖으로 나가지 않게."""
    if ms and all(is_local(a) for a in ms):
        return {"provider": ms[0]["provider"], "model": ms[0]["model"]}
    try:
        import agent_dispatcher as d
        if not (d._router_key() and d._router_alive()):          # noqa: SLF001 — FreeLLMAPI 가 없다
            return {"provider": ms[0]["provider"], "model": ms[0]["model"]} if ms else dict(CLERK)
    except Exception:  # noqa: BLE001
        pass
    return dict(CLERK)


def _norm(t: str) -> str:
    return re.sub(r"[\W_]+", "", t or "").lower()


def _json_block(raw: str) -> dict | None:
    raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    i, j = raw.find("{"), raw.rfind("}")
    if i < 0 or j <= i:
        return None
    try:
        return json.loads(raw[i:j + 1])
    except ValueError:
        return None


def summarize(rid: str) -> dict:
    with _LOCK:
        r = _load(rid)
        if r.get("busy"):
            raise ValueError("답하는 중에는 정리할 수 없습니다")
        if not any(m["kind"] == "agent" for m in r["messages"]):
            raise ValueError("정리할 대화가 없습니다")
        r["busy"] = True
        r["typing"] = {"clerk": _now()}
        _save(r)
    threading.Thread(target=_summarize, args=(rid,), daemon=True).start()
    return view(rid)


def _summarize(rid: str) -> None:
    try:
        r = _load(rid)
        ms = _members(r)
        said: dict[str, list[str]] = {}
        for m in r["messages"]:
            if m["kind"] == "agent":
                said.setdefault(m["name"], []).append(m["text"])
        clerk = {"name": "서기", **_clerk(ms)}
        try:
            out = _call(clerk, "너는 대화를 정리하는 서기다. 한국어로 쓰고 JSON 만 낸다.",
                        SUMMARY.format(names=", ".join(a["name"] for a in ms), transcript=_transcript(r)))
        except Exception as e:  # noqa: BLE001
            _update(rid, lambda x: _push(x, "system", "", f"정리 담당({clerk['model']})이 응답하지 않았습니다. ({str(e)[:120]})",
                                         level="error"))
            return
        data = _json_block(out["text"])
        if data is None:
            _update(rid, lambda x: _push(x, "summary", "", out["text"], ok=False, model=out["actual"]))
            return

        def has(name: str, quote: str) -> bool:
            q = _norm(quote)
            return len(q) >= 4 and any(q in _norm(t) for t in said.get(name, []))

        items: dict[str, list] = {"agree": [], "disputes": [], "check": [], "decide": []}
        for row in data.get("agree") or []:
            if isinstance(row, dict) and row.get("text"):
                items["agree"].append({"text": str(row["text"]), "by": [str(b) for b in row.get("by") or []]})
        for key, field in (("disputes", "claim"), ("check", "fact")):
            for row in data.get(key) or []:
                if not isinstance(row, dict):
                    continue
                by = str(row.get("by", "")).strip()
                ok = has(by, str(row.get("quote", "")))
                note = ""
                if not ok:
                    real = next((n for n in said if n != by and has(n, str(row.get("quote", "")))), "")
                    note = f"실제로는 {real}의 말입니다" if real else "그 사람 말에서 인용을 찾지 못했습니다"
                items[key].append({"by": by, "text": str(row.get(field, "")), "quote": str(row.get("quote", "")),
                                   "verified": ok, "note": note})
        items["decide"] = [str(x) for x in data.get("decide") or [] if str(x).strip()][:3]
        _update(rid, lambda x: _push(x, "summary", "", "", ok=True, items=items, model=out["actual"], sec=out["sec"]))
    finally:
        def done(x):
            x["busy"] = False
            x["typing"] = {}
        try:
            _update(rid, done)
        except KeyError:
            pass


# ── 위키로 보내기 (결재) ────────────────────────────────────────────────
def to_markdown(r: dict) -> str:
    day = r["created"][:10]
    title = r["title"].replace('"', "'")
    ms = _members(r)
    out = ["---", f'title: "{NAME} — {title}"', "type: query", "tags: [multi-agent, llm]",
           "sources:", f'  - "{NAME} 대화 {r["id"]} (조각보 스튜디오, {day})"',
           f"created: {day}", f"updated: {day}", "confidence: low", "contested: false", "contradictions: []",
           "related: [settalk-multi-ai-chat]", "---", "",
           f"# {NAME} — {title}", "",
           "> 사용자와 AI 에이전트의 대화 기록. AI 의 말은 검증되지 않았다. '(확인 안 됨)' 표시는 원문 그대로다.", "",
           "참가자: " + ", ".join(f"{a['name']}({PERSONAS[a['persona']]['label']}, {a['model']})" for a in ms), "",
           "## 대화", ""]
    for m in r["messages"]:
        if m["kind"] == "user":
            att = ", ".join(("사진 " if x["kind"] == "image" else "파일 ") + x["label"] for x in m.get("files") or [])
            out += [f"**나:** {m['text']}" + (f" (첨부: {att})" if att else ""), ""]
        elif m["kind"] == "agent":
            out += [f"**{m['name']}:** {m['text']}", ""]
        elif m["kind"] == "summary" and m.get("ok"):
            it = m["items"]
            out += ["### 정리", ""]
            for key, label in (("agree", "합의"), ("disputes", "쟁점"), ("check", "확인할 사실")):
                for row in it.get(key) or []:
                    by = row["by"] if isinstance(row.get("by"), str) else ", ".join(row.get("by") or [])
                    flag = "" if row.get("verified", True) else f" ⚠ {row.get('note', '')}"
                    out.append(f"- {label} — {by + ': ' if by else ''}{row['text']}{flag}")
            out += [f"- 정할 것 — {d}" for d in it.get("decide") or []] + [""]
    if r.get("decision"):
        out += ["## 사용자 결론", "", r["decision"], ""]
    return "\n".join(out)


def request_wiki(rid: str, decision: str = "") -> dict:
    import workspace_store
    with _LOCK:
        r = _load(rid)
        if not any(m["kind"] == "agent" for m in r["messages"]):
            raise ValueError("보낼 대화가 없습니다")
        if decision.strip():
            r["decision"] = decision.strip()[:2000]
        if r.get("wiki") and r["wiki"].get("status") == "pending":
            return r["wiki"]
        row = workspace_store.add("approvals", {
            "label": f"{NAME} 대화를 위키 brainstorm/ 에 저장: {r['title'][:50]}",
            "department": "orchestration_dept", "status": "pending", "kind": "sarangbang_wiki", "room_id": rid,
            "detail": to_markdown(r)[:1500]})
        r["wiki"] = {"status": "pending", "approval_id": row.get("id")}
        _push(r, "system", "", "위키 저장 결재를 올렸습니다. 프로젝트 탭 결재함에서 승인하면 저장됩니다.")
        _save(r)
        return r["wiki"]


def save_to_wiki(rid: str) -> str:
    """결재 승인 뒤에만 부른다."""
    from knowledge_base import KB_PATH
    with _LOCK:
        r = _load(rid)
        day = r["created"][:10]
        rel = f"brainstorm/sarangbang-{day.replace('-', '')}-{rid[:6]}.md"
        p = Path(KB_PATH) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(to_markdown(r), encoding="utf-8", newline="\n")
        log = Path(KB_PATH) / "log.md"
        if log.exists():
            with log.open("a", encoding="utf-8", newline="\n") as fh:
                fh.write(f"\n## [{datetime.now():%Y-%m-%d}] create | {NAME} 기록\n- {rel}: {r['title'][:80]}\n")
        r["wiki"] = {**(r.get("wiki") or {}), "status": "saved", "path": rel}
        _push(r, "system", "", f"위키에 저장했습니다: {rel}")
        _save(r)
    return rel


def reject_wiki(rid: str) -> None:
    with _LOCK:
        r = _load(rid)
        r["wiki"] = {**(r.get("wiki") or {}), "status": "rejected"}
        _push(r, "system", "", "위키 저장 결재가 거절됐습니다")
        _save(r)


def _provider_down(provider: str) -> str:
    """프로바이더가 이 PC 에서 아예 준비되지 않았으면 그 까닭(사람이 읽을 문장), 준비됐으면 ''."""
    try:
        import providers
        for row in providers.catalog():
            if row["id"] == provider:
                return "" if row.get("ready") else (row.get("why") or "준비되지 않았습니다.").rstrip(".") + "."
    except Exception:  # noqa: BLE001
        pass
    return ""


def no_model() -> str:
    """에이전트에게 줄 수 있는 모델이 하나도 없으면 안내 문장, 있으면 ''."""
    import providers
    return providers.no_model()


def meta() -> dict:
    return {"name": NAME, "no_model": no_model(), "personas": {k: {"label": v["label"], "hint": v["hint"], "prompt": v["prompt"]}
                                       for k, v in PERSONAS.items()},
            "max_members": MAX_MEMBERS, "clerk": CLERK}


def recover() -> None:
    """서버가 재시작되면 '답하는 중'으로 멈춘 방을 풀어 준다."""
    for p in ROOMS.glob("*.json"):
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
            if r.get("busy"):
                r.update(busy=False, typing={}, cancel=False)
                _push(r, "system", "", "서버가 다시 시작돼 진행 중이던 답이 끊겼습니다")
                _save(r)
        except (OSError, ValueError):
            continue


# 서버 프로세스가 처음 이 모듈을 읽을 때 한 번 — 그때는 이 모듈의 스레드가 없다.
# 시험(tests/test_sarangbang.py)은 임시 폴더를 쓰므로 실제 방을 건드리지 않게 끈다.
if not __import__("os").environ.get("MT_SARANGBANG_TEST"):
    recover()
