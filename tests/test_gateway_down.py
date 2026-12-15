"""게이트웨이 꺼짐(12-10 런타임 1단계): API_SERVER_KEY 는 있는데 8642 가 받지 않으면 기본 보보로 넘긴다.

server.py 를 모듈로 불러 _assistant_call 만 부른다(서버를 띄우지 않는다 — 띄우면 GPU 감시·알림이 켜진다).
게이트웨이 주소는 아무도 듣지 않는 포트로 바꾼다."""
import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "bridge")]


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()                      # 닫은 포트 — 아무도 듣지 않는다
    return port


class GatewayDown(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        import lite_bobo
        import providers
        cls.server, cls.lb, cls.providers = server, lite_bobo, providers

    def setUp(self):
        s, lb = self.server, self.lb
        self.tmp = tempfile.TemporaryDirectory()
        self._saved = (s.ASSISTANT_BASE, os.environ.get("API_SERVER_KEY"), lb.STORE, lb.pick, lb._call,
                       lb._kb_context, dict(s._LITE_FOR))
        s.ASSISTANT_BASE = f"http://127.0.0.1:{_free_port()}"
        s._GW_DOWN_UNTIL[0] = 0.0
        os.environ["API_SERVER_KEY"] = "test-key"
        lb.STORE = Path(self.tmp.name) / "s"
        lb.pick = lambda auto=False: ("ollama", "fake:1b", "자동(로컬)")
        lb._kb_context = lambda q: ("", [])
        lb._call = lambda *a: self.providers.Result(text="기본 보보의 답")
        import ollama_fit
        self._of = (ollama_fit.num_ctx, ollama_fit.loaded)
        ollama_fit.num_ctx, ollama_fit.loaded = (lambda m: 8192), (lambda m: True)

    def tearDown(self):
        s, lb = self.server, self.lb
        base, key, lb.STORE, lb.pick, lb._call, lb._kb_context, lite_for = self._saved
        s.ASSISTANT_BASE = base
        s._GW_DOWN_UNTIL[0] = 0.0
        s._LITE_FOR.clear()
        s._LITE_FOR.update(lite_for)
        if key is None:
            os.environ.pop("API_SERVER_KEY", None)
        else:
            os.environ["API_SERVER_KEY"] = key
        import ollama_fit
        ollama_fit.num_ctx, ollama_fit.loaded = self._of
        self.tmp.cleanup()

    def test_health_says_gateway_down(self):
        st, body = self.server._assistant_call("GET", "/health")
        self.assertEqual(st, 200)
        self.assertTrue(body["gateway_down"] and body["lite"])
        self.assertEqual(body["notice"], self.server.GATEWAY_DOWN_NOTE)

    def test_chat_on_hermes_session_goes_lite(self):
        st, body = self.server._assistant_call("POST", "/api/sessions/api_abc_123/chat",
                                               {"message": "안녕"}, timeout=5)
        self.assertEqual(st, 200)
        self.assertEqual(body["message"]["content"], "기본 보보의 답")
        self.assertTrue(body["gateway_down"])
        # 같은 Hermes 대화의 다음 질문은 같은 가벼운 대화로 이어진다
        lite_sid = self.server._LITE_FOR["api_abc_123"]
        self.server._assistant_call("POST", "/api/sessions/api_abc_123/chat", {"message": "또"}, timeout=5)
        self.assertEqual(len(self.lb._load(lite_sid)["messages"]), 4)

    def test_new_session_and_lite_ids(self):
        st, body = self.server._assistant_call("POST", "/api/sessions", {"title": "대시보드 · 1"})
        sid = body["session"]["id"]
        self.assertTrue(sid.startswith("lite_") and body["gateway_down"])
        # lite_ 대화는 키가 있어도(게이트웨이가 돌아와도) 기본 보보가 받는다
        st, body = self.server._assistant_call("POST", f"/api/sessions/{sid}/chat", {"message": "안녕"})
        self.assertEqual((st, body["message"]["content"]), (200, "기본 보보의 답"))
        self.assertNotIn("gateway_down", body)

    def test_old_history_is_honest(self):
        st, body = self.server._assistant_call("GET", "/api/sessions/api_abc_123/messages")
        self.assertEqual(st, 503)
        self.assertIn("꺼져", body["error"])

    def test_refused_vs_timeout(self):
        self.assertTrue(self.server._gateway_refused(ConnectionRefusedError(10061, "refused")))
        self.assertFalse(self.server._gateway_refused(TimeoutError("timed out")))


if __name__ == "__main__":
    unittest.main()
