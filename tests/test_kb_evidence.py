"""라이트 보보 근거 줄 모으기(bridge/kb_evidence.py) 시험.

1) 위키 없이: 검색어 걷어 내기, 줄 고르기(핵심어·수치 갈래·표 머리·상한).
2) 위키가 있으면: 기준점에서 거짓 "없음" 의 원인이던 문항들이 이제 답 줄을 붙이는가.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "bridge")]

import kb_evidence as K  # noqa: E402


class Offline(unittest.TestCase):
    def test_kb_query_strips_request_words(self):
        self.assertEqual(K.kb_query("소비자용 GPU 한 장으로 7B 모델 전체 가중치를 강화학습하는 논문 있어? 있으면 제목과 출처도"),
                         "소비자용 GPU 한 장 7B 전체 가중치 강화학습 논문")
        self.assertEqual(K.kb_query("위키에 BC-250 보드로 Qwen3.8-27B 돌린 구동기 있지? 디코드 속도가 얼마였어?"),
                         "BC-250 보드 Qwen3.8-27B 돌린 구동기 디코드 속도")
        self.assertEqual(K.kb_query("있어?"), "있어?")              # 다 걷히면 원문

    def test_ascii_terms_whole_word(self):
        self.assertFalse(K._hit("pro", "backpropagation and probability"))
        self.assertTrue(K._hit("pro", "swe-bench pro: 42/50"))
        self.assertTrue(K._hit("속도", "디코드 속도는"))

    def test_pick_numeric_line_beyond_900_chars(self):
        lines = ["---", "title: x", "---", "# 제목"] + [f"서론 문장 {i} " + "가" * 80 for i in range(30)] + \
                ["디코드 속도는 약 19 tok/s 였다."]
        picked = K._pick_lines(lines, 3, K._terms("BC-250 디코드 속도"), [u for q, u in K._AFFINITY if q.search("속도")], True)
        self.assertEqual(picked[0], len(lines) - 1)

    def test_table_header_and_cap(self):
        lines = ["| 모델 | tok/s |", "|---|---|", "| A | 10 |", "| Gemma | 55 tok/s |"] + ["gemma " + "나" * 300] * 20
        picked = K._pick_lines(lines, 0, ["gemma"], [], False)
        self.assertIn(0, picked)                          # 표 줄을 골랐으면 머리 줄도
        self.assertNotIn(1, picked)                       # 구분 줄은 빼고
        self.assertLessEqual(sum(min(len(lines[i]), K.LINE_CHARS) for i in picked), K.DOC_CHARS + K.LINE_CHARS)


try:
    import knowledge_base as kb
    HAVE_KB = kb.available() and (kb.KB_PATH / "references" / "bc250-qwen38-27b-llamacpp-run.md").exists()
except Exception:  # noqa: BLE001
    HAVE_KB = False


@unittest.skipUnless(HAVE_KB, "위키가 없음")
class WithWiki(unittest.TestCase):
    def check(self, q: str, path: str, needle: str):
        ctx, ev = K.gather(q)
        self.assertIn(path, [e["path"] for e in ev])
        self.assertTrue(any(needle in e["text"] for e in ev if e["path"] == path), ctx[:1500])
        for e in ev:
            if e["line"] is None:                          # 문서 제목(줄 번호 없는 근거)
                self.assertIn(e["text"], ctx)
            else:
                self.assertIn(f"L{e['line']}: ", ctx)

    def test_baseline_false_none_cases(self):
        self.check("위키에 BC-250 보드로 Qwen3.8-27B 돌린 구동기 있지? 디코드 속도가 얼마였어?",
                   "references/bc250-qwen38-27b-llamacpp-run.md", "tok/s")
        self.check("허깅페이스 하네스 어댑터 글에서 Hermes Agent 어댑터가 SWE-bench Pro 에서 몇 문항을 풀었어?",
                   "references/harness-adapters-for-all-2026.md", "42")
        self.check("소비자용 GPU 한 장으로 7B 모델 전체 가중치를 강화학습하는 논문 있어? 있으면 제목과 출처도",
                   "references/pocketrl-rlvr-single-rtx5090-2026.md", "PocketRL")

    def test_kind_attached(self):
        _, ev = K.gather("BC-250 에서 Qwen3.8-27B 디코드 속도")
        self.assertIn("community", {e["kind"] for e in ev if "bc250" in e["path"]})

    def test_line_kind_and_tags_stripped(self):
        """논문 문서 안의 커뮤니티 줄(PocketRL '7.3시간')은 줄 kind 가 community, 꼬리표는 보이지 않는다."""
        ctx, ev = K.gather("PocketRL 로 7B 를 학습하는 데 시간과 비용이 얼마나 들었대?")
        self.assertNotIn("〔kind", ctx)
        rows = [e for e in ev if "7.3시간" in e["text"]]
        if rows:
            self.assertEqual(rows[0]["kind"], "community")
            self.assertIn("(이 줄: 커뮤니티 글)", ctx)


if __name__ == "__main__":
    unittest.main()
