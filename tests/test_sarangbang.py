"""사랑방(bridge/sarangbang.py) 시험.  python -m unittest discover tests

모델은 부르지 않는다. 저장소는 임시 폴더로 돌리고, 대화 진행(_run)은
_call 을 가짜로 바꿔 순서·패스·자기 이름 떼기·오류 표시를 본다.
"""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ["MT_SARANGBANG_TEST"] = "1"      # 가져올 때 실제 방을 복구하지 않게
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "bridge")]

import sarangbang as sb  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self._saved = (sb.STORE, sb.ROOMS, sb.AGENTS)
        sb.STORE, sb.ROOMS, sb.AGENTS = d, d / "rooms", d / "agents.json"
        sb.ROOMS.mkdir(parents=True, exist_ok=True)
        # 기본 에이전트의 첫 모델은 이 PC 에 무엇이 도는지(라우터·Ollama)로 정해진다. 시험은 그것과 상관없게
        # 기본값(클라우드)으로 고정한다 — Docker 에서 PC 의 Ollama 가 보여 '로컬'이 되며 깨졌다(12-08)
        self._first = sb._first_model  # noqa: SLF001
        sb._first_model = lambda a: {}  # noqa: SLF001

    def tearDown(self):
        sb._first_model = self._first  # noqa: SLF001
        sb.STORE, sb.ROOMS, sb.AGENTS = self._saved
        self.tmp.cleanup()


class Agents(Base):
    def test_defaults_created_and_undeletable(self):
        names = [a["name"] for a in sb.agents()]
        self.assertEqual(names, ["가람", "나래"])
        with self.assertRaises(ValueError):
            sb.delete_agent("garam0000001")

    def test_create_validates(self):
        with self.assertRaises(ValueError):
            sb.create_agent({"name": ""})
        with self.assertRaises(ValueError):
            sb.create_agent({"name": "a@b"})
        with self.assertRaises(ValueError):
            sb.create_agent({"name": "다온", "persona": "없는것"})
        a = sb.create_agent({"name": "다온", "persona": "sharp"})
        self.assertEqual(a["prompt"], sb.PERSONAS["sharp"]["prompt"])
        with self.assertRaises(ValueError):
            sb.create_agent({"name": "다온"})           # 이름 겹침
        sb.delete_agent(a["id"])
        self.assertNotIn("다온", [x["name"] for x in sb.agents()])

    def test_avatar_rules(self):
        """사랑방 에이전트도 사무실 캐릭터를 고른다. 0번(임금)은 오케스트레이터 몫이라 못 고른다."""
        got = {a["id"]: a["avatar"] for a in sb.agents()}
        self.assertEqual((got["garam0000001"], got["narae0000002"]), (11, 16))
        for bad in (0, -1, 999, "3", True):
            with self.assertRaises(ValueError):
                sb.create_agent({"name": "다온", "avatar": bad})
        a = sb.create_agent({"name": "다온", "avatar": 23})
        self.assertEqual(a["avatar"], 23)
        self.assertEqual(sb.update_agent(a["id"], {"avatar": 5})["avatar"], 5)
        b = sb.create_agent({"name": "두리"})                 # 안 고르면 id 로 정한 얼굴(1 이상)
        self.assertGreaterEqual(next(x for x in sb.agents() if x["id"] == b["id"])["avatar"], 1)

    def test_update_keeps_other_fields(self):
        a = sb.update_agent("narae0000002", {"provider": "ollama", "model": "gemma3:12b"})
        self.assertEqual(a["name"], "나래")
        self.assertTrue(sb.is_local(a))


class Rooms(Base):
    def test_members_limit_and_privacy(self):
        r = sb.create_room()
        self.assertEqual(r["privacy"], "cloud")
        extra = [sb.create_agent({"name": n})["id"] for n in ("하나", "두리", "세찬")]
        with self.assertRaises(ValueError):
            sb.set_members(r["id"], ["garam0000001", "narae0000002", *extra])   # 5명
        with self.assertRaises(ValueError):
            sb.set_members(r["id"], [])
        sb.update_agent("garam0000001", {"provider": "ollama", "model": "gemma3:12b"})
        v = sb.set_members(r["id"], ["garam0000001"])
        self.assertEqual(v["privacy"], "local")
        self.assertEqual(v["clerk"]["provider"], "ollama")    # 모두 로컬이면 정리도 로컬
        self.assertTrue(any("나갔습니다" in m["text"] for m in v["messages"]))

    def test_bad_room_id(self):
        with self.assertRaises(KeyError):
            sb.view("../../etc")


