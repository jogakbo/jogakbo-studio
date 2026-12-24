#!/usr/bin/env python3
"""
Shared knowledge base accessor — Jogakbo ↔ knowledge-base.

조각보 멀티에이전트 프레임워크가 GraphRAG 지식베이스(`knowledge-base`)를
**경로 참조**로 사용하기 위한 가벼운 접근 모듈. 외부 의존성 없음(표준 라이브러리만).

- 지식베이스는 별도 위치(D:\\jogakbo\\knowledge-base)에 있고, 자체 GitHub
  repo로 PC2/모바일과 동기화된다. 이 모듈은 그 폴더를 **복사하지 않고 참조**한다.
- 경로는 환경변수 `GRAPHRAG_KB_PATH`로 재정의 가능(미설정 시 기본 경로 사용) —
  프레임워크의 기존 `os.environ.get(...)` 설정 관례를 따른다.

사용 예 (각 부서 에이전트에서):
    from knowledge_base import KB_PATH, list_nodes, read_node, search
    for slug in list_nodes("concepts"):
        ...
    text = read_node("concepts/transformer")
    hits = search("attention")

GraphRAG 검색 (그래프 순회 기반):
    from knowledge_base import retrieve, build_context
    for doc in retrieve("PPO와 GRPO 차이", hops=1, include_body=False):
        print(doc["slug"], doc["score"], doc["why"])
    prompt_ctx = build_context("PPO와 GRPO 차이")

retrieve() 는 어휘 검색으로 씨앗 노드를 찾은 뒤 graph/graph.json 의
related/wikilink 엣지를 따라 이웃까지 확장한다. 어휘 검색만으로는 놓치는
"직접 언급되지 않았지만 구조적으로 연결된" 문서를 끌어온다.
그래프가 없거나 낡았으면 조용히 씨앗(어휘 검색)만으로 동작한다.
"""
from __future__ import annotations

import os
import re      # 최신성 질의 판정용 정규식 상수가 모듈 수준에 있다.
               # 다른 함수들은 안에서 지역 import 하지만 상수는 그럴 수 없다.
from pathlib import Path

# 기본 위치 우선순위:
# 1. 환경변수 GRAPHRAG_KB_PATH
# 2. 워크스페이스 내 로컬 KB (스크립트 위치 기준)
# 3. 레거시 절대 경로 (D:\jogakbo\knowledge-base)
_SCRIPT_DIR = Path(__file__).resolve().parent
_LOCAL_KB   = _SCRIPT_DIR / "knowledge_base"
_LEGACY_KB  = str(_SCRIPT_DIR.parent / "knowledge-base")   # 조각보 묶음: 스튜디오 옆 폴더

def _resolve_kb_path() -> Path:
    env = (os.environ.get("GRAPHRAG_KB_PATH") or "").strip()
    if env:
        return Path(env)
    # 우선순위 탐색 (모든 플랫폼 공통)
    candidates = [
        _SCRIPT_DIR.parent / "knowledge-base",        # 스튜디오 옆(조각보 묶음의 기본 배치)
        Path("/mnt/d/jogakbo/knowledge-base"),       # WSL → Windows 원본 KB
        _LOCAL_KB,                                              # 워크스페이스 내 로컬 KB
        Path("/mnt/d/jogakbo/studio/knowledge_base"),    # WSL → 로컬 KB
    ]
    for p in candidates:
        try:
            if p.is_dir() and (p / "SCHEMA.md").exists():
                return p
        except Exception:
            pass
    return Path(_LEGACY_KB)

KB_PATH = _resolve_kb_path()

# 그래프의 주요 진입점(노드 카테고리 + 스키마/인덱스/로그).
# 사람이 정리한 노드. 위키의 본체다.
NODE_DIRS = ("concepts", "entities", "comparisons")

# 조각보가 쌓은 것. 검토를 통과한 프로젝트의 기록과 산출물이 여기 들어간다
# (shared_memory/experience.py). 큐레이션된 노드와 섞지 않고 따로 두되,
# **검색에는 함께 넣는다** — 넣지 않으면 쌓아도 아무도 못 읽는다.
EXPERIENCE_DIRS = ("raw/projects",)

# 사람이 밖에서 넣은 글(「자료 넣기」·inject()). 같은 사유로 검색에 넣는다.
# 2026-12-09 실측: 빈 위키에 글 하나를 넣고 retrieve·search 를 돌리니 질의 3개 모두
# 0건이었다 — 화면 트리에는 「읽을 거리」로 보이는데 보보는 몰랐다. 위키 파이프라인이
# 도는 곳(사장님 위키)에서는 graph.json 이 이미 이 폴더를 노드로 갖고 있으므로,
# _experience_nodes() 는 그래프에 없는 것만 보탠다.
INJECTED_DIRS = ("raw/articles",)

# 크론이 매일 모으는 논문·문헌(collect_references.py · scholar_alerts.py).
#
# 여기 빠져 있었다. 뺀 사유는 코드 어디에도 없고, 바로 위 EXPERIENCE_DIRS
# 주석이 쓴 원칙이 그대로 적용된다 — "검색에는 함께 넣는다. 넣지 않으면
# 쌓아도 아무도 못 읽는다." glossary 는 지금 0건이지만 같은 성격이라 함께 둔다.
#
# **효과 범위를 실측했다. 처음 생각보다 좁다.**
#
# 넣기 전 `search("PPO", limit=30)` 이 30건 전부 concepts 를 돌려주길래
# "논문 89건은 어휘 검색에서 0건" 이라고 단정했다. 틀렸다 — 두 가지가
# 섞여 있었다:
#
#   1. `search()` 는 SEARCH_DIRS 를 **순서대로** 훑다가 limit 을 채우면 즉시
#      반환한다. concepts 가 먼저라 작은 limit 에서는 그것만 나온다.
#      limit=200 으로 올리면 references 21건이 나온다. 이건 별개의 결함이고
#      아래 `search` 주석에 적어 뒀다.
#   2. 근거 조회(`retrieve`)는 SEARCH_DIRS 가 아니라 `load_graph()` 에서
#      후보를 뽑고, **그 그래프에는 references 89건이 이미 들어 있었다.**
#      그래서 이 변경 전후로 retrieve 결과가 **전혀 바뀌지 않았다**
#      (질의 5개 실측, 출처 구성 동일).
#
# 즉 "AI 출력은 좌석을 받고 논문은 못 받는다" 는 내 진단은 **틀렸다.**
# 이 변경이 실제로 고치는 것은 `search()`·`list_nodes()` 의 도달 범위
# 하나다 — 그 전에는 어떤 limit 으로도 references 에 닿을 수 없었다
# (`search("Schulman")` 이 지금은 references 8건을 돌려준다).
REFERENCE_DIRS = ("references", "glossary")

# 논문 **전문**(PDF → md). 21건뿐이지만 위키에서 가장 내용이 두꺼운 문서다.
#
# 여기도 빠져 있었다. references 를 넣을 때 같은 사유("넣지 않으면 쌓아도
# 아무도 못 읽는다")가 그대로 적용되는데 같이 들어가지 못했다. 실측:
# `search("attention is all you need")` 가 **전문 문서를 0건** 돌려줬다.
# 그래프(`retrieve`)에는 `paper` 노드로 들어 있어 근거로는 쓰였지만,
# 이름으로 찾는 길은 없었던 것이다.
#
# 맨 뒤에 둔다. `search()` 는 폴더 순서대로 훑다가 limit 을 채우면 멈추므로
# (아래 주석 참고), 긴 전문이 앞에 서면 개념 노드를 밀어낸다.
FULLTEXT_DIRS = ("raw/papers",)

# 검색·검색씨앗이 훑는 범위.
SEARCH_DIRS = NODE_DIRS + REFERENCE_DIRS + EXPERIENCE_DIRS + INJECTED_DIRS + FULLTEXT_DIRS

# 다른 노트 앱에서 가져온 글(kb_import.py). `raw/imports/<이름>/` 마다 한 번의 가져오기다.
# 폴더 이름이 그때그때 생기므로 상수가 아니라 `search_dirs()` 가 그 자리에서 센다 —
# `_import.json`(가져오기 기록)이 있는 폴더만. 맨 뒤에 둔다: 이름이 같으면 위키 문서가 이긴다.
#
# 넣은 근거(2026-12-21 실측, research/obsidian-import-search-20261221.md): 위키 사본에 노트
# 320개를 가져온 뒤 kb_eval 을 넣기 전과 비교했다. 점수는 그 문서에 적는다.
# 확인되지 않은 자료라서 점수에 IMPORTED_WEIGHT 를 곱한다 — 같은 말로 맞으면 위키 문서가 앞선다.
IMPORTS_ROOT = "raw/imports"
IMPORTS_MANIFEST = "_import.json"
IMPORTED_WEIGHT = 0.8


def import_dirs() -> tuple[str, ...]:
    """가져오기 기록이 있는 `raw/imports/<이름>` 폴더들(이름 순)."""
    root = KB_PATH / IMPORTS_ROOT
    if not root.is_dir():
        return ()
    return tuple(f"{IMPORTS_ROOT}/{d.name}" for d in sorted(root.iterdir())
                 if d.is_dir() and not d.name.startswith(".") and (d / IMPORTS_MANIFEST).is_file())


