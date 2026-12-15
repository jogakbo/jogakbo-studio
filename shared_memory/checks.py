"""기계 검사 — 확인할 수 있는 것은 모델에게 묻지 않는다.

"RL Survey" 3번 산출물에서 검토 모델은 Dreamer 의 틀린 논문 번호를 한 번 잡고,
다음 두 번은 같은 번호가 남은 글을 "모든 번호가 근거에 있다" 며 95점·92점으로
통과시켰다. 번호가 자료에 있는지는 문자열 비교다. 매번 같은 답이 나와야 한다.

판정은 셋이다.
  error  — 확실히 틀렸다. 반려한다(번호·링크·경로·카드 번호·직접 인용·출처 없는 글).
  warn   — 의심스럽다. 사람과 검토 모델에게 보인다(숫자 — 계산값·절 번호가 섞인다).
  (미확인) 조회가 실패해 알 수 없는 것은 여기서 다루지 않는다 — verify.py 가 한다.
"""
from __future__ import annotations

import re
import unicodedata

try:
    import departments
    import evidence
    import numcheck
except ImportError:
    from shared_memory import departments, evidence, numcheck

_ARXIV = re.compile(r"(?<![\d.])(\d{4}\.\d{4,5})(?:v\d+)?(?![\d.]*\d)")
_ARXIV_CTX = re.compile(r"arxiv|논문|paper|번호|abs/", re.I)
_URL = re.compile(r"https?://[^\s)\]>`'\"|*]+")
_WIKI = re.compile(r"\b(?:concepts|comparisons|entities|references|raw|reports)/[\w가-힣./-]+\.md\b")
_QUOTE = re.compile(r"[“\"]([^“”\"\n]{25,400})[”\"]")
_FENCE = re.compile(r"```.*?```", re.S)
_OPINION = re.compile(r"^\W*(?:\*\*)?(?:판단|의견|추론|추정|제안|권고|참고|주의|한계|요약하면|확인 필요)(?:\*\*)?\s*[:：(—-]")
# "다음 표는 …을 정리한 것입니다" — 글이 스스로를 설명하는 줄은 주장이 아니다
_INTRO = re.compile(r"^(?:이 (?:표|글|문서)|본 (?:표|글|문서)|다음|아래)(?:은|는|의|에| )")
_ABSENT = re.compile(r"조회 범위|자료가 없|근거가 없|확인되지 않|확인 필요|확인할 수 없|찾지 못|정보가 없|제공되지 않|언급(?:이|되지) ?(?:없|않)")
# 글의 성격상 문장마다 출처를 요구하지 않는 부서(대본·코드). 정본은 부서
# 매니페스트의 checks 키(departments.py) — 사용자가 만든 부서도 고를 수 있다.
# 이 튜플은 옛 기록·시험이 읽는 기본값으로만 남긴다.
LOOSE_DEPTS = ("content_dept", "dev_dept")


def loose(dept: str) -> bool:
    """이 부서가 느슨한 검사(출처 없는 문장·따옴표를 경고로만)인가 — 부서 정본의 checks 값."""
    try:
        return departments.loose_checks(dept)
    except Exception:  # noqa: BLE001 — 부서 폴더를 못 읽어도 검사는 돈다
        return dept in LOOSE_DEPTS


_loose = loose
UNCITED_MAX = 0.35


def norm(s: str) -> str:
    """글자와 숫자만 남긴다. PDF 문장 160개로 시험해 이 방식만 전부 되찾았다."""
    return "".join(c for c in unicodedata.normalize("NFKC", s).lower() if c.isalnum())


def blocks(body: str) -> list[str]:
    """검사 단위: 문단 한 줄·목록 항목·표의 행. 코드와 제목은 뺀다."""
    out = []
    lines = _FENCE.sub("", body or "").splitlines()
    for i, raw in enumerate(lines):
        t = raw.strip()
        if not t or t.startswith(("#", ">", "---", "***", "$$", "![")):
            continue
        if t.startswith("|"):
            nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
            if re.fullmatch(r"[|\s:-]+", t) or re.fullmatch(r"\|[|\s:-]+", nxt):
                continue                      # 구분선·머리행
        out.append(raw)
    return out


def _is_claim(line: str) -> bool:
    t = re.sub(r"^[\s>*+\-\d.)|]+", "", line).strip()
    if len(norm(t)) < 25 or _OPINION.match(line.strip(" -*|")) or _ABSENT.search(t) or _INTRO.match(t):
        return False
    return not t.endswith((":", "："))


