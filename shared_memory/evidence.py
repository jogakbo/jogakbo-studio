"""근거 카드 — 조회한 자료를 번호 붙은 발췌로 나눈다.

전에는 조회한 글을 통째로 프롬프트에 붙였다. 두 가지가 새었다.

1. 바깥 조회(논문 초록)가 앞자리를 다 차지해 위키가 잘렸다. 실측으로 7,000자 중
   1,000~1,700자만 들어간 산출물이 10개였다. 이제 위키 몫을 절반 보장한다.
2. 글이 어느 자료에서 나왔는지 남지 않았다(27개 중 1개만 위키 경로를 적었다).
   이제 문장 끝에 `[E3]` 을 붙이게 하고, 통과하면 번호를 출처 목록으로 푼다.

카드 하나 = {"id","title","ref","kind","text"}
kind: wiki(우리 위키) · live(방금 조회한 바깥 자료) · ai(이전 AI 산출물 — 단독 근거 불가)
"""
from __future__ import annotations

import re

_KB_HEAD = re.compile(r"(?m)^## (?P<title>.+)\n- 출처: `(?P<ref>[^`]+)`\n(?:- 선택 사유:.*\n)?")
_LIVE_HEAD = re.compile(r"(?m)^#{2,3} (?P<title>.+)$")
_ARXIV = re.compile(r"arXiv:\s?(\d{4}\.\d{4,5})", re.I)
_URL = re.compile(r"https?://[^\s)\]>`'\"|]+")
MARK = re.compile(r"\[\s*(E\d{1,2}(?:\s*[,·;]\s*E\d{1,2})*)\s*\]")
LEGEND = "## 출처"


def _live_cards(block: str) -> list[dict]:
    heads = list(_LIVE_HEAD.finditer(block or ""))
    if not heads:
        t = (block or "").strip()
        return [{"title": "실시간 조회", "ref": "실시간 조회", "kind": "live", "text": t}] if t else []
    out = []
    for i, h in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(block)
        text = block[h.end():end].strip()
        if len(text) < 20:                    # "## arXiv — 최신순 8건" 같은 묶음 제목
            continue
        a, u = _ARXIV.search(text), _URL.search(text)
        ref = f"arXiv:{a.group(1)}" if a else (u.group(0) if u else "실시간 조회")
        out.append({"title": h.group("title").strip(), "ref": ref, "kind": "live", "text": text})
    return out


def _kb_cards(block: str) -> list[dict]:
    heads = list(_KB_HEAD.finditer(block or ""))
    out = []
    for i, h in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(block)
        text = block[h.end():end].strip()
        ref = h.group("ref").replace("\\", "/")
        if text:
            out.append({"title": h.group("title").strip(), "ref": ref, "text": text,
                        "kind": "ai" if ref.startswith(("raw/projects/", "workspace/")) else "wiki"})
    return out


def _fit(cards: list[dict], budget: int) -> list[dict]:
    """관련 높은 순으로 온 카드를 담는다. 첫 카드가 마지막 카드의 두 배쯤 받고,
    짧은 카드가 남긴 몫은 뒤 카드가 쓴다."""
    out, left, n = [], budget, len(cards)
    w = [2 - i / max(1, n - 1) for i in range(n)]
    for i, c in enumerate(cards):
        share = int(left * w[i] / sum(w[i:]))
        room = share - len(c["title"]) - len(c["ref"]) - 30
        if room < 150:
            break
        text = c["text"]
        if len(text) > room:
            cut = text[:room]
            # 문장 중간에서 끊기면 모델이 뒤를 지어낸다. 마지막 문장 끝까지만.
            k = max(cut.rfind("\n"), cut.rfind(". "), cut.rfind("다. "))
            text = cut[:k + 1].rstrip() if k > room // 2 else cut
            text += " …(발췌)"
        out.append({**c, "text": text})
        left -= len(text) + len(c["title"]) + len(c["ref"]) + 30
    return out


