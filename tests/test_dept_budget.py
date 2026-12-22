"""부서별 비용 상한(bridge/dept_budget.py, C6) — 모델·네트워크 없이 돈다."""
import json
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT / "bridge"), str(ROOT / "shared_memory")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import call_log  # noqa: E402
import departments  # noqa: E402
import providers  # noqa: E402
import dept_budget as B  # noqa: E402

DAY = 86400


class Budget(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.saved = (departments.DIR, providers.CONFIG, B.ALERTS, call_log.DIR, sys.modules.get("notify"))
        departments.DIR = self.tmp / "departments"
        providers.CONFIG = self.tmp / "model_config.json"
        B.ALERTS = self.tmp / "budget_alerts.json"
        call_log.DIR = self.tmp / "calls"
        self.sent = []
        sys.modules["notify"] = types.SimpleNamespace(send=lambda text, quiet=False: self.sent.append(text))
        d = departments.DIR / "finance_dept"
        d.mkdir(parents=True)
        self.manifest(cost_cap={"daily": 1000, "monthly": 5000})
        self.config(prices={"openai/gpt-x": {"in": 1000, "out": 10000}})

    def tearDown(self):
        departments.DIR, providers.CONFIG, B.ALERTS, call_log.DIR, nb = self.saved
        if nb is None:
            sys.modules.pop("notify", None)
        else:
            sys.modules["notify"] = nb

    def manifest(self, **m):
        (departments.DIR / "finance_dept" / "department_manifest.json").write_text(
            json.dumps({"department_name": "금융투자부", **m}, ensure_ascii=False), encoding="utf-8")

    def config(self, **c):
        providers.CONFIG.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")

    def row(self, provider="openai", model="gpt-x", tin=100_000, tout=100_000, ts=None, ok=True, dept="finance_dept"):
        return {"ts": ts or time.time(), "provider": provider, "requested": model, "actual": model, "ok": ok,
                "tokens_in": tin, "tokens_out": tout, "dept": dept}

    # ── 값 매기기
    def test_cost(self):
        self.assertEqual(B.cost(self.row()), 1100.0)                      # 0.1M×1000 + 0.1M×10000
        self.assertEqual(B.cost(self.row(provider="router")), 0.0)        # 무료
        self.assertEqual(B.cost(self.row(provider="ollama")), 0.0)        # 로컬
        self.assertEqual(B.cost(self.row(provider="chatgpt")), 0.0)       # 플랜은 돈 0(횟수 상한은 따로)
        self.assertIsNone(B.cost(self.row(model="gpt-unknown")))           # 가격 모름
        self.assertIsNone(B.cost(self.row(tin=None)))                      # 토큰 모름
        self.assertEqual(B.cost(self.row(ok=False)), 0.0)

    def test_spent_daily_vs_monthly(self):
        now = time.mktime(time.strptime("2026-12-17 12:00", "%Y-%m-%d %H:%M"))
        rows = [self.row(ts=now), self.row(ts=now - DAY), self.row(ts=now - 20 * DAY),   # 11월 27일은 이번 달 아님
                self.row(ts=now, dept="dev_dept")]
        s = B.spent("finance_dept", now, rows)
        self.assertEqual(s["daily"], {"won": 1100.0, "unknown": 0})
        self.assertEqual(s["monthly"], {"won": 2200.0, "unknown": 0})

    def test_over(self):
        now = time.time()
        self.assertIn("상한 1,000원", B.over("finance_dept", now, [self.row(ts=now)]))
        self.assertEqual(B.over("finance_dept", now, [self.row(ts=now, tin=10_000, tout=10_000)]), "")
        self.assertIn("확인할 수 없", B.over("finance_dept", now, [self.row(ts=now, model="gpt-unknown")]))
        self.manifest()                                                    # 상한 없음 = 무제한
        self.assertEqual(B.over("finance_dept", now, [self.row(ts=now, tin=10**9)]), "")

    # ── 호출 직전 관문
    def test_gate_free_and_under_cap_unchanged(self):
        local = lambda d: "qwen2.5:7b"                                     # noqa: E731
        self.assertEqual(B.gate("finance_dept", "router", "auto", local), ("router", "auto"))
        self.assertEqual(B.gate("finance_dept", "openai", "gpt-x", local), ("openai", "gpt-x"))
        self.assertEqual(self.sent, [])

    def test_gate_user_choice_stops_and_alerts_once(self):
        call_log.record(self.row())                                         # 오늘 1,100원
        self.config(prices={"openai/gpt-x": {"in": 1000, "out": 10000}},
                    model_choice={"dept": {"finance_dept": {"provider": "openai", "model": "gpt-x"}}})
        for _ in range(2):
            with self.assertRaises(B.BudgetStop):
                B.gate("finance_dept", "openai", "gpt-x", lambda d: "qwen2.5:7b")
        self.assertEqual(len(self.sent), 1)                                 # 같은 날 두 번 알리지 않는다
        self.assertIn("바꾸지 않고", self.sent[0])

    def test_gate_not_chosen_goes_local(self):
        call_log.record(self.row())
        got = B.gate("finance_dept", "openai", "gpt-x", lambda d: "qwen2.5:7b")
        self.assertEqual(got, ("ollama", "qwen2.5:7b"))
        B.gate("finance_dept", "openai", "gpt-x", lambda d: "qwen2.5:7b")
        self.assertEqual(len(self.sent), 1)
        self.assertIn("로컬 모델(qwen2.5:7b)", self.sent[0])

    # ── 정본(departments)
    def test_departments_cost_cap(self):
        self.assertEqual(departments.get("finance_dept")["cost_cap"], {"daily": 1000, "monthly": 5000})
        d, err = departments.update("finance_dept", {"cost_cap": {"daily": -1}})
        self.assertIsNone(d)
        self.assertIn("0 이상", err)
        d, err = departments.update("finance_dept", {"cost_cap": {"monthly": "30000"}})
        self.assertEqual(d["cost_cap"], {"monthly": 30000})
        d, err = departments.update("finance_dept", {"cost_cap": None})
        self.assertIsNone(d["cost_cap"])
        m = json.loads((departments.DIR / "finance_dept" / "department_manifest.json").read_text(encoding="utf-8"))
        self.assertNotIn("cost_cap", m)


if __name__ == "__main__":
    unittest.main()
