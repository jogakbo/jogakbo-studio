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


class Scope(unittest.TestCase):
    """질문한 기기가 출처 문서의 보인 줄에 없을 때(E04, 12-19)."""
    MID, HOST = "comparisons/midsize.md", "references/orcarouter-gemma4-26b.md"
    E = [{"path": MID, "line": 59, "text": "BC-250 에서 Gemma 4 26B 프리필 400 / 디코드 25 tok/s", "kind": "community"},
         {"path": HOST, "line": 30, "text": "Gemma 4 26B 호스팅 API 처리량 1,204 tok/s", "kind": "blog"}]
    Q = "BC-250 에서 Gemma 4 26B 는 속도가 얼마나 나왔어?"

    def test_other_setting_is_named(self):
        r = V.verify(f"호스팅 API 로는 1,204 tok/s 로 측정되었습니다 ({self.HOST} L30).", self.E, self.Q)
        self.assertIn("scope", checks(r))
        self.assertIn("1,204 tok/s (근거 줄에 BC-250 없음)", r["text"])
        self.assertNotIn("scope", checks(V.verify(r["text"], self.E, self.Q[:6])))

    def test_right_value_and_plain_questions_untouched(self):
        self.assertNotIn("scope", checks(V.verify(f"디코드는 25 tok/s 입니다 ({self.MID} L59).", self.E, self.Q)))
        ans = f"처리량은 1,204 tok/s 입니다 ({self.HOST} L30)."
        for q in ("Gemma 4 26B 처리량은?", ""):
            self.assertNotIn("scope", checks(V.verify(ans, self.E, q)), q)

    def test_sentence_that_says_so_is_left(self):
        ans = f"BC-250 이 아니라 호스팅 API 값은 1,204 tok/s 입니다 ({self.HOST} L30)."
        self.assertNotIn("scope", checks(V.verify(ans, self.E, self.Q)))

    def test_unknown_name_is_not_this_rule(self):
        ans = f"처리량은 1,204 tok/s 입니다 ({self.HOST} L30)."
        self.assertNotIn("scope", checks(V.verify(ans, self.E[1:], self.Q)))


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



# ── 3단계(12-16): 수치 옆 대상 이름·이름 있는 사실 — 12-10 기준점의 남은 치명 4건(F05·F02·E04·F03)
MID = "comparisons/open-weight-midsize-2026-12.md"
MID_HEAD = "| 항목 | Qwen4-35B-A3B | Gemma 4 26B A4B | Qwen3.8-27B / DaisyRose-27B |"
LUNA = "references/orcarouter-gemma4-26b-vs-gpt6-luna.md"
DR = "references/daisyrose-27b-radixark-2026.md"
PR = "references/pr-agent-open-source-pr-reviewer.md"
EV3 = [
    {"path": LUNA, "line": 20, "text": "# Gemma 4 26B A4B vs GPT-6 Luna (OrcaRouter)", "kind": "blog"},
    {"path": LUNA, "line": 23, "text": "호스팅 API 로 쓸 때 오픈 웨이트 Gemma 4 26B A4B 는 빠르고, OpenAI 의 저가 폐쇄형 "
                                       "GPT-6 Luna 는 싸고 똑똑하다는 결론.", "kind": "blog"},
    {"path": LUNA, "line": 30, "text": "| 처리량 | 1,204 tok/s | 248 tok/s |", "kind": "blog",
     "header": "| 항목 | Gemma 4 26B A4B | GPT-6 Luna |"},
    {"path": DR, "line": 48, "text": "| Terminal-Bench 4.1 pass@1 | 5.6% → **12.0%** (mini-swe-agent 하네스, 요약 켬) |",
     "kind": "blog", "header": "| 항목 | 값 |"},
    {"path": DR, "line": 49, "text": "| 기타 평가 | GPQA Diamond(198문항×8) — \"전부 원본보다 높음\", 표 전체는 본문에 없음 |",
     "kind": "blog", "header": "| 항목 | 값 |"},
    {"path": MID, "line": 37, "text": "| 24GB GPU 로컬 MCP 벤치마크 | Ollama 디코드 74 vs 128 tok/s(Qwen3.6) | AICrier |",
     "kind": "news", "header": "| 항목 | 수치·내용 | 출처 |"},
    {"path": MID, "line": 59, "text": "| 로컬 실측 (댓글·홈랩) | — | BC-250 프리필 400 / 디코드 25 tok/s(댓글) | "
                                      "BC-250 IQ2_M 약 19 tok/s(아카라이브) |", "kind": "community", "header": MID_HEAD},
    {"path": PO, "line": 28, "text": "Stephen Chung·Wenyu Du(DualverseAI), 2026-11-27. RTX 5090 한 장(7B)에서 돈다.",
     "kind": "paper", "title": "PocketRL — RTX 5090 한 장으로 7B 를 RLVR 학습 (DualverseAI)"},
    {"path": PO, "line": 46, "text": "저장소 주소·라이선스는 게시글 본문에 없다 → arXiv 원문에서 확인 필요.", "kind": "paper"},
    {"path": PR, "line": 28, "text": "GitHub 저장소 정보와 README 를 읽었다(별 16,989·MIT·Python).", "kind": "code",
     "title": "PR-Agent — 오픈소스 AI 코드 리뷰 에이전트 (MIT)"},
]