class Text(unittest.TestCase):
    def test_strip_self_name(self):
        self.assertEqual(sb._strip("<think>x</think>가람: 안녕", "가람"), "안녕")
        self.assertEqual(sb._strip("가람, 제 생각은", "가람"), "제 생각은")
        self.assertEqual(sb._strip("나래, 동의합니다", "가람"), "나래, 동의합니다")

    def test_pass(self):
        for t in ("패스", "패스.", "pass", "패스합니다"):
            self.assertTrue(sb._is_pass(t), t)
        self.assertFalse(sb._is_pass("패스하기엔 아쉬운 점이 있습니다"))
        for t in ("동의합니다.", "저도 동의해요", "공감합니다", "패스. 8시 30분이면 좋은 선택이야"):
            self.assertTrue(sb._is_pass(t), t)
        self.assertFalse(sb._is_pass("동의하지만 비용은 따로 봐야 합니다"))

    def test_foreign(self):
        self.assertTrue(sb._FOREIGN.search("이것은 漢字"))
        self.assertIsNone(sb._FOREIGN.search("한국어와 English 123"))

    def test_transcript_marks_self(self):
        r = {"messages": [{"kind": "user", "text": "질문"},
                          {"kind": "agent", "agent": "garam0000001", "name": "가람", "text": "A"},
                          {"kind": "agent", "agent": "narae0000002", "name": "나래", "text": "B"}]}
        t = sb._transcript(r, me="garam0000001")
        self.assertIn("[가람 (너)] A", t)
        self.assertIn("[나래] B", t)

    def test_fake_machine_check_label_is_renamed(self):
        """12-08 glm-4.7-flash 가 '(기계 검산) ... 680만 ÷ 9,750 ≈ 70개'처럼 기계 표시를 흉내 냈다."""
        r = {"messages": [{"kind": "agent", "agent": "garam0000001", "name": "가람",
                           "text": "(기계 검산) 680만 ÷ 9,750 ≈ 70개. [기계 검산] 맞음"}]}
        t = sb._transcript(r)
        self.assertNotIn("기계 검산", t)
        self.assertIn("(본인 검산) 680만", t)


class Models(Base):
    def test_cooldown_marks_and_clears(self):
        sb._COOL.clear()
        sb._cool_mark("router", "glm-4.7-flash", 'HTTP 429: {"error":"All models exhausted"}')
        self.assertIn("한도", sb._cool_why("router", "glm-4.7-flash"))
        sb._COOL[("router", "glm-4.7-flash")]["until"] = 0          # 시간이 지나면 풀린다
        self.assertEqual(sb._cool_why("router", "glm-4.7-flash"), "")

    def test_models_list(self):
        import providers
        saved = providers.catalog
        providers.catalog = lambda fresh=False: [
            {"id": "auto", "label": "자동", "ready": True, "models": []},
            {"id": "router", "label": "무료", "ready": True, "cost": "free", "leaves_pc": True, "models": [
                {"id": "a", "available": True}, {"id": "b", "available": False, "why": "no_key"},
                {"id": "c", "available": True}]},
            {"id": "ollama", "label": "Ollama", "ready": False, "why": "꺼짐", "models": []}]
        try:
            sb._COOL.clear()
            sb._cool_mark("router", "c", "HTTP 429")
            g = {x["id"]: x for x in sb.models()["groups"]}
            self.assertNotIn("auto", g)
            self.assertEqual(g["router"]["hidden"], 1)              # 키 없는 모델은 숫자만
            self.assertEqual([(m["id"], m["available"]) for m in g["router"]["models"]], [("a", True), ("c", False)])
            self.assertFalse(g["ollama"]["ready"])
        finally:
            providers.catalog = saved
            sb._COOL.clear()


