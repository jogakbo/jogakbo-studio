"""jogakbo-kb v1 규격 시험. 진짜 지식베이스가 있을 때만 돈다(내용이 아니라 모양을 본다)."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("GRAPHRAG_KB_PATH", r"D:\jogakbo\knowledge-base")

import kb_api as k  # noqa: E402

HAVE = k.kb.available() and k.kb.graph_available()
ENVELOPE = {"ok", "truncated", "next", "elapsed_ms"}


def any_slug() -> str:
    nodes = k.kb.load_graph()["nodes"]
    return next(s for s, m in nodes.items() if m.get("type") == "concept")


@unittest.skipUnless(HAVE, "지식베이스 없음")
class Envelope(unittest.TestCase):
    def test_every_tool_returns_envelope(self):
        slug = any_slug()
        path = k.kb.load_graph()["nodes"][slug]["path"]
        for r in (k.search_nodes("강화학습", limit=2, hops=0), k.read_node(path, max_chars=500),
                  k.neighbors(slug, limit=3), k.resolve_citation(path, "존재하지않는문장입니다아")):
            self.assertTrue(ENVELOPE <= set(r), r)
            self.assertTrue(r["ok"])
            self.assertIsInstance(r["elapsed_ms"], int)

    def test_errors_have_code_and_hint_fields(self):
        for r in (k.search_nodes(""), k.search_nodes("x", hops=2), k.search_nodes("x", limit=99),
                  k.read_node("../../etc/passwd"), k.neighbors("없는-노드-xyz"),
                  k.neighbors(any_slug(), hops=3), k.neighbors(any_slug(), edge_types=["친구"])):
            self.assertFalse(r["ok"])
            self.assertTrue({"code", "message", "retryable", "hint"} <= set(r["error"]))


@unittest.skipUnless(HAVE, "지식베이스 없음")
class Source(unittest.TestCase):
    def test_hits_carry_source(self):
        for h in k.search_nodes("트랜스포머 어텐션", limit=3)["data"]["hits"]:
            self.assertEqual(set(h["source"]), {"path", "commit", "locator"})
            if h["source"]["locator"] != k.UNKNOWN:
                self.assertRegex(h["source"]["locator"], r"^L\d+-L\d+$")

    def test_read_range_and_truncation(self):
        slug = any_slug()
        path = k.kb.load_graph()["nodes"][slug]["path"]
        r = k.read_node(path, range="L1-L3")
        self.assertEqual(r["data"]["line_range"], "L1-L3")
        r = k.read_node(path, max_chars=200)
        self.assertLessEqual(len(r["data"]["body"]), 200)

    def test_citation_found_and_not_found(self):
        slug = any_slug()
        path = k.kb.load_graph()["nodes"][slug]["path"]
        lines = (k.kb.KB_PATH / path).read_text(encoding="utf-8").splitlines()
        line = next(x for x in lines[k._body_start(lines):] if len(x) > 40)  # noqa: SLF001
        r = k.resolve_citation(path, line[3:38])
        self.assertTrue(r["data"]["found"])
        self.assertEqual(r["data"]["locator"], r["data"]["source"]["locator"])
        r = k.resolve_citation(path, "이 문장은 어디에도 없는 지어낸 인용입니다")
        self.assertFalse(r["data"]["found"])
        self.assertEqual(r["data"]["locator"], k.UNKNOWN)


@unittest.skipUnless(HAVE, "지식베이스 없음")
class Graph(unittest.TestCase):
    def test_edge_filter_and_hub_skip(self):
        hub = max(k._degree().items(), key=lambda kv: kv[1])[0]  # noqa: SLF001
        r = k.neighbors(hub, edge_types=["related"], limit=50)["data"]
        self.assertTrue(all(n["edge_type"] == "related" for n in r["neighbors"]))
        two = k.neighbors(hub, hops=2, max_degree=5, limit=50)["data"]
        self.assertTrue(two["skipped_hubs"])
        for n in two["neighbors"]:
            self.assertIn(n["edge_source"]["origin"], {"frontmatter", "body", "citations.json", "computed"})

    def test_edge_line_holds_the_other_slug(self):
        # 2026-12-05: 'rl' 이 'url:' 줄에 걸리던 부분 일치를 막는다. 받은 줄에 상대가 낱말로 있어야 한다.
        import re
        r = k.neighbors("actor-critic", edge_types=["related", "wikilink"], limit=50)["data"]
        self.assertTrue(r["neighbors"])
        for n in r["neighbors"]:
            es = n["edge_source"]
            self.assertRegex(es["locator"], r"^L\d+-L\d+$")
            i = int(es["locator"][1:].split("-")[0])
            line = (k.kb.KB_PATH / es["path"]).read_text(encoding="utf-8").splitlines()[i - 1]
            other = n["slug"] if es["path"].endswith("actor-critic.md") else "actor-critic"
            self.assertRegex(line, r"(?<![\w-])" + re.escape(other) + r"(?![\w-])")
            self.assertFalse(line.startswith(("slug:", "title:")))



HAVE_PDF = HAVE and any((k.kb.KB_PATH / "raw" / "pdfs").glob("*.pdf"))


@unittest.skipUnless(HAVE_PDF, "PDF 없음")
class Pdf(unittest.TestCase):
    def test_search_gives_page_locator(self):
        r = k.search_pdf("experience replay", limit=3)
        self.assertTrue(ENVELOPE <= set(r) and r["ok"], r)
        for h in r["data"]["hits"]:
            self.assertRegex(h["source"]["locator"], r"^p\.\d+$")
            self.assertEqual(h["source"]["locator"], f"p.{h['page']}")
            self.assertTrue(h["pdf"].startswith("raw/pdfs/"))

    def test_word_boundary(self):
        # 'lora' 가 'exploration' 안에서 잡히면 안 된다.
        for h in k.search_pdf("lora", limit=10)["data"]["hits"]:
            self.assertRegex(h["snippet"].lower(), r"(?<![a-z])lora(?![a-z])")

    def test_read_page_and_errors(self):
        h = k.search_pdf("attention", limit=1)["data"]["hits"][0]
        r = k.read_pdf_page(h["pdf"], f"p.{h['page']}", max_chars=300)
        self.assertTrue(r["ok"])
        self.assertEqual(r["data"]["source"]["locator"], f"p.{h['page']}")
        self.assertLessEqual(len(r["data"]["content"]), 300)
        for bad in (k.read_pdf_page(h["pdf"], "3"), k.read_pdf_page("없는.pdf", "p.1"),
                    k.read_pdf_page(h["pdf"], "p.9999"), k.search_pdf("x", limit=0),
                    k.search_pdf("x", pdf="없는.pdf")):
            self.assertFalse(bad["ok"])

    def test_korean_query_hint(self):
        r = k.search_pdf("경험 재생 메모리")
        if not r["data"]["hits"]:
            self.assertIn("영어", r["data"].get("hint", ""))


if __name__ == "__main__":
    unittest.main()


HAVE_KIND = HAVE and any(v.get("kind") for v in k.kb.load_graph()["nodes"].values())


@unittest.skipUnless(HAVE_KIND, "자료 종류(kind)가 든 그래프 없음")
class Kind(unittest.TestCase):
    """12-10 자료 종류 필터: 걸면 그 종류만, 안 걸면 예전과 같다."""

    def test_filter_keeps_only_that_kind(self):
        r = k.search_nodes("MCP 와 CLI 비교", limit=5, kind="blog")
        self.assertTrue(r["ok"])
        hits = r["data"]["hits"]
        self.assertTrue(hits)
        self.assertTrue(all(h["kind"] == "blog" for h in hits))

    def test_several_kinds_and_spaces(self):
        hits = k.search_nodes("모델 비교", limit=8, kind=" blog , community ")["data"]["hits"]
        self.assertTrue(all(h["kind"] in ("blog", "community") for h in hits))

    def test_no_filter_is_unchanged_and_carries_kind(self):
        hits = k.search_nodes("GRPO", limit=5)["data"]["hits"]
        self.assertTrue(all("kind" in h for h in hits))
        # 개념 노드는 종류가 없다 — 빈 값으로 온다
        self.assertTrue(any(h["kind"] == "" for h in hits))

    def test_bad_kind_is_invalid_argument(self):
        r = k.search_nodes("x", kind="paper,잡지")
        self.assertFalse(r["ok"])
        self.assertEqual(r["error"]["code"], "invalid_argument")


@unittest.skipUnless(HAVE, "지식베이스 없음")
class LineKind(unittest.TestCase):
    """줄 단위 출처(2026-12-10): 논문 문서 안의 커뮤니티 수치는 줄 kind 가 community 여야 한다."""

    POCKET = "references/pocketrl-rlvr-single-rtx5090-2026.md"

    def _row(self, path, needle):
        body = (k.KB_PATH if hasattr(k, "KB_PATH") else k.kb.KB_PATH) / path
        lines = body.read_text(encoding="utf-8").splitlines()
        n = next(i + 1 for i, x in enumerate(lines) if needle in x)
        r = k.evidence(path, [n])
        self.assertTrue(r["ok"])
        return r["data"]["evidence"][0]

    def test_mixed_line_is_community(self):
        e = self._row(self.POCKET, "7.3시간\"은")
        self.assertEqual(set(e), {"path", "line", "text", "kind", "kind_from", "note"})
        self.assertEqual((e["kind"], e["kind_from"]), ("community", "line"))
        self.assertNotIn("〔kind:", e["text"])

    def test_paper_line_stays_paper(self):
        e = self._row(self.POCKET, "$4.71")
        self.assertEqual((e["kind"], e["kind_from"]), ("paper", "doc"))

    def test_table_row_tag(self):
        e = self._row("references/qwen4-35b-a3b-release.md", "AICrier(2차 기사")
        self.assertEqual(e["kind"], "news")
        self.assertTrue(e["text"].endswith("|"))

    def test_read_node_lists_odd_lines(self):
        d = k.read_node(self.POCKET)["data"]
        self.assertEqual(d["doc_kind"], "paper")
        self.assertIn("community", {x["kind"] for x in d["line_kinds"]})

    def test_citation_carries_kind(self):
        d = k.resolve_citation(self.POCKET, "게시글 쪽 표현이고 논문 수치가 아니다")["data"]
        self.assertTrue(d["found"])
        self.assertEqual(d["evidence"][0]["kind"], "community")
