"""jogakbo-kb v1 — 지식베이스 조회 도구 4개의 규격 구현.

MCP 서버·보보·스튜디오가 모두 이 함수들을 부른다. 저장소(지금은 graph.json 과 마크다운)는
이 뒤에 숨는다. 그래프 DB 로 바꿔도 반환 모양은 그대로여야 한다.

규격: knowledge-base/concepts/jogakbo-mcp-server-spec-draft.md §2 (v1 확정)

    search_nodes(query, limit=5, scope="all", hops=1, kind="")
    read_node(path, range="", max_chars=8000)
    neighbors(slug, edge_types=None, hops=1, limit=20, max_degree=60)
    resolve_citation(path, quote)
    evidence(path, lines)          # 근거 줄 {path, line, text, kind, kind_from, note} (12-10 줄 단위 출처)

모든 반환은 봉투 {ok, data|error, truncated, next, elapsed_ms} 이고, 자료를 돌려주는 곳마다
source{path, commit, locator} 가 붙는다. 모르는 것은 지어내지 않는다 — locator 를 못 찾으면
"미확인" 이다.
"""
from __future__ import annotations

import builtins
import importlib.util
import re
import sys
import time
from pathlib import Path

import knowledge_base as kb

_HERE = Path(__file__).resolve().parent
if str(_HERE / "shared_memory") not in sys.path:
    sys.path.insert(0, str(_HERE / "shared_memory"))
from checks import norm  # noqa: E402

UNKNOWN = "미확인"
# 자료 종류(source_kind). 위키 그래프가 references/ 노드에만 nodes[slug].kind 로 적는다
# (knowledge-base/scripts/source_kind.py 가 판정, 이름표 KIND_LABEL 과 같은 순서).
KINDS = ("paper", "book", "news", "blog", "community", "media", "docs", "code", "unknown")
KIND_LABEL = {"paper": "논문", "book": "책", "news": "기사", "blog": "블로그",
              "community": "커뮤니티", "media": "영상·SNS", "docs": "공식 문서",
              "code": "코드·모델", "unknown": "종류 미정"}


def _kinds(kind: str) -> tuple[set[str], str]:
    """'paper,docs' → ({'paper','docs'}, ''). 모르는 값이면 (빈 집합, 그 값)."""
    want = {k.strip().lower() for k in (kind or "").split(",") if k.strip()}
    bad = sorted(want - set(KINDS))
    return (set(), bad[0]) if bad else (want, "")


SCOPES = {"all": None, "concepts": ("concepts",), "comparisons": ("comparisons",),
          "entities": ("entities",), "references": ("references",)}
# 사람이 건 링크가 기계가 만든 연결보다 믿을 만하다. 이웃을 자를 때 이 순서로 남긴다.
EDGE_RANK = ["related", "contrasts-with", "is-a", "uses", "applies-to", "wikilink", "source",
             "same-work", "authored-by", "cites", "co-author", "co-cites"]
# 엣지마다 '어디에 적혀 있어서 생겼는가'. 원본 문서의 줄을 찾을 수 있는 것과 계산으로 생긴 것.
_EDGE_ORIGIN = {"related": "frontmatter", "contrasts-with": "frontmatter", "is-a": "frontmatter",
                "uses": "frontmatter", "applies-to": "frontmatter", "wikilink": "body",
                "source": "frontmatter", "same-work": "frontmatter", "authored-by": "frontmatter",
                "cites": "citations.json", "co-author": "computed", "co-cites": "computed"}


# ── 줄 단위 출처 종류 (2026-12-10, knowledge-base/scripts/line_kind.py · SCHEMA 「줄 단위 출처 표시」) ──
# 문서 종류(kind)만으로는 논문 문서 안에 섞인 커뮤니티 수치(PocketRL '7.3시간')를 못 가린다. 줄마다
# 꼬리표 〔kind:…〕 > 소제목 꼬리표 > frontmatter 출처 항목 > 문서 종류 순으로 정한다. 못 정하면 None.
_LK: object = None
_LK_CACHE: dict[str, tuple[float, list[dict]]] = {}


