"""셋톡 — 사용자 한 명과 서로 다른 AI 둘이 한 방에서 결정을 검토한다.

흐름(위키 brainstorm/settalk-multi-ai-chat.md §8, 2026-12-06 결정):
  1. 독립 답   두 AI 가 서로 안 보고 답한다. 둘 다 끝나야 함께 공개한다.
  2. 반박·보완 상대 답을 보고 실질 약점(없으면 없음)과 반대편의 가장 강한 이유.
  3. 정리표   합의점·쟁점·확인할 사실·사용자가 정할 것. JSON 으로 받아
              발언자 인용이 그 사람 답에 실제로 있는지 코드로 대조한다.
  4. 사용자   결론, @지명 추가 질문, 위키로 보내기(결재).

손 시험(2026-12-07, D:/jogakbo/research/settalk-trial/findings.md)에서 배운 것:
  - 참가자가 빠지면 판을 멈춘다. 상대 없이 반박을 돌리면 자기 답만 깎는다.
  - "약점 하나 이상" 강제는 말투 트집을 낳는다.
  - 정리표는 발언자를 자주 틀리게 붙인다 → 인용 대조.
모델을 몰래 바꾸지 않는다. 참가자가 막히면 멈추고 알린다.
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
import sys as _sys
_SM = str(Path(__file__).resolve().parent.parent / "shared_memory")
if _SM not in _sys.path:
    _sys.path.insert(0, _SM)
import atomic_file  # noqa: E402

STORE = ROOT / "shared_memory" / "store" / "settalk"
STORE.mkdir(parents=True, exist_ok=True)
_LOCK = threading.Lock()

DEFAULT = {
    "A": {"name": "가람", "provider": "router", "model": "glm-4.7-flash"},
    "B": {"name": "나래", "provider": "router", "model": "gpt-oss-120b"},
    "clerk": {"provider": "router", "model": "gpt-oss-120b"},
}

SYSTEM = """너는 '셋톡'의 참가자 {name}이다. 방에는 사용자 한 명과, 다른 회사가 만든 AI 참가자 {other}가 있다.
사용자는 결정을 앞두고 검토를 부탁했다.
규칙:
- 의견과 판단은 자유롭게 말한다. 사용자의 비위를 맞추지 않는다.
- 사실을 주장할 때는 근거를 단다. 사용자가 준 사실은 [사실 1]처럼 번호로 단다.
- 사용자가 주지 않은 사실(가격, 성능 수치, 회사 정책, 통계 등)을 쓰면 그 문장 끝에 반드시 (확인 안 됨)을 붙인다.
- 모르는 것은 지어내지 말고 모른다고 쓴다.
- 한국어로, 500자 안팎으로 쓴다.{role}"""

ROUND1 = """[고민]
{question}

[사용자가 준 사실]
{facts}

아래 형식으로 답하라.
결론: (한 줄)
이유:
위험:"""

ROUND2 = """상대 참가자 {other}의 답이다.
---
{other_answer}
---
너의 첫 답은 이랬다.
---
{my_answer}
---
상대 답을 검토하라. 말투나 표현이 아니라 내용만 본다. 아래 형식으로 답하라.
동의하는 점:
약점: (상대 답의 실질적인 약점. 없으면 '없음')
반대편의 가장 강한 이유: (약점이 '없음'이면 필수. 상대와 내가 고르지 않은 선택지를 고를 가장 강한 이유 하나)
생각이 바뀐 점: (없으면 '없음')
최종 결론: (한 줄)
결론 변경: 예 또는 아니오"""

CLERK = """아래는 사용자의 고민과 두 AI 참가자 A({a})·B({b})의 대화다.
새 결론이나 새 사실을 만들지 말고, 두 참가자의 말에서만 뽑아라.

[고민] {question}
[사용자가 준 사실]
{facts}

[A 첫 답]
{a1}

[B 첫 답]
{b1}

[A 반박]
{a2}

[B 반박]
{b2}

JSON 하나로만 답하라. 다른 글은 쓰지 마라.
{{"agree": [{{"text": "합의한 내용", "quote_A": "A 의 말 그대로 짧게", "quote_B": "B 의 말 그대로 짧게"}}],
 "disputes": [{{"by": "A 또는 B", "claim": "그 참가자의 주장", "quote": "그 참가자의 말 그대로 짧게"}}],
 "check": [{{"by": "A 또는 B", "fact": "확인이 필요한 사실", "quote": "그 참가자의 말 그대로 짧게"}}],
 "decide": ["…"]}}
