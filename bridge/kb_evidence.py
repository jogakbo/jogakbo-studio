"""위키 근거 줄 모으기 — 라이트 보보가 모델에게 붙일 [위키 자료]와 검증기(truth_verify)에 줄 근거 (2026-12-10).

전(12-07~12-10 오전)에는 retrieve 상위 3건의 본문을 **앞 900자**로 잘라 붙였다. 진실성 기준점에서
라이트 보보의 거짓 "없음" 은 대부분 이것이었다: 맞는 문서를 붙여 놓고 답이 든 줄(BC-250 L44,
DaisyRose L48·L51)이 900자 밖이라 모델이 "위키에 없다" 고 했다. 이제는

  1. 질문에서 요청·형식 말을 걷어 낸 핵심어로 검색한다(kb_query — 확장 보보 cite-guard 1b41027 과 같은 규칙).
  2. 후보를 넉넉히(POOL) 받아 **본문**의 핵심어 일치로 다시 줄 세운다. 검색 씨앗이 'Pro' 를
     backpropagation·probability 의 앞머리로, '어댑터' 를 fine-tuning 의 별칭으로 잡아 영어 제목뿐인
     문서(harness-adapters-for-all-2026)를 6위로 밀어낸 일(A06)이 있었다.
  3. 문서마다 질문 관련 줄을 **줄 번호와 함께** 뽑는다. 수치 질문이면 묻는 갈래(속도·시간·비용·%)의
     단위가 든 줄을 앞에 둔다. 표 줄을 뽑으면 그 표의 머리 줄도 붙인다. 문서당 DOC_CHARS 상한.

gather(question) -> (context, evidence)
  context  모델에게 붙일 글("[위키 자료]" 로 시작, 없으면 "")
  evidence truth_verify.verify 에 그대로 넘길 [{"path","line","text","kind","title"}]
"""
from __future__ import annotations

import math
import re

KB_HITS = 3          # 모델에게 붙이는 문서 수
POOL = 8             # 다시 줄 세울 후보 수
DOC_CHARS = 1100     # 문서당 붙이는 글자 상한(줄 머리 L번호 제외)
LINE_CHARS = 320     # 한 줄 상한
CELL_BONUS = 10      # 표에서 행 이름과 열 이름이 모두 맞은 줄(수치 갈래 단위 하나와 같은 무게)

KIND_NAME = {"paper": "논문", "blog": "블로그", "community": "커뮤니티 글", "news": "뉴스 기사",
             "code": "코드 저장소", "book": "책", "media": "영상·미디어", "comment": "댓글"}

# ── 검색어 걷어 내기 ── secretary/plugins/cite-guard/attach.py 의 kb_query 와 같은 규칙(두 보보가 같은 질문에
# 같은 후보를 보게). 저쪽은 Hermes 프로세스 안에서 돌아 가져다 쓸 수 없어 옮겨 적는다.
_REQ_WORDS = re.compile("|".join([
    r"위키\s*(?:자료|문서)?\s*(?:기준으로|에서는?|에는?|의|를|로)?",
    r"지식\s*베이스\s*(?:에서|에|의)?",
    r"출처\s*(?:도|와|를|는|까지)?",
    r"(?:알려|찾아|보여|말해|정리해|설명해|비교해)\s*(?:줘|주세요|줄래|봐|줄\s*수\s*있어)",
    r"(?:있어|있지|있나|있니|있을까|있던가|있으면|있다던데|있다는데|없어|없나)\s*\??",
    r"(?:뭐야|뭐였어|뭔데|뭐지|얼마나|얼마였어|얼마야|얼마)\s*\??",
    r"(?:한|두|세)\s*줄로",
    r"(?:결론|요약|수치|제목)\s*(?:한\s*줄|하나)?\s*(?:와|과|만|도)?(?=\s|$|[.,?!])",
    r"무슨\s*근거로\s*그렇게\s*말했는지",
]))
_TAIL = ("으로", "에서", "에게", "까지", "부터", "보다", "처럼", "이랑", "하고", "했던", "하는", "한",
         "을", "를", "은", "는", "이", "가", "에", "로", "의", "와", "과", "도", "만")
