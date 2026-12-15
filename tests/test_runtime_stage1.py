"""런타임 1단계(12-10): 빨리 실패·자동 넘김·게이트웨이 꺼짐·Hermes 대기 단계·사라진 모델. 모델·네트워크는 부르지 않는다."""
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "bridge")]

import agent_dispatcher as d  # noqa: E402
import hermes_live  # noqa: E402
import lite_bobo as lb  # noqa: E402
import ollama_fit  # noqa: E402
import providers  # noqa: E402


class FastFail(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._saved = (lb.STORE, lb.pick, lb._call, lb._kb_context, lb._local_model, lb.FAST_FAIL,
                       ollama_fit.num_ctx, ollama_fit.loaded, d.call_log.record)
        lb.STORE = Path(self.tmp.name) / "s"
        lb._kb_context = lambda q: ("", [])
        ollama_fit.num_ctx = lambda m: 8192
        ollama_fit.loaded = lambda m: True
        d.call_log.record = lambda row: row
        self.calls = []

    def tearDown(self):
        (lb.STORE, lb.pick, lb._call, lb._kb_context, lb._local_model, lb.FAST_FAIL,
         ollama_fit.num_ctx, ollama_fit.loaded, d.call_log.record) = self._saved
        self.tmp.cleanup()

    def ask(self, text="안녕", **kw):
        sid = lb.create("")["id"]
        return lb.chat(sid, text, **kw)

    def test_fixed_model_blocked_korean_and_buttons(self):
        lb.pick = lambda auto=False: ("router", "gemini-2.5-flash", "모델 설정")

        def boom(backend, model, *a):
            self.calls.append(model)
            raise providers.ProviderError("HTTP 429: Too Many Requests — quota exceeded for model")
        lb._call = boom
        lb._local_model = lambda: "qwen2.5:7b"
        st, r = self.ask()
        self.assertEqual(st, 502)
        self.assertEqual(r["code"], "model_blocked")
        self.assertEqual(r["actions"], ["retry", "other_model"])
        self.assertEqual(r["error"], "gemini-2.5-flash 이(가) 사용 한도에 걸렸습니다.")
        self.assertNotIn("Too Many", r["error"] + r["hint"])         # 영어 원문은 화면 글에 없다
        self.assertIn("429", r["detail"])
        self.assertEqual(self.calls, ["gemini-2.5-flash"])             # 다른 모델로 몰래 바꾸지 않는다

    def test_fixed_model_silent_for_20s(self):
        lb.FAST_FAIL = 0.5
        lb.pick = lambda auto=False: ("router", "slow-model", "모델 설정")
        lb._call = lambda *a: time.sleep(3)
        t0 = time.time()
        st, r = self.ask()
        self.assertLess(time.time() - t0, 2)
        self.assertEqual(st, 502)
        self.assertIn("초 안에 답을 시작하지 못했습니다", r["error"])

    def test_streaming_answer_is_not_cut(self):
        lb.FAST_FAIL = 0.3

        def slow_stream(backend, model, msgs, ctx, on_text, sid):
            on_text("첫 글자")
            time.sleep(0.8)
            return providers.Result(text="첫 글자가 나온 뒤 오래 걸린 답")
        lb.pick = lambda auto=False: ("router", "m", "모델 설정")
        lb._call = slow_stream
        st, r = self.ask()
        self.assertEqual((st, r["message"]["content"]), (200, "첫 글자가 나온 뒤 오래 걸린 답"))

    def test_auto_falls_back_to_local_with_note(self):
        lb.pick = lambda auto=False: ("router", "auto:hermes", "자동(FreeLLMAPI)")
        lb._local_model = lambda: "qwen2.5:7b"

        def call(backend, model, *a):
            self.calls.append(f"{backend}/{model}")
            if backend == "router":
                raise providers.ProviderError("HTTP 503 Service Unavailable")
            return providers.Result(text="로컬이 답했습니다.")
        lb._call = call
        st, r = self.ask()
        self.assertEqual(st, 200)
        self.assertEqual(self.calls, ["router/auto:hermes", "ollama/qwen2.5:7b"])
        self.assertEqual(r["model"], "ollama/qwen2.5:7b")
        self.assertEqual(r["fallback"], "무료 클라우드가 모델 서버가 지금 받지 않아 로컬 qwen2.5:7b 로 넘겨 답했습니다.")
        self.assertTrue(r["message"]["content"].endswith(f"({r['fallback']})"))

    def test_other_model_button_uses_auto(self):
        seen = []
        lb.pick = lambda auto=False: seen.append(auto) or ("ollama", "x", "자동(로컬)" if auto else "모델 설정")
        lb._call = lambda *a: providers.Result(text="답")
        sid = lb.create("")["id"]
        st, _ = lb.handle("POST", f"/api/sessions/{sid}/chat", {"message": "안녕", "auto_once": True})
        self.assertEqual((st, seen), (200, [True]))

    def test_korean_error_table(self):
        cases = {"HTTP 429 rate limit": "사용 한도에 걸렸습니다", "model on cooldown": "잠시 쉬는 중입니다(쿨다운)",
                 "HTTP 401 Unauthorized": "키가 맞지 않거나 권한이 없습니다", "404 model not found": "그 모델을 찾지 못했습니다",
                 "HTTP 503": "모델 서버가 지금 받지 않습니다", "Connection refused": "모델 서버에 연결하지 못했습니다"}
        for raw, want in cases.items():
            self.assertEqual(lb.korean_error(RuntimeError(raw)), want, raw)
            lb.korean_error(RuntimeError(raw)).encode("cp949")


class HermesLive(unittest.TestCase):
    LOG = """2026-12-10 18:49:07,1 INFO [api_x_1] agent.turn_context: conversation turn: session=api_x_1 model=auto:hermes
2026-12-10 18:49:07,2 INFO [api_x_1] agent.conversation_loop: API call #1: model=old-model provider=custom
2026-12-10 18:49:08,1 INFO [api_x_1] agent.turn_context: conversation turn: session=api_x_1 model=auto:hermes
2026-12-10 18:49:08,2 INFO [api_x_1] plugins.cite-guard: wiki attach: session api_x_1 — [] + kb hits []
2026-12-10 18:49:09,3 WARNING [api_x_1] agent.conversation_loop: API call failed (attempt 1/5) error_type=RateLimitError thread=a
2026-12-10 18:49:09,4 INFO [api_y_2] agent.conversation_loop: API call failed (attempt 3/5) error_type=RateLimitError
2026-12-10 18:49:10,5 INFO [api_x_1] agent.chat_completion_helpers: Fallback activated: auto:hermes → qwen3-kb (custom)
2026-12-10 18:49:11,6 INFO [api_x_1] agent.tool_executor: tool mcp_jogakbo_kb_search_nodes completed (0.44s, 8717 chars)"""

    def test_steps_of_last_turn_only(self):
        r = hermes_live.parse(self.LOG.splitlines(), "api_x_1")
        self.assertEqual(r["steps"], ["질문을 받았습니다", "위키 자료 붙이는 중", "무료 모델 한도 — 다시 시도 1/5",
                                      "qwen3-kb 로 넘김", "도구 사용: kb_search_nodes"])
        self.assertEqual((r["label"], r["model"], r["retries"]), ("도구 사용: kb_search_nodes", "qwen3-kb", 1))

    def test_unknown_session_and_bad_id(self):
        self.assertFalse(hermes_live.parse(self.LOG.splitlines(), "api_z_9")["active"])
        self.assertFalse(hermes_live.live("nope.log", "../x")["active"])

    def test_reads_file_tail(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "agent.log"
            p.write_text("x" * 1000 + "\n" + self.LOG + "\n", encoding="utf-8")
            self.assertEqual(hermes_live.live(str(p), "api_x_1")["model"], "qwen3-kb")


class MissingModel(unittest.TestCase):
    def setUp(self):
        self._saved = (providers._models, providers.config, dict(providers._CACHE))
        providers._CACHE.clear()
        providers._models = lambda name: ({"ready": True, "models": [{"id": "qwen2.5:7b"}]} if name == "ollama"
                                          else {"ready": False, "models": []})
        providers.config = lambda: {"model_choice": {"bobo": {"provider": "ollama", "model": "gone:9b"},
                                                     "default": {"provider": "ollama", "model": "qwen2.5:7b"},
                                                     "dept": {"x": {"provider": "router", "model": "y"}}}}

    def tearDown(self):
        providers._models, providers.config = self._saved[0], self._saved[1]
        providers._CACHE.clear()
        providers._CACHE.update(self._saved[2])

    def test_listed_and_missing(self):
        self.assertIs(providers.listed("ollama", "qwen2.5:7b"), True)
        self.assertIs(providers.listed("ollama", "gone:9b"), False)
        self.assertIsNone(providers.listed("router", "y"))          # 목록을 못 읽으면 '사라짐' 이라 하지 않는다
        self.assertEqual(providers.missing_choices(),
                         [{"where": "bobo", "label": "보보 대화", "provider": "ollama", "model": "gone:9b"}])

    def test_calls_go_auto(self):
        self.assertIsNone(providers.bobo_override())                # Hermes: 사라진 모델을 넘기지 않는다
        saved = (d._router_key, lb._local_model)
        try:
            d._router_key = lambda: ""
            lb._local_model = lambda: "qwen2.5:7b"
            b, m, why = lb.pick()
            self.assertEqual((b, m), ("ollama", "qwen2.5:7b"))
            self.assertIn("목록에서 사라짐", why)
        finally:
            d._router_key, lb._local_model = saved


if __name__ == "__main__":
    unittest.main()
