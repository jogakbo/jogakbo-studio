"""jogakbo-kb MCP 서버를 진짜 MCP 클라이언트로 띄워 도구 4개를 한 번씩 부른다.

    D:\\jogakbo\\hermes-agent\\venv\\Scripts\\python.exe tests\\mcp_kb_smoke.py
"""
import asyncio
import json
import os
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = Path(__file__).resolve().parent.parent / "mcp_kb_server.py"


async def main() -> int:
    params = StdioServerParameters(command=sys.executable, args=[str(SERVER)], env=dict(os.environ) if os.environ.get("SMOKE_FULL_ENV") else None)
    async with stdio_client(params, errlog=open(os.environ.get("SMOKE_ERRLOG", os.devnull), "w", encoding="utf-8")) as (r, w), ClientSession(r, w) as s:
        t = time.perf_counter()
        await s.initialize()
        tools = [x.name for x in (await s.list_tools()).tools]
        print("도구:", tools, f"(연결 {time.perf_counter() - t:.1f}초)")
        assert tools == ["search_nodes", "read_node", "neighbors", "resolve_citation",
                         "search_pdf", "read_pdf_page"], tools

        async def call(name, **kw):
            try:
                res = await asyncio.wait_for(s.call_tool(name, kw), 40)
            except BaseException as e:  # noqa: BLE001
                print("  call_tool 실패:", type(e).__name__, repr(e)[:500], flush=True)
                raise
            try:
                d = json.loads(res.content[0].text)
            except Exception:
                print("  응답 원문:", res, flush=True)
                raise
            print(f"- {name}: ok={d['ok']} {d.get('elapsed_ms')}ms")
            return d

        hit = (await call("search_nodes", query="PPO와 GRPO 차이", limit=3))["data"]["hits"][0]
        print("  ", hit["path"], hit["source"])
        node = (await call("read_node", path=hit["path"], max_chars=1500))["data"]
        line = next(x for x in node["body"].splitlines() if len(x) > 40)
        nb = (await call("neighbors", slug=hit["slug"], edge_types=["related"], limit=3))["data"]
        print("  ", [(n["slug"], n["edge_source"]["locator"]) for n in nb["neighbors"]])
        c = (await call("resolve_citation", path=hit["path"], quote=line[2:40]))["data"]
        print("   인용 확인:", c["found"], c["locator"])
        ph = (await call("search_pdf", query="experience replay", limit=2))["data"]["hits"][0]
        pg = (await call("read_pdf_page", pdf=ph["pdf"], page=ph["source"]["locator"], max_chars=500))["data"]
        print("   PDF:", ph["pdf"], ph["source"]["locator"], "→", pg["source"]["locator"])
        bad = await call("search_nodes", query="x", hops=3)
        assert not bad["ok"] and bad["error"]["code"] == "invalid_argument"
    print("통과")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