def search_dirs() -> tuple[str, ...]:
    """SEARCH_DIRS + 가져온 글 폴더. 검색이 훑는 실제 범위."""
    return SEARCH_DIRS + import_dirs()

# 근거 자료의 '출처 종류'. 방법 절이 "위키 5건" 이라고만 적으면 그 5건 중
# 무엇이 사람이 쓴 것이고 무엇이 **이전 AI 출력**인지 알 수 없다. 실측하면
# 섞여 있다 — "강화학습 정책 최적화 PPO" 질의에서 6건 중 2건이
# raw/projects 였다.
#
# 분류를 여기 두는 이유: 폴더 분류의 주인이 이 파일이다. 쓰는 쪽에 두면
# 폴더가 늘었을 때 두 곳을 고쳐야 하고, 한 곳만 고치면 조용히 어긋난다.
ORIGIN_KO = {
    "node": "사람이 정리한 노드",
    "reference": "수집한 논문·문헌",
    "experience": "이전 프로젝트 산출물(AI 출력)",
    "injected": "직접 넣은 자료",
    "imported": "다른 앱에서 가져온 노트(확인 안 됨)",
    "unknown": "분류 불명",
}


def origin_of(path: str) -> str:
    """경로 하나의 출처 종류. `concepts/ppo.md` · `raw/projects/x.md` 형식."""
    p = (path or "").replace("\\", "/").lstrip("./")
    if p.startswith("raw/projects/"):
        return "experience"
    if p.startswith(IMPORTS_ROOT + "/"):
        return "imported"
    if p.startswith("raw/"):
        return "injected"
    head = p.split("/", 1)[0]
    if head in NODE_DIRS:
        return "node"
    if head in ("references", "glossary"):
        return "reference"
    return "unknown"


def origin_counts(paths: list[str]) -> dict[str, int]:
    """출처 종류별 건수. 0 인 종류는 넣지 않는다 — 안 쓰인 종류를
    "0건" 으로 적으면 읽는 사람이 세어야 할 것이 늘기만 한다."""
    out: dict[str, int] = {}
    for p in paths or []:
        k = origin_of(p)
        out[k] = out.get(k, 0) + 1
    return out


def origin_label(paths: list[str]) -> str:
    """사람이 읽을 한 줄. 예: "위키 6건 (노드 3 · 논문 1 · 이전 산출물 2)".

    `experience` 가 섞였는지가 핵심이라 그 이름만은 줄이지 않는다.
    """
    c = origin_counts(paths)
    if not c:
        return ""
    short = {"node": "노드", "reference": "논문", "experience": "이전 산출물",
             "injected": "직접 넣음", "imported": "가져온 노트", "unknown": "분류 불명"}
    order = ["node", "reference", "injected", "imported", "experience", "unknown"]
    parts = [f"{short[k]} {c[k]}" for k in order if c.get(k)]
    return f"위키 {sum(c.values())}건 ({' · '.join(parts)})"
GRAPH_PATH = KB_PATH / "graph" / "graph.json"
SCHEMA_PATH = KB_PATH / "SCHEMA.md"
INDEX_PATH = KB_PATH / "index.md"
LOG_PATH = KB_PATH / "log.md"


def available() -> bool:
    """지식베이스가 실제로 참조 가능한 위치에 존재하는지."""
    return KB_PATH.is_dir() and SCHEMA_PATH.exists()


def _require() -> None:
    if not KB_PATH.is_dir():
        raise FileNotFoundError(
            f"GraphRAG knowledge base not found at {KB_PATH}. "
            f"Set GRAPHRAG_KB_PATH or clone knowledge-base there."
        )


def list_nodes(category: str | None = None, *, experience: bool = True) -> list[str]:
    """노드 slug 목록 (예: 'concepts/transformer'). category로 한 종류만 조회 가능.

    experience=False 면 사람이 정리한 노드만. 위키 자체의 통계를 낼 때처럼
    "큐레이션된 것" 과 "쌓인 것" 을 구분해야 하는 자리에서 쓴다.
    """
    _require()
    cats = (category,) if category else (search_dirs() if experience else NODE_DIRS)
    out: list[str] = []
    for cat in cats:
        d = KB_PATH / cat
        if d.is_dir():
            out += [f"{cat}/{p.stem}" for p in sorted(d.glob("*.md"))]
    return out


def read_node(slug_or_relpath: str) -> str:
    """노드 본문 읽기. 'concepts/transformer' 또는 'concepts/transformer.md' 모두 허용."""
    _require()
    rel = slug_or_relpath if slug_or_relpath.endswith(".md") else slug_or_relpath + ".md"
    f = (KB_PATH / rel).resolve()
    if KB_PATH.resolve() not in f.parents:           # 경로 이탈 방지
        raise ValueError(f"path escapes knowledge base: {slug_or_relpath}")
    return f.read_text(encoding="utf-8")


def search(pattern: str, *, limit: int = 50) -> list[tuple[str, str]]:
    """노드 본문 단순 텍스트 검색. (relpath, 매칭 라인) 튜플 목록 반환.

    어휘 기반 1차 검색(시맨틱/벡터 검색은 향후 확장 항목 — 리뷰 리포트 P3 참조).

    **알려진 결함 — limit 이 폴더 순서를 편든다.** 아래 루프는 SEARCH_DIRS 를
    순서대로 훑다가 limit 을 채우면 그 자리에서 반환한다. concepts 가 먼저라
    `search("PPO", limit=30)` 은 30건 전부 concepts 를 돌려준다. limit=200
    에서야 references 21건이 보인다. 즉 **기본 limit 으로는 뒤쪽 폴더가
    사실상 보이지 않는다.**

    고치려면 폴더별로 고르게 걷거나(라운드로빈) 전부 모은 뒤 자르면 되는데,
    후자는 limit 이 막으려던 비용을 되살린다. 근거 조회(`retrieve`)는 이
    함수가 아니라 `load_graph()` 로 후보를 뽑으므로 **근거의 구성에는 영향이
    없다** — 실측으로 확인했다. 그래서 급하지 않다고 보고 남겨 둔다.
    """
    _require()
    needle = pattern.lower()
    hits: list[tuple[str, str]] = []
    for cat in search_dirs():
        for p in (KB_PATH / cat).glob("*.md"):
            try:
                for line in p.read_text(encoding="utf-8").splitlines():
                    if needle in line.lower():
                        hits.append((f"{cat}/{p.stem}", line.strip()))
                        if len(hits) >= limit:
                            return hits
            except OSError:
                continue
    return hits


def search_docs(pattern: str) -> list[tuple[str, str]]:
    """본문에 pattern 이 든 문서를 **모두**, 문서마다 처음 맞은 줄 하나로 돌려준다(화면의 본문 검색용).

    search() 는 줄을 세어 50줄에서 끊으므로 "PPO" 가 511건에 있어도 14건만 나왔다(12-22 실측).
    전부 훑어도 1,400건에 0.5초라 자르지 않는다.
    """
    _require()
    needle = pattern.strip().lower()
    if not needle:
        return []
    hits: list[tuple[str, str]] = []
    for cat in search_dirs():
        for p in sorted((KB_PATH / cat).glob("*.md")):
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            line = next((ln for ln in text.splitlines() if needle in ln.lower()), None)
            if line is not None:
                hits.append((f"{cat}/{p.stem}", line.strip()))
    return hits


# ---------------------------------------------------------------------------
# GraphRAG — 그래프 순회 기반 검색
# ---------------------------------------------------------------------------
# 어휘 검색은 질의어가 본문에 그대로 있는 문서만 찾는다. 그래서 "PPO와 GRPO 차이"를
# 물으면 comparisons/grpo-vs-ppo.md 는 찾아도, 그 비교가 전제하는 actor-critic·
# value-function 은 놓친다. graph.json 의 엣지를 한두 홉 따라가면 그 전제들이 딸려온다.
# 이것이 이 저장소를 GraphRAG "자료원"이 아니라 실제 GraphRAG 로 쓰는 부분이다.

_GRAPH_CACHE: dict | None = None
_GRAPH_MTIME: float | None = None

# 홉 거리에 따른 점수 감쇠. 2홉까지만 의미 있게 본다.
_HOP_DECAY = 0.45
# 엣지 종류별 가중치 — frontmatter related 는 저자가 명시적으로 건 링크라
# 본문 [[wikilink]] 보다 신뢰도가 높다.
_EDGE_WEIGHT = {"related": 1.0, "wikilink": 0.8}

