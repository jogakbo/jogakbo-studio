"""GPU 읽기: nvidia-smi 가 있어도 값을 못 주는 PC 에서 시스템 현황이 죽지 않는다."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from integrations import power  # noqa: E402


def _smi(text):
    return mock.patch.object(power.subprocess, "run", return_value=SimpleNamespace(stdout=text))


class Read(unittest.TestCase):
    def test_error_sentence(self):
        with _smi("NVIDIA-SMI has failed because it couldn't communicate with the NVIDIA driver.\n"):
            self.assertIn("error", power.read())

    def test_empty(self):
        with _smi(""):
            self.assertIn("error", power.read())

    def test_normal_and_not_supported(self):
        with _smi("45, 1308, 24576, 0, 35.9, 350.00, [N/A], NVIDIA GeForce RTX 3090\n"):
            g = power.read()
        self.assertEqual((g["temp_c"], g["fan_pct"], g["name"]), (45.0, None, "NVIDIA GeForce RTX 3090"))


if __name__ == "__main__":
    unittest.main()
