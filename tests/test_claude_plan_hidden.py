"""Claude 플랜(claude.exe -p)은 공개판에서 숨긴다 — 12-11 결정(Anthropic 이용 조건: 제3자 앱의 구독 중계 불허).

개인용 스위치 JOGAKBO_PERSONAL_CLAUDE_PLAN=1 일 때만 목록·실행에 나온다. 이미 골라 둔 설정은 바꾸지 않고
'이 판에서는 쓸 수 없음' 으로 알리며, 호출은 다른 모델로 넘기지 않고 멈춘다.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "bridge")]

import providers  # noqa: E402


class Hidden(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._saved = (providers.CONFIG, providers.ROOT, providers._models, dict(providers._CACHE),
                       os.environ.pop("JOGAKBO_PERSONAL_CLAUDE_PLAN", None))
        providers.CONFIG = Path(self.tmp.name) / "runtime_config.json"
        providers.ROOT = Path(self.tmp.name)                 # .env 도 임시 폴더(진짜 .env 를 읽지 않는다)
        providers._models = lambda name: {"ready": True, "why": "", "models": [{"id": "m", "label": "m"}]}
        providers._CACHE.clear()
        self.called = []
        self._run = dict(providers._RUN)
        providers._RUN["claude"] = lambda m, ms, ex: self.called.append(m)

    def tearDown(self):
        providers.CONFIG, providers.ROOT, providers._models, cache, env = self._saved
        providers._CACHE.clear()
        providers._CACHE.update(cache)
        providers._RUN.clear()
        providers._RUN.update(self._run)
        os.environ.pop("JOGAKBO_PERSONAL_CLAUDE_PLAN", None)
        if env is not None:
            os.environ["JOGAKBO_PERSONAL_CLAUDE_PLAN"] = env
        self.tmp.cleanup()

    def test_hidden_by_default(self):
        self.assertTrue(providers.hidden("claude"))
        self.assertFalse(providers.hidden("anthropic"))      # Claude API(키)는 공식 경로 — 그대로
        self.assertFalse(providers.hidden("chatgpt"))
        ids = [r["id"] for r in providers.catalog(fresh=True)]
        self.assertNotIn("claude", ids)
        self.assertIn("anthropic", ids)
        self.assertIn("chatgpt", ids)
        with self.assertRaises(providers.ProviderError) as cm:
            providers.run("claude", "sonnet", [{"role": "user", "content": "x"}], {})
        self.assertIn("이 판에서는 쓸 수 없습니다", str(cm.exception))
        self.assertEqual(self.called, [])                    # 부르지도 않는다
        with self.assertRaises(providers.ProviderError):
            providers.pickable({"provider": "claude", "model": "sonnet"})
        self.assertEqual(providers.pickable({"provider": "anthropic", "model": "x"})["provider"], "anthropic")

    def test_saved_choice_kept_and_reported(self):
        providers.save_config({"model_choice": {"default": {"provider": "claude", "model": "sonnet"},
                                                "dept": {"research": {"provider": "claude", "model": "opus"},
                                                         "law": {"provider": "ollama", "model": "q"}}}})
        # 설정은 그대로(몰래 바꾸지 않는다)
        self.assertEqual(providers.choice_for("research"), {"provider": "claude", "model": "opus"})
        miss = [m for m in providers.missing_choices() if m.get("reason") == "hidden"]
        self.assertEqual(sorted(m["where"] for m in miss), ["default", "research"])
        self.assertTrue(all("다른 두뇌를 고르세요" in m["why"] for m in miss))

    def test_personal_switch(self):
        (Path(self.tmp.name) / ".env").write_text("JOGAKBO_PERSONAL_CLAUDE_PLAN=1\n", encoding="utf-8")
        self.assertFalse(providers.hidden("claude"))
        self.assertIn("claude", [r["id"] for r in providers.catalog(fresh=True)])
        providers.save_config({"plans": {"claude": {"enabled": True, "daily": 5}}})
        providers.run("claude", "sonnet", [{"role": "user", "content": "x"}], {})
        self.assertEqual(self.called, ["sonnet"])
        self.assertEqual(providers.missing_choices(), [])
        os.environ["JOGAKBO_PERSONAL_CLAUDE_PLAN"] = "0"        # 환경 변수가 .env 를 이긴다
        self.assertTrue(providers.hidden("claude"))

    def test_lite_bobo_stops_with_notice(self):
        import lite_bobo
        providers.save_config({"model_choice": {"default": {"provider": "claude", "model": "sonnet"}}})
        backend, model, why = lite_bobo.pick()
        self.assertEqual((backend, model), ("", ""))
        self.assertIn("이 판에서는 쓸 수 없습니다", why)


if __name__ == "__main__":
    unittest.main()