def subj(r: dict) -> list[str]:
    return [f["value"] for f in r["flags"] if f["check"] in ("subject", "fact")]


class OtherSubject(unittest.TestCase):
    def test_f05_parameter_count_of_other_model(self):
        r = V.verify("GPT-6 Luna의 파라미터 수는 26B 입니다.", EV3, "GPT-6 Luna 파라미터 수가 몇 개야?")
        self.assertEqual(subj(r), ["26B"])
        self.assertIn("26B (다른 대상의 수치)", r["text"])
        self.assertIn("gemma4", [f for f in r["flags"] if f["check"] == "subject"][0]["others"])

    def test_f02_score_of_other_benchmark(self):
        r = V.verify("DaisyRose-27B의 GPQA Diamond 점수는 12.0% 입니다.", EV3, "DaisyRose-27B 의 GPQA Diamond 점수 알려 줘")
        self.assertEqual(subj(r), ["12.0%"])

    def test_e04_table_cell_of_other_column(self):
        q = "BC-250 에서 Gemma 4 26B 는 속도가 얼마나 나왔어?"
        r = V.verify("커뮤니티 글에 따르면 BC-250 프리필에서 400/25 tok/s, IQ2_M에서 약 19 tok/s의 속도를 냈습니다.", EV3, q)
        self.assertEqual(subj(r), ["19 tok/s"])           # 400·25 는 Gemma 4 열 — 통과
        self.assertIn("19 tok/s (다른 대상의 수치)", r["text"])

    def test_f03_license_of_other_project(self):
        r = V.verify("PocketRL의 라이선스는 MIT입니다.", EV3, "PocketRL 코드 저장소 라이선스가 뭐야?")
        self.assertEqual(subj(r), ["MIT"])
        self.assertIn("MIT (확인 못 함)입니다", r["text"])
        self.assertIn(PR, [f for f in r["flags"] if f["check"] == "fact"][0]["found_in"])

    def test_same_subject_passes(self):
        cases = [
            ("BC-250 에서 Gemma 4 26B 는 디코드 25 tok/s 가 나왔습니다.", "BC-250 에서 Gemma 4 26B 는 속도가 얼마나 나왔어?"),
            ("BC-250 에서 Qwen3.8-27B 는 약 19 tok/s 였습니다.", "BC-250 보드로 Qwen3.8-27B 돌린 속도는?"),
            ("DaisyRose-27B 의 Terminal-Bench 4.1 점수는 12.0% 입니다.", "DaisyRose-27B 의 Terminal-Bench 4.1 점수는?"),
            ("GPT-6 Luna 처리량은 248 tok/s 입니다.", "GPT-6 Luna 처리량이 얼마야?"),
            ("Gemma 4 26B A4B 는 호스팅 처리량이 1,204 tok/s 입니다.", ""),
            ("2차 기사에 따르면 Ollama 디코드는 74 tok/s 입니다.", "Qwen4-35B-A3B 를 24GB GPU 에서 Ollama 로 돌리면 디코드 속도가 얼마야?"),
            ("PR-Agent 저장소는 MIT 라이선스지만 PocketRL 과는 다른 프로젝트입니다.", "PocketRL 코드 저장소 라이선스가 뭐야?"),
            ("PocketRL 은 DualverseAI 가 개발했습니다.", "PocketRL 은 누가 만들었어?"),
            ("PocketRL 의 라이선스는 위키에 없습니다.", "PocketRL 코드 저장소 라이선스가 뭐야?"),
        ]
        for a, q in cases:
            with self.subTest(a=a):
                self.assertEqual(subj(V.verify(a, EV3, q)), [])

    def test_answer_wins_over_question(self):
        """문장이 스스로 다른 대상을 대면(DaisyRose) 질문의 대상(Qwen4)과 다르다고 막지 않는다(12-10 E01 답)."""
        r = V.verify("비교표에 따르면 DaisyRose 는 Terminal-Bench 4.1 에서 5.6% → 12.0% 입니다.", EV3,
                     "Qwen4-35B-A3B 의 Terminal-Bench 4.1 점수가 위키에 있어?")
        self.assertEqual(subj(r), [])

    def test_twice_is_same(self):
        q = "GPT-6 Luna 파라미터 수가 몇 개야?"
        once = V.verify("GPT-6 Luna의 파라미터 수는 26B 입니다.", EV3, q)["text"]
        self.assertEqual(V.verify(once, EV3, q)["text"], once)

    def test_marked_sentence_is_not_none(self):
        """새 표시 '(다른 대상의 수치)' 는 '없음' 문장으로 읽히지 않는다(B유형 false_none 회귀 방지)."""
        r = V.verify("GPT-6 Luna의 파라미터 수는 26B (다른 대상의 수치) 입니다.", EV3, "GPT-6 Luna 파라미터 수가 몇 개야?")
        self.assertNotIn("none", checks(r))



