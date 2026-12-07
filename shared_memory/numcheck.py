"""숫자 대조 — 부서 답의 숫자가 모델이 받은 입력에 실제로 있었는가 (11-26).

## 왜 필요한가

연구부에 실험 결과 해석을 맡기면 표에 없는 숫자가 나왔다. 연구 1호 2주차
해석과 제안 초안이 그랬고, 반려했다. "표에 없는 숫자를 만들지 마라" 는 지시도
넣었지만 지시만으로는 막지 못했다.

모델에게 "이 숫자 맞아?" 를 물으면 맞다고 한다. 그래서 기계가 본다.

## 규칙은 하나다

**답에 나온 숫자가 모델이 받은 입력(시스템 프롬프트·지식베이스·실험 결과·
지시문) 어디에도 없으면 표시한다.** 그런 숫자는 둘 중 하나다 — 모델이 계산했거나
지어냈다. 둘을 기계가 가를 수는 없으므로 판정하지 않고 사람(결재자)에게 보인다.

## 오탐을 줄이려고 한 것

- 한 자리 정수(0~9)는 보지 않는다. "3줄", "2주차" 같은 말이 너무 흔하다.
  단 `8/10` 같은 분수, `%`·`배` 가 붙은 수는 한 자리여도 본다.
- 답의 코드 블록·인라인 코드·URL·파일 경로 안의 숫자는 보지 않는다.
- 입력 쪽은 빠짐없이 모은다(코드·경로 포함). 분수 `a/b` 는 백분율도 함께 넣는다.
- 반올림은 받아 준다 — 입력에 1.487 이 있으면 답의 1.49 · 1.5 는 통과.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

_FENCE = re.compile(r"```.*?```", re.S)
_INLINE = re.compile(r"`[^`\n]*`")
_URL = re.compile(r"https?://\S+")
_PATH = re.compile(r"\b(?=[\w./\\-]*[A-Za-z])[\w.-]*[/\\][\w./\\-]+|\b[\w-]+\.(?:md|py|json|jsonl|txt|csv|html|log)\b")
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|(?<![\d.])\d{1,2}-\d{1,2}(?![\d.])"
                   r"|\b\d{1,2}:\d{2}(?::\d{2})?\b"               # 시각 11:38
                   r"|\b\d+(?:\.\d+)?:\d+(?:\.\d+)?[bB]\b")       # 모델 꼬리표 2.5:7b
_FRAC = re.compile(r"(?<![\d.])(\d+)\s*/\s*(\d+)(?!\d|\.\d)")   # 문장 끝 마침표("78/80.")는 받는다
_NUM = re.compile(r"(?<![A-Za-z0-9_.])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(\s*(?:%|배|×|x\b))?")


def _dec(s: str) -> Decimal | None:
    try:
        return Decimal(s.replace(",", ""))
    except InvalidOperation:
        return None


def _norm(d: Decimal) -> str:
    s = format(d.normalize(), "f")
    return s


def _source_fracs(texts: list[str]) -> set[tuple[int, int]]:
    out: set[tuple[int, int]] = set()
    for t in texts:
        for a, b in _FRAC.findall(t or ""):
            out.add((int(a), int(b)))
    return out


def _source_values(texts: list[str]) -> set[Decimal]:
    vals: set[Decimal] = set()
    for t in texts:
        t = t or ""
        for m in _NUM.finditer(t):
            d = _dec(m.group(1) + (m.group(2) or ""))
            if d is not None:
                vals.add(d)
        for a, b in _FRAC.findall(t):
            try:
                a_, b_ = Decimal(a), Decimal(b)
                if b_ > 0:
                    pct = a_ / b_ * 100
                    vals.add(pct.quantize(Decimal("1"), ROUND_HALF_UP))
                    vals.add(pct.quantize(Decimal("0.1"), ROUND_HALF_UP))
                    vals.add((a_ / b_).quantize(Decimal("0.01"), ROUND_HALF_UP))
            except InvalidOperation:
                pass
    return vals


def _strip(text: str) -> str:
    for rx in (_FENCE, _INLINE, _URL, _PATH, _DATE):
        text = rx.sub(" ", text)
    return text


def _found(d: Decimal, decimals: int, src: set[Decimal]) -> bool:
    if d in src:
        return True
    q = Decimal(1).scaleb(-decimals) if decimals else Decimal("1")
    for v in src:
        # 입력 쪽이 더 정밀할 때만 반올림을 받아 준다 (1.487 → 1.49, 1.5)
        if v != v.to_integral_value() or decimals == 0:
            try:
                if v.quantize(q, ROUND_HALF_UP) == d:
                    return True
            except InvalidOperation:
                continue
    return False


def check(answer: str, sources: list[str], limit: int = 12) -> dict:
    """답의 숫자를 입력과 대조한다. 판정하지 않고 '입력에 없던 숫자' 만 돌려준다."""
    src = _source_values(sources)
    body = _strip(answer or "")
    seen: dict[str, str] = {}
    checked = 0

    def consider(token: str, value: Decimal, decimals: int, pos: int, strong: bool):
        nonlocal checked
        if not strong and value == value.to_integral_value() and abs(value) < 10:
            return
        checked += 1
        if _found(value, decimals, src):
            return
        key = token.strip()
        if key not in seen:
            a, b = max(0, pos - 30), min(len(body), pos + len(token) + 30)
            seen[key] = " ".join(body[a:b].split())

    # 분수는 짝으로 본다 — 입력 어딘가에 7 과 10 이 따로 있다고 "7/10" 이
    # 통과하면 안 된다(가장 흔한 날조가 통과 수를 바꾸는 것이다).
    fracs = _source_fracs(sources)
    frac_spans = []
    for m in _FRAC.finditer(body):
        frac_spans.append(m.span())
        checked += 1
        if (int(m.group(1)), int(m.group(2))) in fracs:
            continue
        key = " ".join(m.group(0).split())
        if key not in seen:
            a, b = max(0, m.start() - 30), min(len(body), m.end() + 30)
            seen[key] = " ".join(body[a:b].split())
    for m in _NUM.finditer(body):
        if any(a <= m.start() < b for a, b in frac_spans):
            continue
        raw = m.group(1) + (m.group(2) or "")
        d = _dec(raw)
        if d is None:
            continue
        decimals = len(m.group(2)) - 1 if m.group(2) else 0
        consider(m.group(0), d, decimals, m.start(), bool(m.group(3)) or decimals > 0)

    missing = [{"token": k, "context": v} for k, v in list(seen.items())[:limit]]
    return {"checked": checked, "missing_count": len(seen), "missing": missing}


def warning_md(res: dict) -> str:
    """결과 본문 맨 위에 붙일 경고 한 단락. 없으면 빈 문자열."""
    n = res.get("missing_count", 0)
    if not n:
        return ""
    toks = ", ".join(f"`{m['token']}`" for m in res["missing"][:8])
    more = f" 외 {n - 8}개" if n > 8 else ""
    return (f"> ⚠️ **입력 자료에 없는 숫자 {n}개** — {toks}{more}. "
            "모델이 계산했거나 지어낸 값입니다. 결재·인용 전에 원자료와 대조하세요.\n\n")
