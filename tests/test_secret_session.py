"""저장소를 못 읽는 세션(보보 게이트웨이)에서 떠도 원격이 무인증으로 열리지 않는다 (C5, 12-18)."""
import contextlib
import io
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "shared_memory", ROOT / "scripts"):
    sys.path.insert(0, str(p))

import mt_control as C  # noqa: E402
import secret_store as S  # noqa: E402
import server  # noqa: E402


class LockWhenUnreadable(unittest.TestCase):
    def lock(self, key, moved):
        with mock.patch.object(S, "indexed", return_value=moved), \
                contextlib.redirect_stderr(io.StringIO()):
            return server._lock_if_key_unreadable(key)  # noqa: SLF001

    def test_readable_key_is_kept(self):
        self.assertEqual(self.lock("k", ["MYUNGTECH_ACCESS_KEY"]), "k")

    def test_never_set_stays_open_as_before(self):
        self.assertEqual(self.lock("", []), "")

    def test_moved_but_unreadable_locks(self):
        a, b = (self.lock("", ["MYUNGTECH_ACCESS_KEY"]) for _ in range(2))
        self.assertGreaterEqual(len(a), 32)
        self.assertNotEqual(a, b)


class StartInLogonSession(unittest.TestCase):
    def start(self, rc, alive):
        with tempfile.TemporaryDirectory() as d:
            flag = Path(d) / "watchdog.stop"
            flag.write_text("x", encoding="utf-8")
            with mock.patch.object(C, "STOP_FLAG", flag), \
                    mock.patch.object(C.subprocess, "run",
                                      return_value=types.SimpleNamespace(returncode=rc)) as run, \
                    mock.patch.object(C, "_alive", return_value=alive), \
                    mock.patch("time.sleep"):
                ok = C._start_in_logon_session(wait=0.05)  # noqa: SLF001
            self.assertFalse(flag.exists())
            self.assertIn(C.AUTOSTART_TASK, run.call_args[0][0])
            return ok

    def test_started(self):
        self.assertTrue(self.start(0, True))

    def test_task_refused(self):
        self.assertFalse(self.start(1, True))

    def test_not_logged_on(self):
        self.assertFalse(self.start(0, False))


if __name__ == "__main__":
    unittest.main()
