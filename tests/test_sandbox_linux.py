"""리눅스 코드 실행 격리(integrations/sandbox_linux.py) — 막혀야 할 것이 실제로 막히는지 (12-08).

bwrap 이 있는 리눅스에서만 돈다. 커널·AppArmor 가 사용자 이름공간을 막는 곳에서는 격리 자체가 안 되므로
건너뛴다(그때 codetask 는 닫힌 채 실패한다 — test_closed_when_unavailable 이 그것을 본다).
"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

LINUX = sys.platform.startswith("linux")
if LINUX:
    from integrations import sandbox_linux as sb


def _usable() -> str:
    if not LINUX:
        return "리눅스가 아님"
    if not shutil.which("bwrap"):
        return "bwrap 없음"
    try:
        code, _, err = sb.run([str(sb.python_exe()), "-c", "print(1)"], Path(tempfile.gettempdir()), 20)
    except sb.SandboxError as exc:
        return f"이 커널에서 격리를 못 만듦: {exc}"
    return "" if code == 0 else f"시험 실행 실패: {err[-200:]}"


WHY = _usable()


@unittest.skipIf(WHY, WHY)
class SandboxLinux(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name) / "work"
        self.work.mkdir()
        self.secret = Path(self.tmp.name) / "secret.txt"        # 작업 폴더 바로 옆
        self.secret.write_text("SECRET", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def py(self, code: str, timeout: float = 20):
        return sb.run([str(sb.python_exe()), "-c", code], self.work, timeout)

    def test_work_folder_is_writable(self):
        code, out, _ = self.py("open('a.txt','w').write('x'); print(open('a.txt').read())")
        self.assertEqual((code, out.strip()), (0, "x"))
        self.assertTrue((self.work / "a.txt").exists())

    def test_outside_is_invisible(self):
        code, out, _ = self.py(f"import os; print(os.path.exists({str(self.secret)!r}), os.path.exists({str(Path.home())!r} + '/.bashrc'))")
        self.assertEqual(out.strip(), "False False")

    def test_writes_outside_do_not_reach_disk(self):
        target = Path(self.tmp.name) / "escape.txt"
        self.py(f"open({str(target)!r}, 'w').write('x')")
        self.assertFalse(target.exists())

    def test_network_is_blocked(self):
        code, out, _ = self.py("import socket\ntry:\n socket.create_connection(('1.1.1.1', 443), timeout=3); print('open')\n"
                               "except OSError: print('blocked')")
        self.assertEqual(out.strip(), "blocked")

    def test_timeout_returns_none(self):
        code, _, _ = self.py("while True: pass", timeout=2)
        self.assertIsNone(code)

    def test_fork_bomb_is_capped(self):
        code, out, _ = self.py("import os, time\nn = 0\ntry:\n while True:\n  if os.fork() == 0:\n   time.sleep(3); os._exit(0)\n  n += 1\n"
                               "except OSError: print(n)")
        self.assertLessEqual(int(out.strip()), sb.PROC_MAX)


@unittest.skipUnless(LINUX, "리눅스가 아님")
class ClosedWhenUnavailable(unittest.TestCase):
    def test_closed_when_unavailable(self):
        """bwrap 이 없으면 격리 없이 돌리지 않고 SandboxError."""
        from unittest import mock
        with mock.patch.object(sb.shutil, "which", return_value=None):
            with self.assertRaises(sb.SandboxError):
                sb.run(["true"], Path(tempfile.gettempdir()), 5)


if __name__ == "__main__":
    unittest.main()