def _line_kind_mod():
    global _LK
    if _LK is None:
        try:
            spec = importlib.util.spec_from_file_location(
                "kb_line_kind", kb.KB_PATH / "scripts" / "line_kind.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _LK = mod
        except Exception:  # noqa: BLE001 — 위키 쪽 모듈이 없으면 문서 종류로만 답한다
            _LK = False
    return _LK or None


def _line_kinds(f: Path) -> list[dict]:
    rel = _rel(f)
    mt = f.stat().st_mtime
    hit = _LK_CACHE.get(rel)
    if hit and hit[0] == mt:
        return hit[1]
    mod = _line_kind_mod()
    text = f.read_text(encoding="utf-8", errors="replace")
    if mod:
        kinds = mod.line_kinds(text, rel)
    else:
        nk = ((kb.load_graph().get("nodes") or {}).get(f.stem) or {}).get("kind") or ""
        kinds = [{"kind": nk, "kind_from": "doc" if nk else "none", "note": ""}] * len(text.splitlines())
    _LK_CACHE[rel] = (mt, kinds)
    return kinds


def _rows(f: Path, nums: list[int], lines: list[str] | None = None) -> list[dict]:
    """근거 줄 — truth_verify 형식 {path, line, text, kind, kind_from, note}. line 은 1부터.
    text 는 꼬리표를 떼어 낸 줄(종류는 kind 에), kind 는 못 정하면 None(개념·비교 문서 등)."""
    lines = lines if lines is not None else f.read_text(encoding="utf-8", errors="replace").splitlines()
    kinds, rel = _line_kinds(f), _rel(f)
    mod = _line_kind_mod()
    out = []
    for n in nums:
        if not 1 <= n <= len(lines) or not lines[n - 1].strip():
            continue
        k = kinds[n - 1] if n - 1 < len(kinds) else {"kind": "", "kind_from": "none", "note": ""}
        text = mod.strip_tag(lines[n - 1]) if mod else lines[n - 1]
        row = {"path": rel, "line": n, "text": text.strip(), "kind": k["kind"] or None,
               "kind_from": k["kind_from"], "note": k.get("note") or ""}
        if lines[n - 1].lstrip().startswith("|"):
            # 표 줄이면 그 표의 머리 행 — 검증기가 칸의 수치가 어느 열 대상인지 본다(진실성 3단계)
            j = n - 1
            while j > 0 and lines[j - 1].lstrip().startswith("|"):
                j -= 1
            if j < n - 1:
                row["header"] = (mod.strip_tag(lines[j]) if mod else lines[j]).strip()
        out.append(row)
    return out


def _span(locator: str) -> list[int]:
    m = re.match(r"^L(\d+)-L(\d+)$", locator or "")
    return list(builtins.range(int(m.group(1)), int(m.group(2)) + 1)) if m else []


def evidence(path: str, lines: list[int] | str) -> dict:
    """경로와 줄 번호(목록 또는 'L10-L20') → 근거 줄들. 검증기(bridge/truth_verify)·라이트 보보용."""
    t0 = time.perf_counter()
    f = _safe(path or "")
    if not f:
        return _err(t0, "not_found", f"노드가 없습니다: {path}")
    nums = _span(lines) if isinstance(lines, str) else [int(x) for x in (lines or [])]
    loc = lines if isinstance(lines, str) else ""
    return _ok(t0, {"evidence": _rows(f, nums), "source": _src(_rel(f), loc)})


# ── 봉투 ────────────────────────────────────────────────────────────────
def _ok(t0: float, data: dict, truncated: bool = False, next_: str | None = None) -> dict:
    return {"ok": True, "data": data, "truncated": truncated, "next": next_,
            "elapsed_ms": int((time.perf_counter() - t0) * 1000)}


def _err(t0: float, code: str, message: str, hint: str = "", retryable: bool = False) -> dict:
    return {"ok": False, "error": {"code": code, "message": message, "retryable": retryable, "hint": hint},
            "truncated": False, "next": None, "elapsed_ms": int((time.perf_counter() - t0) * 1000)}


def commit() -> str:
    """지식베이스 저장소의 HEAD (짧은 해시). git 을 띄우지 않고 파일로 읽는다."""
    g = kb.KB_PATH / ".git"
    try:
        head = (g / "HEAD").read_text(encoding="utf-8").strip()
        if head.startswith("ref: "):
            ref = head[5:]
            f = g / ref
            if f.exists():
                return f.read_text(encoding="utf-8").strip()[:7]
            for line in (g / "packed-refs").read_text(encoding="utf-8").splitlines():
                if line.endswith(" " + ref):
                    return line[:7]
            return UNKNOWN
        return head[:7]
    except OSError:
        return UNKNOWN


def _src(path: str, locator: str = "", rev: str = "") -> dict:
    return {"path": path, "commit": rev or commit(), "locator": locator or UNKNOWN}


def _safe(path: str) -> Path | None:
    rel = path if path.endswith(".md") else path + ".md"
    f = (kb.KB_PATH / rel).resolve()
    return f if kb.KB_PATH.resolve() in f.parents and f.is_file() else None


def _rel(f: Path) -> str:
    return f.resolve().relative_to(kb.KB_PATH.resolve()).as_posix()


def _body_start(lines: list[str]) -> int:
    if lines and lines[0].strip() == "---":
        for i, x in enumerate(lines[1:], 1):
            if x.strip() == "---":
                return i + 1
    return 0


def _locate(lines: list[str], text: str) -> str:
    """text 의 첫 줄이 본문 몇 번째 줄에 있는가 → 'L시작-L끝'. 못 찾으면 미확인."""
    want = [norm(x) for x in text.splitlines() if len(norm(x)) >= 8]
    if not want:
        return UNKNOWN
    keys = [norm(x) for x in lines]
    for i in builtins.range(_body_start(lines), len(lines)):
        if keys[i] and (keys[i] == want[0] or (len(keys[i]) >= 8 and want[0] in keys[i])
                        or keys[i].startswith(want[0][:40])):
            return f"L{i + 1}-L{min(len(lines), i + len(text.splitlines()))}"
    return UNKNOWN


# ── 1. search_nodes ────────────────────────────────────────────────────
def search_nodes(query: str, limit: int = 5, scope: str = "all", hops: int = 1,
                 kind: str = "") -> dict:
    t0 = time.perf_counter()
    query = (query or "").strip()
    if not 1 <= len(query) <= 500:
        return _err(t0, "invalid_argument", "query 는 1~500자입니다", "질의를 짧게 다시 쓰세요")
    if not 1 <= int(limit) <= 20:
        return _err(t0, "invalid_argument", "limit 은 1~20 입니다", "limit 을 줄이세요")
    if scope not in SCOPES:
        return _err(t0, "invalid_argument", f"scope 는 {', '.join(SCOPES)} 중 하나입니다")
    if hops not in (0, 1):
        return _err(t0, "invalid_argument", "hops 는 0 또는 1 입니다",
                    "2홉부터는 그래프의 절반 가까이가 딸려 와 근거가 되지 않습니다. neighbors 를 쓰세요")
    kinds, bad = _kinds(kind)
    if bad:
        return _err(t0, "invalid_argument", f"kind 는 {', '.join(KINDS)} 중에서 쉼표로 고릅니다: {bad}")
    dirs = SCOPES[scope]
    nodes = kb.load_graph().get("nodes") or {}
    # 범위·종류를 걸면 잘려 나갈 몫까지 넉넉히 받아 둔다. 종류는 드문 것(블로그 9건/1,269)이
    # 있어서 더 넉넉히 받는다.
    pool = int(limit) * (12 if kinds else 4 if dirs else 1)
    docs = kb.retrieve(query, hops=hops, limit=pool, include_body=False)
    rev, hits = commit(), []
    for d in docs:
        path = d.get("path") or ""
        if dirs and not path.startswith(tuple(p + "/" for p in dirs)):
            continue
        nkind = (nodes.get(d.get("slug") or "") or {}).get("kind") or ""
        # 종류를 걸면 종류가 없는 노드(개념·비교·인물 등)는 뺀다
        if kinds and nkind not in kinds:
            continue
        why = d.get("why") or ""
        matched = "graph" if d.get("hop") else ("vector" if "임베딩" in why else "lexical")
        excerpt, loc, ev = "", "", []
        f = _safe(path) if path else None
        if f:
            text = f.read_text(encoding="utf-8", errors="replace")
            excerpt = kb._relevant_slice(text, query, 400).replace("…(앞부분 생략)\n", "")[:400]  # noqa: SLF001
            loc = _locate(text.splitlines(), excerpt)
            ev = _rows(f, _span(loc), text.splitlines())
        hits.append({"slug": d["slug"], "path": path, "title": d.get("title") or d["slug"],
                     "type": d.get("type") or "", "kind": nkind,
                     "score": round(float(d.get("score") or 0), 4),
                     "matched": matched, "why": why, "excerpt": excerpt, "evidence": ev,
                     "source": _src(path, loc, rev) if path else _src(d["slug"], "", rev)})
        if len(hits) >= int(limit):
            break
    return _ok(t0, {"hits": hits}, truncated=len(docs) > len(hits) and len(hits) >= int(limit))


# ── 2. read_node ───────────────────────────────────────────────────────
_RANGE = re.compile(r"^L(\d+)-L(\d+)$")


def read_node(path: str, range: str = "", max_chars: int = 8000) -> dict:  # noqa: A002 — 규격 이름
    t0 = time.perf_counter()
    f = _safe(path or "")
    if not f:
        return _err(t0, "not_found", f"노드가 없습니다: {path}", "search_nodes 로 경로를 먼저 찾으세요")
    if not 200 <= int(max_chars) <= 40000:
        return _err(t0, "invalid_argument", "max_chars 는 200~40000 입니다")
    lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
    a, b = 1, len(lines)
    if range:
        m = _RANGE.match(range.strip())
        if not m or int(m.group(1)) < 1 or int(m.group(1)) > int(m.group(2)):
            return _err(t0, "invalid_argument", "range 는 'L10-L80' 꼴입니다")
        a, b = int(m.group(1)), min(len(lines), int(m.group(2)))
    fm, body_from = {}, 0
    text = "\n".join(lines)
    if text.lstrip().startswith("---"):
        try:
            import yaml
            end = next(i for i, x in enumerate(lines[1:], 1) if x.strip() == "---")
            fm = yaml.safe_load("\n".join(lines[1:end])) or {}
            body_from = end + 1
        except Exception:  # noqa: BLE001 — 머리말이 깨져도 본문은 보여 준다
            fm = {}
    if not range:
        a = body_from + 1
    out, n, cut = [], 0, False
    for i in builtins.range(a - 1, b):
        if n + len(lines[i]) + 1 > int(max_chars):
            b, cut = i, True
            break
        out.append(lines[i])
        n += len(lines[i]) + 1
    rel = _rel(f)
    lk, mod = _line_kinds(f), _line_kind_mod()
    # 문서 종류와 다른 줄(꼬리표·소제목 꼬리표)만 따로 적는다. 나머지 본문 줄은 doc_kind 다.
    doc_k = mod.doc_kind(fm, rel) if mod else ""
    odd = [{"line": i + 1, "kind": lk[i]["kind"] or None, "kind_from": lk[i]["kind_from"],
            "note": lk[i].get("note") or ""}
           for i in builtins.range(a - 1, min(b, len(lk))) if lk[i]["kind_from"] in ("line", "section")]
    return _ok(t0, {"path": rel, "title": str(fm.get("title") or f.stem), "frontmatter": fm,
                    "doc_kind": doc_k or None, "line_kinds": odd,
                    "body": "\n".join(out), "line_range": f"L{a}-L{b}", "total_lines": len(lines),
                    "source": _src(rel, f"L{a}-L{b}")}, truncated=cut)


# ── 3. neighbors ───────────────────────────────────────────────────────
def _degree() -> dict[str, int]:
    return {k: len(v) for k, v in kb._adjacency().items()}  # noqa: SLF001


def neighbors(slug: str, edge_types: list[str] | None = None, hops: int = 1, limit: int = 20,
              max_degree: int = 60) -> dict:
    t0 = time.perf_counter()
    slug = (slug or "").strip().removesuffix(".md").rsplit("/", 1)[-1]
    nodes = kb.load_graph().get("nodes") or {}
    if slug not in nodes:
        return _err(t0, "not_found", f"그래프에 없는 노드입니다: {slug}", "search_nodes 의 slug 를 쓰세요")
    if hops not in (1, 2):
        return _err(t0, "invalid_argument", "hops 는 1 또는 2 입니다",
                    "3홉이면 그래프의 75% 이상이 딸려 옵니다")
    if not 1 <= int(limit) <= 50:
        return _err(t0, "invalid_argument", "limit 은 1~50 입니다")
    bad = [t for t in (edge_types or []) if t not in EDGE_RANK]
    if bad:
        return _err(t0, "invalid_argument", f"모르는 엣지 종류: {', '.join(bad)}",
                    f"쓸 수 있는 것: {', '.join(EDGE_RANK)}")
    allow = set(edge_types or EDGE_RANK)
    adj, deg = kb._adjacency(), _degree()  # noqa: SLF001
    found: dict[str, tuple[int, str, str]] = {}          # 이웃 → (홉, 엣지 종류, 거쳐 온 노드)
    frontier, hubs = [slug], []
    for depth in (1, 2)[:hops]:
        nxt = []
        for node in frontier:
            if depth > 1 and deg.get(node, 0) > max_degree:
                hubs.append(node)                         # 허브를 거쳐 가면 다 이어진다 — 건너뛴다
                continue
            for nb, kind in adj.get(node, []):
                if kind not in allow or nb == slug:
                    continue
                if nb in found:                           # 같은 홉에서 더 믿을 만한 엣지로 바꾼다
                    d0, k0, _ = found[nb]
                    if d0 == depth and EDGE_RANK.index(kind) < EDGE_RANK.index(k0):
                        found[nb] = (depth, kind, node)
                    continue
                found[nb] = (depth, kind, node)
                nxt.append(nb)
        frontier = nxt
    order = sorted(found.items(), key=lambda kv: (kv[1][0], EDGE_RANK.index(kv[1][1])
                                                  if kv[1][1] in EDGE_RANK else 99, kv[0]))
    rev, out = commit(), []
    for nb, (depth, kind, via) in order[:int(limit)]:
        meta, vmeta = nodes.get(nb) or {}, nodes.get(via) or {}
        out.append({"slug": nb, "title": meta.get("title") or nb, "path": meta.get("path") or "",
                    "type": meta.get("type") or "", "hop": depth, "edge_type": kind, "via": via,
                    "edge_source": _edge_source(via, nb, kind, vmeta, meta, rev)})
    return _ok(t0, {"slug": slug, "degree": deg.get(slug, 0), "neighbors": out,
                    "skipped_hubs": sorted(set(hubs))[:20], "total": len(found)},
               truncated=len(found) > len(out))


_EDGE_AT: dict = {"graph": None, "map": {}}


def _edge_at() -> dict[tuple[str, str, str], tuple[str, int]]:
    """(src, dst, 종류) → (줄이 있는 쪽 slug, 줄 번호). 그래프 생성기가 적어 둔 값(2026-12-05)."""
    g = kb.load_graph()
    if _EDGE_AT["graph"] is not g:
        m = {}
        for e in g.get("edges") or []:
            if e.get("line"):
                m[(e["src"], e["dst"], e["type"])] = (e["dst"] if e.get("at") == "dst" else e["src"],
                                                      int(e["line"]))
        _EDGE_AT.update(graph=g, map=m)
    return _EDGE_AT["map"]


def _word(token: str) -> re.Pattern:
    return re.compile(r"(?<![\w-])" + re.escape(token) + r"(?![\w-])", re.IGNORECASE)


def _edge_source(a: str, b: str, kind: str, ameta: dict, bmeta: dict, rev: str) -> dict:
    """엣지가 어디에 적혀 있는가.

    그래프 생성기가 적어 둔 줄을 쓴다. 그 뒤 문서가 고쳐졌을 수 있어서 그 줄에 상대가 아직
    있는지 확인하고, 없으면 같은 문서에서 상대 slug 를 **낱말로** 다시 찾는다. 그래도 없으면 미확인.
    (예전: 상대 slug 가 '들어 있는' 첫 줄 — 표본 15.5% 가 엉뚱한 줄이었다. 'rl' 이 'url:' 에 걸림)
    """
    origin = _EDGE_ORIGIN.get(kind, "computed")
    nodes = kb.load_graph().get("nodes") or {}
    if origin in ("frontmatter", "body"):
        at = _edge_at()
        for key in ((a, b, kind), (b, a, kind)):
            if key not in at:
                continue
            holder, n = at[key]
            other = key[1] if holder == key[0] else key[0]
            if kind == "authored-by":                     # 저자 줄에는 slug 가 아니라 이름이 있다
                other = (nodes.get(other) or {}).get("title") or other
            elif kind == "same-work":                     # 같은 식별자(arXiv 번호)가 적힌 줄이다
                other = (nodes.get(holder) or {}).get("identifier") or other
            f = _safe((nodes.get(holder) or {}).get("path") or "")
            if not f:
                continue
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
            pat = _word(other) if kind != "authored-by" else re.compile(
                r"\s+".join(map(re.escape, other.split())), re.IGNORECASE)
            if 1 <= n <= len(lines) and pat.search(lines[n - 1]):
                return {"origin": origin, **_src(_rel(f), f"L{n}-L{n}", rev)}
            for i, line in enumerate(lines, 1):           # 문서가 고쳐져 줄이 밀렸다
                if pat.search(line) and not line.startswith(("slug:", "title:")):
                    return {"origin": origin, **_src(_rel(f), f"L{i}-L{i}", rev)}
        return {"origin": origin, **_src(ameta.get("path") or a, "", rev)}
    if origin == "citations.json":
        return {"origin": origin, **_src("graph/citations.json", "", rev)}
    return {"origin": "computed", **_src("graph/graph.json", "", rev),
            "rule": "같은 저자" if kind == "co-author" else "같은 문헌을 함께 인용"}


# ── 4. resolve_citation ────────────────────────────────────────────────
def resolve_citation(path: str, quote: str) -> dict:
    t0 = time.perf_counter()
    f = _safe(path or "")
    if not f:
        return _err(t0, "not_found", f"노드가 없습니다: {path}")
    q = (quote or "").strip().strip("\"'“”‘’")
    if len(norm(q)) < 6:
        return _err(t0, "invalid_argument", "quote 가 너무 짧습니다 (글자·숫자 6자 이상)")
    lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
    rel, nq = _rel(f), norm(q)
    found = None
    for i, line in enumerate(lines):
        if q in line:
            found = ("exact", i, i)
            break
    if not found:                                    # 줄바꿈을 넘는 인용: 최대 4줄 창
        keys = [norm(x) for x in lines]
        for i in range(len(lines)):
            joined = ""
            for j in range(i, min(len(lines), i + 4)):
                joined += keys[j]
                if nq in joined:
                    found = ("normalized", i, j)
                    break
            if found:
                break
    if not found:
        return _ok(t0, {"found": False, "match": "none", "locator": UNKNOWN, "context": "",
                        "source": _src(rel, "")})
    kind, a, b = found
    ctx = "\n".join(lines[max(0, a - 1):min(len(lines), b + 2)])
    return _ok(t0, {"found": True, "match": kind, "locator": f"L{a + 1}-L{b + 1}", "context": ctx[:1200],
                    "evidence": _rows(f, list(builtins.range(a + 1, b + 2)), lines),
                    "source": _src(rel, f"L{a + 1}-L{b + 1}")})


# ── 5. search_pdf · read_pdf_page (규격 v1.1) ─────────────────────────────
# 위키 요약이 아니라 논문 PDF 원문에서 찾는다. locator 는 "p.N" (1부터).
_PAGE = re.compile(r"^p\.(\d+)$")


def search_pdf(query: str, limit: int = 5, pdf: str = "") -> dict:
    t0 = time.perf_counter()
    import kb_pdf
    query = (query or "").strip()
    if not 1 <= len(query) <= 500:
        return _err(t0, "invalid_argument", "query 는 1~500자입니다")
    if not 1 <= int(limit) <= 20:
        return _err(t0, "invalid_argument", "limit 은 1~20 입니다")
    name = Path(pdf).name if pdf else ""
    if name and name not in kb_pdf.pages():
        return _err(t0, "not_found", f"PDF 가 없습니다: {pdf}", "pdf 를 비우고 전체에서 찾으세요")
    rev = commit()
    hits = kb_pdf.search(query, int(limit), name)
    for h in hits:
        h["source"] = _src(h["pdf"], f"p.{h['page']}", rev)
    data = {"hits": hits, "pdf_count": len(kb_pdf.pages())}
    if not hits and re.search(r"[가-힣]", query):
        data["hint"] = "PDF 원문은 영어입니다. 영어 용어로 다시 찾으세요 (예: 경험 재생 → experience replay)"
    return _ok(t0, data)


def read_pdf_page(pdf: str, page: str = "p.1", max_chars: int = 8000) -> dict:
    t0 = time.perf_counter()
    import kb_pdf
    m = _PAGE.match(str(page).strip())
    if not m:
        return _err(t0, "invalid_argument", "page 는 'p.N' 형식입니다 (예: p.3)")
    if not 200 <= int(max_chars) <= 40000:
        return _err(t0, "invalid_argument", "max_chars 는 200~40000 입니다")
    got = kb_pdf.page_text(pdf or "", int(m.group(1)))
    if not got:
        return _err(t0, "not_found", f"그런 PDF 또는 쪽이 없습니다: {pdf} {page}",
                    "search_pdf 결과의 pdf·page 를 그대로 쓰세요")
    text, total = got
    n = int(m.group(1))
    rel = f"{kb_pdf.PDF_DIR}/{Path(pdf).name}"
    nxt = f"p.{n + 1}" if n < total else None
    return _ok(t0, {"pdf": rel, "page": n, "pages": total, "content": text[:int(max_chars)],
                    "source": _src(rel, f"p.{n}")}, truncated=len(text) > int(max_chars), next_=nxt)
