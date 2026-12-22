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
  subject 수치는 근거에 있지만 그 자리의 대상(모델·벤치마크·기기)이 답과 다름 → "(다른 대상의 수치)"
          표 줄은 칸 단위로 본다: 그 칸의 행 이름 + 열 머리(근거 항목의 "header") + 칸 글.
          예) 답 "GPT-6 Luna 26B" ← 근거 "Gemma 4 26B A4B vs GPT-6 Luna" 의 26 은 Gemma 4 쪽(12-10 F05)
  scope   수치의 출처 문서가 질문의 한 대상(Gemma 4)은 다루지만 질문한 다른 대상(BC-250)은 보인 줄에
          한 번도 없고, 문장도 그걸 밝히지 않음 → "(근거 줄에 BC-250 없음)"
  fact    이름 있는 사실(라이선스·소속·개발사·저장소)이 그 대상과 함께 적힌 근거 줄에 없음 → "(확인 못 함)"
          예) 답 "PocketRL 라이선스는 MIT" ← MIT 는 다른 문서(PR-Agent)의 줄에만 있음(12-10 F03)
  claim   주장 문장(수치·고유명·날짜·사실 서술)이 근거 줄로 받쳐지지 않음 → 문장 끝에 "(근거 못 찾음)".
          지우지 않는다. 거짓 표시 0 이 먼저라 확신할 때만 붙인다(진실성 C2, 12-16):
          ⓐ 인용한 줄(±1)에 문장의 수치·영문 이름이 하나도 없음 — 수치·이름이 없는 문장은 한국어 근거일 때
             내용어 셋 이상이 하나도 없음(영어 근거 + 한글 답이면 수치·영문 이름만 본다)
          ⓑ 인용한 줄이 계획·예정인데 문장은 단정함
          ⓒ 인용 없는 문장의 영문 이름이 근거 어디에도(질문에도) 없음