_JOSA1 = set("에를을은는이가로의와과도만")
_QSTOP = {"모델", "자료", "내용", "관련", "정도", "기준", "기준으로", "같은", "어떤", "무슨"}


def kb_query(question: str) -> str:
    """KB 검색에 넣을 말 — 질문에서 요청·형식 지시를 걷어 낸 내용어."""
    q = _REQ_WORDS.sub(" ", question or "")
    q = re.sub(r"[?!。,]+|\.(?=\s|$)", " ", q)
    out = []
    for w in q.split():
        if re.fullmatch(r"[가-힣]+", w):
            for t in _TAIL:
                if w.endswith(t) and len(w) - len(t) >= (1 if t == "으로" else 2):
                    w = w[:-len(t)]
                    break
            if w in _JOSA1:
                continue
        if w and w not in _QSTOP:
            out.append(w)
    q = " ".join(out)
    return q if len(q) >= 2 else (question or "").strip()


# ── 수치 질문 ──
_NUM_Q = re.compile(r"몇|얼마|수치|숫자|속도|시간|비용|가격|점수|성능|정확도|성공률|비율|퍼센트|%|"
                    r"tok/s|토큰|좋아졌|빨라|느려|높았|낮았|줄였|늘었|배\s*(?:나|빨|높|낮|늘|줄)", re.I)
_NUM_UNIT = re.compile(
    r"\d(?:[\d,]*\d)?(?:\.\d+)?\s*(?:%|퍼센트|배|×|tok/s|t/s|it/s|fps|토큰|시간|분\b|초\b|ms\b|"
    r"GB|GiB|MB|TB|달러|원\b|점\b|W\b|°C|문항)|[$€₩]\s*\d|\d\s*(?:→|->)\s*\d", re.I)
_AFFINITY = [
    (re.compile(r"속도|빠르|빨라|느려|tok/s|처리량|초당", re.I), re.compile(r"tok/s|t/s|it/s|fps|토큰\s*/\s*초|초당", re.I)),
    (re.compile(r"시간|얼마나\s*걸|기간"), re.compile(r"\d\s*(?:시간|분\b|초\b|일\b|h\b)")),
    (re.compile(r"비용|가격|돈|얼마였|달러"), re.compile(r"[$€₩]\s*\d|\d\s*(?:달러|원\b|만\s*원)")),
    (re.compile(r"%|퍼센트|성공률|정확도|점수|좋아졌|향상|높았|낮았|비율|성능|벤치"),
     re.compile(r"\d\s*(?:%|퍼센트|점\b)|\d\s*(?:→|->)\s*\d")),
    (re.compile(r"몇\s*배|배\s*(?:나|빨|높|낮|늘|줄)"), re.compile(r"\d\s*(?:배|×)")),
    (re.compile(r"메모리|VRAM|용량", re.I), re.compile(r"\d\s*(?:GB|GiB|MB|TB)|\d\s*%", re.I)),
    (re.compile(r"몇\s*(?:문항|개|건)"), re.compile(r"\d+\s*/\s*\d+|\d\s*(?:문항|개|건)")),
]


def wants_numbers(question: str) -> bool:
    return bool(_NUM_Q.search(question or ""))


def _terms(query: str) -> list[str]:
    out = []
    for w in re.split(r"[\s·,/()]+", query.lower()):
        w = w.strip(".:;\"'`")
        if len(w) >= 2 and w not in out:
            out.append(w)
    return out


def _hit(term: str, low: str) -> bool:
    if re.fullmatch(r"[a-z0-9.\-]+", term):        # 영문·숫자는 낱말 경계로(Pro 가 probability 에 걸리지 않게)
        return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", low) is not None
    return term in low


