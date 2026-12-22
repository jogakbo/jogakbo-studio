"""위키 관문(kb_gate) — 12-16 「위키 관문」 1단계. 모델을 부르지 않는 기계 대조."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "bridge"), str(ROOT / "shared_memory")]

import kb_gate  # noqa: E402

RAW = """---
type: "article"
source_url: "https://example.org/omega"
title: "Omega v1"
---

# Omega v1

Omega is a framework for long-running agents. It keeps state across 48 hour sessions.
In our benchmark Omega completes 71.2% of tasks, compared with 55.0% for the baseline.
Omega runs on a single RTX 4090 and is released under the Apache-2.0 license.

## Next

- Planned: support for multi-node clusters in a future release.
""" + "\n".join(f"Detail line {i}: the scheduler checkpoints every step to disk." for i in range(60))


def doc(body: str, **fm) -> str:
    base = {"title": "Omega v1 — 장기 실행 에이전트", "type": "reference", "tags": ["agent"],
            "sources": [{"type": "web", "url": "https://example.org/omega", "path": "raw/articles/omega.md"}],
            "related": ["agent-harness-cost-and-state"]}
    base.update(fm)
    import yaml
    return "---\n" + yaml.safe_dump(base, allow_unicode=True, sort_keys=False) + "---\n\n" + body


class Gate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.kb = Path(self.tmp.name)
        (self.kb / "raw" / "articles").mkdir(parents=True)
        (self.kb / "references").mkdir()
        (self.kb / "raw" / "articles" / "omega.md").write_text(RAW, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_gate(self, body, **fm):
        return kb_gate.check(doc(body, **fm), kb=self.kb, path="references/omega.md")

    def test_auto_blocks_not_claims(self):
        # refresh_links.py 자동 블록(주석 줄·목록)은 대조 대상이 아니다 — 주석의 auto·papers·refresh_links.py 를 이름으로 잡던 오탐
        body = ("## 요약\n\n- Omega 는 장기 실행 에이전트 프레임워크다.\n\n"
                "<!-- auto:papers — refresh_links.py 가 매일 다시 씁니다. 손으로 고치지 마십시오 -->\n"
                "## 이 개념을 다룬 위키 논문 (자동)\n\n이 개념에 이어진 논문 **3편**\n\n"
                "- [[zeta-paper|Zeta: Quantum Sparrow Routing for Hyperbolic Llamas]] — ZetaNet 99.9%\n"
                "<!-- /auto:papers -->\n"
                "<!-- auto:links -->\n- Gamma Delta Epsilon 은 다른 글이다.\n<!-- /auto:links -->\n")
        sents = [s for _, s, _ in kb_gate.claims(body, 1)]
        self.assertEqual(len(sents), 1, sents)
        self.assertIn("Omega", sents[0])
        r = self.run_gate(body)
        self.assertEqual(r["flags"], [], r)

    def test_clean_doc_passes(self):
        r = self.run_gate("## 요약\n\n- Omega 는 장기 실행 에이전트 프레임워크다.\n"
                          "- 벤치마크에서 과제의 71.2% 를 끝냈고 기준선은 55.0% 였다.\n")
        self.assertEqual(r["flags"], [], r)
        self.assertTrue(r["ok"], r)

    def test_number_and_name_not_in_source(self):
        r = self.run_gate("## 요약\n\n- 벤치마크에서 과제의 83.4% 를 끝냈다.\n- Kubernetes 위에서 WASM 으로 돈다.\n")
        whys = " ".join(f["why"] for f in r["flags"])
        self.assertIn("83.4", whys)
        self.assertIn("Kubernetes", whys)
        self.assertIn("WASM", whys)
        self.assertFalse(r["ok"])

    def test_plan_stated_as_fact_uncited(self):
        r = self.run_gate("## 핵심\n\n- 멀티 노드 클러스터를 지원한다(multi-node clusters).\n")
        self.assertTrue(any("계획·예정" in f["why"] for f in r["flags"]), r)

    def test_url_not_in_source(self):
        r = self.run_gate("## 요약\n\n- 결과표는 https://example.org/omega/results 에 있다(Omega).\n")
        self.assertTrue(any("주소가 원문에 없음" in f["why"] for f in r["flags"]), r)

    def test_missing_raw_and_short_raw(self):
        r = kb_gate.check(doc("- Omega 는 프레임워크다.\n", sources=[{"type": "web", "url": "u", "path": "raw/x.md"}]),
                          kb=self.kb)
        self.assertEqual(r["missing_raw"], ["raw/x.md"])
        self.assertFalse(r["ok"])
        r = kb_gate.check(doc("- Omega 는 프레임워크다.\n"), "Omega is a framework.", kb=self.kb)
        self.assertTrue(any("원문 사본이 짧음" in f["why"] for f in r["flags"]))

    def test_schema_hub_only_and_duplicate(self):
        r = self.run_gate("- Omega 는 장기 실행 에이전트 프레임워크다.\n", related=["rl", "llm"], tags=[])
        self.assertTrue(any("tags 없음" in s for s in r["schema"]), r["schema"])
        self.assertTrue(any("허브" in s for s in r["schema"]), r["schema"])
        (self.kb / "references" / "old.md").write_text(
            doc("x", sources=[{"type": "paper", "url": "https://arxiv.org/abs/2512.01234"}]), encoding="utf-8")
        r = kb_gate.check(doc("- Omega 는 프레임워크다.\n",
                              sources=[{"type": "paper", "url": "https://arxiv.org/abs/2512.01234",
                                        "path": "raw/articles/omega.md"}]), kb=self.kb, path="references/new.md")
        self.assertTrue(any("2512.01234" in s and "old.md" in s for s in r["schema"]), r["schema"])

    def test_raw_mode_needs_type(self):
        r = kb_gate.check('---\ntitle: "x"\n---\n\nbody', kb=self.kb, mode="raw")
        self.assertEqual(r["schema"], ["type 없음"])

    def test_false_positive_patterns_1216(self):
        ko = ("이 도구는 데스크톱에서 돈다. 사람이 동작한다고 확인했다. 전환되는지 시험했다. "
              "개인정보는 밖으로 나가지 않는다. 결과는 분명해진다.\n" * 30)
        bad = kb_gate.check_lines(["CONNECT AI LAB 이 동작한다고 밝혔다.", "Chrome 에서 전환되는지 봤다.",
                                   "[[llm-pentest-agent]] 와 이어진다.", "데스크톱 앱이다."],
                                  "CONNECT AI LAB Chrome\n" + ko)[1]
        self.assertEqual(bad, [])

    def test_pickle_doc_shapes_not_flagged(self):
        """12-16 실측(피클 12건): 표 머리 행, '조각보 축·AERMOD 축' 판정 줄, [[링크]]만 있는 줄, 영어 원문의
        한국어 번역 문장, 〔kind:news〕 꼬리, '본문 미열람' 같은 자기 고지는 원문 주장이 아니다."""
        r = self.run_gate("## 핵심\n\n| 항목 | 원문 값 | 비고 |\n|---|---|---|\n| 과제 완료율 | 71.2% | Omega 〔kind:news〕 |\n\n"
                          "- 장기 실행 에이전트가 상태를 오래 유지하는 문제를 다룬다.\n"
                          "- 본문 세부 표는 미열람.\n\n## 판단\n\n**조각보 축 (해당)**: jogakbo/studio 에 쓸 만하다.\n"
                          "**AERMOD 축**: 비해당.\n[[agent-harness-cost-and-state]]\n")
        self.assertEqual(r["flags"], [], r["flags"])

    def test_math_symbols_are_not_names(self):
        bad = lambda s: kb_gate.check_lines([s], RAW)[1]  # noqa: E731
        for s in (r"정책 $\pi_\theta(a|s)$ 를 갱신한다", r"기댓값 $$\mathbb{E}[r_t + \gamma V]$$ 를 쓴다",
                  r"상태 \(s_t = phi_x\) 이다", "길이 $n$ 과 $d$ 를 곱한다"):
            self.assertEqual(bad(s), [], s)
        # 수식 밖의 이름과 돈 표기 사이의 이름은 그대로 잡는다
        self.assertTrue(any("Zeta" in x for x in bad(r"Zeta 는 $\theta$ 를 쓴다")))
        self.assertTrue(any("Zeta" in x for x in bad("가격은 $48 이고 Zeta 는 $48 이다")))

    def test_cite_window_two_lines(self):
        lines = [f"line {i}" for i in range(1, 20)]
        lines[9] = "beam size 5 by default; WER is similar"     # L10
        self.assertEqual(kb_gate.cite_check("beam size, WER 를 맞춘다", [12], lines, korean=False), [])

    @unittest.skipUnless(shutil.which("git"), "git 이 없음")
    def test_cli_branch_table(self):
        kb = self.kb
        run = lambda *a: subprocess.run(["git", "-C", str(kb), *a], capture_output=True, text=True, check=True)
        run("init", "-q", "-b", "main")
        run("config", "user.email", "t@t")
        run("config", "user.name", "t")
        run("add", "-A")
        run("commit", "-qm", "base")
        run("checkout", "-qb", "kb/pickle")
        (kb / "references" / "omega.md").write_text(doc("## 요약\n\n- 과제의 99.9% 를 끝냈다(Omega).\n"),
                                                    encoding="utf-8")
        run("add", "-A")
        run("commit", "-qm", "pickle")
        out = subprocess.run([sys.executable, str(ROOT / "kb_gate.py"), "--kb", str(kb), "--branch", "kb/pickle",
                              "--base", "main", "--json", "--no-fetch"], capture_output=True, text=True,
                             encoding="utf-8")
        res = json.loads(out.stdout)
        self.assertEqual([r["path"] for r in res], ["references/omega.md"])
        self.assertTrue(any("99.9" in f["why"] for f in res[0]["flags"]))
        self.assertEqual(out.returncode, 1)


if __name__ == "__main__":
    unittest.main()
