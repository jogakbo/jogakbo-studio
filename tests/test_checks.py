# -*- coding: utf-8 -*-
"""근거 검사·카드·결재·호출 기록 시험.  python -m unittest discover tests"""
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "bridge"), str(ROOT / "shared_memory")]

from shared_memory import call_log, checks, evidence, workspace_store as ws  # noqa: E402

CARDS = [
    {"id": "E1", "title": "Dreamer", "ref": "arXiv:1912.01603", "kind": "live",
     "text": "- arXiv:1912.01603\n- 초록: Learns behaviors by latent imagination from a world model."},
    {"id": "E2", "title": "GRPO", "ref": "concepts/grpo.md", "kind": "wiki",
     "text": "GRPO 는 critic 을 두지 않고 같은 질문의 여러 답을 서로 견준다. 메모리 24 GB 에서 쟀다."},
    {"id": "E3", "title": "지난 산출물", "ref": "raw/projects/x.md", "kind": "ai", "text": "지난 글"}]


def kinds(body, dept="research_dept", allowed="", cards=CARDS):
    return {(f["level"], f["kind"]) for f in checks.run(body, cards, allowed, dept)}


class Checks(unittest.TestCase):
    def test_wrong_arxiv_number(self):
        # 검토 모델이 95점·92점으로 통과시킨 실제 오류다
        self.assertIn(("error", "arxiv"), kinds("Dreamer 논문은 arXiv:1909.11017 이다 [E1]."))
        self.assertNotIn(("error", "arxiv"), kinds("Dreamer 논문은 arXiv:1912.01603v2 이다 [E1]."))

    def test_unknown_card_link_path(self):
        self.assertIn(("error", "card"), kinds("세계 모델로 행동을 배운다 [E9]."))
        self.assertIn(("error", "url"), kinds("자세한 것은 https://example.com/made-up [E1]"))
        self.assertIn(("error", "path"), kinds("`concepts/none.md` 참고 [E2]"))
        self.assertNotIn(("error", "path"), kinds("`concepts/grpo.md` 참고 [E2]"))

    def test_quote_must_be_verbatim(self):
        self.assertIn(("error", "quote"), kinds('저자는 "월드 모델은 언제나 모델 없는 방법보다 훨씬 더 우수하다" 고 썼다 [E1].'))
        # 줄바꿈·공백·기호 차이는 같은 문장으로 본다
        self.assertNotIn(("error", "quote"), kinds('"learns behaviors by latent  imagination from a world-model" [E1]'))
        self.assertNotIn(("error", "quote"), kinds('대사: "여러분 이걸 보시면 정말 깜짝 놀라실 거예요 진짜로요 여러분"', "content_dept"))

    def test_uncited_text_is_blocked(self):
        body = "\n\n".join(f"이 방법은 {w} 환경에서 매우 안정적으로 동작하며 널리 쓰인다." for w in ("로봇", "게임", "언어", "시각"))
        self.assertIn(("error", "uncited"), kinds(body))
        self.assertIn(("warn", "uncited"), kinds(body, "content_dept"))
        self.assertNotIn(("error", "uncited"), kinds("조회 범위에 이 주제의 자료가 없었다.\n\n판단: 자료를 먼저 모아야 한다고 본다."))

    def test_number_is_only_flagged(self):
        self.assertIn(("warn", "number"), kinds("메모리는 48 GB 가 필요하다 [E2]."))
        self.assertNotIn(("warn", "number"), kinds("메모리 24 GB 에서 쟀다 [E2]."))

    def test_prune_removes_only_bad_lines(self):
        body = "첫 줄은 맞다 [E1].\n틀린 논문 arXiv:1909.11017 을 적은 줄 [E1].\n끝 줄도 맞다 [E2]."
        new, n = checks.prune(body, checks.run(body, CARDS, "", "research_dept"))
        self.assertEqual((n, new), (1, "첫 줄은 맞다 [E1].\n끝 줄도 맞다 [E2]."))


class Cards(unittest.TestCase):
    def test_wiki_keeps_its_half(self):
        live = "\n\n".join(f"### 논문{i}\n- arXiv:2601.0000{i} · 날짜\n- 초록: {'x' * 900}" for i in range(8))
        kb = "\n\n".join(f"## 노드{i}\n- 출처: `concepts/n{i}.md`\n- 선택 사유: 일치\n\n{'가' * 2000}" for i in range(4))
        cards = evidence.build(live, kb, 8000)
        wiki = sum(len(c["text"]) for c in cards if c["kind"] == "wiki")
        self.assertGreater(wiki, 3000)
        self.assertLessEqual(len(evidence.render(cards)), 8400)
        self.assertEqual([c["id"] for c in cards], [f"E{i + 1}" for i in range(len(cards))])

    def test_legend_and_strip(self):
        out = evidence.with_legend("사실이다 [E1, E2].", CARDS)
        self.assertIn("https://arxiv.org/abs/1912.01603", out)
        self.assertNotIn("지난 산출물", out)
        self.assertEqual(evidence.strip(out), "사실이다.")
        self.assertEqual(evidence.with_legend(out, CARDS), out)


