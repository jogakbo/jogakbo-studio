"""기본 보보(bridge/lite_bobo.py) 시험 — Hermes 없이 메인 채팅이 도는지.

모델은 부르지 않는다(_call 을 가짜로, /api/chat 은 이 프로세스 안의 가짜 Ollama 로).
응답 모양이 Hermes 게이트웨이와 같아야 화면이 그대로 돈다.
"""
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "bridge")]

import agent_dispatcher as d  # noqa: E402
import lite_bobo as lb  # noqa: E402
import ollama_fit  # noqa: E402
import providers  # noqa: E402


class Lite(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._saved = (lb.STORE, lb.pick, lb._call, lb._kb_context, ollama_fit.num_ctx, ollama_fit.loaded)
        lb.STORE = Path(self.tmp.name) / "s"
        lb.pick = lambda: ("ollama", "fake:1b", "자동(로컬)")
        lb._kb_context = lambda q: ("[위키 자료]\n- 트랜스포머 (concepts/transformer.md)\n  L9: 어텐션만 쓴다",
                                    [{"path": "concepts/transformer.md", "line": 9, "text": "어텐션만 쓴다",
                                      "kind": None}])
        ollama_fit.num_ctx = lambda m: 8192
        ollama_fit.loaded = lambda m: False
        self.sent = []
        self.seen_live = []
        self.logged = []
        self._rec = d.call_log.record
        d.call_log.record = self.logged.append              # 진짜 logs/calls 에 쓰지 않는다

        def fake(backend, model, messages, ctx, on_text, sid):
            self.sent.append(messages)
            self.ctx = ctx
            on_text("<think>생각 중")                       # 닫히지 않은 생각은 보이지 않는다
            self.seen_live.append(lb.live(sid))
            on_text("<think>생각</think>안녕하세요")
            self.seen_live.append(lb.live(sid))
            return providers.Result(text="<think>생각</think>안녕하세요, 보보입니다.")
        lb._call = fake

    def tearDown(self):
        (lb.STORE, lb.pick, lb._call, lb._kb_context, ollama_fit.num_ctx, ollama_fit.loaded) = self._saved
        d.call_log.record = self._rec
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
        st, r = lb.handle("POST", f"/api/sessions/{sid}/chat", {"message": "이 내용 위키에 넣어 줘"})
        self.assertEqual((st, r["message"]["content"]), (200, lb.TOOL_REPLY))
        self.assertNotIn("actions", r)
        # 12-11: 링크를 주면 고정 답 대신 [넣기] 버튼(같은 kb_link 엔진). 모델은 부르지 않는다.
        st, r = lb.handle("POST", f"/api/sessions/{sid}/chat",
                          {"message": "https://example.com/a?utm_source=x 읽고 요약해 줘 https://youtu.be/dQw4w9WgXcQ"})
        self.assertEqual(st, 200)
        self.assertEqual(r["message"]["content"], lb.LINK_ASK.format(n=2))
        self.assertEqual(r["actions"], ["kb_links"])
        self.assertEqual(len(r["links"]), 2)
        self.assertEqual(self.sent, [])
        self.assertIn("자료 넣기", lb.TOOL_REPLY)
        # 첨부 파일 경로가 있으면 읽을 수 있으므로 모델에 넘긴다
        lb.handle("POST", f"/api/sessions/{sid}/chat",
                  {"message": "첨부: workspace/uploads/a.txt 를 위키에 넣을지 판단해 줘"})
        self.assertEqual(len(self.sent), 1)

    def test_bad_id(self):
        self.assertEqual(lb.handle("GET", "/api/sessions/../../x/messages")[0], 404)

    def test_live_stages_and_stream(self):
        """기다리는 동안 단계·쓰는 중인 글이 보이고, 끝나면 사라진다(12-10)."""
        sid = lb.handle("POST", "/api/sessions", {})[1]["session"]["id"]
        self.assertEqual(lb.handle("GET", f"/api/sessions/{sid}/live"), (200, {"active": False}))
        st, r = lb.handle("POST", f"/api/sessions/{sid}/chat", {"message": "너는 누구야"})
        self.assertEqual(st, 200)
        self.assertEqual(self.ctx, 8192)                                  # num_ctx 가 로컬 호출로 간다
        a, b = self.seen_live
        self.assertEqual((a["stage"], a["text"], a["first"]), ("load", "", None))   # 아직 글 없음 → 불러오는 중
        self.assertEqual((b["stage"], b["text"]), ("write", "안녕하세요"))
        self.assertIsNotNone(b["first"])
        self.assertEqual(r["message"]["content"], "안녕하세요, 보보입니다.")      # 저장 형식은 그대로
        self.assertIsNotNone(r["first"])
        self.assertEqual(lb.live(sid), {"active": False})

    def test_answer_goes_through_verifier(self):
        """후보가 붙었는데 '위키에 없다' 고 하면 엔진이 막고, 근거에 없는 수치는 표시한다(12-10 진실성 1단계)."""
        lb._call = lambda *a: providers.Result(text="위키에 트랜스포머 자료는 없습니다. 층은 96개입니다.")
        sid = lb.handle("POST", "/api/sessions", {})[1]["session"]["id"]
        st, r = lb.handle("POST", f"/api/sessions/{sid}/chat", {"message": "트랜스포머가 뭐야"})
        out = r["message"]["content"]
        self.assertTrue(out.startswith("위키에서 후보 1개를 찾았지만 확인하지 못했습니다: concepts/transformer.md"))
        self.assertIn("96개 (확인 못 함)", out)
        self.assertEqual({f["check"] for f in r["verify"]}, {"none", "number"})
        saved = lb.handle("GET", f"/api/sessions/{sid}/messages")[1]["data"][-1]
        self.assertEqual(saved["content"], out)
        row = self.logged[-1]
        self.assertEqual(row["provider"], "truth_verify")
        self.assertNotIn("sentence", json.dumps(row["verify"], ensure_ascii=False))   # 기록에 답 본문 없음

    def test_no_evidence_no_change(self):
        lb._kb_context = lambda q: ("", [])
        lb._call = lambda *a: providers.Result(text="위키에 없습니다. 100개쯤일 겁니다.")
        sid = lb.handle("POST", "/api/sessions", {})[1]["session"]["id"]
        st, r = lb.handle("POST", f"/api/sessions/{sid}/chat", {"message": "아무 질문"})
        self.assertEqual(r["message"]["content"], "위키에 없습니다. 100개쯤일 겁니다.")
        self.assertNotIn("verify", r)

    def test_system_introduces_three_features(self):
        for w in ("보보에게 묻기", "사랑방", "프로젝트", "누구냐"):
            self.assertIn(w, lb.SYSTEM)


class Fit(unittest.TestCase):
    """로컬 모델 판정·컨텍스트 크기(bridge/ollama_fit.py) — 입출력 없는 판정 함수만."""

    def test_judge(self):
        self.assertEqual(ollama_fit.judge(["embedding"], 8192, 1.2, 24)["why"], "대화용 아님 (임베딩 모델)")
        self.assertFalse(ollama_fit.judge(["embedding"], 8192, 1.2, 24)["chat"])
        ok = ollama_fit.judge(["completion", "tools"], 32768, 4.7, 24)
        self.assertEqual((ok["chat"], ok["warn"]), (True, []))
        self.assertIn("8k 미만", ollama_fit.judge(["completion"], 4096, 2, 24)["why"])
        self.assertIn("GPU 메모리", ollama_fit.judge(["completion"], 32768, 18.6, 8)["why"])
        self.assertTrue(ollama_fit.judge([], None, None, None)["chat"])     # 옛 Ollama: 능력을 모르면 통과

    def test_pick_ctx(self):
        self.assertEqual(ollama_fit.pick_ctx(131072, 8.2, 24.0), 16384)    # 3090 + gemma3:12b
        self.assertEqual(ollama_fit.pick_ctx(131072, 8.2, 8.0), 8192)      # GPU 가 빠듯하면 8k
        self.assertEqual(ollama_fit.pick_ctx(32768, 4.7, None), 8192)      # GPU 를 모르면 8k
        self.assertEqual(ollama_fit.pick_ctx(4096, 2.0, 24.0), 4096)       # 모델 최대를 넘지 않는다

    def test_fit_history_drops_oldest(self):
        hist = [{"role": "user", "content": f"{i}번 " + "가" * 3000} for i in range(6)]
        kept = lb.fit_history(lb.SYSTEM, hist, "질문", 8192)
        self.assertLess(len(kept), len(hist))
        self.assertEqual(kept, hist[len(hist) - len(kept):])              # 앞(오래된 것)부터 덜어 낸다
        self.assertEqual(lb.fit_history(lb.SYSTEM, hist[:1], "질문", 16384), hist[:1])


class OllamaChat(unittest.TestCase):
    """/api/chat 으로 num_ctx 를 실어 보내고, 흘려 받은 글·토큰 수를 읽는다 — 가짜 Ollama 로."""

    def setUp(self):
        got = self.got = {}

        class H(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                got["path"] = self.path
                got["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                for piece in ("<think>음</think>", "안녕", "하세요"):
                    self.wfile.write((json.dumps({"message": {"content": piece}, "done": False}) + "\n").encode())
                self.wfile.write((json.dumps({"model": "fake:1b", "done": True, "done_reason": "stop",
                                              "prompt_eval_count": 120, "eval_count": 7}) + "\n").encode())

            def log_message(self, *a):
                pass

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self._saved = (d.OLLAMA_BASE_URL, d.ensure_ollama, d.call_log.record)
        d.OLLAMA_BASE_URL = f"http://127.0.0.1:{self.srv.server_port}"
        d.ensure_ollama = lambda wait=25.0: True
        self.rows = []
        d.call_log.record = lambda row: self.rows.append(row) or row

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        d.OLLAMA_BASE_URL, d.ensure_ollama, d.call_log.record = self._saved

    def test_num_ctx_stream_and_log(self):
        seen = []
        res = lb._call("ollama", "fake:1b", [{"role": "user", "content": "안녕"}], 16384, seen.append, "lite_x")
        self.assertEqual(self.got["path"], "/api/chat")
        self.assertEqual(self.got["body"]["options"]["num_ctx"], 16384)
        self.assertTrue(self.got["body"]["stream"])
        self.assertEqual(seen[-1], "<think>음</think>안녕하세요")
        self.assertEqual(lb._visible(res.text), "안녕하세요")
        self.assertEqual((res.tokens_in, res.tokens_out, res.finish), (120, 7, "stop"))
        row = self.rows[-1]
        self.assertEqual((row["ok"], row["purpose"], row["num_ctx"], row["tokens_in"], row["tokens_out"], row["finish"]),
                         (True, "lite_bobo", 16384, 120, 7, "stop"))

    def test_dispatcher_ollama_path_unchanged(self):
        """다른 부서는 /v1/chat/completions 그대로다 — 이번 일은 기본 보보 경로만 바꾼다."""
        import inspect
        src = inspect.getsource(d._run_backend)  # noqa: SLF001
        self.assertIn("/v1/chat/completions", src)
        self.assertNotIn("/api/chat", src)


if __name__ == "__main__":
    unittest.main()
