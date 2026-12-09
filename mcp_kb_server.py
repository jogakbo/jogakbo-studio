"""jogakbo-kb MCP 서버 (stdio) — kb_api.py 의 도구 6개(위키 4 + PDF 원문 2)를 그대로 내놓는다.

    python mcp_kb_server.py            # Hermes 가 띄운다: secretary/config.yaml mcp_servers.jogakbo_kb

읽기 전용이다. 규격은 knowledge-base/concepts/jogakbo-mcp-server-spec-draft.md §2.
stdout 은 MCP 통신선이라, 도구가 실행되는 동안 print 는 전부 stderr 로 돌린다.
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ.setdefault("GRAPHRAG_KB_PATH", str(HERE.parent / "knowledge-base"))

# numpy 같은 C 확장을 도구 실행 스레드에서 처음 import 하면 Windows 에서 멈춘다(실측: 첫 검색이
# 영영 돌아오지 않았다). 그래서 시작할 때 주 스레드에서 다 불러 두고 그래프도 미리 올린다.
with contextlib.redirect_stdout(sys.stderr):
    import numpy  # noqa: F401
    import kb_api
    import kb_embed  # noqa: F401
    kb_api.kb.load_graph()
    import kb_pdf
    kb_pdf.pages()  # PDF 쪽 글 캐시를 미리 채운다(처음 한 번은 수 초)

from mcp.server.fastmcp import FastMCP  # noqa: E402

mcp = FastMCP("jogakbo-kb", instructions=(
    "조각보 지식베이스(위키·논문 요약) 조회 도구. 읽기 전용. 모든 결과에 source{path, commit, locator} 가 있다. "
    "답에 위키 내용을 쓸 때는 source.path 와 locator 를 함께 적는다. "
    "순서: search_nodes 로 찾고 → read_node 로 읽고 → 인용문은 resolve_citation 으로 확인한다. "
    "locator 가 '미확인' 이면 줄 위치를 지어내지 않는다."))


def _q(fn, *a, **k) -> str:
    """봉투를 JSON 글로 준다. 구조화 출력(outputSchema)은 쓰지 않는다 — 클라이언트마다 검증이 달라 깨진다."""
    with contextlib.redirect_stdout(sys.stderr):
        try:
            out = fn(*a, **k)
        except Exception as e:  # noqa: BLE001 — 모델에게는 봉투로 알린다
            out = {"ok": False, "error": {"code": "upstream_error", "message": str(e)[:300],
                                           "retryable": True, "hint": "잠시 뒤 다시 시도하세요"},
                    "truncated": False, "next": None, "elapsed_ms": 0}
    return json.dumps(out, ensure_ascii=False, default=str)


@mcp.tool()
def search_nodes(query: str, limit: int = 5, scope: str = "all", hops: int = 1,
                 kind: str = "") -> str:
    """위키에서 질의에 맞는 노드를 찾는다. 한국어·영어 모두 된다.

    query: 1~500자. limit: 1~20. scope: all|concepts|comparisons|entities|references.
    hops: 0(직접 맞는 것만) 또는 1(바로 연결된 노드까지).
    kind: 자료 종류로 좁히기, 쉼표로 여럿(예: "paper,docs"). paper(논문) book(책) news(기사)
      blog(블로그) community(커뮤니티) media(영상·SNS) docs(공식 문서) code(코드·모델) unknown.
      걸면 종류가 없는 노드(개념·비교·인물)는 빠진다. 비우면 거르지 않는다.
    각 hit 에 kind(자료 종류, 개념 노드는 ""), why(고른 이유), excerpt, source 가 있다.
    답할 때 출처 종류를 밝히고, 수치 근거는 paper·docs 를 먼저 쓴다.
    """
    return _q(kb_api.search_nodes, query, limit=limit, scope=scope, hops=hops, kind=kind)


@mcp.tool()
def read_node(path: str, range: str = "", max_chars: int = 8000) -> str:  # noqa: A002
    """위키 노드 본문을 읽는다. path 는 search_nodes 가 준 path (예: concepts/grpo.md).

    range: 'L10-L80' 처럼 줄 범위(선택). max_chars: 200~40000. 잘리면 truncated=true.
    """
    return _q(kb_api.read_node, path, range=range, max_chars=max_chars)


@mcp.tool()
def neighbors(slug: str, edge_types: list[str] | None = None, hops: int = 1, limit: int = 20) -> str:
    """한 노드와 연결된 노드를 본다. slug 는 search_nodes 의 slug.

    edge_types(선택): related, contrasts-with, is-a, uses, applies-to, wikilink, source, same-work,
    authored-by, cites, co-author, co-cites. hops: 1 또는 2. 각 이웃에 edge_source(연결이 적힌 곳)가 있다.
    """
    return _q(kb_api.neighbors, slug, edge_types=edge_types, hops=hops, limit=limit)


@mcp.tool()
def resolve_citation(path: str, quote: str) -> str:
    """인용문이 위키 원문에 실제로 있는지 확인하고 줄 위치를 준다. found=false 면 그 인용은 쓰지 않는다."""
    return _q(kb_api.resolve_citation, path, quote)


@mcp.tool()
def search_pdf(query: str, limit: int = 5, pdf: str = "") -> str:
    """논문 PDF 원문(raw/pdfs)에서 쪽 단위로 찾는다. 위키 요약에 없는 수치·표·문장을 확인할 때 쓴다.
    결과마다 pdf, page, snippet, source{path, locator:'p.N'}. pdf 를 주면 그 파일 안에서만 찾는다."""
    return _q(kb_api.search_pdf, query, limit, pdf)


@mcp.tool()
def read_pdf_page(pdf: str, page: str = "p.1", max_chars: int = 8000) -> str:
    """PDF 한 쪽의 원문을 읽는다. page 는 'p.N'. 인용할 때는 source.path 와 'p.N' 을 받은 그대로 적는다."""
    return _q(kb_api.read_pdf_page, pdf, page, max_chars)


if __name__ == "__main__":
    mcp.run()
