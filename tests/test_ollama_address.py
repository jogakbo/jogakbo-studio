"""코드가 고르는 Ollama 주소는 127.0.0.1 이다(12-22).

Ollama 는 기본으로 127.0.0.1 에만 열린다. Windows 에서 localhost 는 ::1 을 먼저 두드리고 거절당한 뒤
돌아오느라 연결마다 2초가 든다. 위키 검색·분류처럼 짧은 호출이 모두 그만큼 느려졌다.
"""
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CODE = ("import sys; sys.path[:0]=['.','bridge']; import kb_embed, agent_dispatcher as d;"
        "print(kb_embed.OLLAMA); print(d.OLLAMA_BASE_URL)")


class OllamaAddress(unittest.TestCase):
    def pick(self, **env):
        e = {k: v for k, v in os.environ.items() if not k.startswith(("OLLAMA", "MT_OLLAMA"))}
        r = subprocess.run([sys.executable, "-c", CODE], cwd=ROOT, env={**e, **env}, capture_output=True,
                           text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        return r.stdout.split()[-2:]

    def test_default_and_bind_value(self):
        for env in ({}, {"OLLAMA_HOST": "0.0.0.0"}):
            self.assertEqual(self.pick(**env), ["http://127.0.0.1:11434"] * 2, env)

    def test_explicit_address_is_kept(self):
        self.assertEqual(self.pick(OLLAMA_HOST="http://10.0.0.5:11434"), ["http://10.0.0.5:11434"] * 2)

    def test_no_localhost_left_in_code(self):
        left = [str(p.relative_to(ROOT)) for d in (".", "bridge", "integrations", "shared_memory", "orchestrator")
                for p in (ROOT / d).glob("*.py") if "//localhost:11434" in p.read_text(encoding="utf-8", errors="ignore")]
        self.assertEqual(left, [])


if __name__ == "__main__":
    unittest.main()
