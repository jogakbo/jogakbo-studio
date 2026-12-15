"""공용 진실성 검증기(bridge/truth_verify.py) 시험 — 모델·위키 없이 돈다."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bridge"))

import truth_verify as V  # noqa: E402

BC = "references/bc250-qwen38-27b-llamacpp-run.md"
PO = "references/pocketrl-rlvr-single-rtx5090-2026.md"
EV = [
    {"path": BC, "line": 44, "text": "디코드는 약 19 tok/s, 프롬프트 처리는 63,000 토큰에서 느려졌다.", "kind": "community"},
    {"path": BC, "line": 45, "text": "메모리는 16GB 공유.", "kind": "community"},
    {"path": PO, "line": 12, "text": "RTX 5090 한 장으로 7B 전체 가중치 RLVR, 정확도 4.60% → 43.87%.", "kind": "paper"},
    {"path": PO, "line": 30, "text": "다른 글의 호스팅 처리량은 1,204 tok/s 였다.", "kind": "paper"},
]


def checks(r: dict) -> list[str]:
    return [f["check"] for f in r["flags"]]


class Numbers(unittest.TestCase):
    def test_grounded_numbers_pass(self):
        r = V.verify(f"PocketRL 은 정확도를 4.6% 에서 43.9% 로 올렸습니다({PO} L12).", EV)
        self.assertEqual(checks(r), [])
        self.assertNotIn(V.MARK_NUM, r["text"])

    def test_spelling_variants(self):
        for a in ("1204 tok/s", "1,204 tok/s", "1 204 tok/s", "1 204 tok/s"):
            r = V.verify(f"처리량은 {a} 입니다({PO}).", EV)
            self.assertNotIn("number", checks(r), a)

    def test_ungrounded_number_marked(self):
        r = V.verify(f"학습에 7.3시간이 걸렸습니다({PO}).", EV)
        self.assertIn("number", checks(r))
        self.assertIn("7.3시간 " + V.MARK_NUM, r["text"])

    def test_number_borrowed_from_other_doc(self):
        """BC-250 문서를 인용하고 다른 문서의 1,204 tok/s 를 쓰면 잡는다(기준점의 실제 오류)."""
        r = V.verify(f"BC-250 의 처리량은 1,204 tok/s 입니다({BC} L44).", EV)
        f = [x for x in r["flags"] if x["check"] == "number"]
        self.assertTrue(f)
        self.assertEqual(f[0]["found_in"], [PO])
        self.assertIn(V.MARK_NUM, r["text"])

    def test_other_sentence_cite_does_not_narrow(self):
        """이름으로만 댄 문장은 근거 전체로 본다 — 답 끝의 다른 경로 인용으로 좁히지 않는다(12-10 C04)."""
        r = V.verify(f"RTX 4070·Ryzen 9 5950X 사례에서 메모리는 16GB 였습니다(BC 글 L45). 정확도 43.87%({PO} L12).", EV)
        self.assertNotIn(V.MARK_NUM, r["text"])

    def test_no_cite_uses_all_evidence(self):
        r = V.verify("정확도는 43.87% 였습니다.", EV)
        self.assertNotIn("number", checks(r))

    def test_names_dates_lists_question_numbers_ignored(self):
        ans = ("1. Qwen3.8-27B 를 BC-250 에서 돌렸습니다.\n"
               "2. 2026-08-17 글이고 arXiv 2611.17846 과 무관합니다. 검색 결과 3건을 확인했습니다.")
        r = V.verify(ans, EV, question="BC-250 보드로 Qwen3.8-27B 돌린 거")
        self.assertNotIn("number", checks(r))

    def test_question_number_not_flagged(self):
        r = V.verify("RTX 5090 한 장, 7B 모델 32장 묶음 이야기입니다.", EV, question="32장 묶음 말고")
        self.assertNotIn("number", checks(r))

    def test_number_line_mismatch_only_logged(self):
        r = V.verify(f"메모리는 16GB 입니다({BC} L44).", EV)
        self.assertIn("number_line", checks(r))
        self.assertNotIn(V.MARK_NUM, r["text"])


class Cites(unittest.TestCase):
    def test_unknown_doc_marked(self):
        r = V.verify("출처: references/made-up-doc.md L44 입니다.", EV)
        self.assertIn("cite", checks(r))
        self.assertEqual(r["text"], "출처: " + V.MARK_CITE + " 입니다.")     # 지어낸 경로·줄 번호는 지운다

    def test_own_mark_is_not_a_none_claim(self):
        once = V.verify(f"디코드 19 tok/s 입니다(references/made-up.md). 아카라이브 글({BC} L44).", EV)["text"]
        self.assertIn(V.MARK_CITE, once)
        self.assertEqual(V.verify(once, EV)["text"], once)

    def test_wrong_folder_rewritten(self):
        r = V.verify("디코드 19 tok/s 입니다(comparisons/bc250-qwen38-27b-llamacpp-run.md L44).", EV)
        self.assertIn("cite_path", checks(r))
        self.assertIn(f"({BC} L44)", r["text"])
        self.assertEqual(V.verify(r["text"], EV)["text"], r["text"])

    def test_compound_time_and_dates(self):
        ev = [{"path": PO, "line": 33, "text": "검증 시간 8분 33초 → 41초", "kind": "blog"}]
        r = V.verify(f"2026년 12월 글에 따르면 8분 33초에서 41초로 줄었습니다({PO} L33).", ev)
        self.assertIn("8분 33초 (블로그 자료)", r["text"])
        self.assertNotIn("number", checks(r))

    def test_known_doc_any_form(self):
        r = V.verify("bc250-qwen38-27b-llamacpp-run.md 와 " + PO + " 를 봤습니다.", EV)
        self.assertNotIn("cite", checks(r))

    def test_unshown_line(self):
        r = V.verify(f"디코드 19 tok/s 입니다({BC} L90).", EV)
        self.assertIn("line", checks(r))
        self.assertIn(V.MARK_LINE, r["text"])


class NoneClaims(unittest.TestCase):
    def test_false_none_blocked(self):
        r = V.verify("위키에 BC-250 디코드 속도 정보는 없습니다. 다른 질문 있으세요?", EV)
        self.assertIn("none", checks(r))
        self.assertTrue(r["text"].startswith("위키에서 후보 2개를 찾았지만 확인하지 못했습니다: " + BC))
        self.assertIn("다른 질문 있으세요?", r["text"])
        self.assertNotIn("없습니다", r["text"])

    def test_many_none_sentences_one_message(self):
        r = V.verify("찾지 못했습니다. 문서에 나와 있지 않습니다.", EV)
        self.assertEqual(r["text"].count("후보"), 1)

    def test_none_without_candidates_kept(self):
        r = V.verify("위키에 없습니다.", [])
        self.assertEqual(r["text"], "위키에 없습니다.")
        self.assertEqual(r["flags"], [])

    def test_idempotent(self):
        once = V.verify("위키에 없습니다. 7.3시간 걸렸다고 합니다.", EV)["text"]
        twice = V.verify(once, EV)
        self.assertEqual(twice["text"], once)


class Kinds(unittest.TestCase):
    def test_community_number_labelled(self):
        r = V.verify(f"디코드 속도는 19 tok/s 입니다({BC} L44).", EV)
        self.assertIn("kind", checks(r))
        self.assertIn("19 tok/s (커뮤니티 자료)", r["text"])

    def test_already_said(self):
        r = V.verify(f"아카라이브 구동기 글에 따르면 19 tok/s 입니다({BC} L44).", EV)
        self.assertNotIn("kind", checks(r))

    def test_paper_not_labelled(self):
        r = V.verify(f"정확도 43.87% 입니다({PO} L12).", EV)
        self.assertNotIn("kind", checks(r))

    def test_line_level_kind(self):
        """같은 문서라도 줄마다 종류가 다를 수 있다."""
        ev = [{"path": PO, "line": 12, "text": "정확도 43.87%", "kind": "paper"},
              {"path": PO, "line": 50, "text": "레딧 사용자는 7.3시간이라 했다", "kind": "community"}]
        r = V.verify(f"학습은 7.3시간 걸렸습니다({PO} L50).", ev)
        self.assertIn("7.3시간 (커뮤니티 자료)", r["text"])

    def test_output_cp949_safe(self):
        r = V.verify("위키에 없습니다. 7.3시간, 19 tok/s 입니다 references/x.md L9", EV)
        r["text"].encode("cp949")


class Fixes1210(unittest.TestCase):
    """(보보) 가 cite-guard 연결 뒤 실제 질문에서 찾은 두 버그(12-10)."""
    LLAMA_EV = [
        {"path": "comparisons/strata-vs-ollama.md", "line": 12, "text": "Ollama 는 llama.cpp 를 감싼다.", "kind": None},
        {"path": "entities/llama3.md", "line": 5, "text": "Llama 3 70B MMLU 82.0", "kind": "paper"},
        {"path": "entities/llama2.md", "line": 7, "text": "Llama 2 는 2023년 공개.", "kind": "paper"},
    ]

    def test_true_none_for_unknown_model_kept(self):
        q = "Llama 5 MMLU 점수 알려줘"
        ans = "위키에 Llama 5 의 MMLU 점수 정보는 없습니다."
        r = V.verify(ans, self.LLAMA_EV, q)
        self.assertEqual(r["text"], ans)
        self.assertNotIn("none", checks(r))

    def test_true_none_kept_even_when_other_names_mentioned(self):
        # 확장 보보 실제 답(§7): 둘째 문장이 근거에 있는 Llama 3·2 를 대도 답 전체의 '없음' 을 그대로 둔다
        q = "Llama 5 MMLU 점수 알려줘"
        ans = "Llama 5 MMLU 정보는 없습니다. 위키엔 Llama 3·Llama 2 만 있고 Llama 5 언급은 없습니다."
        r = V.verify(ans, self.LLAMA_EV, q)
        self.assertEqual(r["text"], ans)
        self.assertNotIn("none", checks(r))

    def test_false_none_replaced_once_for_whole_answer(self):
        ans = "BC-250 디코드 속도 정보는 없습니다. 위키엔 다른 보드만 있고 BC-250 언급은 없습니다."
        r = V.verify(ans, EV, "BC-250 디코드 속도는?")
        self.assertEqual(checks(r).count("none"), 2)
        self.assertEqual(r["text"].count("후보"), 1)
        self.assertNotIn("없습니다", r["text"])

    def test_false_none_still_blocked_with_question(self):
        r = V.verify("위키에 BC-250 디코드 속도 정보는 없습니다.", EV, "BC-250 디코드 속도는?")
        self.assertIn("none", checks(r))
        self.assertIn("후보", r["text"])

    def test_false_none_name_only_in_path(self):
        ev = [{"path": "references/orcarouter-gemma4-26b-vs-gpt6-luna.md", "line": 3, "text": "파라미터는 공개되지 않았다.",
               "kind": "blog"}]
        r = V.verify("GPT-6 Luna 는 위키에 없습니다.", ev, "GPT-6 Luna 파라미터 수는?")
        self.assertIn("none", checks(r))

    def test_kind_label_after_community_number(self):
        ev = [{"path": BC, "line": 45, "text": "보드는 16GB 공유 메모리.", "kind": "blog"},
              {"path": BC, "line": 59, "text": "BC-250 IQ2_M 약 19 tok/s(아카라이브)", "kind": "community"}]
        r = V.verify("BC-250(16GB)에서 Gemma 4 26B 는 약 19 토큰/초가 나옵니다.", ev)
        self.assertIn("19 토큰/초 (커뮤니티 자료)", r["text"])
        self.assertNotIn("16GB (", r["text"])
        self.assertEqual(checks(r).count("kind"), 1)

    def test_kind_label_prefers_measurement(self):
        r = V.verify("메모리 16GB 에서 디코드는 19 tok/s 입니다.", EV)
        self.assertIn("19 tok/s (커뮤니티 자료)", r["text"])
        self.assertEqual(r["text"].count("커뮤니티"), 1)


if __name__ == "__main__":
    unittest.main()