규칙: quote 는 해당 참가자의 답에 있는 문장 일부를 글자 그대로 옮긴다(30자 안팎).
decide 에는 이 고민에서 사용자가 실제로 정해야 할 것을 구체적인 질문으로 1~3개 쓴다(예시 문구를 베끼지 않는다).
'(확인 안 됨)'이 붙은 주장과 [사실 n] 없이 단정한 수치는 check 로 옮긴다.
두 참가자의 최종 결론이 같으면 disputes 는 비우거나, 나온 '반대편의 가장 강한 이유'만 넣는다."""

FOLLOW = """지금까지의 셋톡 대화다.
{transcript}

사용자가 너({name})에게 묻는다: {text}
같은 규칙(사실은 [사실 n] 또는 (확인 안 됨))으로, 300자 안팎으로 답하라."""

# 한국어 답에 섞이면 안 되는 문자: 한자, 가나, 베트남어 등 라틴 확장(llama 가 'ưu先' 을 썼다)
_FOREIGN = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\u1ea0-\u1ef9\u0100-\u024f]")


# ── 저장 ────────────────────────────────────────────────────────────────
def _path(sid: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{12}", sid or ""):
        raise KeyError(sid)
    return STORE / f"{sid}.json"


def load(sid: str) -> dict:
    p = _path(sid)
    if not p.exists():
        raise KeyError(sid)
    return json.loads(p.read_text(encoding="utf-8"))


def _save(s: dict) -> None:
    s["updated"] = datetime.now().isoformat(timespec="seconds")
    with _LOCK:
        tmp = _path(s["id"]).with_suffix(".tmp")
        tmp.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
        atomic_file.replace(tmp, _path(s["id"]))


def listing(limit: int = 50) -> list[dict]:
    rows = []
    for p in sorted(STORE.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]:
        try:
            s = json.loads(p.read_text(encoding="utf-8"))
            rows.append({k: s.get(k) for k in ("id", "question", "status", "created", "updated")})
        except (OSError, ValueError):
            continue
    return rows


# ── 호출 ────────────────────────────────────────────────────────────────
def _call(choice: dict, system: str, user: str) -> dict:
    import agent_dispatcher as d
    t = time.time()
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    last = ""
    for attempt in (1, 2):
        try:
            r = d._run_backend(choice["provider"], choice["model"], msgs, {"temperature": 0.7})  # noqa: SLF001
            text = (r.text or "").strip()
            if text:
                return {"text": text, "actual": r.actual or choice["model"], "sec": round(time.time() - t, 1)}
            last = "빈 답"
        except Exception as e:  # noqa: BLE001
            last = str(e)[:300]
        if attempt == 1:
            time.sleep(15)
    raise RuntimeError(last)


def probe(choice: dict) -> dict:
    """판 시작 전 점검. 짧게 한 번 불러 본다."""
    t = time.time()
    try:
        import agent_dispatcher as d
        r = d._run_backend(choice["provider"], choice["model"],  # noqa: SLF001
                           [{"role": "user", "content": "한국어로 '네' 한 단어만 답하세요."}], {"temperature": 0})
        ok = bool((r.text or "").strip())
        return {"ok": ok, "sec": round(time.time() - t, 1), "actual": r.actual or "", "error": "" if ok else "빈 답"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "sec": round(time.time() - t, 1), "actual": "", "error": str(e)[:200]}


def _facts(s: dict) -> str:
    return "\n".join(f"[사실 {i}] {f}" for i, f in enumerate(s["facts"], 1)) or "(없음)"


def _sys(s: dict, me: str) -> str:
    other = "B" if me == "A" else "A"
    role = (s.get("roles") or {}).get(me, "").strip()
    return SYSTEM.format(name=s["seats"][me]["name"], other=s["seats"][other]["name"],
                         role=f"\n- 사용자가 정한 너의 관점: {role}" if role else "")


# ── 판 진행 ─────────────────────────────────────────────────────────────
def start(question: str, facts: list[str], seats: dict | None = None, roles: dict | None = None,
          clerk: dict | None = None) -> dict:
    question = (question or "").strip()
    if not question:
        raise ValueError("고민을 적어 주세요")
    seats = {k: {**DEFAULT[k], **((seats or {}).get(k) or {})} for k in ("A", "B")}
    s = {"id": uuid.uuid4().hex[:12], "question": question[:2000],
         "facts": [f.strip()[:500] for f in (facts or []) if f and f.strip()][:12],
         "seats": seats, "roles": {k: str((roles or {}).get(k) or "")[:200] for k in ("A", "B")},
         "clerk": {**DEFAULT["clerk"], **(clerk or {})},
         "status": "round1", "stage_note": "두 참가자가 서로 안 보고 답하는 중",
         "round1": None, "round2": None, "summary": None, "followups": [],
         "created": datetime.now().isoformat(timespec="seconds"), "wiki": None}
    _save(s)
    threading.Thread(target=_run, args=(s["id"],), daemon=True, name=f"settalk-{s['id']}").start()
    return s


def _stop(s: dict, who: str, err: str) -> None:
    name = s["seats"][who]["name"] if who in ("A", "B") else "서기"
    model = (s["seats"].get(who) or s["clerk"])["model"]
    s["status"] = "stopped"
    s["stage_note"] = (f"{name}({model})이(가) 응답하지 않아 판을 멈췄습니다. 다른 모델로 바꾸지 않았습니다. "
                       f"모델을 골라 다시 시작해 주세요. ({err[:160]})")
    _save(s)


def _both(s: dict, prompts: dict) -> dict | None:
    out, errs = {}, {}
    with ThreadPoolExecutor(max_workers=2) as ex:
        futs = {k: ex.submit(_call, s["seats"][k], _sys(s, k), prompts[k]) for k in ("A", "B")}
        for k, f in futs.items():
            try:
                out[k] = f.result()
            except Exception as e:  # noqa: BLE001
                errs[k] = str(e)
    if errs:
        k = next(iter(errs))
        _stop(s, k, errs[k])
        return None
    return out


def _run(sid: str) -> None:
    s = load(sid)
    r1 = _both(s, {k: ROUND1.format(question=s["question"], facts=_facts(s)) for k in ("A", "B")})
    if r1 is None:
        return
    s.update(round1=r1, status="round2", stage_note="서로의 답을 보고 반박·보완하는 중")
    _save(s)
    r2 = _both(s, {me: ROUND2.format(other=s["seats"][o]["name"], other_answer=r1[o]["text"], my_answer=r1[me]["text"])
                   for me, o in (("A", "B"), ("B", "A"))})
    if r2 is None:
        return
    for k in ("A", "B"):
        r2[k]["changed"] = _changed(r2[k]["text"])
    s.update(round2=r2, status="summary", stage_note="정리표를 만드는 중")
    _save(s)
    try:
        c = _call(s["clerk"], "너는 대화를 정리하는 서기다. 한국어로 쓰고, JSON 만 낸다.",
                  CLERK.format(a=s["seats"]["A"]["name"], b=s["seats"]["B"]["name"], question=s["question"],
                               facts=_facts(s), a1=r1["A"]["text"], b1=r1["B"]["text"],
                               a2=r2["A"]["text"], b2=r2["B"]["text"]))
    except Exception as e:  # noqa: BLE001
        _stop(s, "clerk", str(e))
        return
    s["summary"] = {**verify_summary(c["text"], s), "actual": c["actual"], "sec": c["sec"]}
    s["metrics"] = metrics(s)
    s.update(status="done", stage_note="")
    _save(s)


def _changed(text: str) -> str:
    m = re.search(r"결론 변경\W*(예|아니오)", text)
    return m.group(1) if m else "표기 없음"


def metrics(s: dict) -> dict:
    out = {}
    for k in ("A", "B"):
        t = (s["round1"] or {}).get(k, {}).get("text", "") + (s["round2"] or {}).get(k, {}).get("text", "")
        out[k] = {"결론 변경": (s["round2"] or {}).get(k, {}).get("changed", "-"),
                  "확인 안 됨": t.count("확인 안 됨"), "사실 인용": len(re.findall(r"\[사실\s?\d+\]", t))}
    return out


# ── 정리표 대조 ─────────────────────────────────────────────────────────
def _norm(t: str) -> str:
    return re.sub(r"[\W_]+", "", t or "").lower()


def _said(quote: str, texts: list[str]) -> bool:
    q = _norm(quote)
    return len(q) >= 4 and any(q in _norm(t) for t in texts)


def _json_block(raw: str) -> dict | None:
    raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    i, j = raw.find("{"), raw.rfind("}")
    if i < 0 or j <= i:
        return None
    try:
        return json.loads(raw[i:j + 1])
    except ValueError:
        return None


def verify_summary(raw: str, s: dict) -> dict:
    """서기의 JSON 을 읽고, 항목마다 인용이 그 발언자의 답에 실제로 있는지 표시한다."""
    said = {k: [s["round1"][k]["text"], s["round2"][k]["text"]] for k in ("A", "B")}
    data = _json_block(raw)
    if data is None:
        return {"ok": False, "raw": raw, "error": "정리표를 JSON 으로 읽지 못했습니다", "items": {}}
    items: dict[str, list] = {"agree": [], "disputes": [], "check": [], "decide": []}
    for row in data.get("agree") or []:
        if not isinstance(row, dict):
            continue
        a, b = _said(row.get("quote_A", ""), said["A"]), _said(row.get("quote_B", ""), said["B"])
        items["agree"].append({**row, "verified": a and b,
                               "note": "" if a and b else "한쪽만 한 말일 수 있습니다(인용 대조 실패)"})
    for key, field in (("disputes", "claim"), ("check", "fact")):
        for row in data.get(key) or []:
            if not isinstance(row, dict):
                continue
            by = str(row.get("by", "")).strip().upper()[:1]
            ok = by in said and _said(row.get("quote", ""), said[by])
            other = "B" if by == "A" else "A"
            note = ""
            if not ok:
                note = (f"실제로는 {s['seats'][other]['name']}의 말입니다" if by in said and _said(row.get("quote", ""), said[other])
                        else "발언자 인용을 찾지 못했습니다")
            items[key].append({**row, "by": by, "text": row.get(field, ""), "verified": ok, "note": note})
    items["decide"] = [str(x) for x in data.get("decide") or [] if str(x).strip()]
    flat = json.dumps(items, ensure_ascii=False)
    foreign = sorted(set(_FOREIGN.findall(flat)))
    return {"ok": True, "items": items, "foreign": "".join(foreign),
            "unverified": sum(1 for k in ("agree", "disputes", "check") for r in items[k] if not r["verified"])}


# ── 추가 질문(@지명) ─────────────────────────────────────────────────────
def _transcript(s: dict) -> str:
    lines = [f"[고민] {s['question']}", _facts(s)]
    for rnd, title in (("round1", "첫 답"), ("round2", "반박")):
        for k in ("A", "B"):
            if s.get(rnd):
                lines.append(f"[{s['seats'][k]['name']} {title}]\n{s[rnd][k]['text']}")
    for f in s["followups"]:
        lines.append(f"[사용자 → {f['to_name']}] {f['text']}")
        for k, a in (f.get("answers") or {}).items():
            lines.append(f"[{s['seats'][k]['name']}] {a['text']}")
    return "\n\n".join(lines)[-12000:]


def followup(sid: str, to: str, text: str, role: str = "") -> dict:
    s = load(sid)
    if s["status"] not in ("done",):
        raise ValueError("판이 끝난 뒤에 물을 수 있습니다")
    text = (text or "").strip()[:1000]
    if not text:
        raise ValueError("질문을 적어 주세요")
    who = ["A", "B"] if to == "both" else [to] if to in ("A", "B") else []
    if not who:
        raise ValueError("누구에게 묻는지 골라 주세요")
    if role:
        for k in who:
            s["roles"][k] = role[:200]
    entry = {"to": to, "to_name": "둘 다" if to == "both" else s["seats"][to]["name"], "text": text,
             "answers": {}, "at": datetime.now().isoformat(timespec="seconds")}
    for k in who:
        try:
            entry["answers"][k] = _call(s["seats"][k], _sys(s, k),
                                        FOLLOW.format(transcript=_transcript(s), name=s["seats"][k]["name"], text=text))
        except Exception as e:  # noqa: BLE001
            entry["answers"][k] = {"text": f"(응답하지 않았습니다 — 다른 모델로 바꾸지 않았습니다: {str(e)[:120]})",
                                   "actual": "", "sec": None, "failed": True}
    s["followups"].append(entry)
    _save(s)
    return entry


# ── 위키로 보내기 (결재를 거친다) ─────────────────────────────────────────
def to_markdown(s: dict) -> str:
    A, B = s["seats"]["A"], s["seats"]["B"]
    day = s["created"][:10]
    title = s["question"][:60].replace('"', "'")
    out = ["---", f'title: "셋톡 — {title}"', "type: query", "tags: [multi-agent, llm]",
           "sources:", f'  - "셋톡 대화 {s["id"]} (조각보 스튜디오, {day})"',
           f"created: {day}", f"updated: {day}", "confidence: low", "contested: false", "contradictions: []",
           "related: [settalk-multi-ai-chat]", "---", "",
           f"# 셋톡 — {title}", "",
           f"> 사용자와 AI 둘({A['name']}={A['model']}, {B['name']}={B['model']})의 결정 검토 기록. "
           "AI 의 말은 검증되지 않았다. '(확인 안 됨)' 표시는 원문 그대로다.", "",
           "## 고민", "", s["question"], ""]
    out += [f"- [사실 {i}] {f}" for i, f in enumerate(s["facts"], 1)] + [""]
    sm = (s.get("summary") or {}).get("items") or {}
    if sm:
        out += ["## 정리표", ""]
        for key, label in (("agree", "합의점"), ("disputes", "쟁점"), ("check", "확인할 사실")):
            out.append(f"### {label}")
            rows = sm.get(key) or []
            for r in rows:
                by = f"{s['seats'][r['by']]['name']}: " if r.get("by") in ("A", "B") else ""
                flag = "" if r.get("verified") else f" ⚠ {r.get('note', '대조 실패')}"
                out.append(f"- {by}{r.get('text', '')}{flag}")
            if not rows:
                out.append("- 없음")
            out.append("")
        out += ["### 사용자가 정할 것"] + [f"- {d}" for d in sm.get("decide") or []] + [""]
    for rnd, label in (("round1", "첫 답"), ("round2", "반박·보완")):
        out += [f"## {label}", ""]
        for k in ("A", "B"):
            r = (s.get(rnd) or {}).get(k)
            if r:
                out += [f"### {s['seats'][k]['name']} ({r['actual']})", "", r["text"], ""]
    for f in s["followups"]:
        out += [f"## 사용자 → {f['to_name']}", "", f["text"], ""]
        for k, a in f["answers"].items():
            out += [f"**{s['seats'][k]['name']}:** {a['text']}", ""]
    if s.get("decision"):
        out += ["## 사용자 결론", "", s["decision"], ""]
    return "\n".join(out)


def request_wiki(sid: str, decision: str = "") -> dict:
    import workspace_store
    s = load(sid)
    if s["status"] != "done":
        raise ValueError("끝난 판만 위키로 보낼 수 있습니다")
    if decision.strip():
        s["decision"] = decision.strip()[:2000]
    if s.get("wiki") and s["wiki"].get("status") in ("pending", "saved"):
        return s["wiki"]
    row = workspace_store.add("approvals", {
        "label": f"셋톡 기록을 위키 brainstorm/ 에 저장: {s['question'][:50]}",
        "department": "orchestration_dept", "status": "pending", "kind": "settalk_wiki", "settalk_id": sid,
        "detail": to_markdown(s)[:1500]})
    s["wiki"] = {"status": "pending", "approval_id": row.get("id")}
    _save(s)
    return s["wiki"]


def save_to_wiki(sid: str) -> str:
    """결재 승인 뒤에만 부른다. 위키에 문서 하나를 쓰고 log.md 에 한 줄 덧붙인다."""
    from knowledge_base import KB_PATH
    s = load(sid)
    day = s["created"][:10]
    rel = f"brainstorm/settalk-{day.replace('-', '')}-{sid[:6]}.md"
    p = Path(KB_PATH) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(to_markdown(s), encoding="utf-8", newline="\n")
    log = Path(KB_PATH) / "log.md"
    if log.exists():
        with log.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(f"\n## [{datetime.now():%Y-%m-%d}] create | 셋톡 기록\n- {rel}: {s['question'][:80]}\n")
    s["wiki"] = {**(s.get("wiki") or {}), "status": "saved", "path": rel}
    _save(s)
    return rel


def reject_wiki(sid: str) -> None:
    s = load(sid)
    s["wiki"] = {**(s.get("wiki") or {}), "status": "rejected"}
    _save(s)