def build(live: str, kb: str, budget: int) -> list[dict]:
    lv, all_kb = _live_cards(live), _kb_cards(kb)
    wiki = [c for c in all_kb if c["kind"] == "wiki"] + [c for c in all_kb if c["kind"] == "ai"]
    if lv and wiki:
        kb_fit = _fit(wiki, budget // 2)
        used = sum(len(c["text"]) + len(c["title"]) + len(c["ref"]) + 30 for c in kb_fit)
        lv_fit = _fit(lv, budget - used)
    else:
        kb_fit, lv_fit = _fit(wiki, budget), _fit(lv, budget)
    cards = kb_fit + lv_fit
    for i, c in enumerate(cards, 1):
        c["id"] = f"E{i}"
    return cards


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[A-Za-z0-9.%]{2,}|[가-힣]{2,}", s.lower())}


def passages(text: str, query: str, budget: int = 1600) -> str:
    """긴 글에서 이 문장과 가장 많이 겹치는 문단만. 앞부분만 자르면 정작 근거가 빠진다."""
    paras = [x.strip() for x in re.split(r"\n\s*\n|\n(?=[#*|-])", text) if len(x.strip()) > 20]
    q = _words(query)
    order = sorted(range(len(paras)), key=lambda i: -len(q & _words(paras[i])))
    keep, used = [], 0
    for i in order:
        part = paras[i][:budget - used]
        if len(part) < 40:
            break
        keep.append((i, part))
        used += len(part)
    return "\n…\n".join(x for _, x in sorted(keep)) or text[:budget]


def adopt(body: str, cards: list[dict], pages: list[dict]) -> tuple[str, list[dict]]:
    """에이전트가 읽은 웹 글 가운데 본문이 주소로 가리킨 것을 카드로 만들고, 주소를 번호로 바꾼다."""
    cards = list(cards)
    for p in sorted(pages, key=lambda p: -len(p["ref"])):
        url = p["ref"]
        if url not in body:
            continue
        have = next((c for c in cards if c["ref"] == url), None)
        lines = "\n".join(x for x in body.splitlines() if url in x)
        if have is None:
            have = {"id": f"E{len(cards) + 1}", "title": p["title"], "ref": url, "kind": "live",
                    "text": passages(p["text"], lines)}
            cards.append(have)
        mark = f"[{have['id']}]"
        body = re.sub(r"\[[^\]\n]*\]\(" + re.escape(url) + r"\)|[(<]\s*" + re.escape(url) + r"\s*[)>]|"
                      + re.escape(url) + r"(?![\w/?#=&%-])", mark, body)
    return body, cards


def render(cards: list[dict]) -> str:
    out = []
    for c in cards:
        tag = " · 이전 AI 산출물(이것만으로 주장하지 말 것)" if c["kind"] == "ai" else ""
        out.append(f"### [{c['id']}] {c['title']}\n- 출처: `{c['ref']}`{tag}\n{c['text']}")
    return "\n\n".join(out)


def cited(body: str) -> list[str]:
    seen: list[str] = []
    for m in MARK.finditer(body or ""):
        for i in re.findall(r"E\d+", m.group(1)):
            if i not in seen:
                seen.append(i)
    return seen


def strip(body: str) -> str:
    """다른 산출물에 넘길 때 번호를 뗀다 — 번호는 산출물마다 다른 자료를 가리킨다."""
    body = (body or "").split(f"\n{LEGEND}\n")[0]
    return re.sub(r"[ \t]*" + MARK.pattern, "", body).rstrip()


def with_legend(body: str, cards: list[dict]) -> str:
    """통과한 글에 번호 풀이를 붙인다. 쓰인 카드만."""
    body = (body or "").split(f"\n{LEGEND}\n")[0].rstrip()
    by = {c["id"]: c for c in cards}
    lines = []
    for i in cited(body):
        c = by.get(i)
        if not c:
            continue
        ref = c["ref"]
        if ref.startswith("arXiv:"):
            ref = f"[{ref}](https://arxiv.org/abs/{ref[6:]})"
        elif not ref.startswith("http"):
            ref = f"`{ref}`"
        tail = " — 이전 AI 산출물" if c["kind"] == "ai" else ""
        lines.append(f"- **[{i}]** {c['title']} — {ref}{tail}")
    return f"{body}\n\n{LEGEND}\n\n" + "\n".join(lines) + "\n" if lines else body
