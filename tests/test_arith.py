"""계산 검산(shared_memory/arith.py)과 사랑방 연결 시험.  python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from shared_memory import arith  # noqa: E402


class Check(unittest.TestCase):
    def wrong(self, text):
        return [(f["said"], f["right"]) for f in arith.check(text)]

    def test_right_calculations_pass(self):
        for t in ("월세 150만 원 × 12개월 = 1,800만 원", "3,000만 원 × 3.5% = 105만 원", "(300 + 200) × 12 = 6000",
                  "30/120 = 25%", "1,000,000 / 3 = 약 33만", "1,000,000 / 3 = 333,333원", "1/3 = 0.33",
                  "120만 원 - 80만 원 = 40만 원, 그리고 40만 × 12 = 480만", "2시간 × 22일 = **44시간**"):
            self.assertEqual(self.wrong(t), [], t)

    def test_wrong_calculations_caught_in_same_unit(self):
        self.assertEqual(self.wrong("월세 150만 원 × 12개월 = 1,600만 원"), [("1,600만", "1,800만")])
        self.assertEqual(self.wrong("3,000만 원 × 3.5% = 150만 원"), [("150만", "105만")])
        self.assertEqual(self.wrong("30/120 = 20%"), [("20%", "25%")])
        self.assertEqual(self.wrong("7 x 8 = 54"), [("54", "56")])
        self.assertEqual(self.wrong("(300 + 200) × 12 = 5000"), [("5000", "6,000")])

    def test_ambiguous_or_not_a_calculation_is_left_alone(self):
        for t in ("100 + 10% = 110", "2024-12-07 기준, 버전 3.5 = 최신", "이자 = 원금 × 이율", "a=1, x = 3",
                  "12개월이면 1,600만 원", ""):
            self.assertEqual(self.wrong(t), [], t)

    def test_real_replies_12_07(self):
        """실제 답에서 나온 꼴: 좁은 빈칸(\\u202f), 빈칸으로 나눈 자릿수, 'h' 단위, 식이 이어지는 줄."""
        nb = " "
        ok = f"통근시간 = 0.5{nb}h × 22{nb}일 × 12{nb}개월 = 132{nb}h → 연간 통근비 = 132{nb}h × 12,000{nb}원 = 1,584,000{nb}원"
        self.assertEqual(self.wrong(ok), [])        # 앞의 '0.5 h' 를 놓쳐 중간부터 읽고 틀렸다고 했던 것
        self.assertEqual(self.wrong("(650 000 원 + 132 000 원) × 12 개월 = 9 384 000 원"), [])
        self.assertEqual(self.wrong("(650 000 원 + 132 000 원) × 12 개월 = 9 284 000 원"), [("9284000", "9,384,000")])
        self.assertEqual(self.wrong("0.5 h × 22 일 × 12 개월 = 133 h"), [("133", "132")])
        self.assertEqual(self.wrong("3 × 4 = 12 × 2 = 24"), [])     # 뒤에 식이 이어지면 앞 등식은 보지 않음
        # 로컬 모델(qwen2.5:7b, gemma3:12b) 답: 끝자리까지 적은 수는 반올림으로 봐주지 않는다
        self.assertEqual(self.wrong("37만 원 × 216 = 7,968만 원"), [("7,968만", "7,992만")])
        self.assertEqual(self.wrong("666만 원 × 0.042 = 280만 원(반올림)"), [("280만", "27.97만")])
        self.assertEqual(self.wrong("335,616원 × 12 = 4,027,376원"), [("4,027,376", "4,027,392")])
        # 끝이 0 인 반올림 값은 봐준다
        self.assertEqual(self.wrong("36.67 h × 12 000 원 ≈ 440 000 원"), [])
        self.assertEqual(self.wrong("36.67 h × 12 000 원 = 440 000 원"), [])
        self.assertEqual(self.wrong("150만 원 × 12 = 1,750만 원"), [("1,750만", "1,800만")])

    def test_korean_numbers_and_value_paren_form_12_07(self):
        """'7만 8750원'을 '7만'으로 읽어 헛경보를 냈고, '값(식)' 꼴은 보지 못했다(12-07 로컬 놀이터 시험)."""
        self.assertEqual(self.wrong("189만 원 × (1/24) = 7만 8750원"), [])
        self.assertEqual(self.wrong("1억 2천만 원 / 12 = 1천만 원"), [])
        self.assertEqual(self.wrong("5천만 × 2 = 1억"), [])
        self.assertEqual(self.wrong("1억 2천만 원 / 12 = 1,100만 원"), [("1,100만", "1,000만")])
        q = ("한 달에 7만 8750원(189만 원 ÷ 24) 지불, 원금은 52500원(189만 원 ÷ 36)씩, "
             "총 이자는 215310원(189만 원 × 5.9% × 36개월 ÷ 12개월)이 발생합니다.")
        self.assertEqual(arith.scan(q)[0], 3)
        self.assertEqual(self.wrong(q), [("215310", "334,530")])
        self.assertEqual(self.wrong("약 33만(100만 ÷ 3)"), [])
        self.assertEqual(self.wrong("회의(3명 × 2)"), [])

    def test_cloud_replies_12_08(self):
        """12-08 클라우드 놀이터(모델 8개, 질문 6개)에서 헛경보였던 꼴과 진짜 틀린 꼴."""
        # 헛경보였던 것: 모두 맞은 것으로 봐야 한다
        self.assertEqual(self.wrong(r"양변을 정리하면 $9,900x \times (1 - 0.035) = 2,180,000$ 이고"), [])   # LaTeX
        self.assertEqual(self.wrong("9,900원 × (1 - 0.035) = 9,553.5원\n(2,000,000원 + 180,000원) ÷ 9,553.5원 = 228.17명"), [])  # 줄 넘김
        self.assertEqual(self.wrong("420,000원 ÷ 0.88 = 477,272원이 나옵니다"), [])                          # 버림
        self.assertEqual(self.wrong("2,180,000 ÷ 9,553.5 = 229명"), [])                                       # 올림(사람 수)
        self.assertEqual(self.wrong("50만 원 ÷ 12 = 4만 1,666원"), [])
        self.assertEqual(self.wrong("(70 - 40) / 40 * 100 = 75%"), [])                                        # ×100 한 퍼센트
        self.assertEqual(self.wrong("x = 218만 / 0.965 = 225.만 원입니다"), [])                              # 깨진 표기는 판정 안 함
        # 진짜 틀린 것: 그대로 잡는다
        self.assertEqual(self.wrong("회원수 = 2,180,000 / 9,535.5 = 약 22,814.34명이므로"), [("22,814.34", "228.62")])
        self.assertTrue(self.wrong("(70 - 40) / 40 * 100 = 65%"))
        self.assertEqual(self.wrong("2,180,000 ÷ 9,553.5 = 231명"), [("231", "228.19")])

    def test_approx_sign_alone_is_checked_12_08(self):
        """'='없이 '≈'만 쓴 식을 지나쳐, 로컬 두 모델이 10배 틀린 답(23명, 맞는 값 229명)이 그대로 넘어갔다."""
        self.assertEqual(self.wrong("218만 ÷ 9,545.5 ≈ 22.88명"), [("22.88", "228.38")])
        self.assertEqual(self.wrong("(2,000,000 + 180,000) ÷ 9,553.5 ≈ 228.2이므로 229명"), [])
        self.assertEqual(self.wrong("680,000 ÷ 9,750 ≈ 69.74개"), [])
        # 이어진 식: 앞 식을 건너뛰어도 다음 식은 앞 식의 답에서 시작해 읽는다
        chain = "= 218만 ÷ (9,900 - 0.035 × 9,900) = 218만 ÷ 9,545.5 ≈ 22.88명"
        self.assertEqual(self.wrong(chain), [("22.88", "228.38")])

    def test_unit_conversion_is_not_judged(self):
        self.assertEqual(arith.scan("2시간(30분 × 4)"), (0, []))
        self.assertEqual(arith.scan("30분 × 4 = 2시간"), (0, []))
        self.assertEqual(self.wrong("3시간 × 5 = 16시간"), [("16", "15")])      # 같은 단위면 본다


if __name__ == "__main__":
    unittest.main()