# ── 수렴 가점: 그래프가 **실제로 기여하게** 만드는 값 ────────────────────
#
# 종전에는 한 노드에 여러 씨앗에서 도달해도 `max()` 로 가장 큰 하나만
# 남겼다. 그러면 **공통 이웃이라는 사실이 버려진다** — 그리고 그것이
# 그래프를 쓰는 거의 유일한 이유다.
#
# 2026-11-13 실측, "서튼과 바르토가 같이 쓴 책":
#
#     씨앗   sutton-richard 6.50 · barto-andrew 1.49 · sutton-rl-book 1.37
#     결과   1위 sutton-richard, 2~8위는 전부 sutton-richard 의 1홉 이웃(2.92 동점)
#            정답 sutton-rl-book 은 2.34(authored-by 경로) 로 9위 → limit 밖
#
# 답은 그래프에 있었다. `sutton-rl-book` 은 **두 사람 모두의 1홉 이웃**이고
# 씨앗에도 들어 있었다. 세 방향에서 증거가 모였는데, max() 가 그중 하나만
# 보고 나머지를 버렸다. 한 씨앗에서만 온 이웃 일곱 개가 그것을 밀어냈다.
#
# 그래서 합산한다 — 가장 큰 기여를 그대로 두고, **나머지 기여를 가중해
# 더한다.** 여러 곳에서 모인 것이 한 곳에서 온 것보다 앞서야 한다.
# 전부 더하면(β=1.0) 이웃이 많은 허브가 질의와 무관하게 올라오므로 0.5다.
#
# 이것이 RAG 와 GraphRAG 의 실질적 차이다. 저장 구조도 홉수도 아니다 —
# **그래프 구조가 점수에 들어가는가**다. 홉수를 1→3 으로 늘려 봐도
# 평가 25건에서 좋아진 것 0건·나빠진 것 0건이었다(같은 날 실측).
_CONVERGE = 0.5


def load_graph(*, force: bool = False) -> dict:
    """graph/graph.json 로드 (mtime 기반 캐시). 없으면 빈 그래프를 돌려준다."""
    global _GRAPH_CACHE, _GRAPH_MTIME
    try:
        mtime = GRAPH_PATH.stat().st_mtime
    except OSError:
        return {"nodes": {}, "edges": []}
    if force or _GRAPH_CACHE is None or _GRAPH_MTIME != mtime:
        import json
        try:
            _GRAPH_CACHE = json.loads(GRAPH_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"nodes": {}, "edges": []}
        _GRAPH_MTIME = mtime
    return _GRAPH_CACHE


def graph_available() -> bool:
    """그래프를 실제로 순회할 수 있는지."""
    return bool(load_graph().get("nodes"))


# 한국어 조사. 줄기를 덧붙일 때만 쓴다 — 원 토큰은 그대로 남긴다.
_JOSA1 = "이가은는을를의에와과도로만랑야며"
_JOSA2 = ("에서", "에게", "으로", "이란", "라는", "처럼", "부터", "까지",
          "보다", "한테", "에는", "에도", "으론", "이라", "라고", "에선")
_HANGUL_ONLY = __import__("re").compile(r"^[가-힣]+$")


def _tokenize(text: str) -> list[str]:
    import re
    raw = [t for t in re.split(r"[^0-9A-Za-z가-힣_.-]+", text.lower()) if t]
    # 한국어는 조사가 붙어 'ppo와'·'grpo의' 처럼 나온다. 원 토큰을 그대로 두되
    # 안에 든 라틴/숫자 덩어리를 따로 떼어내지 않으면 slug 'ppo' 와 매칭되지 않는다.
    out: list[str] = []
    for t in raw:
        out.append(t)
        for part in re.findall(r"[0-9A-Za-z_.-]{2,}", t):
            if part != t:
                out.append(part)
        for part in re.findall(r"[가-힣]{2,}", t):
            if part != t:
                out.append(part)
        # 한글 토큰은 **조사째로** 들어온다. 라틴 덩어리는 위에서 떼어냈지만
        # 순한글은 통째라 'ppo와' 는 잡히고 '서튼이' 는 안 잡혔다 —
        # 2026-11-12 "서튼이 누구야" 0건, "역전파가 뭐야" 0건. 별칭 '서튼' ·
        # '역전파' 가 바로 옆에 있는데도다. 줄기를 **덧붙인다**(바꾸지 않는다).
        if len(t) >= 3 and _HANGUL_ONLY.match(t):
            for suf in _JOSA2:
                if len(t) >= 4 and t.endswith(suf):
                    out.append(t[:-2]); break
            else:
                if t[-1] in _JOSA1:
                    out.append(t[:-1])
    return out


def _adjacency() -> dict[str, list[tuple[str, str]]]:
    """무방향 인접 리스트 {slug: [(이웃, 엣지종류), ...]}."""
    g = load_graph()
    adj: dict[str, list[tuple[str, str]]] = {}
    for e in g.get("edges", []):
        src, dst, kind = e.get("src"), e.get("dst"), e.get("type", "related")
        if not src or not dst:
            continue
        adj.setdefault(src, []).append((dst, kind))
        adj.setdefault(dst, []).append((src, kind))   # 역방향도 문맥이다
    return adj


def neighbors(slug: str, *, hops: int = 1) -> dict[str, tuple[int, str]]:
    """slug 에서 hops 이내 이웃. {이웃slug: (홉수, 엣지종류)} (자기 자신 제외)."""
    adj = _adjacency()
    seen: dict[str, tuple[int, str]] = {}
    frontier = [slug]
    for depth in range(1, max(1, hops) + 1):
        nxt: list[str] = []
        for node in frontier:
            for nb, kind in adj.get(node, []):
                if nb == slug or nb in seen:
                    continue
                seen[nb] = (depth, kind)
                nxt.append(nb)
        frontier = nxt
        if not frontier:
            break
    return seen


_EXP_CACHE: dict[str, dict] | None = None
_EXP_MTIME: float | None = None


def _experience_nodes() -> dict[str, dict]:
    """축적본을 graph.json 노드와 같은 모양으로. {slug: {title, path, type}}

    그래프 파일에는 넣지 않는다. graph.json 은 위키 파이프라인의 산출물이라
    다음 재생성 때 우리가 끼워 넣은 것이 사라진다. 여기서만 들고 있는다.
    """
    global _EXP_CACHE, _EXP_MTIME
    imported_dirs = import_dirs()
    cats = EXPERIENCE_DIRS + INJECTED_DIRS + imported_dirs
    dirs = [KB_PATH / d for d in cats]
    mtime = 0.0
    # 그래프가 바뀌면 '그래프에 없는 것' 도 바뀐다. 가져오기 폴더가 생기고 지워지면 뿌리가 바뀐다.
    for d in dirs + [GRAPH_PATH, KB_PATH / IMPORTS_ROOT]:
        try:
            mtime = max(mtime, d.stat().st_mtime)
        except OSError:
            continue
    if _EXP_CACHE is not None and _EXP_MTIME == mtime:
        return _EXP_CACHE

    in_graph = set(load_graph().get("nodes") or {})
    # 가져온 글은 위키 파일과 이름이 같으면 뺀다. 그래프만 보면 안 된다 — 그래프가 없는 위키
    # (처음 쓰는 사람)에서 가져온 `home` 이 concepts/home 을 가렸다(12-21 시험).
    wiki_stems: set[str] = set()
    if imported_dirs:
        for cat in SEARCH_DIRS:
            dd = KB_PATH / cat
            if dd.is_dir():
                wiki_stems.update(p.stem for p in dd.glob("*.md"))
    out: dict[str, dict] = {}
    for cat, d in zip(cats, dirs):
        if not d.is_dir():
            continue
        injected = cat in INJECTED_DIRS
        imported = cat in imported_dirs
        for p in sorted(d.glob("*.md")):
            if injected and p.stem in in_graph:
                continue                   # 파이프라인이 이미 노드로 만든 글 — 그 메타가 더 낫다
            if imported and (p.stem in in_graph or p.stem in wiki_stems or p.stem in out):
                continue                   # 이름이 같으면 위키 문서(또는 먼저 가져온 글)가 이긴다
            title = p.stem.replace("-", " ")
            tags: list[str] = []
            try:
                head = p.read_text(encoding="utf-8")[:600 if imported else 400]
                for i, line in enumerate(head.splitlines()):
                    if imported and i > 0 and line.strip() == "---":
                        break                      # 머리말 끝 — 본문의 'title:' 은 읽지 않는다
                    if line.startswith("title:") and title == p.stem.replace("-", " "):
                        title = line.split(":", 1)[1].strip() or title
                        if not imported:
                            break
                    elif imported and line.startswith("tags:") and "[" in line:
                        tags = [t.strip().strip("'\"") for t in line.split("[", 1)[1].rstrip("]").split(",")
                                if t.strip()][:12]
            except OSError:
                pass
            title = title.strip('"').strip("'")
            if imported:
                out[p.stem] = {"title": title, "path": f"{cat}/{p.name}", "type": "imported",
                               "tags": tags + ["가져온노트"], "weight": IMPORTED_WEIGHT}
                continue
            out[p.stem] = ({"title": title, "path": f"{cat}/{p.name}",
                            "type": "article", "tags": ["읽을거리"]} if injected else
                           {"title": title, "path": f"{cat}/{p.name}",
                            "type": "experience", "tags": ["축적", "프로젝트"]})
    _EXP_CACHE, _EXP_MTIME = out, mtime
    return out


# ── 짧은 영문 낱말은 낱말 경계로만 맞춘다 (2026-12-10, 진실성 1단계 A06) ──────────
# "SWE-bench Pro" 의 'pro' 가 backpropagation·probability·prompt-engineering 의 slug·제목
# 앞머리·가운데에 부분 일치로 각 7.0점을 받아 정답(harness-adapters-for-all-2026)을 6위로
# 밀었다. 세 글자 이하 영문·숫자 낱말은 앞뒤가 영문·숫자가 아닐 때만 맞은 것으로 본다.
# 네 글자부터는 그대로 둔다 — 'grpo' 가 'veilgrpo' 에 맞는 것처럼 붙여 쓴 이름이 많다.
_SHORT_ASCII = re.compile(r"^[a-z0-9]{1,3}$")


