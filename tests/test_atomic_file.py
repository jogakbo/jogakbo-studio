# -*- coding: utf-8 -*-
"""저장이 읽기와 겹쳐도 살아남는가 — 사랑방 방 저장 실패(WinError 5) 재발 방지."""
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shared_memory"))
import atomic_file  # noqa: E402


class Replace(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.dst = Path(self.dir.name) / "a.json"
        self.tmp = Path(self.dir.name) / "a.tmp"
        self.dst.write_text("old", encoding="utf-8")
        self.tmp.write_text("new", encoding="utf-8")

    def tearDown(self):
        self.dir.cleanup()

    def test_waits_for_reader(self):
        f = open(self.dst, encoding="utf-8")            # 윈도우에서는 이 동안 바꿔 끼우기가 거절된다
        threading.Thread(target=lambda: (time.sleep(0.12), f.close())).start()
        atomic_file.replace(self.tmp, self.dst)
        self.assertEqual(self.dst.read_text(encoding="utf-8"), "new")

    def test_gives_up_loudly(self):
        with mock.patch.object(atomic_file, "WAITS", (0, 0)), \
             mock.patch.object(os, "replace", side_effect=PermissionError("x")) as r:
            with self.assertRaises(PermissionError):
                atomic_file.replace(self.tmp, self.dst)
        self.assertEqual(r.call_count, 3)

    def test_other_errors_are_not_retried(self):
        with mock.patch.object(os, "replace", side_effect=FileNotFoundError("x")) as r:
            with self.assertRaises(FileNotFoundError):
                atomic_file.replace(self.tmp, self.dst)
        self.assertEqual(r.call_count, 1)

    def test_stores_use_it(self):
        """상태를 저장하는 파일들이 맨 os.replace 로 되돌아가지 않게."""
        pat = re.compile(r"os\.replace\(|\btmp\.replace\((?!['\"])")
        bad = [f"{p.parent.name}/{p.name}" for d in ("shared_memory", "bridge") for p in (ROOT / d).glob("*.py")
               if p.name != "atomic_file.py" and pat.search(p.read_text(encoding="utf-8"))]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
