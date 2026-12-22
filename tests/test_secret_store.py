"""비밀값 한 곳(shared_memory/secret_store.py, C5) — 진짜 자격 증명 저장소는 건드리지 않는다(가짜 keyring)."""
import contextlib
import io
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT / "shared_memory"), str(ROOT / "scripts"), str(ROOT / "bridge")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import secret_store as S  # noqa: E402

SECRET_A = "sk-test-AAAAAAAAAAAAAAAA"
SECRET_B = "tok-test-BBBBBBBBBBBBBBBB"


class FakeKeyring(types.SimpleNamespace):
    def __init__(self):
        super().__init__(box={})

    def get_password(self, service, key):
        return self.box.get((service, key))

    def set_password(self, service, key, value):
        self.box[(service, key)] = value


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.saved = (S.ENV_FILE, S.INDEX, S._KR)
        S.ENV_FILE = self.tmp / ".env"
        S.INDEX = self.tmp / "index.json"
        S.ENV_FILE.write_text(f'# 주석\nOPENAI_API_KEY="{SECRET_A}"\nTELEGRAM_BOT_TOKEN={SECRET_B}\n'
                              'MT_OLLAMA=on\nEMPTY_KEY=\n', encoding="utf-8")
        self.kr = FakeKeyring()

    def tearDown(self):
        S.ENV_FILE, S.INDEX, S._KR = self.saved

    def use_keyring(self, on=True):
        S._KR = self.kr if on else False

    def test_env_only_when_no_keyring(self):
        self.use_keyring(False)
        self.assertFalse(S.available())
        self.assertEqual(S.get("OPENAI_API_KEY"), SECRET_A)
        self.assertEqual(S.get("EMPTY_KEY", "d"), "d")
        self.assertFalse(S.store("OPENAI_API_KEY", "x"))                  # 없으면 옮기지 않는다

    def test_keyring_first(self):
        self.use_keyring()
        self.kr.set_password(S.SERVICE, "OPENAI_API_KEY", "from-store")
        self.assertEqual(S.get("OPENAI_API_KEY"), "from-store")
        self.assertEqual(S.get("TELEGRAM_BOT_TOKEN"), SECRET_B)             # 저장소에 없으면 .env

    def test_store_index_names_sync(self):
        self.use_keyring()
        self.assertTrue(S.store("OPENAI_API_KEY", SECRET_A))
        self.assertEqual(S.indexed(), ["OPENAI_API_KEY"])
        self.assertNotIn(SECRET_A, S.INDEX.read_text(encoding="utf-8"))     # 이름표에 값 없음
        S.ENV_FILE.write_text("TELEGRAM_BOT_TOKEN=x\n", encoding="utf-8")   # .env 에서 줄을 지워도
        self.assertIn("OPENAI_API_KEY", S.names())                          # 저장됨으로 보인다
        done = S.sync({"OPENAI_API_KEY": "new-value", "TELEGRAM_BOT_TOKEN": "y"})
        self.assertEqual(done, ["OPENAI_API_KEY"])                          # 저장소에 있던 것만 맞춘다
        self.assertEqual(S.get("OPENAI_API_KEY"), "new-value")
        self.assertIsNone(self.kr.get_password(S.SERVICE, "TELEGRAM_BOT_TOKEN"))

    def test_save_keeps_moved_keys_out_of_env(self):
        self.use_keyring()
        self.assertTrue(S.store("OPENAI_API_KEY", SECRET_A))
        S.ENV_FILE.write_text("# 주석\nMT_OLLAMA=on\n", encoding="utf-8")          # 옮긴 줄은 지운 뒤
        done = S.save({"OPENAI_API_KEY": "rotated", "NEW_KEY": "plain"})
        self.assertEqual(done, ["OPENAI_API_KEY"])
        text = S.ENV_FILE.read_text(encoding="utf-8")
        self.assertNotIn("OPENAI_API_KEY", text)                               # .env 에 되살리지 않는다
        self.assertNotIn("rotated", text)
        self.assertIn('NEW_KEY="plain"', text)
        self.assertIn("# 주석", text)
        self.assertEqual(S.get("OPENAI_API_KEY"), "rotated")

    def test_save_without_keyring_writes_env(self):
        self.use_keyring(False)
        self.assertEqual(S.save({"OPENAI_API_KEY": "rotated"}), [])
        text = S.ENV_FILE.read_text(encoding="utf-8")
        self.assertEqual(text.count("OPENAI_API_KEY="), 1)                     # 옛 줄은 바꿔 쓴다
        self.assertEqual(S.get("OPENAI_API_KEY"), "rotated")
        self.assertIn("TELEGRAM_BOT_TOKEN", text)

    def test_readers_use_store(self):
        self.use_keyring()
        self.kr.set_password(S.SERVICE, "OPENAI_API_KEY", "from-store")
        import providers
        import integrations.base as base
        self.assertEqual(base.env("OPENAI_API_KEY"), "from-store")
        if not __import__("os").environ.get("OPENAI_API_KEY"):
            self.assertEqual(providers.env("OPENAI_API_KEY"), "from-store")


class Move(Store):
    def run_move(self, *args):
        import move_secrets_to_keyring as M
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                sys.stdout.reconfigure = lambda **k: None                  # noqa: E731 — StringIO 에는 없음
            except AttributeError:
                pass
            code = M.main(list(args))
        return code, out.getvalue()

    def test_dry_run_names_only(self):
        self.use_keyring()
        code, out = self.run_move()
        self.assertEqual(code, 0)
        self.assertIn("OPENAI_API_KEY", out)
        self.assertIn("TELEGRAM_BOT_TOKEN", out)
        self.assertNotIn("MT_OLLAMA", out)                                  # 설정값은 비밀이 아니다
        self.assertNotIn(SECRET_A, out)
        self.assertNotIn(SECRET_B, out)
        self.assertEqual(self.kr.box, {})                                   # 기본은 아무것도 안 바꾼다

    def test_apply_moves_and_keeps_env(self):
        self.use_keyring()
        before = S.ENV_FILE.read_text(encoding="utf-8")
        code, out = self.run_move("--apply")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.kr.get_password(S.SERVICE, "OPENAI_API_KEY"), SECRET_A)
        self.assertEqual(S.ENV_FILE.read_text(encoding="utf-8"), before)  # .env 는 지우지 않는다
        self.assertNotIn(SECRET_A, out)
        self.assertNotIn(SECRET_B, out)

    def test_apply_without_keyring_stops(self):
        self.use_keyring(False)
        code, out = self.run_move("--apply")
        self.assertEqual(code, 2)
        self.assertIn("설치", out)


if __name__ == "__main__":
    unittest.main()