class Flow(Base):
    """가짜 모델로 대화: 첫 답은 각자, 이어 말하기는 수렴(모두 패스)까지, 끝에 마무리."""

    def setUp(self):
        super().setUp()
        self._call = sb._call
        self.calls = []
        self.follow_says = {"가람": 1, "나래": 0}     # 이어 말하기에서 몇 번 말하고 패스할지

        def fake(a, system, user, on_text=None):
            self.calls.append((a["name"], user))
            if on_text:
                on_text("쓰는 중")
            if "이어 말하기" in user or "반론" in user:
                left = self.follow_says.get(a["name"], 0)
                if left <= 0:
                    return {"text": "패스", "actual": a["model"], "sec": 0.1}
                self.follow_says[a["name"]] = left - 1
            return {"text": sb._strip(f"{a['name']}, 제 의견은 이렇습니다", a["name"]),
                    "actual": a["model"], "sec": 0.1}
        sb._call = fake
        self._call_fake = fake
        # 오류 줄을 만들 때 프로바이더 목록을 실제로 조회하지 않게(서비스가 없는 PC·CI 에서 수 초씩 걸려 시험이 넘침)
        self._down = sb._provider_down
        sb._provider_down = lambda provider: ""

    def tearDown(self):
        sb._call = self._call
        sb._provider_down = self._down
        super().tearDown()

    def _wait(self, rid):
        for _ in range(100):
            if not sb.view(rid).get("busy"):
                return sb.view(rid)
            time.sleep(0.05)
        self.fail("끝나지 않음")

    def test_round(self):
        r = sb.create_room()
        sb.post_message(r["id"], "주말 여행 바다? 산?")
        v = self._wait(r["id"])
        said = [m for m in v["messages"] if m["kind"] == "agent"]
        # 첫 답 2 + 1바퀴 가람 1(나래 패스) + 2바퀴 모두 패스(수렴) + 마무리 1
        self.assertEqual([m["phase"] for m in said], ["first", "first", "follow", "close"])
        self.assertTrue(all(not m["text"].startswith(m["name"]) for m in said))
        self.assertEqual(v["title"], "주말 여행 바다? 산?")
        self.assertEqual(v["drafts"], {})                 # 끝나면 쓰는 중인 글이 남지 않는다

    def test_rounds_capped(self):
        self.follow_says = {"가람": 99, "나래": 99}       # 계속 반박해도
        r = sb.create_room()
        sb.post_message(r["id"], "끝없는 논쟁")
        v = self._wait(r["id"])
        phases = [m["phase"] for m in v["messages"] if m["kind"] == "agent"]
        self.assertEqual(phases.count("follow"), 2 * sb.MAX_ROUNDS)
        self.assertEqual(phases[-1], "close")
        self.assertTrue(any("차례다" in u for _, u in self.calls))   # 두 바퀴째부터 좁히기

    def test_invite_and_interject_while_busy(self):
        th = __import__("threading")
        gate, started = th.Event(), th.Event()
        inner = sb._call

        def slow(a, system, user, on_text=None):
            if "첫" not in self.__dict__.setdefault("seen", ""):
                self.seen = "첫"
                started.set()
                gate.wait(2)
            return inner(a, system, user, on_text)
        sb._call = slow
        r = sb.create_room()
        sb.post_message(r["id"], "주제")
        started.wait(2)                                                       # 첫 답이 시작된 뒤에
        da = sb.create_agent({"name": "다온", "persona": "sharp"})
        sb.set_members(r["id"], ["garam0000001", "narae0000002", da["id"]])   # 진행 중 초대
        v = sb.post_message(r["id"], "@나래 하나 더")                          # 진행 중 끼어들기
        self.assertTrue(v["busy"])
        gate.set()
        v = self._wait(r["id"])
        said = [m for m in v["messages"] if m["kind"] == "agent"]
        self.assertIn(("다온", "joined"), [(m["name"], m["phase"]) for m in said])
        self.assertIn(("나래", "called"), [(m["name"], m["phase"]) for m in said])
        self.assertEqual(sum(1 for m in v["messages"] if m["kind"] == "user"), 2)

    def test_reply_calls_that_agent(self):
        r = sb.create_room()
        sb.post_message(r["id"], "@가람 하나만")
        v = self._wait(r["id"])
        target = next(m for m in v["messages"] if m["kind"] == "agent")
        sb.post_message(r["id"], "그건 왜?", reply_to=target["id"])
        v = self._wait(r["id"])
        last_user = [m for m in v["messages"] if m["kind"] == "user"][-1]
        self.assertEqual(last_user["reply"]["id"], target["id"])
        self.assertEqual(v["messages"][-1]["name"], "가람")
        self.assertIn("답장", sb._transcript(v))

    def test_retry_after_error(self):
        sb._call = lambda a, s, u, on_text=None: (_ for _ in ()).throw(RuntimeError("429"))
        r = sb.create_room()
        sb.post_message(r["id"], "안녕")
        v = self._wait(r["id"])
        err = next(m for m in v["messages"] if m["kind"] == "system")
        self.assertIn(err["about"], ("garam0000001", "narae0000002"))
        sb._call = self._call_fake
        sb.retry(r["id"], err["about"])
        v = self._wait(r["id"])
        self.assertEqual(v["messages"][-1]["kind"], "agent")

    def test_draft_hides_pass(self):
        self.assertTrue(sb._maybe_pass("패"))
        self.assertTrue(sb._maybe_pass("패스."))
        self.assertFalse(sb._maybe_pass("피클은 감성적인"))
        self.assertEqual(sb._strip("<think>생각 중", "가람", partial=True), "")

    def test_mention_only_called(self):
        r = sb.create_room()
        sb.post_message(r["id"], "@나래 한 줄로")
        v = self._wait(r["id"])
        self.assertEqual({m["name"] for m in v["messages"] if m["kind"] == "agent"}, {"나래"})

    def test_error_is_visible(self):
        def boom(a, s, u, on_text=None):
            raise RuntimeError("429 한도")
        sb._call = boom
        r = sb.create_room()
        sb.post_message(r["id"], "안녕")
        v = self._wait(r["id"])
        self.assertTrue(any(m["kind"] == "system" and "429" in m["text"] for m in v["messages"]))


