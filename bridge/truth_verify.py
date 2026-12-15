"""진실성 검증기 — 답을 근거 줄과 맞춰 보고, 근거로 못 받치는 말을 엔진이 고친다 (2026-12-10).

라이트 보보(lite_bobo)와 확장 보보(Hermes cite-guard 플러그인)가 **같은 모듈**을 부른다. 그래서
표준 라이브러리만 쓰고 스튜디오의 다른 모듈을 부르지 않는다(파일 하나만 복사해 가도 돈다).

    verify(answer, evidence, question="") -> {"text", "flags", "candidates"}

evidence 는 모델에게 **보여 준** 근거 줄 목록이다. 한 항목:
    {"path": "references/x.md", "line": 44, "text": "줄 내용", "kind": "community"}
  - line 은 위키 원문 파일의 1부터 센 줄 번호, kind 는 출처 종류(paper·blog·community·news·code·
    comment·media 또는 None). 줄 단위로 다를 수 있다(논문 문서 안의 커뮤니티 수치).

검사(걸리면 text 를 고치고 flags 에 한 줄씩 남긴다 — call_log 기록용):
  cite    답이 인용한 문서가 근거 안에 없음 → 인용 뒤에 "(근거에 없는 문서)"
  line    인용한 줄 번호가 보여 준 줄이 아님 → "(줄 확인 못 함)"
  number  답의 수치가 인용 줄(인용이 없으면 근거 전체)에 없음 → 수치 뒤에 "(확인 못 함)"
          표기 차이는 같은 값으로 본다: 1,204 = 1204 = 1 204, 4.60 = 4.6, 43.87 → 43.9 (반올림)
  none    근거 후보가 있는데 "없음·찾지 못함" 으로 답함 → 그 문장을
          "위키에서 후보 N개를 찾았지만 확인하지 못했습니다: 문서들" 로 바꿈
  kind    커뮤니티·블로그·뉴스 근거의 수치를 종류 없이 말함 → 수치 뒤에 "(커뮤니티 자료)" 식으로
  number_line  (고치지 않음, 기록만) 수치가 인용한 문서에는 있으나 인용한 줄은 아님

고친 표시는 이미 붙어 있으면 다시 붙이지 않는다(두 번 거쳐도 같다).
"""
from __future__ import annotations

import re

MARK_NUM = "(확인 못 함)"
MARK_CITE = "(근거에 없는 문서)"
MARK_LINE = "(줄 확인 못 함)"
NONE_MSG = "위키에서 후보 {n}개를 찾았지만 확인하지 못했습니다: {docs}."
_MARKS = re.compile(r"\((?:확인 못 함|근거에 없는 문서|줄 확인 못 함)\)")
NONE_MSG_RE = re.compile(r"위키에서 후보 \d+개를 찾았지만 확인하지 못했습니다")

KIND_LABEL = {"community": "커뮤니티 자료", "blog": "블로그 자료", "news": "뉴스 기사",
              "comment": "댓글 자료", "media": "미디어 자료"}
LOW_KINDS = set(KIND_LABEL)
# 문장이 이미 출처 종류를 밝혔는가
KIND_WORDS = re.compile(r"커뮤니티|블로그|뉴스|기사|게시판|게시글|게시물|아카라이브|레딧|reddit|후기|구동기|"
                        r"개인\s*(?:사용자|측정|글)|사용자\s*(?:보고|글|측정)|포럼|댓글|미디어|영상|트윗|"
                        r"공식\s*(?:측정|발표)이?\s*아닌", re.I)

# 모델마다 다른 하이픈·공백 문자(gpt-oss 는 U+2011·U+202F 를 쓴다)
_UNI = str.maketrans({"‐": "-", "‑": "-", "‒": "-", "–": "-", "−": "-",
                      " ": " ", " ": " ", " ": " ", " ": " "})

# "없음" 류. 앞부분은 위키·문서·자료를 주어로 한 부정, 뒷부분은 홀로 쓰여도 '못 찾음' 인 말.
NONE_LOOSE = re.compile(r"(정보|자료|내용|언급|기록|수치|점수|데이터)[은는이가도]?\s*(없|나와\s*있지\s*않)|"
                        r"찾지\s*못했|확인되지\s*않")