def _hit(t: str, hay: str) -> bool:
    if _SHORT_ASCII.match(t):
        return re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", hay) is not None
    return t in hay


def _score_meta(terms: list[str], slug: str, meta: dict, query: str = "") -> float:
    """slug·제목·태그 매칭 점수. 그래프 노드와 축적본에 같은 자를 댄다.

    `query` 는 **원문 질의**다. 선언된 이름이 여러 낱말로 된 구(句)일 때
    토큰 단위 비교로는 못 잡기 때문에 따로 받는다 — 아래 '구 일치' 참조.
    """
    title = str(meta.get("title") or slug).lower()
    tags = " ".join(str(t) for t in (meta.get("tags") or [])).lower()
    # 별칭은 **저자가 선언한 또 하나의 이름**이다. 제목과 같은 자로 잰다.
    #
    # 2026-11-12 에 큐레이션 91건에 한국어 이름을 달았다(add_korean_aliases.py).
    # 그 전에는 "서튼이 누구야" 가 0건, "트랜스포머 어텐션" 이 1홉 이웃으로만
    # 걸렸다 — 코퍼스가 영어라 한국어 질의어가 닿을 자리가 없었기 때문이다.
    # 여기서 별칭을 보지 않으면 그 작업이 카탈로그에만 남고 검색에는 안 쓰인다.
    aliases = " ".join(str(a) for a in (meta.get("aliases") or [])).lower()
    alias_set = {str(a).strip().lower() for a in (meta.get("aliases") or [])}
    slug_l = slug.lower()
    # 긴 이름 안에서 두 글자가 맞은 것은 **약한 증거**다. 경험 노드의 slug 는
    # 한글 문장 통째라 60자가 넘고(`강화학습-최신-트렌드-서베이-월드-모델-및-로봇-…`),
    # 그 안에 '모델' 이 들어 있다는 이유로 대기질 질의에서 1등을 했다. 짧고
    # 정확한 이름이 이겨야 한다 — 24자까지는 제값, 그보다 길면 비례해 깎는다.
    dilute = min(1.0, 24.0 / max(len(slug_l), 1))
    t_dilute = min(1.0, 40.0 / max(len(title), 1))
    s = 0.0
    for t in terms:
        if _hit(t, slug_l):
            s += 3.0 * dilute
        if _hit(t, title):
            s += 2.5 * t_dilute
        if _hit(t, aliases):
            s += 2.5
        # ── 선언된 이름과 **정확히** 같은 경우 ────────────────────────
        #
        # 부분 일치와 전체 일치는 증거의 세기가 다르다. "강화학습" 이
        # `concepts/rl` 의 별칭과 **글자 그대로 같다**면, 그것은 긴 보고서
        # 제목 안에 그 네 글자가 들어 있는 것과 비교할 수 없는 증거다.
        #
        # 2026-11-13 실측: "강화학습 기초" 질의에서
        #     llm-강화학습-학습-위키-및-로드맵-단계별-학습-로드맵   3.30
        #     rl (별칭 '강화학습')                                2.50
        # 부분 일치가 전체 일치를 눌렀다. 희석 계수를 더 세게 주는 방법도
        # 있으나, 그러면 긴 이름이 전부 안 걸리게 되어 반대쪽이 망가진다.
        # 정확히 같은 것을 **올리는** 쪽이 부작용이 없다.
        if t in alias_set:
            s += 4.0
        if t == slug_l:
            s += 4.0
        if _hit(t, tags):
            s += 1.5

    # ── 경험 노드는 큐레이션 노드와 **동급이 아니다** ────────────────────
    #
    # `type: experience` 는 지난 세션에 **AI 가 낸 산출물**이다. 사람이
    # 검증한 개념 문서와 같은 저울에 올리면 두 가지 이유로 이긴다:
    # ① slug 와 제목이 한글 문장 통째라서 흔한 말이 많이 들어 있고,
    # ② 수가 많다(2026-11-13 현재 raw/projects 등 50건 이상).
    #
    # 이 때문에 같은 사고가 두 번 났다 — 11-12 "힌턴 논문" 질의에서
    # `지식베이스-논문-노드-품질-점검…` 류가 1~3등을 먹었고, 같은 날
    # 대기질 질의에서도 경험 노드가 올라왔다. 희석 계수로 두 번 막았으나
    # 부분 일치가 쌓이면 다시 넘어온다.
    #
    # 지우지는 않는다 — 지난 산출물에는 쓸 내용이 있다. 다만 **둘 다
    # 걸렸을 때는 검증된 쪽이 먼저 나와야** 한다. 0.65 는 경험 노드가
    # 단독으로 걸릴 때는 여전히 올라오되, 개념 문서와 맞붙으면 지는 값이다.
    # ── 구(句) 일치: 선언된 이름이 질의에 통째로 들어 있다 ──────────────
    #
    # 별칭은 한 낱말이 아닐 때가 많다 — `llm-agent` 의 별칭은 "LLM 에이전트",
    # `llm-evaluation` 은 "LLM 평가" 다. 질의 "LLM 에이전트는 무엇을 하나" 의
    # 토큰은 ['llm', '에이전트는', '에이전트'] 이고, 그중 어느 것도 "llm
    # 에이전트" 와 **같지 않다.** 그래서 위의 정확 일치 보너스가 안 걸리고,
    # 2026-11-13 실측에서 정답이 5위에 머물렀다(상위 3위 안에 못 들어옴).
    #
    # 질의에 그 이름이 **그대로 적혀 있다**면 토큰이 어떻게 쪼개졌든 강한
    # 증거다. 세 글자 이상만 본다 — 두 글자는 우연히 들어가기 쉽다.
    if query:
        q = " ".join(str(query).lower().split())
        for a in alias_set:
            if len(a) >= 3 and a in q:
                s += 4.0
                break
        if len(slug_l) >= 3 and slug_l.replace("-", " ") in q:
            s += 2.0

    # ── 경험 노드는 큐레이션 노드와 **동급이 아니다** ────────────────────
    #
    # `type: experience` 는 지난 세션에 **AI 가 낸 산출물**이다. 사람이
    # 검증한 개념 문서와 같은 저울에 올리면 두 가지 이유로 이긴다:
    # ① slug 와 제목이 한글 문장 통째라서 흔한 말이 많이 들어 있고,
    # ② 수가 많다(2026-11-13 현재 raw/projects 등 50건 이상).
    #
    # 이 때문에 같은 사고가 두 번 났다 — 11-12 "힌턴 논문" 질의에서
    # `지식베이스-논문-노드-품질-점검…` 류가 1~3등을 먹었고, 같은 날
    # 대기질 질의에서도 경험 노드가 올라왔다. 희석 계수로 두 번 막았으나
    # 부분 일치가 쌓이면 다시 넘어온다.
    #
    # 지우지는 않는다 — 지난 산출물에는 쓸 내용이 있다. 다만 **둘 다
    # 걸렸을 때는 검증된 쪽이 먼저 나와야** 한다. 0.65 는 경험 노드가
    # 단독으로 걸릴 때는 여전히 올라오되, 개념 문서와 맞붙으면 지는 값이다.
    if str(meta.get("type") or "") == "experience":
        s *= 0.65
    return s


# ── 최신성 질의 ──────────────────────────────────────────────────────
#
# "최근 동향" 은 의미 질의가 아니라 **시간 질의**다. 코사인 유사도에는 시간
# 축이 없으므로, 일반적인 질의에 가장 가까운 것은 특정 논문이 아니라 일반적인
# 개념 노트가 된다 — 검색이 틀린 게 아니라 맞게 동작한 결과다.
#
# 실측: "2026년 10월 LLM 동향" 으로 물었을 때 색인된 arXiv 논문 49편 중
# **0편**이 걸리고 `llm`, `llm-engineering`, `slm-vs-llm`, `korean-llm-training`
# 같은 개념 노트만 올라왔다. 그 상태로 "최근 동향 보고서" 를 쓰게 하면 근거
# 없이 쓰거나 반려를 반복한다.
_RECENCY_RE = re.compile(
    r"최근|요즘|동향|근황|트렌드|신규|새로\s*나온|최신|"
    r"recent|latest|trend|state[-\s]of[-\s]the[-\s]art|sota|"
    r"20\d\d\s*년|20\d\d-\d\d")


def is_recency_query(query: str) -> bool:
    """이 질문이 '새로 나온 것' 을 묻고 있는가."""
    return bool(_RECENCY_RE.search(query or ""))


def _ref_yymm(meta: dict) -> str:
    """arXiv ID 에서 연월을 뽑는다. 없으면 빈 문자열.

    `http://arxiv.org/abs/2606.25960v1` 의 `2606` 이 2026년 6월이다. 노드
    메타에 수집 날짜 필드가 따로 없어 이것이 유일하게 믿을 만한 시간 정보다.
    """
    for src in meta.get("sources") or []:
        m = re.search(r"arxiv\.org/abs/(\d{2})(\d{2})\.", str(src))
        if m:
            return m.group(1) + m.group(2)
    return ""


