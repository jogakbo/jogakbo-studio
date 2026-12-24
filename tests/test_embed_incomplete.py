"""임베딩을 못 했으면 못 했다고 남는다(12-23). Ollama 가 꺼진 채 돈 작업이 'ok' 로 보고됐다."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import kb_embed  # noqa: E402

NODES = {"a": {"title": "가"}, "b": {"title": "나"}}


class Incomplete(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.kb = Path(t.name)

    def test_left_counts_what_was_not_embedded(self):
        with mock.patch.object(kb_embed, "embed", return_value=None):
            self.assertEqual(kb_embed.sync(self.kb, NODES), (0, 0))
        self.assertEqual(kb_embed.LAST_LEFT, 2)

    def test_left_is_cleared_by_a_full_run(self):
        kb_embed.LAST_LEFT = 5
        with mock.patch.object(kb_embed, "embed", side_effect=lambda ts: [[1.0, 0.0] for _ in ts]):
            self.assertEqual(kb_embed.sync(self.kb, NODES), (2, 2))
            self.assertEqual(kb_embed.LAST_LEFT, 0)
            kb_embed.sync(self.kb, NODES)
        self.assertEqual(kb_embed.LAST_LEFT, 0)


if __name__ == "__main__":
    unittest.main()