NONE_RE = re.compile(
    r"(위키|문서|자료|기록|KB|지식\s*베이스|본문|원문|글)[^.\n]{0,25}(없|나오지\s*않|보이지\s*않|"
    r"찾(지|을\s*수)\s*(못|없)|확인되지\s*않|확인할\s*수\s*없|실려\s*있지\s*않|적혀\s*있지\s*않|"
    r"포함되어\s*있지\s*않|언급(이|은|되어\s*있지)?\s*(없|않))"
    r"|찾(지|을\s*수)\s*(못|없)|확인(할\s*수\s*없|되지\s*않|하지\s*못|되지\s*않았)|"
    r"(나와|적혀|실려|명시되어|언급되어|기재되어|담겨)\s*있지\s*않|(명시|기재|기록|언급|공개|수록)되지\s*않|"
    r"(존재|제공)하?지\s*않|정보가\s*없|자료가\s*없|수치가\s*없|기록이\s*없|언급이\s*없|미확인|"
    r"(언급|명시|기재|소개)하고\s*있지\s*(는\s*)?않|(포함|수록)되어\s*있지\s*않")

# 답 속 수치. 낱말에 붙은 숫자(BC-250·Qwen3.8·L44·gpt-oss-120b)는 이름이라 보지 않는다.
NUM = re.compile(r"(?<![A-Za-z0-9_.\-/])(\d{1,3}(?:[, ]\d{3})+(?![\d.,])|\d+(?:\.\d+)?)(?![\d])")
RATE_UNIT = re.compile(r"/|%|퍼센트|배|×|점|초|분|시간|ms|fps|tok|토큰")   # 사양(GB·개)이 아닌 측정값
# 근거 쪽은 느슨하게(이름 속 숫자도 값으로 센다 — 근거에 있으면 통과가 맞다)
NUM_LOOSE = re.compile(r"\d{1,3}(?:[, ]\d{3})+(?![\d])|\d+(?:\.\d+)?")
UNIT = re.compile(r"\s*(?:분\s*\d+(?:\.\d+)?\s*초|시간\s*\d+\s*분|%p|%|퍼센트|배|×|tok/s|t/s|it/s|fps|토큰\s*/\s*초|토큰|tokens?|시간|분|초|ms|GiB|GB|MB|TB|"
                  r"달러|만\s*원|억\s*원|원|점|문항|건|회|개월|개|명|장|층|위|번|년|대|억|만|W|°C|[kKMB](?![A-Za-z]))")
# 수치 주장이 아닌 것: 검색 규모·목록 번호, 경로·줄 번호·주소·논문 번호·날짜
META = re.compile(r"\d[\d,]*\s*(?:개의?\s*(?:페이지|문서|노드|후보|파일|결과)|건의?\s*(?:검색\s*)?결과|"
                  r"건\s*(?:을|를)?\s*(?:확인|찾))|후보\s*\d+\s*개")
PATH = re.compile(r"(?:(?:references|concepts|comparisons|entities|brainstorm|reports|raw/[A-Za-z0-9_\-]+)/)?"
                  r"[A-Za-z0-9_.\-]+\.md\b")
LOCATOR = re.compile(r"\bL(\d+)(?:\s*[-~]\s*L?(\d+))?")
NOISE = re.compile(r"https?://\S+|arXiv[: ]\s*\d{4}\.\d{4,5}|\b\d{4}\.\d{4,5}\b|"
                   r"\b(?:19|20)\d\d[-./]\d{1,2}(?:[-./]\d{1,2})?\b")
_LOC_AFTER = re.compile(r"[ \t]*" + LOCATOR.pattern)
SENT_END = re.compile(r"(?<=[.!?。])\s+|\n+")


def plain(s: str) -> str:
    return (s or "").translate(_UNI)


def _stem(path: str) -> str:
    p = plain(path).replace("\\", "/").rsplit("/", 1)[-1]
    return p[:-3] if p.endswith(".md") else p


def _value(tok: str) -> tuple[float, int] | None:
    """'1,204' → (1204.0, 0), '4.60' → (4.6, 2). 못 읽으면 None."""
    t = re.sub(r"[, ]", "", tok)
    try:
        v = float(t)
    except ValueError:
        return None
    return v, (len(t.split(".", 1)[1]) if "." in t else 0)


