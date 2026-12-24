"""공개본 비밀값 검사: 자기 PC 주소는 비밀이 아니고, 진짜 값은 계속 잡아야 한다(12-24)."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import make_public as mp  # noqa: E402


class PublicScan(unittest.TestCase):
    def test_loopback_is_not_secret_but_key_is(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "studio"
            root.mkdir()
            (root / ".env").write_text("HOST=127.0.0.1\nMY_KEY=zq81-real-value\n", encoding="utf-8")
            out = Path(d) / "out"
            out.mkdir()
            (out / "a.py").write_text("url = 'http://127.0.0.1:9000'\n", encoding="utf-8")
            (out / "b.py").write_text("x = 'zq81-real-value'\n", encoding="utf-8")
            with mock.patch.object(mp, "ROOT", root):
                bad = mp.scan(out)
        self.assertEqual([b.split(":")[0] for b in bad], ["b.py"])


if __name__ == "__main__":
    unittest.main()
