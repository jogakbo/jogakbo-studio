"""감시견처럼 저장소 뿌리만 경로에 넣고 불러도 notify 가 열려야 한다(12-18·12-19 알림 실패)."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class NotifyImport(unittest.TestCase):
    def test_import_like_watchdog(self):
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from shared_memory import notify; assert callable(notify.send)"
        r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60, cwd=ROOT.anchor)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