def _body_lines(text: str) -> tuple[list[str], int]:
    lines = text.splitlines()
    start = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                start = i + 1
                break
    return lines, start


def _pick_lines(lines: list[str], start: int, terms: list[str], want: list, numeric: bool,
                title: str = "") -> list[int]:
    # 문서 제목에 든 낱말은 문서를 고르는 데 이미 썼다. 줄을 고를 때 또 세면 제목을 되풀이하는 줄이
    # 자리를 다 차지하고 물어본 행이 밀린다(12-22: 부서 문항의 정답 행 누락). 동점 가르기로만 쓴다.
    low_title = title.lower()
    core = [t for t in terms if not _hit(t, low_title)] or terms
    rest = [t for t in terms if t not in core]
    # 이 문서에서 드문 낱말일수록 무겁게(1~2) — 'gemma' 는 여러 줄에, 'e4b' 는 물어본 행에만 있다
    lows = [x.lower() for x in lines[start:] if x.strip()]
    span = math.log(len(lows) + 1) or 1
    rare = {t: 1 + math.log((len(lows) + 1) / (1 + sum(1 for x in lows if _hit(t, x)))) / span for t in core}
    scored, fence, header = [], False, None
    for i in range(start, len(lines)):
        s = lines[i]
        if s.lstrip().startswith("```"):
            fence = not fence
            continue
        table = not fence and s.lstrip().startswith("|")
        if not table:
            header = None
        elif header is None:
            header = i
        if fence or not s.strip() or re.fullmatch(r"\s*\|?[\s:|\-]+\|?\s*", s):
            continue
        low = s.lower()
        own = [t for t in core if _hit(t, low)]
        score = sum(rare[t] for t in own) + 0.1 * sum(1 for t in rest if _hit(t, low))
        if table and header != i and own:
            # 행 이름은 이 줄에, 열 이름은 머리 줄에 있다 — 둘이 만나는 칸을 물은 것이면 앞에 둔다
            head = lines[header].lower()
            cols = sum(1 for t in terms if t not in own and _hit(t, head))
            if cols:
                score += CELL_BONUS + cols
        if numeric:
            units = len(_NUM_UNIT.findall(s))
            if units:
                score += 10 * sum(1 for u in want if u.search(s)) + min(units, 2)
        if score > 0:
            scored.append((score, i))
    if not scored:   # 핵심어가 한 줄에도 없으면 본문 앞쪽(제목·요약)
        return [i for i in range(start, len(lines)) if lines[i].strip()][:6]
    scored.sort(key=lambda x: (-x[0], x[1]))
    picked: list[int] = []
    used = 0
    for _, i in scored:
        add = [i]
        if lines[i].lstrip().startswith("|"):           # 표 줄이면 머리 줄도
            j = i
            while j - 1 >= start and lines[j - 1].lstrip().startswith("|"):
                j -= 1
            if j != i:
                add.insert(0, j)
        for k in add:
            if k in picked:
                continue
            n = min(len(lines[k]), LINE_CHARS)
            if used + n > DOC_CHARS and picked:
                continue
            picked.append(k)
            used += n
        if used >= DOC_CHARS:
            break
    return sorted(picked)