고친 표시는 이미 붙어 있으면 다시 붙이지 않는다(두 번 거쳐도 같다).
"""
from __future__ import annotations

import re

MARK_NUM = "(확인 못 함)"
MARK_CITE = "(근거에 없는 문서)"
MARK_LINE = "(줄 확인 못 함)"
MARK_SUBJ = "(다른 대상의 수치)"
MARK_CLAIM = "(근거 못 찾음)"
NONE_MSG = "위키에서 후보 {n}개를 찾았지만 확인하지 못했습니다: {docs}."
_MARKS = re.compile(r"\((?:확인 못 함|근거에 없는 문서|줄 확인 못 함|다른 대상의 수치|근거 못 찾음|근거 줄에 [^()]{2,40} 없음)\)")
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


# ── 대상 이름(3단계, 12-16) ─────────────────────────────────────────────
# 버전 붙은 이름(Gemma 4·Qwen3.8·BC-250·GPT-6·Bench 4.1). 글자 둘 이상 — A4B·E4B 의 A4 는 이름이 아니다.
_VNAME = re.compile(r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z.]+[ \-_]?\d+(?:\.\d+)?)(?![\d.])")
# 버전 없는 고유명(GPQA·Diamond·PocketRL·OrcaRouter). 한글이 바로 붙어도 된다(MIT입니다).
_CAP = re.compile(r"(?<![A-Za-z0-9])([A-Z][A-Za-z]{2,}|[A-Z]{2,}[A-Za-z]*)(?![A-Za-z0-9])")
_SUBJ_STOP = {"ttft", "api", "gpu", "cpu", "ram", "vram", "llm", "moe", "url", "the", "and", "for", "with",
              "local", "note", "ollama", "github", "readme", "license", "licence", "arxiv", "hugging", "face",
              "open", "source", "repo", "repository", "code", "paper"}
_SEG = re.compile(r"\s+vs\.?\s+|[·,;|]|\s/\s|\s→\s")
LICENSE = re.compile(r"(?<![A-Za-z0-9])(MIT|Apache(?:[- ]?2(?:\.0)?)?|A?GPL(?:-?v?\d(?:\.\d)?)?|LGPL(?:-?v?\d(?:\.\d)?)?|"
                     r"BSD(?:-\d-Clause)?|MPL(?:-?2\.0)?|CC[- ]BY(?:-[A-Z]{2})*(?:[- ]\d\.\d)?|Unlicense|ISC)"
                     r"(?![A-Za-z0-9])", re.I)
FACT_KEY = re.compile(r"라이선스|라이센스|licen[cs]e|소속|개발사|만든\s*(?:곳|회사|팀|기관)|에\s*의해\s*(?:개발|공개|제작)|"
                      r"(?:이|가)\s*(?:개발|공개|제작)(?:했|하였|한)", re.I)


def _subjects(text: str) -> set[str]:
    """글 속 대상 이름(정규화). 경로·주소·줄 번호는 미리 지운 글을 넘긴다."""
    out = {_norm(m.group(1)) for m in _VNAME.finditer(text)}
    out |= {m.group(1).lower() for m in _CAP.finditer(text)}
    return {n for n in out if len(n) >= 3 and n not in _SUBJ_STOP}


_TECH = re.compile(r"^(?:ddr|lpddr|gddr|avx|fp|bf|nvfp|mxfp|int|pcie|q|iq|tg|pp|ram|ttft|vs|from|of|to|with|in|at|on)\d", re.I)


def _vnames(text: str, val: tuple[float, int] | None = None) -> set[str]:
    """다른 대상 후보: 버전 붙은 이름. 측정값(Ollama 74 tok/s·TTFT 14.65초)·연도(midsize-2026)·
    기술 규격(DDR4·AVX2·FP8·IQ2)·그 수치 자체가 붙은 말은 뺀다."""
    out = set()
    for m in _VNAME.finditer(text):
        name = m.group(1)
        num = re.search(r"\d+(?:\.\d+)?$", name).group(0)
        spaced = bool(re.search(r"[A-Za-z.]\s\d", name))
        if re.search(r"(?:19|20)\d\d$", name) or _TECH.match(_norm(name)) or re.search(r"[A-Za-z]\.\s*\d", name):   # Ch.5 는 장 번호
            continue
        if spaced and (not name[0].isupper() or not re.fullmatch(r"\d{1,2}(?:\.\d)?", num)
                       or re.match(r"\s*[%±/]", text[m.end(1):]) or UNIT.match(text, m.end(1))):
            continue                                   # "Gemma 4" 는 이름, "Ollama 74 tok/s" 는 측정값
        if val is not None and _value(num) and _same(val, _value(num)):
            continue
        out.add(_norm(name))
    return out




def _unit_class(u: str) -> str:
    u = re.sub(r"\s+", "", u or "").lower()
    if not u:
        return ""
    for cls, pat in (("pct", r"%|퍼센트"), ("rate", r"tok/s|t/s|it/s|fps|토큰/초|토큰|tokens?"),
                     ("mem", r"gib|gb|mb|tb"), ("time", r"분\d|시간\d|ms|초|분|시간"), ("money", r"달러|원"),
                     ("scale", r"[kmb]|억|만")):
        if re.match(pat, u):
            return cls
    return u[:2]


def _occurs(part: str, val: tuple[float, int], unit: str) -> bool:
    """조각 안에 그 수치가 '값으로' 있나. 이름 속 숫자(Qwen3.8 의 3.8)와 단위가 다른 수(16개 ↔ 16.0%)는 아니다."""
    masked = _VNAME.sub(lambda m: " " * len(m.group(0)), part)
    for m in NUM_LOOSE.finditer(masked):
        v = _value(m.group(0))
        # 반올림 일치(6.38 → 6)는 답에 소수가 있을 때만 — 정수 답은 정수 근거와만 맞춘다
        if not v or not _same(val, v) or (val[1] == 0 and v[1] > 0 and abs(v[0] - val[0]) > 1e-9):
            continue
        eu = UNIT.match(masked, m.end())
        ec = _unit_class(eu.group(0) if eu else "")
        if ec and ec != unit:                      # 근거 쪽 단위가 다르면 다른 양("74 vs 128 tok/s" 의 74 는 단위 없음 — 통과)
            continue
        return True
    return False


_EV_NOISE = re.compile(r"\[\[[^\]]*\]\]|`[^`]*`|\b[A-Za-z][\w.-]*/[A-Za-z][\w.-]{2,}\b")   # 위키 링크·코드·owner/repo


def _contexts(e: dict, val: tuple[float, int], unit: str) -> list[tuple[list[str], str]]:
    """근거 줄에서 그 수치가 값으로 놓인 자리들. 자리마다 (조각 목록, 함께 보는 글).
    표 줄이면 ([행 이름, 열 머리, 칸 글], 칸 글), 아니면 vs·쉼표 따위로 나눈 ([조각], 줄 전체).
    이름 없는 조각(서버 1→12대)은 대상을 말할 수 없어 뺀다."""
    t = _EV_NOISE.sub(" ", plain(str(e.get("text") or "")))
    if t.lstrip().startswith("|"):
        cells = [c.strip() for c in t.strip().strip("|").split("|")]
        hd = _EV_NOISE.sub(" ", plain(str(e.get("header") or "")))
        head = [c.strip() for c in hd.strip().strip("|").split("|")] if e.get("header") else []
        # 칸 안도 vs·쉼표로 나눈다("Ollama 디코드 74 vs 128 tok/s(Qwen3.6)" 의 Qwen3.6 은 128 쪽)
        return [([cells[0] if k else "", head[k] if k < len(head) else "", seg], c)
                for k, c in enumerate(cells) for seg in _SEG.split(c) if _occurs(seg, val, unit)]
    return [([seg], t) for seg in _SEG.split(t) if _occurs(seg, val, unit) and _subjects(seg)]


def _scope_gap(question: str, ev: list[dict]) -> dict[str, tuple[str, ...]]:
    """문서(stem)마다, 질문의 버전 붙은 이름 중 일부는 나오는데 **빠진** 이름(질문에 적힌 꼴).
    빠진 이름이 다른 근거 문서에는 나올 때만 본다 — 위키가 모르는 이름이면 none·number 가 맡는다.
    '보인 줄에 없다' 만 말한다(문서 전체를 읽은 것이 아니다)."""
    q = _strip_refs(plain(question))
    want = _vnames(q)
    shown = {_norm(m.group(1)): m.group(1) for m in _VNAME.finditer(q) if _norm(m.group(1)) in want}
    if len(shown) < 2:
        return {}
    texts: dict[str, str] = {}
    for e in ev:
        texts[e["stem"]] = texts.get(e["stem"], _norm(e["stem"])) + " " + _norm(
            f"{e.get('title') or ''} {e.get('header') or ''} {e.get('text') or ''}")
    known = {n for n in shown if any(n in t for t in texts.values())}
    out = {}
    for stem, t in texts.items():
        gone = [n for n in known if n not in t]
        if gone and len(gone) < len(shown):
            out[stem] = tuple(shown[n] for n in sorted(gone))
    return out


def _other_subject(val, unit: str, e: dict, names: set[str], sent_norm: str,
                   sent_vals: list[tuple[float, int]]) -> tuple[str, list[str]]:
    """이 근거 줄의 그 수치 자리가 답의 대상(names = 답 문장 + 질문의 이름)을 받치나.
    ("support"|"conflict"|"neutral", 다른 대상 이름들).
    support  = 답의 대상이 그 자리에 다 있거나, 일부가 있고 다른 대상은 없거나,
               답 문장의 다른 수치도 같은 자리(표는 칸, 글은 줄)에 함께 있다(12GB·64GB 가 한 줄에)
    conflict = 답의 대상 중 빠진 것이 있고, 그 자리엔 다른 대상(답 문장에 없는 버전 붙은 이름)이 있다.
               답의 대상과 겹치는 조각(열 머리 "Qwen3.8-27B / DaisyRose-27B" 에 DaisyRose)은 다른 대상이 아니다.
    neutral  = 값으로 놓인 자리가 없거나 이름이 겹치지 않는 자리 — 받치지도 반박하지도 않는다"""
    others: list[str] = []
    status = "neutral"
    for parts, around in _contexts(e, val, unit):
        if any(not _same(val, v) and any(_same(v, w) for w in _ev_values(around)) for v in sent_vals):
            return "support", []
        cn = _norm(" ".join(parts))
        missing = [n for n in names if n not in cn]
        extra = []
        for part in parts:
            pn = _norm(part)
            if any(n in pn for n in names):
                continue
            extra += [m for m in _vnames(part, val) if m not in sent_norm
                      and not any(m in n or n in m for n in names)]
        if not missing or (not extra and len(missing) < len(names)):
            return "support", []
        if extra:
            status = "conflict"
            others += extra
    return status, sorted(set(others))


def _strip_refs(s: str) -> str:
    for r in (PATH, NOISE, LOCATOR):
        s = r.sub(" ", s)
    return s


# ── 주장 문장(C2, 12-16) ───────────────────────────────────────────────
_HANGUL = re.compile(r"[가-힣]")
_KO_TOK = re.compile(r"[가-힣]{2,}")
_KO_TAIL = re.compile(r"(?:입니다|합니다|했습니다|됩니다|됐습니다|있습니다|없습니다|이었습니다|였습니다|이다|한다|했다|"
                      r"된다|있다|였다|이며|하며|하고|해서|에서|에게|으로|부터|까지|보다|처럼|라고|다고|이라|라는|"
                      r"하는|되는|이고|에는|으로는|와|과|은|는|이|가|을|를|에|의|로|도|만|께)$")
_KO_STOP = set("위키 자료 근거 문서 경로 확인 내용 따르면 기준 정도 경우 수치 결과 대해 관련 이것 이는 그리고 "
               "하지만 다만 또한 그래서 현재 지금 여기 거기 이번 사용 사용자 답변 질문 정보 참고 기록 보고 "
               "약간 대략 모두 각각 가장 매우 조금 많이 같은 다른 이런 그런 있는 없는 하는 되는 했다".split())
_HEDGE = re.compile(r"확인하지 못|확인 못|모르|알 수 없|않았|추측|보입니다|것 같|일반적으로|권합니다|보세요|"
                    r"하시겠|드릴까요|\?$")
# 출처를 말하는 문장("…에서 확인되었습니다", "[위키 자료] 제목(경로 L58)에 따르면") — 사실 주장이 아니다
_SOURCE_TALK = re.compile(r"\[위키 자료|위키 자료\]|출처|수록|확인되었|확인됩니다|에 실려|나와 있|적혀 있|기록되어|언급|〔kind")
# 계획 줄: 미래형만("RAM 32GB 계획" 같은 설정 이름의 '계획' 은 아니다)
_PLAN_LINE = re.compile(r"예정|로드맵|준비 중|추가할|할 계획|계획이다|계획이며|계획 중|TODO|coming soon|planned|roadmap|"
                        r"future work", re.I)
_PLAN_SAID = re.compile(r"계획|예정|목표|다음|앞으로|할 것|추진|로드맵|준비|planned|will")
_CITE_ONLY = re.compile(r"[\s\[\]()（）【】:：·,\-—>*`'\"“”]|출처|위키|자료|경로|근거|참고|L\d+")


def _ko_words(s: str) -> list[str]:
    out = []
    for t in _KO_TOK.findall(s):
        for _ in range(2):
            t2 = _KO_TAIL.sub("", t)
            if t2 == t:
                break
            t = t2
        if len(t) >= 2 and t not in _KO_STOP:
            out.append(t)
    return list(dict.fromkeys(out))


def _claim_marks(text: str, sents: list[tuple[int, int]], cites, ev: list[dict], q_text: str,
                 blocked: list[tuple[int, int]], q_names: set[str]) -> tuple[list[dict], list[tuple[int, int, str]]]:
    """주장 문장 대조. (flags, edits). 확신 없는 문장은 통과시킨다."""
    flags, edits = [], []
    by_doc: dict[str, dict[int, str]] = {}
    for e in ev:
        if isinstance(e.get("line"), int):
            # 표 줄은 머리 행도 함께 본다(열 이름이 대상이다)
            by_doc.setdefault(e["stem"], {})[e["line"]] = plain(f"{e.get('header') or ''} {e.get('text') or ''}")
    ev_lines = [plain(f"{e.get('header') or ''} {e.get('text') or ''}") for e in ev]
    # 인용만 있는 짧은 문장("(references/x.md L12)")은 앞 문장의 인용이다
    s_cites: dict[int, list] = {}
    keep: list[tuple[int, int]] = []
    for a, b in sents:
        mine = [c for c in cites if a <= c[1] < b]
        rest = _CITE_ONLY.sub("", PATH.sub("", text[a:b]))
        if mine and keep and len(rest) < 4:
            s_cites.setdefault(keep[-1][0], []).extend(mine)
            continue
        keep.append((a, b))
        s_cites.setdefault(a, []).extend(mine)
    for a, b in keep:
        s = text[a:b]
        if (_inside(a, blocked) or _MARKS.search(s) or NONE_MSG_RE.search(s) or _HEDGE.search(s.strip())
                or _SOURCE_TALK.search(s)):
            continue
        if NONE_RE.search(s) or NONE_LOOSE.search(s):
            continue                                   # '없음' 주장은 none 검사 몫
        body = _strip_refs(s)
        vals = [v for v in (_value(m.group(1)) for m in NUM.finditer(body)) if v and (v[0] >= 10 or v[1])]
        names = _subjects(body)
        why = ""
        mine = [c for c in s_cites.get(a, []) if c[3] and c[0] in by_doc]
        if mine:
            lines = by_doc[mine[0][0]] if len({c[0] for c in mine}) == 1 else {}
            if not lines:
                lines = {}
                for c in mine:
                    lines.update({(c[0], k): v for k, v in by_doc[c[0]].items()})
                win = [v for (st, k), v in lines.items() if any(st == c[0] and k in {n + d for n in c[3] for d in (-1, 0, 1)}
                                                                 for c in mine)]
                exact = [v for (st, k), v in lines.items() if any(st == c[0] and k in c[3] for c in mine)]
            else:
                want = {n + d for c in mine for n in c[3] for d in (-1, 0, 1)}
                win = [v for k, v in lines.items() if k in want]
                exact = [v for k, v in lines.items() if any(k in c[3] for c in mine)]
            if not win:
                continue                               # 보여 준 줄이 아님 — line 검사 몫
            w = " ".join(win)
            wn = _norm(w)
            w_vals = _ev_values(w)
            korean_src = len(_HANGUL.findall(w)) > len(w) * 0.2
            words = _ko_words(body) if korean_src else []
            ko_hit = any(x[:2] in w for x in words)
            if vals or names:
                hit = any(any(_same(v, x) for x in w_vals) for v in vals) or any(n in wn for n in names)
                # 다른 근거 줄 하나에 문장의 수치·이름이 다 있으면 인용만 어긋난 것 — 주장은 받쳐진다
                # (수치가 있으면 수치로, 없으면 이름으로 본다 — 이름 뽑기는 수치보다 거칠다)
                elsewhere = any(all(any(_same(v, x) for x in _ev_values(t)) for v in vals) if vals
                                else all(n in _norm(t) for n in names) for t in ev_lines)
                if not hit and not ko_hit and not elsewhere:
                    why = "인용한 줄에 문장의 수치·이름이 없음"
            elif korean_src and len(words) >= 3 and not ko_hit:
                why = "인용한 줄에 문장의 내용어가 없음"
            if not why and exact and _PLAN_LINE.search(" ".join(exact)) and not _PLAN_SAID.search(body):
                why = "인용한 줄은 계획·예정인데 문장은 단정함"
        if not why:
            continue
        flags.append({"check": "claim", "sentence": s.strip()[:120], "why": why})
        # 표시는 문장 끝(마침표·인용 앞)에
        first_cite = min((c[1] for c in s_cites.get(a, []) if a <= c[1] < b), default=None)
        pos = first_cite if first_cite is not None else b
        while pos > a and text[pos - 1] in " \t.!?。[(【":
            pos -= 1
        edits.append((pos, pos, " " + MARK_CLAIM))
    return flags, edits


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
    q_names_all = _subjects(_strip_refs(plain(question)))
    gap = _scope_gap(question, ev)
    gap_done: set[int] = set()                       # 문장마다 한 번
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
        if re.match(r"\s*분의", text[m.end(1):]):        # 4분의 1 — 분수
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
        # 다른 대상의 수치: 수치는 근거에 있지만 그 자리의 대상이 답 문장(+질문)의 대상과 다르다
        s_text = _strip_refs(_MARKS.sub(" ", text[sa:sb]))
        own_names = _subjects(s_text)
        s_names = own_names | q_names_all
        # 답 속 표 줄·인용한 표 줄(| 처리량 | 1,204 | 248 |)은 문장 단위 대상을 정할 수 없다 — 건너뛴다
        if s_names and s_text.count("|") < 2 and val[0] != 0:
            s_norm = _norm(s_text)
            # 같은 문장의 다른 수치(두 자리 이상·소수) — 함께 놓인 근거 자리는 같은 대상을 말한다
            s_vals = [v for v in (_value(x.group(1)) for x in NUM.finditer(s_text)) if v and (v[0] >= 10 or v[1])]
            unit_cls = _unit_class(u.group(0) if u else "")
            judged = [(_other_subject(val, unit_cls, e, s_names, s_norm, s_vals), e) for e in hits]
            wrong = [(w, e) for (st, w), e in judged if st == "conflict"]
            if wrong and not any(st == "support" for (st, _), _ in judged):
                flags.append({"check": "subject", "value": token,
                              "why": "근거의 이 수치는 다른 대상의 것",
                              "others": sorted({n for w, _ in wrong for n in w})[:5],
                              "lines": sorted({e.get("line") for _, e in wrong if e.get("line")})[:5]})
                if not already(end, MARK_SUBJ):
                    edits.append((end, end, " " + MARK_SUBJ))
                continue
        # 질문한 대상이 출처 문서의 보인 줄에 없음: BC-250 속도를 물었는데 호스팅 API 글의 1,204 tok/s(E04).
        # 문장이 질문의 이름을 스스로 대면 무엇의 값인지 밝힌 것이라 건드리지 않는다.
        if u and gap and sa not in gap_done and s_text.count("|") < 2 and all(e["stem"] in gap for e in hits):
            lost = set.intersection(*[set(gap[e["stem"]]) for e in hits])
            if lost and not any(_norm(n) in _norm(s_text) for names in gap.values() for n in names):
                gap_done.add(sa)
                name = sorted(lost)[0]
                flags.append({"check": "scope", "value": token, "missing": sorted(lost),
                              "why": f"이 수치의 근거 문서에서 보인 줄에 {name} 이 없음"})
                edits.append((end, end, f" (근거 줄에 {name} 없음)"))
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

    # ── fact: 이름 있는 사실(라이선스·소속·개발사)은 그 대상과 같은 근거 줄(또는 그 대상의 문서)에 있어야 한다
    for sa, sb in sents:
        if _inside(sa, blocked):
            continue
        s = text[sa:sb]
        if not FACT_KEY.search(s) or NONE_RE.search(s) or NONE_LOOSE.search(s):
            continue
        clean = _strip_refs(_MARKS.sub(" ", s))
        lic = [(m.start(1), m.end(1), m.group(1)) for m in LICENSE.finditer(clean)]
        # 대상: 문장이 스스로 댄 이름(PR-Agent 저장소는 MIT) — 없으면 질문의 이름
        own_s = {n for n in _subjects(LICENSE.sub(" ", clean))}
        about = own_s or q_names_all
        if lic:
            values = lic
        elif re.search(r"라이선스|라이센스|licen[cs]e", s, re.I):
            values = []                                # 라이선스 문장인데 라이선스 이름이 없다 — 볼 것 없음
        else:
            # 소속·개발사: 대상이 아닌 고유명(DualverseAI) — 질문에 있던 이름은 대상이다
            values = [(m.start(1), m.end(1), m.group(1)) for m in _CAP.finditer(clean)
                      if m.group(1).lower() not in _SUBJ_STOP and m.group(1).lower() not in about
                      and not any(m.group(1).lower() in a or a in m.group(1).lower() for a in about)]
        for _, _, v in values:
            key = re.match(r"[A-Za-z]+", v).group(0) if lic else v
            pat = re.compile(r"(?<![A-Za-z0-9])" + re.escape(key) + r"(?![A-Za-z0-9])", re.I)

            def backed(e: dict) -> bool:
                if not pat.search(plain(str(e.get("text") or ""))):
                    return False
                if not about:
                    return True
                hay = _norm(f"{e.get('text', '')} {e.get('title', '')} {e.get('path', '')}")
                return any(a in hay for a in about)
            if any(backed(e) for e in ev):
                continue
            elsewhere = sorted({str(e["path"]) for e in ev if pat.search(plain(str(e.get("text") or "")))})
            flags.append({"check": "fact", "value": v,
                          "why": "그 대상의 근거 줄에 없음" + (", 다른 문서에 있음" if elsewhere else ""),
                          **({"found_in": elsewhere[:3]} if elsewhere else {})})
            m = re.search(r"(?<![A-Za-z0-9])" + re.escape(v) + r"(?![A-Za-z0-9])", s)
            end = sa + m.end() if m else sb
            if not already(end, MARK_NUM):
                edits.append((end, end, " " + MARK_NUM))

    # ── claim: 주장 문장 — 이미 표시가 붙은 문장(수치·사실)은 건너뛴다
    marked_at = {e[0] for e in edits if e[2].strip() in (MARK_NUM, MARK_SUBJ)}
    c_flags, c_edits = _claim_marks(text, [(a, b) for a, b in sents if not any(a <= x <= b for x in marked_at)],
                                    cites, ev, plain(question), blocked, q_names_all)
    flags += c_flags
    edits += [x for x in c_edits if not any(x[0] == y[0] for y in edits)]

    for a, b, rep in sorted(edits, key=lambda x: (x[0], x[1]), reverse=True):
        text = text[:a] + rep + text[b:]
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return {"text": text, "flags": flags, "candidates": candidates}
