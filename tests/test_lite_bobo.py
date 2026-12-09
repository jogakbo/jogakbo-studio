"""가벼운 보보(bridge/lite_bobo.py) 시험 — Hermes 없이 메인 채팅이 도는지.

모델은 부르지 않는다(call_llm 을 가짜로). 응답 모양이 Hermes 게이트웨이와 같아야 화면이 그대로 돈다.
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "bridge")]

import agent_dispatcher as d  # noqa: E402
import lite_bobo as lb  # noqa: E402


class Lite(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._saved = (lb.STORE, lb.pick, d.call_llm, lb._kb_context)
        lb.STORE = Path(self.tmp.name) / "s"
        lb.pick = lambda: ("ollama", "fake:1b", "자동(로컬)")
        lb._kb_context = lambda q: "[위키 자료]\n- 트랜스포머: 어텐션만 쓴다"
        self.sent = []

        def fake(backend, model, messages, **kw):
            self.sent.append(messages)
            return "<think>생각</think>안녕하세요, 보보입니다."
        d.call_llm = fake

    def tearDown(self):
        lb.STORE, lb.pick, d.call_llm, lb._kb_context = self._saved
        self.tmp.cleanup()

    def test_gateway_shapes(self):
        st, h = lb.handle("GET", "/health")
        self.assertEqual((st, h["ok"], h["lite"]), (200, True, True))
        st, made = lb.handle("POST", "/api/sessions", {"title": "대시보드 · 1"})
        sid = made["session"]["id"]
        self.assertEqual(lb.handle("POST", "/api/sessions", {"title": "대시보드 · 1"})[0], 400)   # 제목 중복
        st, r = lb.handle("POST", f"/api/sessions/{sid}/chat", {"message": "트랜스포머가 뭐야"})
        self.assertEqual(st, 200)
        self.assertEqual(r["message"], {"role": "assistant", "content": "안녕하세요, 보보입니다."})
        self.assertIn("[위키 자료]", self.sent[0][-1]["content"])          # 근거는 사용자 자리에
        self.assertEqual(self.sent[0][0]["role"], "system")
        st, ms = lb.handle("GET", f"/api/sessions/{sid}/messages")
        self.assertEqual([m["role"] for m in ms["data"]], ["user", "assistant"])
        self.assertEqual(ms["data"][0]["content"], "트랜스포머가 뭐야")      # 자료는 기록에 남기지 않는다
        st, ls = lb.handle("GET", "/api/sessions?limit=10")
        self.assertEqual(ls["data"][0]["preview"], "트랜스포머가 뭐야")
        self.assertEqual(lb.handle("PATCH", f"/api/sessions/{sid}", {"title": "새 제목"})[1]["session"]["title"], "새 제목")
        self.assertEqual(lb.handle("DELETE", f"/api/sessions/{sid}")[0], 200)
        self.assertEqual(lb.handle("GET", f"/api/sessions/{sid}/messages")[0], 404)

    def test_no_model(self):
        lb.pick = lambda: ("", "", "쓸 수 있는 모델이 없습니다")
        sid = lb.handle("POST", "/api/sessions", {})[1]["session"]["id"]
        st, r = lb.handle("POST", f"/api/sessions/{sid}/chat", {"message": "안녕"})
        self.assertEqual(st, 503)
        self.assertIn("모델이 없습니다", r["error"])

    def test_tool_asks_get_fixed_reply(self):
        # 12-09: 7B 모델은 "주소를 주시면 위키에 넣을 수 있습니다" 라고 지어냈다. 모델을 부르지 않는다.
        sid = lb.handle("POST", "/api/sessions", {})[1]["session"]["id"]
        for q in ("https://example.com 읽고 요약해 줘", "이 내용 위키에 넣어 줘"):
            st, r = lb.handle("POST", f"/api/sessions/{sid}/chat", {"message": q})
            self.assertEqual((st, r["message"]["content"]), (200, lb.TOOL_REPLY))
        self.assertEqual(self.sent, [])
        self.assertIn("자료 넣기", lb.TOOL_REPLY)
        # 첨부 파일 경로가 있으면 읽을 수 있으므로 모델에 넘긴다
        lb.handle("POST", f"/api/sessions/{sid}/chat",
                  {"message": "첨부: workspace/uploads/a.txt 를 위키에 넣을지 판단해 줘"})
        self.assertEqual(len(self.sent), 1)

    def test_bad_id(self):
        self.assertEqual(lb.handle("GET", "/api/sessions/../../x/messages")[0], 404)


if __name__ == "__main__":
    unittest.main()