def _same(ans: tuple[float, int], ev: tuple[float, int]) -> bool:
    if abs(ans[0] - ev[0]) < 1e-9:
        return True
    # 답이 더 짧게 반올림했으면 같은 값(43.87 → 43.9, 1204.5 → 1205 는 아님: 소수 0자리면 정수 비교)
    return ans[1] < ev[1] and abs(round(ev[0], ans[1]) - ans[0]) < 1e-9


def _ev_values(text: str) -> list[tuple[float, int]]:
    out = []
    for m in NUM_LOOSE.finditer(plain(text)):
        v = _value(m.group(0))
        if v:
            out.append(v)
    return out


def _sentences(text: str) -> list[tuple[int, int]]:
    spans, start = [], 0
    for m in SENT_END.finditer(text):
        if m.start() > start:
            spans.append((start, m.start()))
        start = m.end()
    if start < len(text):
        spans.append((start, len(text)))
    return spans


def _cites(text: str) -> list[tuple[str, int, int, set[int] | None]]:
    """(stem, 시작, 끝, 줄 번호 집합 또는 None). 경로 뒤 20자 안의 L번호를 그 경로의 줄로 본다."""
    out = []
    for m in PATH.finditer(text):
        lines = None
        tail = text[m.end():m.end() + 20]
        lm = LOCATOR.search(tail)
        if lm:
            a = int(lm.group(1))
            b = int(lm.group(2) or a)
            lines = set(range(min(a, b), max(a, b) + 1)) if abs(b - a) < 200 else {a, b}
        out.append((_stem(m.group(0)), m.start(), m.end(), lines))
    return out


def _skip_spans(text: str) -> list[tuple[int, int]]:
    spans = [(m.start(), m.end()) for r in (PATH, LOCATOR, NOISE, META) for m in r.finditer(text)]
    # 줄머리 목록 번호(1. 2) 따위)
    spans += [(m.start(1), m.end(1)) for m in re.finditer(r"(?m)^\s*(\d{1,2})[.)]\s", text)]
    return spans


def _inside(i: int, spans: list[tuple[int, int]]) -> bool:
    return any(a <= i < b for a, b in spans)


# 버전 숫자가 붙은 고유명 — Llama 5, GPT-6, BC-250, Qwen3.8, Gemma 4. 숫자로 시작하는 낱말(26B)은 아니다.
_NAME = re.compile(r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z.]*[ \-_]?\d+(?:\.\d+)?)(?![\d.])")


def _norm(s: str) -> str:
    return re.sub(r"[\s\-_]+", "", s.lower())


def _key_names(*texts: str) -> set[str]:
    return {_norm(m.group(1)) for t in texts for m in _NAME.finditer(t or "")}


def _names_absent(names: set[str], ev: list[dict]) -> bool:
    """고유명이 있는데 근거(본문·경로) 어디에도 없다 — 후보는 엉뚱한 문서다(12-10 Llama 5 MMLU)."""
    if not names:
        return False
    hay = _norm(" ".join(f"{e.get('path', '')} {e.get('text', '')}" for e in ev))
    return not any(n in hay for n in names)