_NAME = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-.][A-Za-z0-9]+)*")
_NONE = re.compile(r"(?:자료|정보|데이터|수치|문서|논문|근거|조회|검색|기록)[^.\n]{0,40}(?:없|않|못)")


def missing_names(topic: str, cards: list[dict]) -> list[str]:
    """요구에 나온 고유한 이름 가운데 자료 어디에도 없는 것(예: `Quorvex-7`).

    대문자나 숫자가 든 이름만 본다. 이런 이름에 대해 쓴 문장은 자료에서 왔을 수 없다.
    """
    if not cards:
        return []
    src = norm("\n".join(f"{c['title']} {c['ref']} {c['text']}" for c in cards))
    out = []
    for t in _NAME.findall(topic or ""):
        if len(t) >= 4 and re.search(r"[A-Z0-9]", t) and t.lower() not in ("arxiv", "json", "html") \
                and norm(t) not in src and t not in out:
            out.append(t)
    return out


def is_coined(name: str) -> bool:
    """흔한 약어(API, KPI)나 낱말이 아니라 무언가의 고유한 이름인가."""
    return len(name) >= 5 and bool(re.search(r"\d", name) or re.search(r"[a-z][A-Z]", name))


def is_absent(body: str) -> bool:
    """'자료가 없었다' 가 글의 대부분인가. 정직한 답이라 검토에 넘겨 반려시키지 않는다."""
    rows = [x for x in blocks((body or "").split(f"\n{evidence.LEGEND}\n")[0]) if len(norm(x)) >= 8]
    none = [x for x in rows if _NONE.search(x)]
    rest = [x for x in rows if x not in none and _is_claim(x)]
    return bool(none) and len(none) >= 1.5 * len(rest)


def run(body: str, cards: list[dict], allowed: str = "", dept: str = "", topic: str = "",
        loose_override: bool | None = None) -> list[dict]:
    """문제 목록. allowed = 자료 밖이지만 써도 되는 글(요구사항·사장님 지시·앞 산출물).
    topic = 이 산출물의 제목과 요구. loose_override = 부서와 상관없이 느슨하게(「자료 불필요」 일)."""
    lz = loose(dept) if loose_override is None else bool(loose_override)
    body = (body or "").split(f"\n{evidence.LEGEND}\n")[0]
    src = "\n".join(f"{c['title']} {c['ref']} {c['text']}" for c in cards) + "\n" + allowed
    low, squeezed, ids = src.lower(), norm(src), {c["id"] for c in cards}
    out: list[dict] = []

    def add(level: str, kind: str, token: str, why: str, line: str) -> None:
        if not any(f["kind"] == kind and f["token"] == token for f in out):
            out.append({"level": level, "kind": kind, "token": token[:120], "why": why,
                        "line": " ".join(line.split())[:200]})

    for line in body.splitlines():
        for m in evidence.MARK.finditer(line):
            for i in re.findall(r"E\d+", m.group(1)):
                if i not in ids:
                    add("error", "card", i, "없는 근거 번호", line)
        # "2024.12345" 꼴은 거의 다 논문 번호지만, 문맥이 전혀 없으면 숫자일 수 있다.
        for m in _ARXIV.finditer(line):
            if m.group(1) in low:
                continue
            if _ARXIV_CTX.search(line) or line.lstrip().startswith("|") or "[" + m.group(1) in line:
                add("error", "arxiv", m.group(1), "조회한 자료에 없는 논문 번호", line)
        for u in _URL.findall(line):
            u = u.rstrip(".,;:")
            a = _ARXIV.search(u)
            if (a and a.group(1) in low) or u.lower().rstrip("/") in low:
                continue
            if not a:
                add("error", "url", u, "조회한 자료에 없는 링크", line)
        for w in _WIKI.findall(line):
            if w.lower() not in low:
                add("error", "path", w, "조회한 자료에 없는 위키 문서", line)
    unknown = [] if lz else missing_names(topic, cards)
    for line in blocks(body):
        for t in unknown:
            if t.lower() in line.lower() and _is_claim(line) and not _NONE.search(line):
                add("error", "name", f"{t} — {line.strip()[:60]}", f"자료에 없는 이름 `{t}` 에 대한 설명", line)
        if cards:
            for q in _QUOTE.findall(line):
                if norm(q) and norm(q) not in squeezed:
                    # 대본의 대사와 코드의 문자열은 인용이 아니다
                    add("warn" if lz else "error", "quote", q, "원문에 없는 문장을 따옴표로 인용", line)

    if cards:
        claims = [x for x in blocks(body) if _is_claim(x)]
        bare = [x for x in claims if not evidence.MARK.search(x)]
        if claims and len(bare) / len(claims) > UNCITED_MAX and len(bare) >= 3:
            level = "warn" if lz else "error"
            for x in bare[:8]:
                add(level, "uncited", x.strip()[:80], "근거 번호가 없는 주장", x)
        ai = {c["id"] for c in cards if c["kind"] == "ai"}
        for x in claims:
            got = set(evidence.cited(x))
            if got and got <= ai:
                add("warn", "ai-only", x.strip()[:80], "이전 AI 산출물만 근거로 쓴 주장", x)

    clean = _ARXIV.sub(" ", evidence.MARK.sub(" ", body))
    for n in numcheck.check(clean, [src])["missing"]:
        add("warn", "number", n["token"], "자료에 없는 숫자(계산값이면 식을 적을 것)", n["context"])
    return out


