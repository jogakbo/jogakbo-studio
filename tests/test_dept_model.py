"""모델은 부서 단위로 고른다 — 에이전트의 옛 「선호 모델」은 쓰이지 않는다(12-10, 화면 검토 S6).

전에는 부서 폴더에서 파일 이름 순으로 처음 값이 있는 에이전트의 preferred_model 이
부서 전체에 걸렸고, 뒤 순서 에이전트의 값은 조용히 무시됐다. 임시 폴더만 쓴다.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "bridge"), str(ROOT / "shared_memory")]

import agent_dispatcher as d  # noqa: E402


class DeptModel(unittest.TestCase):
    def test_agent_preferred_model_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            agents = ws / "departments" / "research_dept" / "agents"
            agents.mkdir(parents=True)
            (agents / "a.json").write_text(json.dumps({"preferred_model": "gemma3:27b"}), encoding="utf-8")
            (ws / "runtime_config.json").write_text(json.dumps({"global_model": "qwen2.5:7b"}), encoding="utf-8")
            with mock.patch.object(d, "MYUNG_TECH_WORKSPACE", ws), \
                 mock.patch.object(d, "RUNTIME_CONFIG", ws / "runtime_config.json"):
                self.assertEqual(d.dept_local_model("research_dept"), "qwen2.5:7b")

    def test_department_choice_wins_for_local(self):
        pick = {"provider": "ollama", "model": "gemma3:12b"}
        with mock.patch.object(d.providers, "choice_for", return_value=pick):
            self.assertEqual(d.choose_backend("research_dept"), ("ollama", "gemma3:12b"))

    def test_server_only_clears_preferred_model(self):
        src = (ROOT / "server.py").read_text(encoding="utf-8")
        allowed = src[src.index('allowed = {"character_name", "role", "base_prompt", "persona",'):]
        allowed = allowed[:allowed.index("}")]
        self.assertNotIn("preferred_model", allowed)
        self.assertNotIn('"preferred_model": str(body.get("preferred_model")', src)

    def test_model_window_lists_departments_from_canon(self):
        src = (ROOT / "virtual-office" / "src" / "components" / "ModelModal.tsx").read_text(encoding="utf-8")
        self.assertIn("useDepartments()", src)
        self.assertNotIn("Object.entries(deptLabels)", src)


if __name__ == "__main__":
    unittest.main()
