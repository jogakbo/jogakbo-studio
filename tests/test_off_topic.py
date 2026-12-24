"""위키와 무관한 질문에 엉뚱한 자료를 붙이지 않는가(12-23). 진짜 위키·Ollama 는 쓰지 않는다."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import kb_embed  # noqa: E402
import knowledge_base as kb  # noqa: E402

WEATHER = "내일 서울에 비가 오는지 그리고 우산을 가져가야 하는지"
NODES = {"nodes": {"sutton": {"title": "리처드 서튼", "slug": "sutton", "tags": []}}}


class OffTopic(unittest.TestCase):
    def seeds(self, query, near, title=0.0):
        with mock.patch.object(kb, "load_graph", return_value=NODES), \
                mock.patch.object(kb, "_experience_nodes", return_value={}), \
                mock.patch.object(kb, "_informative", side_effect=lambda t: t), \
                mock.patch.object(kb, "_score_meta", return_value=title), \
                mock.patch.object(kb, "search", return_value=[("concepts/filler", "하는지")]), \
                mock.patch.object(kb_embed, "rank", return_value=near):
            return kb._seed_scores(query)

    def test_far_and_unnamed_gets_nothing(self):
        self.assertEqual(self.seeds(WEATHER, {"moe": 0.42}), {})
        self.assertEqual(self.seeds(WEATHER, {"moe": 0.42}, title=2.0), {})

    def test_near_question_keeps_sources(self):
        self.assertTrue(self.seeds(WEATHER, {"moe": 0.52}))

    def test_name_in_title_wins_over_distance(self):
        self.assertTrue(self.seeds("서튼과 바르토가 같이 쓴 책", {"x": 0.40}, title=6.5))

    def test_without_embedding_nothing_is_judged(self):
        self.assertTrue(self.seeds(WEATHER, {}))      # Ollama 가 꺼졌을 때는 전처럼 찾는다

    def test_short_or_latin_questions_are_left_alone(self):
        self.assertTrue(self.seeds("홍길동이 누구야", {"x": 0.38}))
        self.assertTrue(self.seeds("우리가 산 BC-250 보드는 어디에 두었지", {"x": 0.38}))


if __name__ == "__main__":
    unittest.main()