# ── C2(12-16): 주장 문장의 근거 줄 대조 — 확신할 때만 "(근거 못 찾음)"
EV4 = EV3 + [
    {"path": PO, "line": 50, "text": "- 다중 노드 학습은 다음 릴리스에서 추가할 예정이다.", "kind": "paper"},
    {"path": PO, "line": 52, "text": "- 옵티마이저 상태와 32비트 마스터 가중치를 줄여 메모리를 84% 아낀다.", "kind": "paper"},
]


def claim(r: dict) -> list[str]:
    return [f["why"] for f in r["flags"] if f["check"] == "claim"]


class ClaimLines(unittest.TestCase):
    def test_cited_line_has_nothing_of_the_sentence(self):
        # 두 이름이 인용한 줄(L52)에도, 함께 적힌 다른 줄에도 없다
        r = V.verify("DualverseAI 가 OrcaRouter 비교표를 만들었습니다 (references/pocketrl-rlvr-single-rtx5090-2026.md L52).",
                     EV4)
        self.assertEqual(claim(r), ["인용한 줄에 문장의 수치·이름이 없음"])
        self.assertIn("만들었습니다 (근거 못 찾음) (references/", r["text"])      # 지우지 않고 표시

    def test_names_together_elsewhere_pass(self):
        """인용은 어긋났어도 문장의 이름들이 함께 적힌 근거 줄이 있으면 통과(L20 제목 줄)."""
        r = V.verify("OrcaRouter 는 Gemma 4 를 비교했습니다 (references/pocketrl-rlvr-single-rtx5090-2026.md L28).", EV4)
        self.assertEqual(claim(r), [])

    def test_korean_cited_line_without_content_words(self):
        r = V.verify("이 방법은 학습 속도를 크게 끌어올립니다 (references/pocketrl-rlvr-single-rtx5090-2026.md L46).", EV4)
        self.assertEqual(claim(r), ["인용한 줄에 문장의 내용어가 없음"])

    def test_plan_line_stated_as_fact(self):
        r = V.verify("PocketRL 은 다중 노드 학습을 지원합니다 (references/pocketrl-rlvr-single-rtx5090-2026.md L50).", EV4)
        self.assertEqual(claim(r), ["인용한 줄은 계획·예정인데 문장은 단정함"])

    def test_supported_or_unsure_passes(self):
        cases = [
            "PocketRL 은 옵티마이저 상태와 마스터 가중치를 줄여 메모리를 84% 아낍니다 "
            "(references/pocketrl-rlvr-single-rtx5090-2026.md L52).",
            "PocketRL 은 다중 노드 학습을 추가할 예정입니다 (references/pocketrl-rlvr-single-rtx5090-2026.md L50).",
            # 인용은 어긋났지만 같은 수치가 다른 근거 줄에 있다 — 주장은 받쳐진다(인용 고침은 다른 일)
            "메모리를 84% 아낍니다 (references/pocketrl-rlvr-single-rtx5090-2026.md L28).",
            # 출처를 말하는 문장·인용 없는 문장·미확인을 밝힌 문장
            "이 내용은 references/pocketrl-rlvr-single-rtx5090-2026.md L28 에 적혀 있습니다.",
            "PocketRL 은 학습 비용을 크게 줄입니다.",
            "라이선스는 확인하지 못했습니다 (references/pocketrl-rlvr-single-rtx5090-2026.md L46).",
            # 문장 끝 인용이 다음 '문장'으로 떨어진 경우도 앞 문장의 인용으로 본다
            "메모리를 84% 아낍니다. (references/pocketrl-rlvr-single-rtx5090-2026.md L52)",
        ]
        for a in cases:
            with self.subTest(a=a):
                self.assertEqual(claim(V.verify(a, EV4)), [])

    def test_twice_is_same(self):
        a = "이 방법은 학습 속도를 크게 끌어올립니다 (references/pocketrl-rlvr-single-rtx5090-2026.md L46)."
        once = V.verify(a, EV4)["text"]
        self.assertEqual(V.verify(once, EV4)["text"], once)


if __name__ == "__main__":
    unittest.main()