def verify(answer: str, evidence: list[dict], question: str = "") -> dict:
    """답을 근거와 맞춰 고친다. 반환 {"text": 고친 답, "flags": [...], "candidates": [문서 경로]}."""
    text = plain(answer or "")
    ev = [dict(e, stem=_stem(str(e.get("path") or ""))) for e in (evidence or []) if e.get("path")]
    for e in ev:
        e["_vals"] = _ev_values(str(e.get("text") or ""))
    candidates = list(dict.fromkeys(str(e["path"]) for e in ev))
    stems = {e["stem"] for e in ev}
    shown: dict[str, set[int]] = {}
    for e in ev:
        if isinstance(e.get("line"), int):
            shown.setdefault(e["stem"], set()).add(e["line"])
    flags: list[dict] = []
    edits: list[tuple[int, int, str]] = []           # (시작, 끝, 바꿀 글) — 뒤에서부터 적용

    def already(pos: int, mark: str) -> bool:
        return text[pos:pos + len(mark) + 2].lstrip().startswith(mark)

    cites = _cites(text)
    real_path = {e["stem"]: str(e["path"]).replace("\\", "/") for e in ev}
    cite_edits: list[tuple[int, int, str]] = []
    # ── cite·line
    for stem, a, b, lines in cites:
        if stem not in stems:
            # 근거에 없는 문서: 경로(와 바로 붙은 줄 번호)를 지우고 표시만 남긴다
            flags.append({"check": "cite", "doc": stem, "why": "근거에 없는 문서를 인용"})
            lm = _LOC_AFTER.match(text, b)
            cite_edits.append((a, lm.end() if lm else b, MARK_CITE))
            continue
        if "/" in text[a:b] and text[a:b] != real_path[stem]:
            # 같은 문서인데 폴더를 틀림(references/ ↔ comparisons/) — 진짜 경로로 고쳐 쓴다
            flags.append({"check": "cite_path", "doc": stem, "why": f"경로를 {real_path[stem]} 로 고침"})
            cite_edits.append((a, b, real_path[stem]))
        if lines and shown.get(stem) and not (lines & shown[stem]):
            flags.append({"check": "line", "doc": stem, "lines": sorted(lines)[:5],
                          "why": "보여 준 줄이 아님"})
            end = b + (LOCATOR.search(text[b:b + 20]).end() if LOCATOR.search(text[b:b + 20]) else 0)
            if not already(end, MARK_LINE):
                cite_edits.append((end, end, " " + MARK_LINE))

    sents = _sentences(text)

    # ── none: 후보가 있는데 '없음'
    none_done = False
    none_sents = [(a, b) for a, b in sents
                  if not NONE_MSG_RE.search(text[a:b]) and NONE_RE.search(_MARKS.sub(" ", text[a:b]))]  # 제 표시의 '없'은 '없음' 이 아니다
    if none_sents:
        # 위키를 말하지 않은 '없음'("Llama 5 MMLU 정보는 없습니다")도 같은 답의 주장이다 — 한쪽만 바꾸면 앞뒤가 어긋난다
        none_sents = [(a, b) for a, b in sents if (a, b) in none_sents or (
            not NONE_MSG_RE.search(text[a:b]) and NONE_LOOSE.search(_MARKS.sub(" ", text[a:b])))]
    # '없음' 이 맞는지는 답 전체로 한 번 정한다 — 문장마다 정하면 한 답 안에서 일부만 바뀌어 앞뒤가 어긋난다(12-10).
    # 기준은 질문의 핵심 고유명(모델명+버전: Llama 5). 그것이 후보 근거 본문·경로 어디에도 없으면 '없음' 들을 그대로 둔다.
    # "위키엔 Llama 3·2 만 있다" 처럼 답이 근거에 있는 다른 이름을 함께 대도 판단은 바뀌지 않는다.
    # 질문에 고유명이 없으면(질문을 안 넘긴 호출 포함) '없음' 문장들의 고유명으로 대신 본다.
    q_names = _key_names(question)
    keep_none = _names_absent(q_names or _key_names(*(text[a:b] for a, b in none_sents)), ev)
    if candidates and not keep_none:
        for a, b in none_sents:
            s = text[a:b]
            flags.append({"check": "none", "sentence": s.strip()[:120], "candidates": candidates})
            if not none_done:
                edits.append((a, b, NONE_MSG.format(n=len(candidates), docs=", ".join(candidates))))
                none_done = True
            else:
                edits.append((a, b, ""))
    blocked = [(a, b) for a, b, rep in edits]
    # 바뀌거나 지워지는 문장 안의 인용 고침은 버린다(위치가 어긋난다)
    edits += [x for x in cite_edits if not any(a <= x[0] <= b for a, b in blocked)]

    # ── number·kind
    q_vals = _ev_values(question)
    skip = _skip_spans(text)
    kind_pick: dict[int, tuple] = {}                 # 문장 시작 → (점수, 끝, 표시, 깃발) — 문장당 하나
    answer_cited = {c[0] for c in cites if c[0] in stems}
    for m in NUM.finditer(text):
        i = m.start(1)
        if _inside(i, skip) or _inside(i, blocked):
            continue
        val = _value(m.group(1))
        if not val:
            continue
        u = UNIT.match(text, m.end(1))
        end = u.end() if u else m.end(1)
        if val[1] == 0 and val[0] < 10 and not u:      # 맨 한 자리 정수(세 가지, 2개)는 주장으로 보지 않는다
            continue
        # 제품·모델 이름 속 숫자(RTX 4070, Ryzen 9 5950X)는 이름이다
        if not u and (re.match(r"[A-Za-z]", text[m.end(1):m.end(1) + 1]) or
                      re.search(r"(?:\b[A-Z]{2,}|Ryzen\s*\d|Core\s*i\d)\s*$", text[max(0, i - 12):i])):
            continue
        # 날짜(2026년, 12월, 3일)는 수치 주장으로 보지 않는다
        if val[1] == 0 and (re.match(r"\s*(?:월|일)", text[m.end(1):]) or
                            (1900 <= val[0] <= 2100 and re.match(r"\s*년", text[m.end(1):]))):
            continue
        if any(_same(val, q) for q in q_vals):           # 질문에 있던 수
            continue
        sa, sb = next(((a, b) for a, b in sents if a <= i < b), (0, len(text)))
        s_cites = [c for c in cites if sa <= c[1] < sb and c[0] in stems]
        # 같은 문장이 경로로 인용한 문서만 좁혀 본다. 인용이 없거나 이름으로만 댄 문장("Strata vs Ollama L79")은
        # 근거 전체 — 답 끝의 다른 인용으로 좁히면 맞는 수치를 '확인 못 함' 으로 덮는다(12-10 C04).
        pool_docs = {c[0] for c in s_cites} if s_cites else stems
        pool = [e for e in ev if e["stem"] in pool_docs]
        cited_lines = set().union(*[c[3] for c in s_cites if c[3]]) if s_cites else set()
        hits = [e for e in pool if any(_same(val, v) for v in e["_vals"])]
        token = text[m.start(1):end].strip()
        if not hits:
            others = [e["path"] for e in ev if e["stem"] not in pool_docs
                      and any(_same(val, v) for v in e["_vals"])]
            flags.append({"check": "number", "value": token,
                          "why": "인용한 문서에 없음, 다른 근거 문서에 있음" if others else "근거에 없음",
                          **({"found_in": others[:3]} if others else {})})
            if not already(end, MARK_NUM):
                edits.append((end, end, " " + MARK_NUM))
            continue
        if cited_lines and not any(e.get("line") in cited_lines for e in hits):
            flags.append({"check": "number_line", "value": token,
                          "lines": sorted({e.get("line") for e in hits if e.get("line")})[:5]})
        # 종류는 답이 인용한 문서(답 어디서든)의 줄을 먼저 본다 — 같은 수가 다른 종류의 문서에도 있을 수 있다
        own = [e for e in hits if e["stem"] in answer_cited] or hits
        kinds = {e.get("kind") for e in own}
        if kinds and kinds <= LOW_KINDS and not KIND_WORDS.search(text[sa:sb]):
            kind = "community" if "community" in kinds else sorted(kinds)[0]
            # 한 문장에 낮은 근거 수치가 여럿이면 표시는 하나 — 커뮤니티 줄에서 온 수치, 그다음 속도·점수 같은
            # 측정값(16GB 같은 사양보다), 그다음 앞쪽 수치 뒤에 붙인다(12-10 BC-250: 16GB 뒤에 붙었다).
            rate = bool(u and RATE_UNIT.search(u.group(0)))
            score = (kind == "community", rate, -i)
            if sa not in kind_pick or score > kind_pick[sa][0]:
                kind_pick[sa] = (score, end, f"({KIND_LABEL[kind]})", {"check": "kind", "value": token, "kind": kind})
    for score, end, label, flag in kind_pick.values():
        flags.append(flag)
        if not already(end, label):
            edits.append((end, end, " " + label))

    for a, b, rep in sorted(edits, key=lambda x: (x[0], x[1]), reverse=True):
        text = text[:a] + rep + text[b:]
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return {"text": text, "flags": flags, "candidates": candidates}