class Arith(Flow):
    def test_wrong_calc_marked_and_shown_to_next_speaker(self):
        first = {"가람": "150만 원 × 12개월 = 1,600만 원이라 부담됩니다", "나래": "150만 원 × 12개월 = 1,800만 원입니다"}

        def fake(a, system, user, on_text=None):
            self.calls.append((a["name"], user))
            if "이어 말하기" in user or "반론" in user:
                return {"text": "패스", "actual": a["model"], "sec": 0.1}
            return {"text": first[a["name"]], "actual": a["model"], "sec": 0.1}
        sb._call = fake
        r = sb.create_room()
        sb.post_message(r["id"], "월세 1년치 얼마야?")
        v = self._wait(r["id"])
        by = {m["name"]: m for m in v["messages"] if m["kind"] == "agent"}
        self.assertEqual(by["가람"]["math"], [{"expr": "150만 원 × 12개월", "said": "1,600만", "right": "1,800만"}])
        self.assertNotIn("math", by["나래"])
        later = [u for n, u in self.calls if "이어 말하기" in u or "반론" in u]
        self.assertTrue(later and all("[기계 검산]" in u and "1,800만" in u for u in later))


if __name__ == "__main__":
    unittest.main()

    def test_stats_counts_per_model(self):
        """비교 표: 고른 모델과 라우터가 실제로 답한 이름('groq/…')은 한 줄, 답한 곳만 따로 적는다."""
        def fake(a, system, user, on_text=None):
            if "이어 말하기" in user or "반론" in user:
                return {"text": "패스", "actual": a["model"], "sec": 0.1}
            if a["name"] == "가람":
                return {"text": "37만 × 216 = 7,968만 원, 2 × 3 = 6", "actual": "groq/" + a["model"], "sec": 2.0}
            return {"text": "150만 원 × 12 = 1,800만 원입니다", "actual": a["model"], "sec": 4.0}
        sb._call = fake
        r = sb.create_room()
        sb.post_message(r["id"], "계산해 줘")
        self._wait(r["id"])
        st = sb.stats(r["id"])
        by = {x["name"]: x for x in st["rows"]}
        self.assertEqual(len(st["rows"]), 2)
        self.assertEqual((by["가람"]["eqs"], by["가람"]["wrong"], by["가람"]["served"]), (2, 1, ["groq"]))
        self.assertEqual((by["나래"]["eqs"], by["나래"]["wrong"], by["나래"]["served"]), (1, 0, []))
        self.assertEqual((by["가람"]["first_sec"], by["나래"]["first_sec"]), (2.0, 4.0))
        self.assertGreaterEqual(by["가람"]["passes"], 1)
        self.assertEqual(st["questions"], 1)


class Attach(Flow):
    """첨부: 올린 폴더 밖은 거절, 글 파일은 본문을, 사진은 설명을 에이전트에게 전한다."""

    def setUp(self):
        super().setUp()
        self._up, self._cap = sb.UPLOADS, sb._caption
        sb.UPLOADS = Path(self.tmp.name) / "uploads"
        sb.UPLOADS.mkdir()
        (sb.UPLOADS / "memo.txt").write_text("회의는 목요일 3시", encoding="utf-8")
        (sb.UPLOADS / "pic.png").write_bytes(b"x")
        sb._caption = lambda f: "(가짜 설명) 고양이 한 마리"

    def tearDown(self):
        sb.UPLOADS, sb._caption = self._up, self._cap
        super().tearDown()

    def test_outside_rejected(self):
        r = sb.create_room()
        with self.assertRaises(ValueError):
            sb.post_message(r["id"], "", files=["../agents.json"])
        with self.assertRaises(ValueError):
            sb.post_message(r["id"], "", files=[])

    def test_files_reach_agents(self):
        r = sb.create_room()
        sb.post_message(r["id"], "", files=[{"name": "memo.txt", "label": "메모.txt"}, "pic.png"])
        v = self._wait(r["id"])
        u = v["messages"][0]
        self.assertEqual([x["kind"] for x in u["files"]], ["file", "image"])
        self.assertEqual(u["files"][1]["caption"], "(가짜 설명) 고양이 한 마리")
        self.assertEqual(v["title"], "메모.txt")
        first = self.calls[0][1]
        self.assertIn("회의는 목요일 3시", first)
        self.assertIn("고양이", first)


