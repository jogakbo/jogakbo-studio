"""화면의 본문 검색: 문서 수로 세고, 뒤쪽 폴더도 빠지지 않는다(12-22). 임시 위키만 쓴다."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import knowledge_base as kb  # noqa: E402


class SearchDocs(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        root = Path(t.name)
        for d in ("concepts", "references"):
            (root / d).mkdir()
        (root / "concepts" / "many.md").write_text("PPO 줄\n" * 80, encoding="utf-8")
        (root / "references" / "late.md").write_text("# 제목\n본문에 ppo 가 있다\n", encoding="utf-8")
        (root / "references" / "none.md").write_text("다른 이야기\n", encoding="utf-8")
        for p in (mock.patch.object(kb, "KB_PATH", root), mock.patch.object(kb, "_require", lambda: None),
                  mock.patch.object(kb, "search_dirs", lambda: ("concepts", "references", "없는폴더"))):
            p.start()
            self.addCleanup(p.stop)

    def test_one_row_per_document_across_folders(self):
        self.assertEqual(kb.search_docs(" PPO "),
                         [("concepts/many", "PPO 줄"), ("references/late", "본문에 ppo 가 있다")])

    def test_old_line_search_missed_the_later_folder(self):
        self.assertEqual({n for n, _ in kb.search("PPO")}, {"concepts/many"})

    def test_blank_finds_nothing(self):
        self.assertEqual(kb.search_docs("  "), [])


if __name__ == "__main__":
    unittest.main()
