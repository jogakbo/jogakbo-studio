"""글 속의 계산식을 기계가 다시 계산한다.   check(text) -> [{"expr", "said", "right"}]

'150만 원 × 12개월 = 1,800만 원'처럼 = 이 있는 식만 본다. 말로 풀어 쓴 계산('12개월이면 1,800만 원')은
식이 아니어서 보지 않는다 — 보지 못한 것은 '맞음'이 아니라 '미확인'이다.
틀렸다고 하는 것은 다시 계산한 값과 적힌 값이 반올림으로 설명되지 않을 만큼 다를 때뿐이다(헛경보를 피한다).
로컬 모델이 계산을 자주 틀리거나 건너뛰었다(12-07 비교: 숫자 6개 중 0~3개만 맞음).
"""
from __future__ import annotations

import ast
import operator
import re

_SCALE = {"천": 1e3, "만": 1e4, "억": 1e8, "조": 1e12}
_UNIT = r"(?:\s?(?:원|개월|달|년|주|일|시간|분|초|회|번|개|명|대|평|km|kg|g|배|권|잔|건|min|h))?"
_G = r"\d[\d,]*(?:\.\d+)?"
_K = rf"{_G}(?:\s?천)?"
# 한국어 큰 수: '189만', '7만 8750', '1억 2천만'. 만·억·조 뒤에만 다음 묶음이 붙는다('24 36' 은 한 수가 아니다).
# 12-07 실측: '7만 8750원'을 '7만'으로 읽어 맞는 계산(189만 ÷ 24)을 틀렸다고 했다.
_KR = rf"(?:{_K}\s?[만억조]\s?)*{_K}(?:\s?[만억조])?"
_NUM = rf"{_KR}(?:\s?%)?"
_TERM = rf"\(?\s*{_NUM}{_UNIT}\s*\)?"
_OP = r"\s*[+\-−×xX*/÷]\s*"
_PAT = re.compile(
    rf"(?<![\d.,\w])(?P<expr>{_TERM}(?:{_OP}{_TERM})+)\s*[=＝]\s*\**\s*(?P<about>약\s*|≈\s*|~\s*|대략\s*)?(?P<res>{_NUM})")
# '값(식)' 꼴: '7만 8750원(189만 원 ÷ 24)'. 12-07 로컬 모델이 = 대신 이렇게 많이 썼다
_PAT2 = re.compile(
    rf"(?<![\d.,\w])(?P<about>약\s*|대략\s*|≈\s*)?(?P<res>{_NUM}){_UNIT}\s*\(\s*(?P<expr>{_TERM}(?:{_OP}{_TERM})+)\s*\)")
_ONE = re.compile(rf"(?P<n>{_KR})(?:\s?(?P<p>%))?{_UNIT}")
_TIME = re.compile(r"(?<=[\d\s])(시간|분|초|h|min|년|개월|달|주|일)")
_PART = re.compile(rf"(?P<d>{_G})(?P<k>\s?천)?(?:\s?(?P<b>[만억조]))?")
_SPACES = re.compile(r"[\u00a0\u2007\u2009\u202f]")     # 좁은 빈칸 등(모델이 숫자와 단위 사이에 쓴다)
_GROUP = re.compile(r"(?<=\d) (?=\d{3}(?![\d.,]))")
_CUT_BEFORE = re.compile(r"(?:[+\-−×xX*/÷(]|\d\s*[A-Za-z가-힣]{0,3})\s*$")
_CUT_AFTER = re.compile(rf"{_UNIT}\s*\**\s*[+×xX*/÷]\s*\d")
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def _parts(n: str) -> list[tuple[str, float]]:
    """'1억 2천만' → [('1', 1e8), ('2', 1e7)]: 묶음마다 (적힌 숫자, 곱할 크기)."""
    out = []
    for p in _PART.finditer(n):
        out.append((p["d"].replace(",", ""), (1e3 if p["k"] else 1.0) * (_SCALE[p["b"]] if p["b"] else 1.0)))
    return out


def _value(m: re.Match) -> float:
    v = sum(float(d) * k for d, k in _parts(m["n"]))
    if m["p"]:
        v /= 100
    return v


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_eval(node.operand)
    raise ValueError("식이 아님")


def _compute(expr: str) -> float | None:
    """'150만 원 × 12개월' → 18000000.0. 못 읽으면 None."""
    out, pos, pct, plus = [], 0, False, False
    for m in _ONE.finditer(expr):
        gap = expr[pos:m.start()]
        ops = re.sub(r"\s", "", gap)
        if ops and not re.fullmatch(r"[()+\-−×xX*/÷]+", ops):
            return None
        out.append(ops.replace("−", "-").replace("×", "*").replace("x", "*").replace("X", "*").replace("÷", "/"))
        out.append(repr(_value(m)))
        pct |= bool(m["p"])
        plus |= any(c in ops for c in "+-−")
        pos = m.end()
    tail = re.sub(r"\s", "", expr[pos:])
    if tail and not re.fullmatch(r"\)+", tail):
        return None
    if pct and plus:          # '100 + 10%' 는 사람마다 뜻이 달라(110? 100.1?) 판정하지 않는다
        return None
    try:
        return _eval(ast.parse("".join(out) + tail, mode="eval"))
    except (SyntaxError, ValueError, ZeroDivisionError):
        return None