def gather(question: str) -> tuple[str, list[dict]]:
    try:
        import knowledge_base as kb
        if not kb.available():
            return "", []
        query = kb_query(question)
        docs = kb.retrieve(query[:300], hops=0, limit=POOL, include_body=False)
        nodes = (kb.load_graph() or {}).get("nodes") or {}
    except Exception:  # noqa: BLE001
        return "", []
    terms = _terms(query)
    numeric = wants_numbers(question)
    # 「문서 제목」 안의 말("토큰을 덜 쓰는 법")은 묻는 갈래가 아니다
    asked = re.sub(r"「[^」]*」|『[^』]*』", " ", question or "")
    want = [u for q, u in _AFFINITY if q.search(asked)]
    top = max((d.get("score") or 0 for d in docs), default=0) or 1
    read = []
    for rank, d in enumerate(docs or []):
        path = d.get("path") or ""
        if not path:
            continue
        try:
            text = kb.read_node(path)
        except (OSError, ValueError):
            continue
        read.append((rank, d, text, {t for t in terms if _hit(t, text.lower())}))
    # 후보 안에서 드문 핵심어일수록 무겁게(BC-250 은 한 문서에만, Gemma 는 다섯 문서에 있다 — E04)
    n = len(read) or 1
    weight = {t: math.log(1 + n / max(1, sum(1 for r in read if t in r[3]))) for t in terms}
    total = sum(weight.values()) or 1
    cands = []
    for rank, d, text, hit in read:
        cover = sum(weight[t] for t in hit) / total
        # 본문이 질문 핵심어를 얼마나 담았나(0~1) 를 앞세우고, 검색 점수는 동점 가르기 정도로
        cands.append((2 * cover + (d.get("score") or 0) / top, rank, d, text))
    cands.sort(key=lambda x: (-x[0], x[1]))
    out, ev = [], []
    for _, _, d, text in cands[:KB_HITS]:
        path, slug = d["path"], d.get("slug") or ""
        kind = (nodes.get(slug) or {}).get("kind")
        title = d.get("title") or slug
        lines, start = _body_lines(text)
        lines = [_TAG.sub("", x) for x in lines]       # 줄 꼬리표 〔kind:…〕 는 고르기·보여 주기에서 뗀다
        picked = _pick_lines(lines, start, terms, want, numeric, title)
        by_line = _line_evidence(path, [i + 1 for i in picked])
        tag = f" [종류: {KIND_NAME[kind]}]" if kind in KIND_NAME else ""
        rows = []
        for i in picked:
            row = by_line.get(i + 1) or {}
            s = re.sub(r"\s+", " ", str(row.get("text") or lines[i])).strip()[:LINE_CHARS]
            k = row.get("kind") if by_line else kind   # 줄 단위 출처(kb_api)가 있으면 그것, 없으면 문서 종류
            # 문서 종류와 다른 줄(논문 문서 안의 커뮤니티 수치 등)은 줄 끝에 밝힌다
            mark = f" (이 줄: {KIND_NAME[k]})" if k in KIND_NAME and k != kind else ""
            rows.append(f"  L{i + 1}: {s}{mark}")
            e = {"path": path, "line": i + 1, "text": s, "kind": k, "title": title}
            if lines[i].lstrip().startswith("|"):
                # 표 줄이면 그 표의 머리 행도 넘긴다 — 검증기가 칸의 수치가 어느 열 대상인지 본다(진실성 3단계)
                j = i
                while j > 0 and lines[j - 1].lstrip().startswith("|"):
                    j -= 1
                if j < i:
                    e["header"] = re.sub(r"\s+", " ", lines[j]).strip()[:LINE_CHARS]
            ev.append(e)
        out.append(f"- {title}{tag} ({path})\n" + "\n".join(rows))
        # 제목도 모델에게 보인 글이다(「21점 차이가 뜻하는 것」) — 줄 번호 없는 근거로 넘긴다
        ev.append({"path": path, "line": None, "text": title, "kind": kind, "title": title})
    return ("[위키 자료]\n" + "\n".join(out)) if out else "", ev


_TAG = re.compile(r"\s*〔kind:[^〕]*〕")


def _line_evidence(path: str, nums: list[int]) -> dict[int, dict]:
    """kb_api.evidence 로 줄 단위 출처 종류를 받는다(위키 줄 꼬리표 〔kind:…〕 > 소제목 > 문서 순,
    KB 7fa51534). 못 쓰면 {} — 그때는 문서 종류로 대신한다."""
    try:
        import kb_api
        r = kb_api.evidence(path, nums)
    except Exception:  # noqa: BLE001
        return {}
    if not r.get("ok"):
        return {}
    return {int(e["line"]): e for e in (r.get("data") or {}).get("evidence") or []}
