"""위키 관문 — 위키에 들어가는 문서를 원문 사본과 기계로 대조한다(12-16 사장님 승인 「위키 관문」 1·2단계).

위키에 쓰는 곳이 다섯(피클 일일·보보 자동 분류·kb_link·수집 스크립트·사람)인데 확인은 사후 전수 읽기였다.
이 모듈은 문서 한 편을 받아 ①원문 사본 ②근거 줄(수치·영문 이름·한글 내용어·계획 단정) ③frontmatter 필수 항목
④related 허브 단독 ⑤arXiv 번호·제목 중복을 본다. 모델을 부르지 않는다.

    import kb_gate
    r = kb_gate.check(doc_md, raw_text, kb=Path("지식베이스 폴더"), path="references/x.md")
    r["ok"], r["flags"]      # [{line, text, why}]

명령줄(브랜치의 새/바뀐 문서마다):
    py -3.11 kb_gate.py --kb D:\\jogakbo\\knowledge-base --branch origin/kb/2026-12-16-pickle [--json]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
for _p in (ROOT, ROOT / "bridge", ROOT / "shared_memory"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

COMMON_LATIN = ("AI API GPU CPU CLI LLM PC OS URL JSON HTML PDF GitHub YouTube Python Docker Linux macOS "
                "Windows MIT Apache README SDK")
WIKILINK = re.compile(r"\[\[[^\]]*\]\]")
# 수식 안의 기호(theta·mathbb·s_t)는 이름이 아니다(12-19 표본 26편). '$5 … $10' 같은 돈은 수식으로 보지 않는다:
# 숫자로 시작하지 않고 \\ _ ^ { = 중 하나가 있거나 글자 하나뿐인 것만. 수치 대조는 수식도 그대로 본다.
MATH = re.compile(r"\$\$.+?\$\$|\\\(.+?\\\)|\\\[.+?\\\]|\$(?![\s\d])(?:[A-Za-z]|[^$\n]*[\\_^{=][^$\n]*)\$")


def kb_root() -> Path:
    return KB_ROOT or Path(".")


KB_ROOT: Path | None = None


# ── 6. 기계 대조 ─────────────────────────────────────────────────────
NAME = re.compile(r"(?<![A-Za-z0-9])[A-Za-z][A-Za-z0-9.+#_\-]*[A-Za-z0-9+#]")
NAME_KO = re.compile(r"(?<![A-Za-z0-9])[A-Z][A-Za-z0-9.\-]*((?:\s[가-힣]{2,}){1,2})")
PARTICLE = r"(?:은|는|이|가|을|를|의|에|에서|와|과|로|으로|도|만|이다|이며|으로서)$"
KO_COMMON = {"데스크톱", "개인정보", "게이트", "요금제", "토크나이저", "사전학습", "참고거리", "대신", "기반", "통해", "사용", "위한", "대한", "관련", "같은", "등", "및", "또는", "그리고", "버전",
             "모델", "방식", "기능", "지원", "환경", "설치", "실행", "형식", "파일", "라이브러리", "저장소",
             "프로젝트", "도구", "서버", "코드", "데이터", "결과", "이상", "이하", "정도", "연동", "호환", "역할",
             "항목", "메뉴", "설정", "화면", "기기"}
# 영문 이름 뒤에 붙어도 이름의 일부가 아닌 흔한 명사("LAB 채널", "GPT 모델", "OPCT 영상")
KO_GENERIC = {"채널", "영상", "동영상", "쇼츠", "게시물", "게시글", "글", "페이지", "문서", "사이트", "홈페이지",
              "블로그", "논문", "회사", "기업", "팀", "계정", "서비스", "제품", "앱", "플랫폼", "커뮤니티", "시리즈",
              "강의", "튜토리얼", "발표", "뉴스", "기사", "저자", "개발자", "사용자", "연구", "소개", "리뷰", "후기",
              "공식", "버전", "업데이트", "출시", "공개", "예제", "데모", "논의", "방법", "사례"}
KO_VERB_END = re.compile(r"(?:다|고|며|서|게|하는|되는|있는|없는|하던|된|한|할|하여|해서|하면|했던|처럼|보다|"
                         r"다고|라고|는지|였는지|었는지|어야|아야|해야|해진|어진|했다고|된다고|ㄴ지)$")


# ── 한글 대조(12-15, connect-tycoon 실측: '프리텐다드'·'경영 성과를 보장하지 않는' 이 수치·영문 대조를 통과) ──
# 협업 표기: 원문의 'A × B' 는 둘이 함께 만든 근거로 본다
COLLAB = {"협업", "공동", "합작", "제휴", "파트너", "파트너십", "공동개발", "함께", "협력"}
COLLAB_RE = re.compile(r"[×✕]|\s[xX]\s")
KO_ENDING = re.compile(r"(?:으로서|으로써|에서는|에서도|에게서|이라는|라는|이다|이며|이고|하며|하고|하는|하여|해서|하면|"
                       r"했다|한다|된다|되는|되어|적인|적으로|들의|들은|들이|들을|으로|에서|에게|까지|부터|처럼|보다|"
                       r"과의|와의|은|는|이|가|을|를|의|에|와|과|로|도|만|들|한|된|할|적)$")
KO_PLAIN = KO_COMMON | KO_GENERIC | COLLAB | {
    "기반", "제공", "구성", "포함", "이용", "가능", "필요", "통한", "위해", "대해", "관한", "여러", "다양", "주요", "핵심",
    "내용", "설명", "정보", "목적", "용도", "대상", "경우", "부분", "전체", "각각", "직접", "자동", "수동", "간단", "쉽게",
    "빠르게", "새로운", "기존", "현재", "최신", "실제", "일반", "기본", "추가", "변경", "관리", "작업", "처리", "생성", "작성",
    "시작", "종료", "확인", "선택", "입력", "출력", "저장", "실행", "동작", "구현", "개발", "운영", "사용자", "사람", "시간",
    "사용할", "사용하는", "있다", "없다", "있는", "없는", "합니다", "입니다", "됩니다", "있습니다", "없습니다", "이러한",
    "그러나", "하지만", "따라서", "또한", "그리고", "스스로", "스스", "오픈소스", "소프트웨어", "프로그램", "시스템", "모듈", "인터페이스",
    "라이선스", "저장소", "언어", "설명", "주소", "링크", "문서", "버전", "프로젝트", "에이전트", "운영체제", "모델",
    "데이터", "서버", "클라이언트", "브라우저", "플랫폼", "서비스", "도구", "기능", "방식", "학습", "인공지능", "사용"}
# 요약에 쓰지 않는 메타(GitHub 별·포크·라이선스·날짜) — 핵심 내용의 GitHub 정보 줄에 있다
META_LINE = re.compile(r"별[은이]?\s*:?\s*\d|포크[는가]?\s*:?\s*\d|\d+\s*개의?\s*(?:별|포크|스타)|스타\s*\d|라이선스|마지막 커밋|"
                       r"만든 날|주 언어|stars?\b|forks?\b", re.I)
# 이름 뒤에 와도 이름의 일부가 아닌 동작 명사('Hugging Face 공유', 'GitHub 배포')
KO_ACTION = {"공유", "연구", "배포", "업로드", "다운로드", "분석", "연동", "학습", "실행", "설치", "검색", "변환",
             "공개", "저장", "호출", "평가", "실험", "적용", "활용", "통합", "기여", "참여", "운영", "제작"}
# 단정·부정 구: 원문에 같은 말이 없으면 근거 없는 단정이다
ASSERT_WORDS = ("보장", "유일", "최초", "최고", "최대", "최소", "반드시", "절대", "전혀", "완벽", "무조건", "공식")
NEG_RE = re.compile(r"([가-힣]{2,})(?:하|되)?지\s*(?:않|못)")


# 서술 꼬리(존댓말·연결형): '게임입니다'→게임, '개발했습니다'→개발, '배포되며'→배포, '돕습니다'→(버림)
KO_PRED = re.compile(r"(?:이었습니다|였습니다|하였습니다|되었습니다|했습니다|됐습니다|입니다|합니다|됩니다|습니다|"
                     r"있으며|있습니다|하였다|되었다|이었다|였다|했으며|되었으며|어졌으며|졌으며|어졌다|졌다|됐으며|됐다|됐|시킨다|시킨|시키는|시켜|"
                     r"으며|하며|되며|하고|되고|해요|이에요|예요|이다|다)$")


def _ko_stem(w: str) -> str:
    w2 = KO_PRED.sub("", w)
    if w2 != w:
        if len(w2) < 2:
            return ""            # 서술어뿐(돕습니다·중입니다) — 내용어가 아니다
        w = w2
    for _ in range(2):
        w2 = KO_ENDING.sub("", w)
        if w2 == w or len(w2) < 2:
            break
        w = w2
    return w


def _in_source(w: str, evidence: str) -> bool:
    return w in evidence or (len(w) >= 3 and w[:-1] in evidence)


def _nojong(t: str) -> str:
    """한글 음절의 받침을 뗀다 — '만들'·'만든' 을 같은 어간으로 본다."""
    return "".join(chr(0xAC00 + (ord(c) - 0xAC00) // 28 * 28) if 0xAC00 <= ord(c) <= 0xD7A3 else c for c in t)


def _ko_near(w: str, ctx: str, ctx_nj: str | None = None) -> bool:
    """어간 비교(12-15): 낱말 그대로, 또는 앞부분(2자 이상, 긴 낱말은 끝 2자까지만 뗀다)이 받침을 떼고
    원문에 있으면 있음. '학습시킨다'↔'학습합니다', '만들어졌으며'↔'만든 날'."""
    if _in_source(w, ctx):
        return True
    nj = ctx_nj if ctx_nj is not None else _nojong(ctx)
    for n in range(len(w), max(2, len(w) - 2) - 1, -1):
        if _nojong(w[:n]) in nj:
            return True
    return False


# 숫자에 붙은 한글(13개의·28명·86점)은 단위다 — 낱말로 보지 않는다
KO_WORD = re.compile(r"(?<![0-9])[가-힣]+")


def ko_claims(ln: str, evidence: str) -> list[str]:
    """한글 내용어·단정 구 가운데 원문에 근거가 없는 것. 원문이 한국어일 때만 부른다.
    - 3자 이상 내용어(조사·어미 뗀 것, 흔한 말 제외)가 원문에 없으면: 4자 이상이면 그 말 하나로도 ⚠
      (음차처럼 뭉개진 말 '프리텐다드'), 3자짜리는 문장 내용어의 40% 이상이 없을 때만 ⚠(바꿔 말하기 오탐을 줄인다).
    - '보장·유일·최초…' 같은 단정어, 'X하지 않는' 의 X 는 원문에 같은 말이 있어야 한다."""
    words = [_ko_stem(w) for w in KO_WORD.findall(ln)]
    content = [w for w in words if len(w) >= 2 and w not in KO_PLAIN]
    ev_nj = _nojong(evidence)
    missing = [w for w in content if len(w) >= 3 and not _ko_near(w, evidence, ev_nj)]
    out = [w for w in missing if len(w) >= 4]
    if len(content) >= 3 and len(missing) / len(content) >= 0.4:
        out += [w for w in missing if len(w) == 3]
    # 문맥에서 떼어 온 드문 말: 원문에 한두 번만 나오는 4자 이상 말이면, 그 말이 나온 원문 줄(앞뒤 한 줄)에
    # 이 문장의 다른 내용어가 하나라도 있어야 한다. 12-15 '프리텐다드 산업별 시뮬레이터' — 원문에서 프리텐다드는
    # 글꼴 이름(라이선스 줄)이었다. 낱말은 있어도 다른 자리 말을 이어 붙인 문장이다.
    src_lines = evidence.splitlines()
    others = set(content)
    for w in dict.fromkeys(content):
        if len(w) < 4 or w in out or not (1 <= evidence.count(w) <= 2):
            continue
        if ev_nj.count(_nojong(w[:max(2, len(w) - 2)])) >= 3:
            continue          # 어간이 원문 곳곳에 나온다('학습시킨'↔'학습') — 드문 말이 아니다
        near = []
        for i, sl in enumerate(src_lines):
            if w in sl:
                near.append(" ".join(src_lines[max(0, i - 1):i + 2]))
        rest = [o for o in others if o != w and len(o) >= 2] + [n.lower() for n in NAME.findall(ln) if len(n) >= 3]
        if rest and near and not any(o in ctx.lower() for ctx in near for o in rest):
            out.append(f"{w}(원문에서는 다른 문맥)")
    for a in ASSERT_WORDS:
        if a in ln and a not in evidence:
            out.append(a)
    for m in NEG_RE.finditer(ln):
        stem = _ko_stem(m.group(1))
        if stem not in KO_PLAIN and not _ko_near(stem, evidence, ev_nj):
            out.append(f"{stem}…않음")
    return list(dict.fromkeys(out))


def _collab_ok(base: str, head: str, evidence: str) -> bool:
    """'A 협업' — 원문에 'A × B'(또는 'B × A')가 있으면 근거로 본다."""
    if base not in COLLAB or not COLLAB_RE.search(evidence):
        return False
    h = re.escape(head.split()[-1]) if head.split() else ""
    return bool(h) and re.search(rf"{h}.{{0,60}}(?:[×✕]|\s[xX]\s)|(?:[×✕]|\s[xX]\s).{{0,60}}{h}",
                                 evidence, re.I) is not None


CAP_SAID = re.compile(r"제공|지원|가능|기능|할 수 있|쓸 수 있")
CAP_SRC = re.compile(r"제공|지원|가능|기능|할 수|수 있|쓸 수|합니다|한다|된다|됩니다|씁니다|돌아|만듭|만든|"
                     r"provide|support|can |allow|enable", re.I)
FUTURE_SRC = re.compile(r"다음으로|다음 계획|예정|계획|할 수 있도록|목표|로드맵|준비 중|추가할|하나씩|TODO|"
                        r"coming soon|planned|roadmap|future work", re.I)
FUTURE_SAID = re.compile(r"계획|예정|목표|다음|앞으로|할 것|추진|로드맵|준비")


WINDOW = 2      # 근거 줄 앞뒤로 볼 줄 수


def cite_check(text: str, cited, src_lines: list[str], korean: bool = True, words_check: bool = True) -> list[str]:
    """모델이 댄 근거 줄과 문장을 맞춘다. ⓐ 줄이 있는가 ⓑ 문장의 내용어 대부분이 그 줄(앞뒤 한 줄)에 있는가
    ⓒ '제공·지원·가능' 이라 했는데 그 줄에 그런 말이 없는가, 원문 줄은 계획·예정인데 문장이 단정하는가."""
    nums = []
    for x in cited if isinstance(cited, list) else []:
        try:
            nums.append(int(str(x).strip().lstrip("Ll")))
        except ValueError:
            continue
    if not nums:
        return ["근거 줄 없음"]
    bad = [n for n in nums if not 1 <= n <= len(src_lines)]
    good = [n for n in nums if 1 <= n <= len(src_lines)]
    if not good:
        return [f"없는 줄 L{', L'.join(map(str, bad))}"]
    near, heads = [], []
    for n in good:
        near += src_lines[max(0, n - 1 - WINDOW):n + WINDOW]
        for j in range(n - 1, -1, -1):          # 그 줄이 든 절의 제목('## 다음 계획')
            if src_lines[j].lstrip().startswith("#"):
                heads.append(src_lines[j])
                break
    ctx = "\n".join(near)
    low = ctx.lower()
    out = []
    # 한글 낱말은 원문이 한국어일 때만 본다 — 영어 원문이면 한글은 모델의 번역어다
    words = [w for w in (_ko_stem(x) for x in KO_WORD.findall(text))
             if korean and len(w) >= 2 and w not in KO_PLAIN]
    words += [n for n in NAME.findall(text) if len(n) >= 3 and n.lower() not in COMMON_LATIN.lower().split()]
    missing = [w for w in dict.fromkeys(words)
               if not (w.lower() in low if re.match(r"[A-Za-z]", w) else _ko_near(w, ctx))]
    if words_check and words and len(missing) / len(set(words)) > 0.4:
        out.append(f"L{', L'.join(map(str, good))} 에 없음: {', '.join(missing[:4])}")
    if korean and CAP_SAID.search(text) and not CAP_SRC.search(ctx):   # 영어 원문이면 한국어 술어 대조는 못 한다
        out.append(f"L{good[0]} 에 '{CAP_SAID.search(text).group(0)}' 근거 없음")
    if FUTURE_SRC.search(ctx + "\n" + "\n".join(heads)) and not FUTURE_SAID.search(text):
        out.append(f"L{good[0]} 은 계획·예정인데 단정함")
    return out


def raw_offset(raw_rel: str, text: str, root: Path | None = None) -> int | None:
    """원문 text 의 1줄이 raw 사본 몇째 줄인가(앞의 frontmatter 만큼 밀린다). 못 찾으면 None."""
    try:
        raw = ((root or kb_root()) / raw_rel).read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, TypeError):
        return None
    tl = text.splitlines()
    tried = 0
    for i, line in enumerate(tl):
        if len(line.strip()) < 12:
            continue
        tried += 1
        for j, x in enumerate(raw):
            if x == line and raw[j:j + 3] == tl[i:i + 3]:
                return j - i
        if tried >= 40:
            break
    return None


def check_lines(lines: list[str], evidence: str) -> tuple[list[str], list[str]]:
    """(⚠ 를 단 줄들, 대조 안 된 항목). 수치는 truth_verify 의 수치 대조, 영문 이름은 포함 여부."""
    import truth_verify as tv
    # 천 단위 쉼표를 지우고 맞춘다 — "27,425," 처럼 뒤에 쉼표가 오면 27 과 425 로 갈라 읽힌다
    nocomma = (lambda s: re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", s))
    rows = [{"path": "source", "line": i + 1, "text": nocomma(ln), "kind": None}
            for i, ln in enumerate(evidence.splitlines()) if ln.strip()]
    low = (evidence + "\n" + COMMON_LATIN).lower()
    # 한글 이름 대조는 원문이 한국어일 때만 — 영어 원문이면 한글은 모델의 번역어다
    hangul = len(re.findall(r"[가-힣]", evidence[:30000]))
    korean_src = hangul > 0.3 * max(1, len(re.findall(r"[A-Za-z가-힣]", evidence[:30000])))
    out, bad = [], []
    for ln0 in lines:
        ln = WIKILINK.sub(" ", ln0)
        miss = []
        res = tv.verify(nocomma(ln), rows)
        miss += [f["value"] for f in res["flags"] if f.get("check") == "number"]
        for nm in NAME.findall(re.sub(r"(?<=[가-힣])\([A-Za-z ]+\)", "", MATH.sub(" ", ln))):   # 모델(Model) 같은 풀이는 뺀다
            # 낱말 경계로 본다 — 'OPT' 가 'Optimal' 안에 들어 있다고 맞은 것으로 치지 않는다
            if len(nm) >= 3 and not re.search(r"(?<![a-z0-9])" + re.escape(nm.lower()) + r"(?![a-z0-9])", low):
                miss.append(nm)
        # 영문 낱말 뒤에 붙은 한글 이름("ELDO 브라우저") — 한글 낱말도 원문에 있어야 한다
        for m in (NAME_KO.finditer(ln) if korean_src else ()):
            # 12-11 오탐("CONNECT AI LAB 채널에 게시된"): 조사·어미에서 끊고, 흔한 명사만 붙었으면 이름이 아니다
            head = m.group(0)[:len(m.group(0)) - len(m.group(1))].strip()
            for ko in m.group(1).split():
                if KO_VERB_END.search(ko) or re.fullmatch(r"[가-힣]?[한된할]", ko):
                    break        # 동사·관형·부사 꼴이면 이름이 아니다
                base = re.sub(PARTICLE, "", ko)
                if base in KO_COMMON or base in KO_GENERIC or base in KO_ACTION \
                        or _collab_ok(base, head, evidence):
                    break
                if len(base) >= 2 and base not in evidence:
                    miss.append(f"{head} {base}")
                    break
                if base != ko:
                    break        # 조사가 붙은 낱말에서 이름이 끝난다
        if korean_src:
            miss += ko_claims(ln, evidence)
        miss = list(dict.fromkeys(miss))
        if miss:
            bad += [f"{m} — 「{ln0[:60]}」" for m in miss]
            out.append(f"{ln} ⚠(원문 대조 안 됨: {', '.join(miss)})")
        else:
            out.append(ln)
    return out, bad


APPLY_PLAIN = KO_PLAIN | {"조각보", "보보", "스튜디오", "위키", "지식", "활용", "적용", "연동", "자료", "정리", "검토",
                          "실험", "환경", "로컬", "클라우드", "모델", "에이전트", "부분", "참고", "도입", "대체",
                          "자동화", "수집", "가능", "사용", "실행", "사용하여", "활용하여", "통해", "클라우드"}
APPLY_LATIN = set((COMMON_LATIN + " studio secretary knowledge-base Ollama PC1 RTX GPU GitHub API FreeLLMAPI "
                    "Hugging Face Python").lower().split())


def apply_grounded(line: str, source: str, cited=None, env: str = "") -> bool:
    """활용 검토 한 줄이 원문(환경 설명 말고)의 구체적인 말을 짚는가.
    cited(근거 줄 번호)가 오면 12-15 규칙: 그 줄(앞뒤 한 줄)이 있어야 하고, [환경]에 나오는 도구 이름과 흔한 말을
    뺀 내용어의 절반 이상이 그 줄에 있어야 한다 — 낱말 하나 겹친 일반론('yt-dlp 로 시뮬레이터 영상 기록')은 버린다."""
    if cited is not None:
        src_lines = source.splitlines()
        nums = [int(str(n).strip().lstrip("Ll")) for n in (cited if isinstance(cited, list) else [])
                if str(n).strip().lstrip("Ll").isdigit()]
        nums = [n for n in nums if 1 <= n <= len(src_lines)]
        if not nums:
            return False
        ctx = "\n".join(x for n in nums for x in src_lines[max(0, n - 2):n + 1])
        envl = env.lower()
        words = [w for w in (_ko_stem(x) for x in KO_WORD.findall(line))
                 if len(w) >= 2 and w not in APPLY_PLAIN and w not in env]
        words += [n for n in NAME.findall(line)
                  if len(n) >= 3 and n.lower() not in APPLY_LATIN and n.lower() not in envl]
        words = list(dict.fromkeys(words))
        if not words:
            return False
        hit = [w for w in words if (w.lower() in ctx.lower() if re.match(r"[A-Za-z]", w) else _ko_near(w, ctx))]
        return len(hit) >= min(2, len(words)) and len(hit) * 2 >= len(words)
    low = source.lower()
    for nm in NAME.findall(line):
        if len(nm) >= 3 and nm.lower() not in APPLY_LATIN and \
                re.search(r"(?<![a-z0-9])" + re.escape(nm.lower()) + r"(?![a-z0-9])", low):
            return True
    for w in re.findall(r"[가-힣]+", line):
        st = _ko_stem(w)
        if len(st) >= 3 and st not in APPLY_PLAIN and st in source:
            return True
    return False




# ── 관문 ──
def _frontmatter(text: str) -> tuple[dict, str, int]:
    """(frontmatter 사전, 본문, 본문이 시작하는 줄 번호 1-기준)."""
    if not text.startswith("---"):
        return {}, text, 1
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text, 1
    try:
        import yaml
        fm = yaml.safe_load(text[3:end]) or {}
    except Exception:  # noqa: BLE001
        fm = {}
    rest = text[end + 4:]
    nl = rest.find("\n")
    body = rest[nl + 1:] if nl >= 0 else ""
    start = text[:len(text) - len(body)].count("\n") + 1
    return (fm if isinstance(fm, dict) else {}), body, start


# 규칙은 위키 스크립트와 같게 — 있으면 그쪽에서 읽고, 없으면 같은 값(12-16 기준)
REQUIRED_KEYS = {k: {"title", "type", "tags", "sources"}
                 for k in ("concept", "comparison", "entity", "query", "paper", "reference")}
RAW_KEYS = {"title", "type"}
HUB_CONCEPTS = {"rl", "llm", "deep-learning", "nlp", "transformer", "optimization"}


def _load_rules(kb: Path | None) -> None:
    global REQUIRED_KEYS, HUB_CONCEPTS
    if not kb or not (kb / "scripts").is_dir():
        return
    import importlib.util
    for name, attr in (("wiki_lint", "REQUIRED_KEYS"), ("link_review", "HUB_CONCEPTS")):
        f = kb / "scripts" / f"{name}.py"
        if not f.exists():
            continue
        try:
            spec = importlib.util.spec_from_file_location(f"_kbgate_{name}", f)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)            # 두 스크립트 모두 import 만으로는 아무것도 하지 않는다
            if attr == "REQUIRED_KEYS":
                REQUIRED_KEYS = dict(mod.REQUIRED_KEYS)
            else:
                HUB_CONCEPTS = set(mod.HUB_CONCEPTS)
        except Exception:  # noqa: BLE001 — 규칙을 못 읽으면 위의 같은 값을 쓴다
            pass


SKIP_SECTIONS = re.compile(r"^#{1,4}\s*(출처|확인 범위|관련|참고 문헌|참고|related|references|sources|see also)",
                           re.I)
CITE = re.compile(r"\s*\(((?:raw|원문)\s*L\d+(?:\s*,\s*(?:raw|원문)?\s*L\d+)*)\)")
WARN = re.compile(r"\s*⚠\([^)]*\)+")
URL = re.compile(r"https?://[^\s)\]>\"'`|]+")
ARXIV = re.compile(r"(?:arxiv\.org/(?:abs|pdf)/|arXiv:\s*)(\d{4}\.\d{4,5})", re.I)
SENT_SPLIT = re.compile(r"(?<=[.!?。])\s+(?=\S)|(?<=다\.)\s+")


# 원문 사본 밖에서 온 줄(GitHub API 메타)과 엔진의 정해진 문장은 대조하지 않는다
META_ROW = re.compile(r"^(설명|별|라이선스|만든 날|주 언어)\s*:")
STOCK = re.compile(r"찾지 못함|원문에 쓰임이 적혀 있지 않다|사람이 검토할 것|미열람|미확인|대조 필요")
# 이 위키의 '축' 판정 줄(조각보 축·AERMOD 축)은 원문 주장이 아니라 우리 쪽 판단이다
AXIS = re.compile(r"^\**\s*(조각보|AERMOD)\s*축")


def claims(body: str, start: int) -> list[tuple[int, str, str]]:
    """본문에서 대조할 문장(줄 번호, 글, 절 제목). 제목·인용 상자·코드·출처 절은 뺀다. 표 행은 칸을 이어 한 문장."""
    out, skip, code, sec, auto = [], False, False, "", False
    blines = body.splitlines()
    for i, ln in enumerate(blines, start):
        s = ln.strip()
        # 자동 블록(refresh_links.py 의 <!-- auto:papers -->·<!-- auto:links --> ~ <!-- /auto:… -->)은 사람이 쓴 주장이 아니다
        if re.match(r"<!--\s*auto:", s):
            auto = not re.search(r"<!--\s*/auto:", s)
            continue
        if re.match(r"<!--\s*/auto:", s):
            auto = False
            continue
        if auto or (s.startswith("<!--") and s.endswith("-->")):
            continue
        if s.startswith("```"):
            code = not code
            continue
        if code or not s:
            continue
        if s.startswith("#"):
            skip = bool(SKIP_SECTIONS.match(s))
            sec = s.lstrip("#").strip()
            continue
        if skip or s.startswith(">") or re.fullmatch(r"\|?[\s:|-]+\|?", s):
            continue
        if s.startswith("|"):
            if i + 1 - start < len(blines) and re.fullmatch(r"\|?[\s:|-]+\|?", blines[i + 1 - start].strip()):
                continue      # 표 머리 행(바로 아래가 ---- 줄)
            cells = [c.strip() for c in s.strip("|").split("|")]
            s = " · ".join(c for c in cells if c)
        s = re.sub(r"^[-*+]\s+|^\d+[.)]\s+", "", s)
        s = re.sub(r"〔[^〕]*〕", "", s)
        if META_ROW.match(s) or STOCK.search(s) or AXIS.match(s) or not WIKILINK.sub("", s).strip(" ·,—-"):
            continue
        for part in SENT_SPLIT.split(s):
            if len(re.sub(r"\W", "", part)) >= 6 and not META_LINE.search(part):
                out.append((i, part.strip(), sec))
    return out


def _tokens(s: str, korean: bool = True) -> set[str]:
    s = WIKILINK.sub(" ", s)
    toks = {n.lower() for n in NAME.findall(s) if len(n) >= 3}
    toks |= set(re.findall(r"\d+(?:\.\d+)?", s))
    if korean:          # 영어 원문이면 한글은 번역어라 줄 찾기에 쓰지 않는다
        toks |= {_ko_stem(w) for w in KO_WORD.findall(s)} - KO_PLAIN - {""}
    return {t for t in toks if len(t) >= 2}


def best_line(text: str, src_lines: list[str], korean: bool = True) -> tuple[int, int]:
    """원문에서 이 문장과 낱말이 가장 많이 겹치는 줄(1-기준)과 겹친 수."""
    want = _tokens(text, korean)
    best, score = 0, 0
    for i, ln in enumerate(src_lines, 1):
        got = len(want & _tokens(ln, korean)) if ln.strip() else 0
        if got > score:
            best, score = i, got
    return best, score


def _korean(text: str) -> bool:
    hangul = len(re.findall(r"[가-힣]", text[:30000]))
    return hangul > 0.3 * max(1, len(re.findall(r"[A-Za-z가-힣]", text[:30000])))


def _raw_body(raw_text: str) -> str:
    return _frontmatter(raw_text)[1] if raw_text.startswith("---") else raw_text


def check(doc_md: str, raw_text: str | None = None, *, raw_paths=(), kb: Path | None = None,
          path: str = "", mode: str = "doc") -> dict:
    """문서 한 편을 관문에 넣는다. raw_text 를 주지 않으면 frontmatter sources[].path(또는 raw_paths)를 kb 에서 읽는다.
    mode: 'doc'(위키 문서) | 'raw'(원문 사본 — frontmatter 만 본다).
    돌려주는 것: {ok, flags:[{line, text, why}], missing_raw:[…], schema:[…]}"""
    global KB_ROOT
    KB_ROOT = kb
    _load_rules(kb)
    fm, body, start = _frontmatter(doc_md)
    flags: list[dict] = []
    schema: list[str] = []
    missing: list[str] = []

    # ③ frontmatter 필수 항목
    ftype = str(fm.get("type") or "")
    if not fm:
        schema.append("frontmatter 없음")
    elif mode == "raw":
        schema += [f"{k} 없음" for k in sorted(RAW_KEYS) if not str(fm.get(k) or "").strip()]
    else:
        need = REQUIRED_KEYS.get(ftype)
        if need is None:
            schema.append(f"type '{ftype}' 은 규격에 없음")
        else:
            schema += [f"{k} 없음" for k in sorted(need) if fm.get(k) in (None, "", [])]
        srcs = fm.get("sources") or []
        if ftype == "reference" and srcs and isinstance(srcs[0], dict) and not srcs[0].get("url"):
            schema.append("sources[0].url 없음")
    if mode == "raw":
        return {"ok": not schema, "flags": [], "missing_raw": [], "schema": schema}

    # ④ related 허브 단독 금지(D36)
    rel = [str(x) for x in (fm.get("related") or []) if x]
    if rel and all(r in HUB_CONCEPTS for r in rel):
        schema.append(f"related 가 허브 개념({', '.join(rel)})뿐 — 구체 개념에도 이을 것(D36)")

    # ⑤ arXiv 번호·제목 중복(references 안에서)
    if kb and (kb / "references").is_dir():
        me = Path(path).name
        ids = set(ARXIV.findall(json.dumps(fm.get("sources") or [], ensure_ascii=False)))
        title_key = re.sub(r"[^a-z0-9가-힣]", "", str(fm.get("title") or "").lower())[:70]
        for other in (kb / "references").glob("*.md"):
            if other.name == me:
                continue
            try:
                head = other.read_text(encoding="utf-8", errors="replace")[:3000]
            except OSError:
                continue
            ofm = _frontmatter(head + "\n---\n")[0] if head.startswith("---") else {}
            oids = set(ARXIV.findall(json.dumps(ofm.get("sources") or [], ensure_ascii=False)))
            if ids & oids:
                schema.append(f"arXiv {', '.join(sorted(ids & oids))} 가 references/{other.name} 에도 있음")
            okey = re.sub(r"[^a-z0-9가-힣]", "", str(ofm.get("title") or "").lower())[:70]
            if title_key and len(title_key) >= 12 and okey == title_key:
                schema.append(f"제목이 references/{other.name} 와 같음")

    # ① 원문 사본
    if raw_text is None:
        paths = list(raw_paths) or [str(s.get("path")) for s in (fm.get("sources") or [])
                                    if isinstance(s, dict) and s.get("path")]
        texts = []
        for rp in paths:
            f = (kb / rp) if kb else Path(rp)
            if f.is_file():
                texts.append(f.read_text(encoding="utf-8", errors="replace"))
            else:
                missing.append(rp)
        if not paths:
            missing.append("(sources 에 원문 사본 path 없음)")
        raw_text = "\n".join(texts)
    if not raw_text.strip():
        flags.append({"line": 0, "text": "", "why": "원문 사본이 없어 대조하지 못함 — 원문 못 읽음"})
        return {"ok": False, "flags": flags, "missing_raw": missing, "schema": schema}

    raw_lines = raw_text.splitlines()
    rbody = _raw_body(raw_text)
    korean = _korean(rbody)
    words = len(re.sub(r"[#>*`\-|\s]+", "", rbody))
    if words < 1500:
        flags.append({"line": 0, "text": "", "why": f"원문 사본이 짧음({words}자, 초록뿐일 수 있음) — "
                                                   "본문 주장 대부분을 대조할 근거가 없다"})
    evidence = "\n".join([raw_text, str(fm.get("title") or ""),
                          json.dumps(fm.get("sources") or [], ensure_ascii=False)])
    src_urls = {str(s.get("url") or "") for s in (fm.get("sources") or []) if isinstance(s, dict)}

    # ② 문장별 근거 대조
    for no, sent, sec in claims(body, start):
        cm = CITE.search(sent)
        cites = [int(x) for x in re.findall(r"L(\d+)", cm.group(1))] if cm else []
        if sec.startswith("활용") and not cites:
            continue          # 활용 검토는 [환경] 이야기라 원문만으로 대조하지 않는다(근거 줄을 댄 줄만 본다)
        text = WARN.sub("", CITE.sub("", sent)).strip()
        if not text:
            continue
        whys = []
        for u in URL.findall(text):
            u = u.rstrip(".,;:")
            if u not in evidence and u not in src_urls:
                whys.append(f"주소가 원문에 없음: {u}")
        bad = check_lines([URL.sub(" ", text)], evidence)[1]
        whys += [re.sub(r" — 「.*$", "", x) for x in bad]
        if not bad:
            if cites:
                whys += cite_check(text, cites, raw_lines, korean)
            else:
                n, score = best_line(text, raw_lines, korean)
                if score == 0 and _tokens(text, korean):
                    whys.append("근거 줄 없음 — 원문에서 맞는 줄을 찾지 못함")
                elif n:
                    whys += cite_check(text, [n], raw_lines, korean, words_check=False)
        for w in dict.fromkeys(whys):
            flags.append({"line": no, "text": text[:160], "why": w})
    return {"ok": not flags and not missing and not schema, "flags": flags, "missing_raw": missing,
            "schema": schema}


# ── 명령줄: 브랜치의 새/바뀐 문서마다 ───────────────────────────────────────
DOC_DIRS = ("references/", "concepts/", "comparisons/", "entities/", "brainstorm/")


def _git(kb: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(kb), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()[:200]}")
    return r.stdout


def changed_docs(kb: Path, branch: str = "", base: str = "origin/main", rev: str = "") -> tuple[str, list[str]]:
    """(읽을 커밋, 새/바뀐 문서 경로). rev 'A..B' 를 주면 그 범위, 아니면 base 와 branch 의 갈림점부터."""
    if rev:
        a, _, b = rev.partition("..")
        b = b or "HEAD"
    else:
        a, b = _git(kb, "merge-base", base, branch).strip(), branch
    names = _git(kb, "diff", "--name-status", "--no-renames", a, b).splitlines()
    docs = [ln.split("\t", 1)[1] for ln in names
            if ln[:1] in ("A", "M") and ln.endswith(".md") and ln.split("\t", 1)[1].startswith(DOC_DIRS)]
    return b, docs


def _read_arxiv_text(c: dict):
    """arXiv: 본문 HTML(arxiv.org/html/<id>)을 먼저, 없으면 초록 페이지의 초록. 위키에 문서를 쓰지 않는다."""
    import kb_link
    aid = c["key"].split(":", 1)[1]
    try:
        src = kb_link.read_web({"key": f"web:arxiv.org/html/{aid}", "url": f"https://arxiv.org/html/{aid}",
                                "kind": "web"}, True)
        if len((src.text or "").strip()) >= 3000:
            return src
    except Exception:  # noqa: BLE001 — 본문 HTML 이 없는 논문이 많다
        pass
    final, data, ctype = kb_link.fetch(c["url"])
    page = kb_link._decode(data, ctype)          # noqa: SLF001
    title = kb_link._meta(page, "citation_title") or aid         # noqa: SLF001
    abstract = kb_link._meta(page, "citation_abstract") or kb_link._meta(page, "og:description")  # noqa: SLF001
    if len(abstract) < 80:
        raise kb_link.Unreadable("arXiv 초록을 찾지 못했습니다")
    return kb_link.Source(kind="arxiv", url=c["url"], title=title, text=f"# {title}\n\n## Abstract\n\n{abstract}\n")


def fetch_raw(url: str, raw_dir: Path) -> tuple[str, str]:
    """원문 사본이 없는 문서: 주소를 kb_link 읽기 길로 읽어 raw_dir 에 사본을 남긴다. (사본 글, 못 읽은 까닭)."""
    import kb_link
    c = kb_link.canon(url)
    kind = c.get("kind")
    try:
        if kind == "github" and len([x for x in url.split("github.com/", 1)[-1].split("/") if x]) > 2:
            # 릴리스·파일·이슈 주소는 README 가 아니라 그 페이지가 원문이다
            src = kb_link.read_web({"key": "web:" + url, "url": url, "kind": "web"}, True)
        elif kind == "arxiv":
            src = _read_arxiv_text(c)
        else:
            src = {"github": lambda: kb_link.read_github(c, True)}.get(kind, lambda: kb_link.read_web(c, True))()
    except Exception as e:  # noqa: BLE001
        return "", f"원문 못 읽음({type(e).__name__}: {str(e)[:100]})"
    text = (src.text or "").strip()
    if len(text) < 200:
        return "", "원문 못 읽음(본문이 비었거나 너무 짧음)"
    raw_dir.mkdir(parents=True, exist_ok=True)
    name = kb_link.slugify(c.get("key", url).replace(":", "-"))[:80] + ".md"
    body = text + "\n"
    import hashlib
    from datetime import date
    head = ("---\n" + "".join(f"{k}: {json.dumps(v, ensure_ascii=False)}\n" for k, v in {
        "type": "article", "source_url": url, "ingested": date.today().isoformat(),
        "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(), "title": src.title or url,
        "fetched_by": "kb_gate.py"}.items()) + "---\n\n")
    (raw_dir / name).write_text(head + body, encoding="utf-8", newline="\n")
    return head + body, ""


def run_cli(argv=None) -> int:
    ap = argparse.ArgumentParser(description="위키 관문 — 브랜치의 새/바뀐 문서를 원문 사본과 대조")
    ap.add_argument("--kb", required=True, help="위키 저장소 경로")
    ap.add_argument("--branch", default="", help="예: origin/kb/2026-12-16-pickle")
    ap.add_argument("--base", default="origin/main", help="갈림점을 찾을 기준(기본 origin/main)")
    ap.add_argument("--rev", default="", help="커밋 범위 'A..B'(이미 병합된 것을 다시 볼 때)")
    ap.add_argument("--raw-dir", default="", help="원문 사본이 없을 때 받아 둘 곳(기본 <kb>/raw/articles)")
    ap.add_argument("--no-fetch", action="store_true", help="원문 사본이 없어도 받으러 가지 않는다")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("files", nargs="*", help="브랜치 대신 문서 파일을 직접")
    a = ap.parse_args(argv)
    kb = Path(a.kb).resolve()
    raw_dir = Path(a.raw_dir) if a.raw_dir else kb / "raw" / "articles"
    results = []
    if a.files:
        items = [(f, Path(f).read_text(encoding="utf-8", errors="replace")) for f in a.files]
        ref = ""
    else:
        if not (a.branch or a.rev):
            ap.error("--branch 나 --rev, 또는 파일을 주세요")
        ref, paths = changed_docs(kb, a.branch, a.base, a.rev)
        items = [(p, _git(kb, "show", f"{ref}:{p}")) for p in paths]
    for p, doc in items:
        fm = _frontmatter(doc)[0]
        raw_text, why = None, ""
        rps = [str(s.get("path")) for s in (fm.get("sources") or []) if isinstance(s, dict) and s.get("path")]
        got = []
        for rp in rps:
            if (kb / rp).is_file():
                got.append((kb / rp).read_text(encoding="utf-8", errors="replace"))
            elif ref:
                try:
                    got.append(_git(kb, "show", f"{ref}:{rp}"))
                except RuntimeError:
                    pass
        if got:
            raw_text = "\n".join(got)
        else:
            url = next((str(s.get("url")) for s in (fm.get("sources") or [])
                        if isinstance(s, dict) and s.get("url")), "")
            if url and not a.no_fetch:
                raw_text, why = fetch_raw(url, raw_dir)
            else:
                raw_text, why = "", "원문 사본 없음" + ("" if url else "(sources url 도 없음)")
        r = check(doc, raw_text, kb=kb, path=p)
        if why:
            r["flags"].insert(0, {"line": 0, "text": "", "why": why})
            r["ok"] = False
        results.append({"path": p, **r})
    if a.json:
        print(json.dumps(results, ensure_ascii=False, indent=1))
    else:
        clean = [r for r in results if r["ok"]]
        print(f"관문: 문서 {len(results)}건 — ⚠ 0: {len(clean)}건, ⚠ 있음: {len(results) - len(clean)}건\n")
        print("| 문서 | ⚠ | 스키마 |")
        print("|---|---|---|")
        for r in results:
            print(f"| {r['path']} | {len(r['flags'])} | {'; '.join(r['schema']) or '-'} |")
        for r in results:
            if r["flags"]:
                print(f"\n## {r['path']}")
                for f in r["flags"]:
                    print(f"- L{f['line']} ⚠ {f['why']}" + (f" — 「{f['text'][:80]}」" if f["text"] else ""))
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8")       # 표·⚠ 를 cp949 콘솔에서도 깨지지 않게
        except (AttributeError, ValueError):
            pass
    sys.exit(run_cli())