def errors(found: list[dict]) -> list[dict]:
    return [f for f in found if f["level"] == "error"]


def feedback(found: list[dict]) -> str:
    """고쳐 쓰는 사람에게 주는 지적. 무엇을 어디서 고칠지만 적는다."""
    lines = ["기계 검사에서 걸린 곳입니다. **아래 줄만 고치고 나머지는 그대로 두세요.** "
             "자료에서 확인되면 맞는 번호로 바꾸고, 확인되지 않으면 그 내용을 지우세요."]
    for f in errors(found)[:15]:
        lines.append(f"- {f['why']}: `{f['token']}`" + (f"\n  위치: {f['line']}" if f["kind"] != "uncited" else ""))
    return "\n".join(lines)


def prune(body: str, found: list[dict]) -> tuple[str, int]:
    """끝내 확인되지 않은 줄을 뺀다. (남은 글, 뺀 줄 수)

    출처 번호가 없는 줄(uncited)은 빼지 않는다 — 틀렸다는 뜻은 아니어서, 검토
    모델이 자료와 대조해 판단한다.
    """
    bad = [f["token"] for f in errors(found) if f["kind"] in ("arxiv", "url", "path", "quote")]
    cards = {f["token"] for f in errors(found) if f["kind"] == "card"}
    named = {f["line"] for f in errors(found) if f["kind"] == "name"}
    out, n = [], 0
    for line in (body or "").splitlines():
        if any(t in line for t in bad) or (cards & set(evidence.cited(line))) \
                or " ".join(line.split())[:200] in named:
            n += 1
            continue
        out.append(line)
    return "\n".join(out), n


ATTACH_MIN = 0.5


def _grams(s: str) -> set[str]:
    """세 글자 조각. 조사와 어미가 바뀌어도 줄기가 겹친다."""
    t = norm(s)
    return {t[i:i + 3] for i in range(len(t) - 2)}


def match(line: str, cards: list[dict]) -> tuple[str, float]:
    """이 줄이 가장 많이 겹치는 카드와 겹친 비율. 줄의 숫자가 하나라도 없는 카드는 뺀다."""
    q = _grams(evidence.MARK.sub(" ", line))
    nums = set(re.findall(r"\d[\d.,]*\d|\d", evidence.MARK.sub(" ", line)))
    best = ("", 0.0)
    for c in cards:
        text = f"{c['title']} {c['ref']} {c['text']}"
        if c["kind"] == "ai" or not q or any(n not in text for n in nums):
            continue
        r = len(q & _grams(text)) / len(q)
        if r > best[1]:
            best = (c["id"], r)
    return best


def attach(body: str, cards: list[dict]) -> tuple[str, int]:
    """번호 없는 주장 줄에 자료를 찾아 번호를 붙인다. (글, 붙인 줄 수)

    번호를 빠뜨린 것은 틀린 것이 아니라 덜 적은 것이다. 어느 자료와 겹치는지는 셀 수
    있으니 글 전체를 다시 쓰게 하지 않는다. 붙인 번호가 맞는지는 주장 대조가 다시 본다.
    """
    todo = {x for x in blocks(body) if _is_claim(x) and not evidence.MARK.search(x)}
    out, n = [], 0
    for line in (body or "").splitlines():
        if line in todo:
            cid, r = match(line, cards)
            if r >= ATTACH_MIN:
                t = line.rstrip()
                line = f"{t[:-1].rstrip()} [{cid}] |" if t.endswith("|") else f"{t} [{cid}]"
                n += 1
        out.append(line)
    return "\n".join(out), n
