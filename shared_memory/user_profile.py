"""사용자 호칭. 화면 글과 에이전트에게 주는 지시문에서 사람을 부르는 말.

처음 만든 사람의 PC 에서는 '사장님'이었고, 코드 곳곳의 글이 그 말로 쓰여 있다. 내려받은 사람에게
'사장님'이라 부르는 것은 맞지 않아(12-07 U16) 호칭을 runtime_config.json 의 user_title 로 뺐다.

글은 그대로 '사장님'으로 써 두고 내보낼 때 say() 로 바꾼다. 뒤에 붙은 조사(이/가, 은/는, 을/를,
과/와)는 바뀐 호칭의 받침에 맞춘다. 정하지 않았으면 '사용자'다.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "runtime_config.json"
DEFAULT = "사용자"
MAX_LEN = 12

_PAIR = {"이": ("이", "가"), "가": ("이", "가"), "은": ("은", "는"), "는": ("은", "는"),
         "을": ("을", "를"), "를": ("을", "를"), "과": ("과", "와"), "와": ("과", "와")}
_WORD = re.compile(r"사장님(이|은|을|과)?(?![가-힣])|사장님(?=[가-힣])")


def stored() -> str:
    """사람이 정한 호칭. 정하지 않았으면 ''."""
    try:
        v = json.loads(CONFIG.read_text(encoding="utf-8")).get("user_title")
    except (OSError, ValueError):
        return ""
    return clean(v) if isinstance(v, str) else ""


def title() -> str:
    return stored() or DEFAULT


def clean(v: str) -> str:
    """한 줄, 짧게. 지시문에 들어가므로 줄바꿈·괄호 같은 것은 뺀다."""
    v = re.sub(r"[\r\n\t\[\]{}<>`\"]", " ", str(v or "")).strip()
    return re.sub(r"\s+", " ", v)[:MAX_LEN]


def has_batchim(word: str) -> bool:
    ch = word[-1:] if word else ""
    if "가" <= ch <= "힣":
        return (ord(ch) - 0xAC00) % 28 != 0
    return ch.isdigit() and ch in "013678"      # 영·일·삼·육·칠·팔


def josa(word: str, particle: str) -> str:
    """word 뒤에 붙일 조사. particle 은 짝 중 아무거나('이' 또는 '가')."""
    pair = _PAIR.get(particle)
    if not pair:
        return particle
    return pair[0] if has_batchim(word) else pair[1]


def say(text: str, who: str | None = None) -> str:
    """글 속 '사장님'(과 붙은 조사)을 지금 호칭으로 바꾼다. 호칭이 '사장님'이면 그대로."""
    t = who if who is not None else title()
    if t == "사장님" or "사장님" not in (text or ""):
        return text
    def sub(m: re.Match) -> str:
        p = m.group(1)
        return t + (josa(t, p) if p else "")
    return _WORD.sub(sub, text)