def recent_refs(limit: int = 40) -> list[tuple[str, str]]:
    """최신순 arXiv 참고문헌 [(slug, yymm), ...]."""
    out = []
    for slug, meta in (load_graph().get("nodes") or {}).items():
        if "arxiv" not in [str(t).lower() for t in (meta.get("tags") or [])]:
            continue
        ym = _ref_yymm(meta)
        if ym:
            out.append((slug, ym))
    out.sort(key=lambda x: x[1], reverse=True)
    return out[:limit]


def recent_relevant(query: str, *, pool: int = 40, limit: int = 4) -> dict[str, float]:
    """최신 논문 중에서 질의와 뜻이 가까운 것.

    순서가 중요하다 — **최신성으로 먼저 좁히고, 그 안에서 관련성으로 고른다.**
    반대로 하면 전체 코퍼스에서 관련성으로 좁히게 되어 다시 개념 노트가
    올라온다(그게 고치려는 증상이다).

    임베딩을 쓸 수 없으면 최신순 그대로 돌려준다 — "최근 것" 이라는 요구는
    그래도 지켜지고, 관련성은 하류의 근거 강제가 거른다.
    """
    cand = recent_refs(pool)
    if not cand:
        return {}
    try:
        import kb_embed
        ranked = kb_embed.rank(KB_PATH, query, limit=pool * 2, min_sim=0.0)
        scored = [(ranked.get(sl, 0.0), sl) for sl, _ in cand]
        scored.sort(reverse=True)
        return {sl: round(sc, 4) for sc, sl in scored[:limit]}
    except Exception:  # noqa: BLE001
        return {sl: 0.0 for sl, _ in cand[:limit]}


# 임베딩 몫으로 떼어 두는 자리 수. 어휘가 잡음으로 전부를 채우는 것을 막는다.
EMBED_SEATS = 2
# 임베딩 씨앗의 점수 배율.
#
# 전에는 `0.001 * v` 였다. 자리는 떼어 줬지만 **점수를 0.0005 로 만들어**
# 최종 정렬에서 맨 뒤로 보냈다. 자리를 주고 순위를 뺏으면 안 준 것과 같다.
#
# 실측(2026-11-11) "대기질 모델 배출량 어떻게 만드나":
#   어휘  5.50 강화학습-최신-트렌드-서베이…  ← "모델" 한 글자가 맞은 것
#         2.50 slm-vs-llm · faq-context-window · faq-self-attention
#   임베딩 0.0006 smoke-model  ← **정답인데 꼴찌**
# 그 결과 limit=8 에 어휘 4건과 그 1홉 이웃 4건이 차고, 정답은 잘렸다.
# bge-m3 자체는 멀쩡했다 — smoke-model 0.551 · cleanair 0.546 · cmaq 0.475.
#
# 3.0 을 쓰면 유사도 0.55 → 1.65 가 된다. 이 값은 **직접 어휘 매치(2.5)보다
# 낮고, 어휘 매치의 1홉 이웃(≈0.45×부모=1.12)보다 높다.** 순서가 이렇게 된다:
#   직접 어휘 매치  >  임베딩 직접 매치  >  어휘 매치의 이웃
# 저자가 "이 문서의 주제" 라고 선언한 것(슬러그·제목)이 여전히 가장 강하고,
# 뜻으로 찾은 것이 남의 이웃보다는 앞선다.
EMBED_WEIGHT = 3.0
# 이번 조회에서 임베딩이 뽑은 씨앗. 근거 문구를 바르게 적기 위한 것뿐이다.
_LAST_EMBED_SEEDS: set[str] = set()
# 최신성 질의일 때 최신 논문에 떼어 주는 자리 수.
RECENT_SEATS = 3


# ── 뜻을 지지 않는 낱말 ────────────────────────────────────────────────
#
# 2026-11-12 실측. "대기질 모델에서 배출량 자료는 어떻게 만드나" 를 물으면
# 1·2등이 `faq-context-window` · `faq-self-attention` 이었다(2.50점, "질의어
# 직접 매치"). 맞은 낱말은 **"어떻게"** 하나다 — 그 두 문서의 제목이
# "…는 어떻게 동작하나요?" 이기 때문이다. 정답인 `smoke-model` 은 임베딩이
# 1.65 로 올려 두었는데 그 아래로 밀렸다.
#
# 두 가지로 막는다.
#
#   ① 아래 목록 — 의문사·조사·군말. 코퍼스에 드물게 나타나므로 빈도로는
#      못 잡는다. 한국어 질의에서 이것들이 제목에 우연히 맞는 일이 잦다.
#   ② 문서빈도(_informative) — "모델" 처럼 **흔해서** 못 가르는 낱말.
#      목록으로 관리하면 분야가 바뀔 때마다 손봐야 하므로 재서 버린다.
_STOPWORDS = {
    # 의문·요청
    "어떻게", "무엇", "뭐야", "뭔가", "뭐지", "어떤", "어느", "언제", "어디",
    "누구", "알려줘", "알려", "설명", "정리", "요약", "말해", "보여줘", "찾아",
    "what", "how", "why", "when", "where", "who", "which", "tell", "explain",
    # 관계·군말
    "차이", "비교", "관련", "대해", "대한", "이란", "라는", "하는", "되는",
    "있는", "없는", "같은", "위해", "통해", "경우", "때문", "정도", "부분",
    "내용", "자료", "방법", "사용", "그리고", "하지만", "그런", "이런",
    "하나", "한다", "된다", "이다", "에서", "으로", "에게", "까지",
    "논문", "문서", "개념", "정보",
    # "온톨로지를 자동으로 만드는 논문" 에 "자동" 하나 맞은 텔레그램 발송 스크립트가 1위였다(12-22)
    "자동", "자동으로", "만드는", "만드",
    "the", "and", "for", "with", "about", "into", "from", "this", "that",
    "does", "can", "are", "was", "were", "has", "have", "its", "but",
}

# 이 비율보다 많은 노드에 나타나면 가르는 힘이 없다고 본다.
# 920 노드 기준 15% = 138건. "모델" 이 여기 걸린다.
_DF_MAX_RATIO = 0.15


def _informative(terms: list[str]) -> list[str]:
    """제목·태그·slug 에 너무 흔히 나오는 낱말을 떨군다.

    전부 떨어지면 **원래 목록을 그대로 돌려준다** — 거르다가 질의를 통째로
    없애면 "자료 0건" 이 되는데, 그것은 거름의 목적이 아니다.
    """
    # 경험 노드(지난 세션 보고서)도 같이 센다. 이쪽 slug 는 한글 문장이라
    # '논문'·'개념' 같은 말이 수십 번 나온다 — 2026-11-12 "힌턴 논문" 질의에서
    # `지식베이스-논문-노드-품질-점검…` 류 셋이 5.50 으로 1~3등을 먹고 정작
    # `hinton-geoffrey`(2.50)가 밀렸다. 맞은 낱말은 "논문" 하나였다.
    nodes = dict(load_graph().get("nodes") or {})
    nodes.update(_experience_nodes())
    if not nodes:
        return terms
    limit = max(8, int(len(nodes) * _DF_MAX_RATIO))
    df: dict[str, int] = {t: 0 for t in terms}
    for slug, meta in nodes.items():
        # 점수를 매길 때 보는 자리(_score_meta)와 **같은 자리**를 세야 한다.
        # 별칭을 빼고 세면 '모델' 의 빈도가 낮게 나와 걸러지지 않고, 그 결과
        # 대기질 질의에 `slm-vs-llm`(별칭 "소형 대 대형 언어모델")이 올라왔다.
        hay = (slug + " " + str(meta.get("title") or "") + " "
               + " ".join(str(x) for x in (meta.get("aliases") or [])) + " "
               + " ".join(str(x) for x in (meta.get("tags") or []))).lower()
        for t in terms:
            if _hit(t, hay):
                df[t] += 1
    kept = [t for t in terms if df[t] <= limit]
    return kept or terms