class Stop(Flow):
    """멈추기: 쓰는 중인 답을 바로 끊고, 쓴 데까지만 남기며, 다음 차례로 넘어가지 않는다."""

    def test_stop_cuts_stream(self):
        th = __import__("threading")
        go = th.Event()

        def streaming(a, system, user, on_text=None):
            self.calls.append((a["name"], user))
            on_text(f"{a['name']}의 긴 답 앞부분")
            go.wait(2)
            for _ in range(50):
                on_text(f"{a['name']}의 긴 답 앞부분 더")      # 멈추면 여기서 끊긴다
                time.sleep(0.01)
            return {"text": "끝까지 다 씀", "actual": a["model"], "sec": 0.1}
        sb._call = streaming
        r = sb.create_room()
        sb.post_message(r["id"], "길게 말해 줘")
        time.sleep(0.1)
        sb.cancel(r["id"])
        go.set()
        v = self._wait(r["id"])
        said = [m for m in v["messages"] if m["kind"] == "agent"]
        self.assertEqual(len(said), 2)
        self.assertTrue(all(m["phase"] == "stopped" and "끝까지" not in m["text"] for m in said))
        self.assertEqual(len(self.calls), 2)                      # 이어 말하기·마무리로 넘어가지 않음
        self.assertIn("멈췄습니다", v["messages"][-1]["text"])
        self.assertNotIn(r["id"], sb._STOP)

    def test_stop_through_real_call_keeps_text_no_retry(self):
        """_call 의 재시도가 멈춤을 삼키면 8초 기다려 다시 부르고 쓰던 글을 지웠다(12-07 실측). 진짜 _call 로 본다."""
        th = __import__("threading")
        go = th.Event()
        d = sys.modules["agent_dispatcher"]
        saved = (sb._call, d.stream_backend)
        sb._call = self._call
        sb._COOL.clear()
        streams = []

        def backend(provider, model, msgs, extra, on_text):
            streams.append(model)
            on_text("앞부분 열두 글자를 씁니다")
            go.wait(2)
            for _ in range(50):
                on_text("앞부분 열두 글자를 씁니다 더")
                time.sleep(0.01)
            raise AssertionError("멈춤이 닿지 않았다")
        d.stream_backend = backend
        try:
            r = sb.create_room()
            sb.post_message(r["id"], "길게 말해 줘")
            time.sleep(0.2)
            t0 = time.time()
            sb.cancel(r["id"])
            go.set()
            v = self._wait(r["id"])
            self.assertLess(time.time() - t0, 4)                       # 8초 재시도 대기가 없어야 한다
            said = [m for m in v["messages"] if m["kind"] == "agent"]
            self.assertTrue(said and all(m["phase"] == "stopped" and m["text"].startswith("앞부분") for m in said))
            self.assertEqual(len(streams), 2)                          # 에이전트마다 한 번씩, 다시 부르지 않음
            self.assertFalse(any(k for k in sb._COOL))                 # 멈춤을 모델 실패로 적지 않음
        finally:
            sb._call, d.stream_backend = saved


class SameModel(unittest.TestCase):
    def test_router_alias_is_same_model(self):
        """12-08 놀이터 표가 라우터의 제공처 이름을 다른 모델로 봐 한 모델이 두 줄로 갈렸다."""
        self.assertTrue(sb._same_model("llama-3.3-70b-fp8-fast", "cloudflare/@cf/meta/llama-3.3-70b-instruct-fp8-fast"))
        self.assertTrue(sb._same_model("nemotron-3.5-super-vl", "openrouter/nvidia/nemotron-3.5-super-vl:free"))
        self.assertFalse(sb._same_model("gpt-oss-120b", "cloudflare/@cf/openai/gpt-oss-20b"))
        self.assertFalse(sb._same_model("qwen2.5:7b", "qwen3:30b-a3b"))
