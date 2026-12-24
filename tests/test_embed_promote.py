"""뜻으로 1위인 문서의 자리(12-23): 차이가 작으면 길게 설명한 질의에서만 3등에 앉힌다. 진짜 위키는 쓰지 않는다."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import knowledge_base as kb  # noqa: E402


def order(emb, describing):
    out = {"a": 9.0, "b": 7.0, "c": 5.0, "d": 4.0, "x": 1.8}
    kb._promote_strong_embed(out, emb, describing=describing)
    return [s for s, _ in sorted(out.items(), key=lambda kv: -kv[1])]


class Promote(unittest.TestCase):
    CLOSE = [("x", 0.60), ("y", 0.59)]

    def test_clear_winner_goes_second(self):
        for d in (True, False):
            self.assertEqual(order([("x", 0.60), ("y", 0.50)], d)[:3], ["a", "x", "b"])

    def test_close_call_goes_third_when_describing(self):
        self.assertEqual(order(self.CLOSE, True)[:3], ["a", "b", "x"])

    def test_close_call_is_ignored_for_short_queries(self):
        self.assertEqual(order(self.CLOSE, False)[-1], "x")

    def test_weak_similarity_never_moves(self):
        self.assertEqual(order([("x", 0.54), ("y", 0.40)], True)[-1], "x")

    def test_ties_do_not_push_it_back(self):
        for emb, pos in ((self.CLOSE, 2), ([("x", 0.60), ("y", 0.50)], 1)):
            out = {"a": 9.0, "b": 5.0, "c": 5.0, "d": 5.0, "x": 1.8}
            kb._promote_strong_embed(out, emb, describing=True)
            got = [s for s, _ in sorted(out.items(), key=lambda kv: -kv[1])]
            self.assertEqual(got.index("x"), pos)
            self.assertEqual(got[0], "a")


if __name__ == "__main__":
    unittest.main()