def _seed_scores(query: str, *, max_seeds: int = 6) -> dict[str, float]:
    """어휘 매칭으로 씨앗 노드와 점수를 뽑는다.

    slug·제목 매치를 태그보다 높게 본다 — 저자가 그 문서의 주제라고 선언한 것이라서다.
    제목·태그로 아무것도 못 찾을 때만 본문까지 훑는다(느리므로 폴백).
    """
    # ── 같은 낱말을 두 번 세지 않는다 ────────────────────────────────
    #
    # `_tokenize` 는 조사를 뗀 줄기를 **덧붙여** 돌려주므로 중복이 생긴다.
    # "작은 모델과 큰 모델 비교" → ['작은', '모델과', '모델', '모델'].
    # `_score_meta` 가 terms 를 순회하며 더하므로 '모델' 이 **두 배**로
    # 집계된다. 2026-11-13 실측: 별칭에 '모델' 이 든 `cleanair-model`,
    # `cmaq-model`, `cmaq-io-architecture` 가 전부 5.00 으로 1~3등을 먹고
    # 정답 `slm-vs-llm` 이 밀렸다.
    #
    # 질의에서 한 낱말을 몇 번 썼는지는 **그 낱말의 중요도가 아니다.**
    # 사장님이 "모델" 을 두 번 쓴 것은 비교 대상이 둘이기 때문이고,
    # 그 문서가 두 배로 관련 있다는 뜻이 아니다. 순서는 유지한다.
    seen: set[str] = set()
    terms = [t for t in _tokenize(query)
             if len(t) >= 2 and t not in _STOPWORDS
             and not (t in seen or seen.add(t))]
    if not terms:
        return {}
    terms = _informative(terms)
    scores: dict[str, float] = {}

    # 사람이 정리한 노드 + 우리가 쌓은 경험. 같은 자로 잰다.
    for pool in (load_graph().get("nodes") or {}, _experience_nodes()):
        for slug, meta in pool.items():
            s = _score_meta(terms, slug, meta, query) * float(meta.get("weight", 1.0))
            if s:
                scores[slug] = max(scores.get(slug, 0.0), s)
    titled = max(scores.values(), default=0.0)      # 제목·태그·별칭으로 맞은 가장 센 점수

    if not scores:
        # 제목·태그로 못 찾으면 본문까지 훑는다. search() 는 구절을 통째로
        # 찾으므로 여러 단어짜리 질의는 늘 0건이 된다 — 낱말로 나눠 던진다.
        for t in terms:
            for relpath, _line in search(t, limit=12):
                key = relpath.split("/")[-1]
                scores[key] = scores.get(key, 0.0) + 1.0

    # ── 자리 배분 ────────────────────────────────────────────────────
    #
    # 후보가 셋이고, 셋 다 혼자서는 못 믿는다.
    #
    #   어휘   저자가 "이 문서의 주제" 라고 선언한 것. 가장 강한 신호지만,
    #          질의가 한국어고 코퍼스가 영어면 0점이 나기 일쑤다. 실측 —
    #          "로봇 조작 정책 학습" 에 `korean-llm-training`(틀림)을 집었다.
    #   최신   "최근 동향" 은 시간 질의다(위 주석 참고).
    #   임베딩 뜻으로 찾지만 **관련성을 판정하지는 못한다** — kb_embed.MIN_SIM
    #          주석의 측정에서 무관 질의가 관련 질의보다 높게 나왔다.
    #
    # 어휘가 **하나도** 못 찾았으면 나머지도 쓰지 않는다. 무조건 빈 자리를
    # 채웠더니 "식당 메뉴판 디자인" 에 `muzero-2020` 같은 6건이 올라왔고,
    # 그게 "[근거 자료 — 실제로 조회한 데이터]" 로 프롬프트에 들어갔다.
    # 없는 근거를 만들어 내는 것이다 — 자료 0건이 정직하다.
    if not scores:
        return {}

    lex = sorted(scores.items(), key=lambda kv: -kv[1])

    # 중복 판정은 **뽑고 나서** 한다. 처음엔 `slug not in scores` 로 걸렀는데,
    # 최신 논문이 어휘 후보 40건 안에 이미 들어 있어서 전부 탈락했다. 후보에
    # 있다는 것과 선정됐다는 것은 다르다 — 어휘가 찾아 놓고 떨어뜨린 것을
    # "이미 찾았으니 됐다" 로 읽으면 안 된다.
    recent = list(recent_relevant(query, limit=RECENT_SEATS)) \
        if is_recency_query(query) else []

    emb: list[tuple[str, float]] = []
    try:
        import kb_embed
        # 하한 없이 받는다. 빈 결과가 "임베딩을 못 썼다" 는 뜻 하나만 갖게 하려는 것이다(아래 _off_topic).
        near = sorted(kb_embed.rank(KB_PATH, query, limit=EMBED_SEATS * 2, min_sim=-1.0).items(),
                      key=lambda kv: -kv[1])
        if near and _off_topic(query, terms, titled, near[0][1]):
            return {}
        emb = [(s, v) for s, v in near if v >= kb_embed.MIN_SIM]
    except Exception:  # noqa: BLE001
        pass      # 임베딩이 없으면 어휘와 최신만으로 간다

    # 최신성 질의면 자리를 **더한다**. "최근 동향" 에 개념 노트("LLM 이란
    # 무엇인가") 다섯 건은 아무것도 보태지 않는다 — 그 질문의 답은 새로
    # 나온 논문에 있다. 빼앗아 끼우면 맥락이 사라지므로 늘린다. 분량 상한은
    # build_context 의 budget_chars 가 따로 지킨다.
    cap = max_seeds + (RECENT_SEATS if recent else 0)
    out: dict[str, float] = {}

    def take(items, n: int, *, lexical: bool = False) -> None:
        """자리를 n개까지 채운다. 이미 앉은 것은 **자리를 더 쓰지 않되
        점수는 더 높은 쪽으로 올린다.**

        예전에는 이미 앉아 있으면 `continue` 로 건너뛰었다. 그러면 두 경로가
        **같이 찾은** 문서가 먼저 들어온 쪽의 점수로 굳는다. 임베딩이 자리를
        먼저 잡으므로, 어휘가 같은 문서에 16.00 을 줘도 임베딩의 1.70 이
        남는다 — 그리고 최종 정렬이 점수순이니 **가장 근거가 좋은 문서가
        가장 아래로 내려간다.**

        2026-11-13 실측, "LLM 에이전트는 무엇을 하나":
            llm             13.00  (어휘만 — '에이전트' 는 없다)
            llm-engineering  9.50
            llm-evaluation   9.50
            llm-agent        1.70  ← 어휘 16.00 을 버리고 임베딩 값을 쓴 결과
        정답이 4등 밑으로 밀렸다. 두 경로가 모두 가리킨 것이 가장 확실한데
        그것이 벌점을 받고 있었다.
        """
        got = 0
        for item in items:
            if got >= n or len(out) >= cap:
                break
            slug, val = item if isinstance(item, tuple) else (item, 0.002)
            if slug in out:
                if val > out[slug]:
                    out[slug] = val
                    if lexical:
                        # 어휘가 이겼다면 질의어가 그 문서에 **실제로 있다**.
                        # 근거를 "뜻이 가까움" 이라고 적으면 거짓이 된다.
                        _LAST_EMBED_SEEDS.discard(slug)
                continue
            out[slug] = val
            got += 1

    take(recent, RECENT_SEATS)                               # 새로 나온 것
    before = set(out)
    take([(sl, EMBED_WEIGHT * v) for sl, v in emb], EMBED_SEATS)  # 뜻이 가까운 것
    # 어느 씨앗이 **뜻으로** 뽑힌 것인지 기록해 둔다. 근거를 "질의어 직접
    # 매치" 라고 적으면 거짓이다 — 질의어는 그 문서에 없다.
    _LAST_EMBED_SEEDS.clear()
    _LAST_EMBED_SEEDS.update(set(out) - before)
    take(lex, cap, lexical=True)                             # 나머지는 어휘가
    _promote_strong_embed(out, emb, describing=len(query.split()) >= DESCRIBING_WORDS)
    return out


# ── 위키에 없는 이야기면 자료를 붙이지 않는다(2026-12-23) ─────────────────
#
# "내일 서울에 비가 오는지 알려 줘" 에 MoE 논문이, "바닷가 식당 추천해 줘" 에 조각보 설계 문서가
# "실제로 조회한 자료" 로 붙었다. '하는지'·'만한' 같은 군말이 본문이나 제목에 맞은 것이다.
# 무관한 질문 20개를 재니 20개 모두 자료가 붙었다. 군말 목록을 늘리는 것으로는 끝이 없다.
# 유사도만으로는 못 가른다("서튼이 누구야" 0.37). 그러나 그런 질문은 제목·별칭이 6.5 이상으로 맞는다.
# 그래서 **뜻도 멀고(0.45 미만) 제목도 스친 정도(3.0 미만)** 일 때만 없다고 한다.
OFF_TOPIC_SIM = float(os.environ.get("KB_OFF_TOPIC_SIM", "0.45"))
OFF_TOPIC_TITLE = 3.0


def _off_topic(query: str, terms: list[str], titled: float, sim: float) -> bool:
    if sim >= OFF_TOPIC_SIM or titled >= OFF_TOPIC_TITLE:
        return False
    if len(query.split()) < 4:
        return False          # 이름 하나만 물은 짧은 질문은 뜻 벡터가 약하다. 본문에 적힌 것이 맞을 수 있다
    # 영문·숫자가 든 말(제품·모델 이름, 번호)도 뜻 벡터가 약하다. 글자가 맞은 쪽을 믿는다
    return not any(re.search(r"[a-z0-9]", t) for t in terms)


