"""작은 로컬 모델은 산출물 하나로, 「자료 불필요」 종류(12-10 사장님 결정) 시험.

python -m unittest discover tests. 모델을 부르지 않는다 — 프롬프트와 판정 함수만 본다.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT / "shared_memory"), str(ROOT / "bridge"), str(ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import project_runner as pr  # noqa: E402
import projects               # noqa: E402


def _proj(kind=None):
    d = {"id": "d1", "title": "회의 안건", "dept": "content_dept", "desc": "안건 다섯 개"}
    return {"id": "prj-test", "title": "안건", "idea": "다음 주 회의 안건 초안", "intent": "",
            "kind": kind, "plan": {"title": "안건", "deliverables": [d], "done_when": []},
            "artifacts": {}, "sources_by_d": {"d1": ""}, "cards_by_d": {"d1": []}, "sources": ""}, d


class SmallModelTest(unittest.TestCase):
    def test_size_from_name(self):
        self.assertEqual(pr.model_size_b("qwen2.5:7b"), 7.0)
        self.assertEqual(pr.model_size_b("gemma3:12b"), 12.0)
        self.assertEqual(pr.model_size_b("qwen2.5:32b-instruct-q4"), 32.0)
        self.assertEqual(pr.model_size_b("llama3.2:3b"), 3.0)

    def test_small_local_judgement(self):
        self.assertTrue(pr.small_local({"backend": "ollama", "model": "qwen2.5:7b"}))
        self.assertTrue(pr.small_local({"backend": "ollama", "model": "gemma3:12b"}))
        self.assertFalse(pr.small_local({"backend": "ollama", "model": "qwen2.5:32b"}))
        # 클라우드·라우터는 크기와 상관없이 지금처럼 쪼갠다
        self.assertFalse(pr.small_local({"backend": "router", "model": "auto"}))
        self.assertFalse(pr.small_local({"backend": "openrouter", "model": "qwen/qwen-2.5-7b-instruct:free"}))
        self.assertFalse(pr.small_local(None))

    def test_unknown_local_size_counts_as_small(self):
        pr._SIZE_CACHE["mystery-local:latest"] = None
        self.assertTrue(pr.small_local({"backend": "ollama", "model": "mystery-local:latest"}))

    def test_merge_keeps_parts_as_sections(self):
        plan = {"title": "회의 안건 초안", "deliverables": [
            {"id": f"d{i}", "title": f"안건 {i}", "dept": "content_dept", "desc": f"설명 {i}"} for i in range(1, 6)]}
        m = pr.merge_deliverables(plan, "아이디어")
        self.assertEqual(len(m["deliverables"]), 1)
        self.assertEqual(m["merged_from"], 5)
        one = m["deliverables"][0]
        self.assertEqual((one["id"], one["dept"], one["title"]), ("d1", "content_dept", "회의 안건 초안"))
        for i in range(1, 6):
            self.assertIn(f"안건 {i}", one["desc"])
        single = {"title": "x", "deliverables": plan["deliverables"][:1]}
        self.assertIs(pr.merge_deliverables(single, "x"), single)


class NodataTest(unittest.TestCase):
    def test_default_kind_keeps_research_rules(self):
        p, d = _proj()
        system, user = pr.draft_prompt(p, d)
        self.assertIn("첫머리에 적고", user)
        self.assertIn("[근거 자료]에 없는 구체적 수치", system)
        self.assertIn("[한마디]", system)

    def test_nodata_drops_research_rules(self):
        p, d = _proj(pr.NODATA)
        system, user = pr.draft_prompt(p, d)
        self.assertNotIn("첫머리에 적고", user)
        self.assertNotIn("[근거 자료]에 없는 구체적 수치", system)
        self.assertNotIn("[빠진 것 적기", system)
        self.assertIn("예상 시간", user + system)
        self.assertIn("확인된 것처럼", user)          # 바깥 사실 날조는 여전히 금지
        self.assertIn("[한마디]", system)

    def test_nodata_skips_lookup(self):
        p, d = _proj(pr.NODATA)
        p.pop("sources_by_d")
        self.assertEqual(pr._sources(p, d), "")

    def test_review_rule_by_kind(self):
        self.assertIn("반려하지 마세요", pr.NODATA_RULE)
        self.assertIn("바깥 사실", pr.NODATA_RULE)
        self.assertIn("지어낸 것으로 보고 반드시 반려", pr.GROUNDING_RULE)

    def test_nodata_results_stay_out_of_wiki(self):
        # 근거 없이 쓴 글이 위키에 쌓이면 다음 연구 일의 '근거'가 된다
        src = (ROOT / "bridge" / "project_runner.py").read_text(encoding="utf-8")
        self.assertIn("wiki_ok = not local_only(p) and not nodata(p)", src)

    def test_create_accepts_only_known_kinds(self):
        self.assertEqual(projects.KINDS, ("nodata",))
        src = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn('kind=body.get("kind") if body.get("kind") in projects.KINDS else None', src)


if __name__ == "__main__":
    unittest.main()