def _tolerance(res: str, about: bool, right: float) -> float:
    """반올림으로 설명되는 차이. 마지막 자릿수의 절반은 늘 봐준다.
    끝이 0 인 정수('440,000')는 그 0 자리까지 반올림했을 수 있어 더 봐주되, 계산값의 0.5%(약·≈ 이면 2%)를 넘기지 않는다.
    12-07 실측: 0.5% 를 늘 봐주니 '37만 × 216 = 7,968만'(실제 7,992만)을 넘어갔다 — 끝자리까지 적은 수는 반올림이 아니다."""
    m = _ONE.match(res)
    n, scale = _parts(m["n"])[-1]                     # 끝 묶음의 자릿수가 반올림 단위다('7만 8750' → 1원)
    unit = 10.0 ** -len(n.split(".")[1]) if "." in n else 1.0
    zeros = 0 if "." in n else len(n) - len(n.rstrip("0"))
    unit *= scale / (100 if m["p"] else 1)
    half = 5 if about else 0.5
    return max(unit * half, min(unit * 10 ** zeros * half, abs(right) * (0.02 if about else 0.005)))


def _fmt(v: float, res: str) -> str:
    """적힌 답과 같은 단위로 쓴다: '1,800만' 이었으면 '1,440만', '25%' 였으면 '20%'."""
    m = _ONE.match(res)
    suf = ""
    big = re.search(r"([만억조])\s*$", m["n"])
    if len(_parts(m["n"])) == 1 and big and "천" not in m["n"]:   # '1,800만' 꼴이면 같은 꼴로, 섞인 꼴은 그냥 수로
        v /= _SCALE[big[1]]; suf += big[1]
    if m["p"]:
        v *= 100; suf += "%"
    s = f"{round(v):,}" if abs(v - round(v)) < 1e-6 else f"{v:,.2f}".rstrip("0").rstrip(".")
    return s + suf


def check(text: str) -> list[dict]:
    """틀린 계산만 돌려준다. expr=적힌 식, said=적힌 답, right=다시 계산한 값."""
    return scan(text)[1]


def scan(text: str) -> tuple[int, list[dict]]:
    """(다시 계산해 본 식의 수, 틀린 것). 비교 표가 '식 n개 중 틀림 k개'를 보인다."""
    found, n = [], 0
    text = _SPACES.sub(" ", text or "")
    text = _GROUP.sub("", text)                       # '650 000 원' → '650000 원' (빈칸으로 자릿수를 나눈 숫자)
    for m in [*_PAT.finditer(text), *_PAT2.finditer(text)]:
        # 식의 앞이나 뒤가 잘렸으면(앞에 '0.5 h ×' 처럼 못 읽은 항, 뒤에 '× 2' 가 이어짐) 판정하지 않는다.
        # 12-07 실측: '0.5 h × 22 일 × 12 개월 = 132 h' 를 중간부터 읽어 맞는 계산을 틀렸다고 했다.
        if _CUT_BEFORE.search(text[:m.start()]) or (m.re is _PAT and _CUT_AFTER.match(text[m.end():])):
            continue
        expr = m["expr"].strip()
        # 단위를 바꾸는 식('30분 × 4 = 2시간', '18개월 = 1.5년')은 환산이 필요해 판정하지 않는다
        unit = re.match(r"\s?(시간|분|초|h|min|년|개월|달|주|일)", text[m.end("res"):])
        if unit and (units := set(_TIME.findall(expr))) and unit[1] not in units:
            continue                                  # 답의 단위가 식에 없으면 환산이다('2시간 × 22일 = 44시간'은 본다)
        if expr.count("(") != expr.count(")"):
            expr = expr.strip("()").strip()
        right = _compute(expr)
        if right is None:
            continue
        n += 1
        said = _value(_ONE.match(m["res"]))
        about = bool(m["about"])
        if abs(right - said) > _tolerance(m["res"], about, right):
            found.append({"expr": expr, "said": m["res"].strip(), "right": _fmt(right, m["res"])})
    return n, found


def note(found: list[dict]) -> str:
    """다른 참가자에게 보일 한 줄."""
    return "; ".join(f"'{f['expr']} = {f['said']}' 은 다시 계산하면 {f['right']}" for f in found)