# ── 뜻이 아주 가까운 임베딩 씨앗은 2등으로 올린다(2026-12-10) ─────────────
#
# 한국어로 **설명만** 하고 이름은 대지 않는 질의 — "관찰을 가리는 GRPO 변형",
# "활성화 크기를 보고 중요한 가중치를 보호하는 4비트 양자화". 답은 영어 제목
# 논문(VeilGRPO·AWQ)인데, 어휘는 질의 속 흔한 개념어(GRPO·강화학습·양자화)로
# 개념 노트를 집고 그 점수가 7~22점이다. 임베딩은 정답을 **1등으로** 찾지만
# 점수가 3.0×유사도 ≈ 2점이라 언제나 5등 밖이었다. 12-10 실측 10건 중 임베딩
# 1위 7건이 최종 5위 이하, 3건은 10위 밖. 보보의 첨부(상위 3건)에는 한 번도
# 못 들어갔다.
#
# 1등은 건드리지 않는다 — 저자가 선언한 이름이 맞은 것이 여전히 가장 강한
# 증거다(이 파일 위쪽의 함정 질의들). 뜻이 **분명히** 가까운 것 하나만 그
# 바로 아래에 앉힌다. 기준 0.55 는 실측에서 정답이 0.56~0.73 이었던 데서
# 골랐다(MIN_SIM 0.35 는 "자리를 줄 만한가", 이것은 "순위를 올릴 만한가" 라
# 더 높다). 유사도만으로는 무관한 1등을 못 거른다 — 아래 EMBED_GAP.
# 측정: kb_eval.py 의 CROSS_CASES(한→영 설명 20건) hit@3 20% → 70%.
EMBED_STRONG = float(os.environ.get("KB_EMBED_STRONG", "0.55"))
# 유사도만으로는 부족하다. "온톨로지를 자동으로 만드는 논문과 그 상위 개념" 에
# 무관한 자율주행 논문이 0.552 로 1등이었다 — 다만 2등과 0.002 차이였다.
# 비슷비슷한 것 중 하나가 우연히 위에 선 것이지 "이것이다" 가 아니다.
# 정답 6건은 2등과 0.040~0.186 벌어졌고, kb_eval 의 우연한 1등들은
# 0.002~0.024 였다. 그 사이 0.03 으로 자른다.
EMBED_GAP = float(os.environ.get("KB_EMBED_GAP", "0.03"))
# 이만큼 길게 물으면 이름을 대지 않고 **설명하는** 질의로 본다. 짧은 질의("RAG 검색 품질 평가")는
# 낱말이 맞은 문서가 대개 옳아서, 차이가 작은 임베딩 1위에게 자리를 주면 오히려 나빠졌다(12-23).
DESCRIBING_WORDS = 6


def _promote_strong_embed(out: dict[str, float],
                          emb: list[tuple[str, float]], *, describing: bool = False) -> None:
    if len(out) < 2 or not emb:
        return
    slug, sim = emb[0]
    runner = emb[1][1] if len(emb) > 1 else 0.0
    if sim < EMBED_STRONG or slug not in out:
        return
    if sim - runner < EMBED_GAP:
        if not describing:
            return
        # 가깝기는 한데 2등과 비슷비슷하다. 2등 자리까지는 못 주고 3등에만 앉힌다(12-23).
        # 전에는 아무것도 안 해서, 정답이 뜻으로 1위인데도 새 논문 하나가 차이를 0.030 에서
        # 0.028 로 줄이자 5위 밖으로 떨어졌다. 위키가 자랄 때마다 경계에 선 것이 이렇게 흔들린다.
        _seat(out, slug, 2)
        return
    _seat(out, slug, 1)          # 1등 바로 아래


def _seat(out: dict[str, float], slug: str, pos: int) -> None:
    """slug 를 pos 번째(0부터) 자리로 올린다. 이미 그 위면 그대로 둔다.

    바로 윗자리 점수 × 0.99 만 주면 모자랐다. 어휘 점수는 같은 값이 흔해서 2~5등이 동점이면
    그 0.99 배는 6등이 된다(12-23 실측: 뜻으로 1위인 논문이 5위에 남았다). 밀려난 것들도 같이 낮춘다.
    """
    order = sorted(out, key=lambda s: -out[s])
    if len(order) <= pos or order.index(slug) <= pos:
        return
    order.remove(slug)
    out[slug] = out[order[pos - 1]] * 0.99
    for s in order[pos:]:
        if out[s] >= out[slug]:
            out[s] = out[slug] * 0.99


def _strip_front(text: str) -> str:
    """YAML 머리말을 뗀다. 본문이 어디서 시작하는지가 중요하다."""
    t = text.lstrip()
    if not t.startswith("---"):
        return text
    end = t.find("\n---", 3)
    return t[end + 4:].lstrip() if end != -1 else text


# 질의는 한국어, 코퍼스는 영어 논문이다. 번역 없이 세면 "지연"은 delay 를 쓴
# 문단에서 0점이 되고, 결국 문서 앞부분이 실린다. 아래는 그 간극만 메우는
# 최소 사전 — 검색 대상을 넓히는 게 아니라, 이미 고른 문서 안에서 어느 구간을
# 실을지 정할 때만 쓴다.
_KO_EN = {
    "지연": ["delay", "latency"], "지터": ["jitter"], "핸드오프": ["handoff"],
    "비동기": ["asynchronous", "async"], "동기": ["synchronous"],
    "성공률": ["success rate"], "베이스라인": ["baseline"], "기준선": ["baseline"],
    "지표": ["metric"], "평가": ["evaluation", "evaluate"], "실험": ["experiment"],
    "결과": ["results"], "비교": ["comparison", "compared"], "제거": ["ablation"],
    "충돌": ["collision"], "개입": ["intervention"], "안전": ["safety", "safe"],
    "추론": ["inference"], "학습": ["training", "learning"], "미세조정": ["fine-tuning"],
    "어댑터": ["adapter"], "정책": ["policy"], "보상": ["reward"],
    "제어": ["control"], "궤적": ["trajectory"], "조작": ["manipulation"],
    "로봇": ["robot"], "보행": ["locomotion"], "파지": ["grasp"],
    "시뮬레이터": ["simulation", "simulator"], "시뮬레이션": ["simulation"],
    "실물": ["real-world"], "실기": ["real-world"], "데이터셋": ["dataset"],
    "파라미터": ["parameter"], "확산": ["diffusion"], "강화학습": ["reinforcement learning"],
    "모방학습": ["imitation learning"], "세계모델": ["world model"],
    # 자율주행 (2026-10-23 추가)
    #
    # 이 사전이 비어 있어서 생긴 일: "자율주행 서베이" 아이디어에서
    # research._terms() 가 뽑은 검색어가 `['references', 'ID', 'results']`
    # 였다. arXiv 에 그걸로 물어 무관한 논문 8건이 왔고, 계획 수립기는 그
    # 8건만 보고 **"자율주행 관련 논문이 없다"** 고 결론냈다 — 같은 순간
    # 위키 조회는 자율주행 논문 4건을 제대로 가져오고 있었는데도.
    #
    # 이 사전 주석이 예고한 그대로다: "두 벌로 갈리면 위키에서는 찾는데
    # arXiv 에서는 못 찾는 상태가 된다."
    "자율주행": ["autonomous driving", "self-driving"],
    "자율차": ["autonomous vehicle"], "자율주행차": ["autonomous vehicle"],
    "인지": ["perception"], "지각": ["perception"],
    "경로계획": ["path planning", "motion planning"],
    "주행": ["driving"], "차선": ["lane"], "차량": ["vehicle"],
    "센서융합": ["sensor fusion"], "센서 융합": ["sensor fusion"],
    "라이다": ["lidar"], "레이더": ["radar"], "점군": ["point cloud"],
    "조감도": ["bird's-eye view"], "객체검출": ["object detection"],
    "객체 검출": ["object detection"], "서베이": ["survey"],
    "관측": ["observation"], "행동": ["action"], "청크": ["chunk"],
}


def _expand(terms: set[str]) -> set[str]:
    """한국어 질의어에 영어 대응어를 얹는다. 원래 어휘는 그대로 둔다."""
    out = set(terms)
    for t in terms:
        for ko, ens in _KO_EN.items():
            if ko in t:          # 조사가 붙은 '지연을'·'성공률이' 까지 잡는다
                out.update(ens)
    return out