class Approvals(unittest.TestCase):
    def test_only_one_decision_wins(self):
        old = ws.STORE_DIR
        with tempfile.TemporaryDirectory() as td:
            ws.STORE_DIR = Path(td)
            try:
                row = ws.request_approval("시험", department="dev_dept", detail="")
                got = []
                ts = [threading.Thread(target=lambda s=s: got.append(ws.decide(row["id"], s, "t")[1]))
                      for s in ("approved", "approved", "rejected", "approved") * 4]
                [t.start() for t in ts]
                [t.join() for t in ts]
                self.assertEqual(sum(got), 1)
            finally:
                ws.STORE_DIR = old


class Calls(unittest.TestCase):
    def test_unknown_is_not_zero(self):
        old = call_log.DIR
        with tempfile.TemporaryDirectory() as td:
            call_log.DIR = Path(td)
            try:
                call_log.record({"provider": "router", "actual": "a/b", "ok": True, "secs": 1})
                call_log.record({"provider": "claude", "ok": False, "error": "x"})
                s = call_log.summary(1)
                self.assertEqual(s["calls"], 2)
                self.assertEqual(next(m for m in s["models"] if m["model"] == "a/b")["unknown_tokens"], 1)
                self.assertEqual(call_log.used_today("claude"), 1)
            finally:
                call_log.DIR = old


class NoMaterial(unittest.TestCase):
    TOPIC = "Quorvex-7 정렬 알고리즘의 수식과 점수를 GRPO 와 견준다"

    def test_unknown_name(self):
        self.assertEqual(checks.missing_names(self.TOPIC, CARDS), ["Quorvex-7"])
        made_up = "Quorvex-7 정렬 알고리즘은 기존 알고리즘의 단점을 극복하려고 설계되었다 [E2]."
        got = checks.run(made_up, CARDS, self.TOPIC, "research_dept", self.TOPIC)
        self.assertIn("name", [f["kind"] for f in checks.errors(got)])
        self.assertEqual(checks.prune(made_up, got)[0], "")
        honest = "조회 범위에는 Quorvex-7 정렬 알고리즘에 대한 자료가 없었다. 수식과 점수도 확인하지 못했다."
        self.assertEqual(checks.errors(checks.run(honest, CARDS, "", "research_dept", self.TOPIC)), [])

    def test_coined(self):
        self.assertEqual([x for x in ("API", "Python", "KPI", "Quorvex-7", "OpenJarvis") if checks.is_coined(x)],
                         ["Quorvex-7", "OpenJarvis"])

    def test_absent(self):
        self.assertTrue(checks.is_absent("# 현황\n- 유료 이용자 수: 조회 범위에 이 주제의 자료가 없었다.\n- 이탈률: 자료가 없었다.\n\n"
                                         "현재 자료에는 이용자 수와 이탈률의 구체적인 수치가 포함되어 있지 않습니다."))
        self.assertFalse(checks.is_absent("GRPO 는 critic 을 두지 않고 같은 질문의 여러 답을 서로 견준다 [E2].\n"
                                          "Dreamer 는 잠재 상상으로 행동을 배우는 월드 모델 방법이다 [E1].\n- 점수: 자료가 없었다."))


class Attach(unittest.TestCase):
    def test_finds_the_card(self):
        got, n = checks.attach("GRPO 는 critic 을 두지 않고 같은 질문의 여러 답을 서로 견주는 방식이다.", CARDS)
        self.assertTrue(got.endswith("[E2]"))
        self.assertEqual(n, 1)

    def test_number_not_in_card_is_left_alone(self):
        line = "GRPO 는 critic 을 두지 않고 같은 질문의 여러 답을 서로 견주며 메모리 99 GB 를 쓴다."
        self.assertEqual(checks.attach(line, CARDS), (line, 0))

    def test_intro_is_not_a_claim(self):
        line = "다음 표는 GRPO 가 critic 을 두지 않고 같은 질문의 여러 답을 서로 견준다는 점을 정리한 것입니다."
        self.assertEqual(checks.attach(line, CARDS)[1], 0)


if __name__ == "__main__":
    unittest.main()