def _relevant_slice(text: str, query: str, max_chars: int) -> str:
    """질의어가 가장 많이 나오는 구간을 잘라 준다.

    앞에서부터 자르면 논문 전문에서는 표지와 초록만 실린다. 우리가 알고 싶은
    것은 대개 방법 절이다. 창을 옮겨 가며 질의어가 가장 많은 곳을 고른다.
    """
    body = _strip_front(text)
    if len(body) <= max_chars:
        return body
    terms = _expand({t for t in _tokenize(query) if len(t) >= 2})
    if not terms:
        return body[:max_chars]

    # 한 덩어리로 실으면 초록이든 방법이든 **하나만** 들어온다. 논문에서 알고
    # 싶은 것은 대개 둘 이상 — 무엇을 하겠다는 것(초록·방법)과 그래서 얼마나
    # 좋아졌는가(실험·표)가 서로 다른 절에 떨어져 있다. 같은 예산을 반으로
    # 나눠 겹치지 않는 상위 두 구간을 싣는다.
    win = max_chars // 2
    low = body.lower()
    step = max(200, win // 4)
    scored: list[tuple[float, int]] = []
    for start in range(0, max(1, len(body) - win + 1), step):
        seg = low[start:start + win]
        scored.append((sum(seg.count(t) for t in terms), start))
    scored.sort(key=lambda x: (-x[0], x[1]))
    if not scored or scored[0][0] <= 0:
        return body[:max_chars]

    picked: list[int] = []
    for score, start in scored:
        if score <= 0:
            break
        if any(abs(start - p) < win for p in picked):
            continue          # 겹치면 같은 내용을 두 번 싣는 셈이다
        picked.append(start)
        if len(picked) == 2:
            break

    parts: list[str] = []
    prev_end = 0
    for start in sorted(picked):
        # 문단 중간에서 시작하지 않게 줄 경계로 당기되, 가까울 때만 당긴다.
        # 줄바꿈이 멀면(긴 한 문단) 예전 코드는 rfind 가 -1 을 줘서 문서 맨
        # 앞으로 되돌아갔다 — 고르고도 앞부분을 싣는 꼴이었다.
        nl = body.rfind("\n", max(0, start - 300), start)
        cut = nl + 1 if nl != -1 else start
        if cut > prev_end:
            parts.append("…(생략)\n" if prev_end else "…(앞부분 생략)\n")
        parts.append(body[cut:cut + win])
        prev_end = cut + win
    if prev_end < len(body):
        parts.append("\n…(뒷부분 생략)")
    return "".join(parts)


def retrieve(
    query: str,
    *,
    hops: int = 1,
    limit: int = 8,
    include_body: bool = True,
    max_chars: int = 4000,
) -> list[dict]:
    """GraphRAG 검색 — 씨앗(어휘) 노드에서 그래프로 확장한 뒤 점수순 문서 목록.

    반환 항목: {slug, path, title, type, score, hop, why, body?}
    `why` 는 이 문서가 왜 선택됐는지에 대한 사람이 읽을 수 있는 사유(근거 추적용).
    그래프가 없으면 씨앗만 돌려주므로, 어휘 검색으로 자연히 열화된다.
    """
    _require()
    seeds = _seed_scores(query)
    if not seeds:
        return []

    nodes = dict(load_graph().get("nodes") or {})
    # 축적본은 그래프에 없으므로 여기서 합쳐 둔다. 엣지가 없어 늘 0홉이다.
    for slug, meta in _experience_nodes().items():
        nodes.setdefault(slug, meta)
    # 기여를 **모은다**. 버리지 않는다 — 여러 방향에서 모인 증거가
    # 한 방향에서 온 증거보다 강하다(위 _CONVERGE 주석 참고).
    # 항목: (점수, 사유, 홉)
    contrib: dict[str, list[tuple[float, str, int]]] = {}
    for slug, base in seeds.items():
        why = ("뜻이 가까움 (임베딩)" if slug in _LAST_EMBED_SEEDS
               else "질의어 직접 매치")
        contrib.setdefault(slug, []).append((base, why, 0))

    if graph_available() and hops > 0:
        for slug, base in seeds.items():
            src_title = (nodes.get(slug) or {}).get("title", slug)
            for nb, (depth, kind) in neighbors(slug, hops=hops).items():
                gain = base * (_HOP_DECAY ** depth) * _EDGE_WEIGHT.get(kind, 0.8)
                contrib.setdefault(nb, []).append(
                    (gain, f"{src_title} 에서 {depth}홉 ({kind})", depth))

    scored: dict[str, dict] = {}
    for slug, items in contrib.items():
        items.sort(key=lambda it: -it[0])
        top_score, top_why, top_hop = items[0]
        extra = sum(s for s, _, _ in items[1:])
        why = top_why
        if len(items) > 1:
            # 몇 곳에서 모였는지 **밝힌다.** 근거 추적이 이 시스템의 핵심이고,
            # "왜 이것이 1위인가" 가 설명되지 않으면 사람이 믿지 못한다.
            why = f"{top_why} + {len(items) - 1}곳에서 더 수렴"
        scored[slug] = {"score": top_score + _CONVERGE * extra,
                        "hop": top_hop, "why": why}

    out: list[dict] = []
    for slug, info in sorted(scored.items(), key=lambda kv: -kv[1]["score"])[:limit]:
        meta = nodes.get(slug) or {}
        rel = meta.get("path") or ""
        if not rel:
            # 본문 폴백으로 잡힌 씨앗은 slug 만 있고 경로가 없다. 그대로 두면
            # 제목만 있고 내용이 빈 문서가 프롬프트에 들어간다.
            for cat in search_dirs():
                cand = KB_PATH / cat / f"{slug}.md"
                if cand.exists():
                    rel = f"{cat}/{slug}.md"
                    break
        doc = {
            "slug": slug,
            "path": rel,
            "title": meta.get("title") or slug,
            "type": meta.get("type") or "",
            "score": round(info["score"], 3),
            "hop": info["hop"],
            "why": info["why"],
        }
        if include_body and rel:
            try:
                doc["body"] = _relevant_slice(read_node(rel), query, max_chars)
            except (OSError, ValueError):
                doc["body"] = ""
        out.append(doc)
    return out


def build_context(query: str, *, hops: int = 1, limit: int = 6,
                  budget_chars: int = 12000) -> str:
    """retrieve() 결과를 LLM 프롬프트에 바로 넣을 수 있는 문자열로 조립.

    문서마다 출처 경로를 머리에 달아, 모델이 인용할 때 경로를 지어내지 않게 한다.
    """
    docs = retrieve(query, hops=hops, limit=limit, include_body=True,
                    max_chars=max(800, budget_chars // max(1, limit)))
    if not docs:
        return ""
    parts = [f"# 지식베이스 검색 결과 — 질의: {query}", ""]
    used = 0
    for d in docs:
        chunk = (
            f"## {d['title']}\n"
            f"- 출처: `{d['path']}`\n"
            f"- 선택 사유: {d['why']} (score {d['score']})\n\n"
            f"{d.get('body') or ''}\n"
        )
        if used + len(chunk) > budget_chars:
            break
        parts.append(chunk)
        used += len(chunk)
    return "\n".join(parts)


def inject(title: str, content: str, *, source_url: str = "", subdir: str = "articles") -> str:
    """원시 지식을 GraphRAG `raw/` 레이어에 SCHEMA 규약대로 저장. relpath 반환.

    Connect AI의 'Brain 주입'(P-Reinforce raw 레이어)에 해당. 이후 저장소의
    raw→concepts→wiki 파이프라인이 이를 구조화한다(별도 단계).
    """
    import re
    import hashlib
    import datetime
    _require()
    title = (title or "untitled").strip()
    # `[^a-z0-9-]` 로 걸러내면 한글이 통째로 사라져 제목이 무엇이든 "note" 가
    # 된다. 파일명이 곧 문서의 이름인 위키에서 note, note-2, note-3 은 이름이
    # 아니다. \w 는 유니코드를 포함하므로 한글이 살아남는다.
    slug = re.sub(r"[^\w-]+", "-", title, flags=re.UNICODE).strip("-_")[:60].lower() or "note"
    dest_dir = KB_PATH / "raw" / subdir
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / f"{slug}.md"
    i = 2
    while path.exists():
        path = dest_dir / f"{slug}-{i}.md"
        i += 1
    body = (content or "").strip() + "\n"
    sha = hashlib.sha256(body.encode("utf-8")).hexdigest()
    today = datetime.date.today().isoformat()
    # 제목을 **따옴표로 감싼다.** 제목에 콜론이 들어가면(사람이 쓰는 제목에는
    # 자주 들어간다 — "RL Survey: Policy, Imitation, …") YAML 이 그 줄을
    # 중첩 매핑으로 읽으려다 실패하고, **frontmatter 전체가 파싱되지 않는다.**
    # 그러면 title·type·tags 가 소비자 쪽에서 통째로 사라진다. 2026-11-13 에
    # raw/projects/ 5건이 이 상태로 발견되었다. type 도 함께 적는다 —
    # 없으면 그래프에 타입 미정으로 올라간다(같은 날 raw/articles 5건).
    def _q(v: str) -> str:
        return '"%s"' % str(v).replace("\\", "\\\\").replace('"', '\\"')

    front = (
        "---\n"
        f"title: {_q(title)}\n"
        "type: article\n"
        f"source_url: {_q(source_url)}\n"
        f"created: {today}\n"
        f"ingested: {today}\n"
        f"sha256: {sha}\n"
        "---\n\n"
    )
    path.write_text(front + body, encoding="utf-8")
    return str(path.relative_to(KB_PATH)).replace("\\", "/")


if __name__ == "__main__":
    print(f"KB_PATH = {KB_PATH}")
    print(f"available = {available()}")
    if available():
        nodes = list_nodes()
        print(f"nodes = {len(nodes)} ({sum(1 for n in nodes if n.startswith('concepts'))} concepts, "
              f"{sum(1 for n in nodes if n.startswith('entities'))} entities, "
              f"{sum(1 for n in nodes if n.startswith('comparisons'))} comparisons)")
        g = load_graph()
        print(f"graph = {len(g.get('nodes') or {})} nodes, "
              f"{len(g.get('edges') or [])} edges (available={graph_available()})")
        import sys
        q = " ".join(sys.argv[1:]) or "PPO와 GRPO 차이"
        print()
        print(f"--- retrieve({q!r}, hops=1) ---")
        for d in retrieve(q, hops=1, limit=8, include_body=False):
            print(f"  {d['score']:6.2f} h{d['hop']}  {d['path']:44} {d['why']}")
