"""사무실 캐릭터(한국 전통 복식)와 에이전트 캐릭터 규칙 시험.  python -m unittest discover tests

- 그림 파일이 렌더러 규격(112x96 시트, 176x176 얼굴)이고, 목록(characters.json)과 수가 맞는지
- 서버 규칙: 오케스트레이터는 늘 0번(임금), 다른 사람은 0번을 고를 수 없다
서버 전체를 띄우지 않으려고 server.py 에서 도우미 함수만 떼어 실행한다.
"""
import ast
import json
import unittest
from pathlib import Path

try:
    from PIL import Image
except ImportError:          # 그림 검사에만 쓴다. 설치판 requirements 에는 없다
    Image = None

ROOT = Path(__file__).resolve().parent.parent
VO = ROOT / "virtual-office"


def _helpers() -> dict:
    src = (ROOT / "server.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    want = {"_char_count", "_is_orchestrator", "_clean_avatar"}
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in want]
    nodes += [n for n in tree.body if isinstance(n, ast.Assign)
              and any(getattr(t, "id", "") == "_CHAR_FILE" for t in n.targets)]
    ns = {"json": json, "Path": Path, "__file__": str(ROOT / "server.py")}
    exec(compile(ast.Module(body=sorted(nodes, key=lambda n: n.lineno), type_ignores=[]), "server_helpers", "exec"), ns)
    return ns


@unittest.skipIf(Image is None, "Pillow 없음")
class Sheets(unittest.TestCase):
    def test_files_match_catalog_and_spec(self):
        cat = json.loads((VO / "src" / "office" / "characters.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(cat), 20)
        self.assertEqual([c["id"] for c in cat], list(range(len(cat))))
        self.assertEqual([c["id"] for c in cat if c["reserved"]], [0])          # 임금만 예약
        for c in cat:
            sh = Image.open(VO / "public" / "assets" / "office" / "characters" / f"char_{c['id']}.png")
            self.assertEqual(sh.size, (112, 96), c["name"])
            fa = Image.open(VO / "public" / "assets" / "avatars" / f"face_{c['id']}.png")
            self.assertEqual(fa.size, (176, 176), c["name"])
            # 프레임 21칸 모두 무언가 그려져 있다
            sh = sh.convert("RGBA")
            for r in range(3):
                for f in range(7):
                    self.assertIsNotNone(sh.crop((f * 16, r * 32, f * 16 + 16, r * 32 + 32)).getbbox(), (c["name"], r, f))


class AvatarRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = _helpers()

    def test_orchestrator_is_always_king(self):
        orch = {"role": "Master Orchestrator", "department": "orchestration_dept"}
        self.assertTrue(self.h["_is_orchestrator"](orch))
        self.assertEqual(self.h["_clean_avatar"](orch, 5), 0)
        self.assertEqual(self.h["_clean_avatar"](orch, None), 0)

    def test_others_cannot_pick_king_or_out_of_range(self):
        a = {"role": "Agent", "department": "dev_dept"}
        n = self.h["_char_count"]()
        self.assertEqual(self.h["_clean_avatar"](a, 0), None)
        self.assertEqual(self.h["_clean_avatar"](a, n), None)
        self.assertEqual(self.h["_clean_avatar"](a, "x"), None)
        self.assertEqual(self.h["_clean_avatar"](a, "7"), 7)
        self.assertEqual(self.h["_clean_avatar"](a, n - 1), n - 1)

    def test_delete_and_create_guards_present(self):
        src = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn('"오케스트레이터는 지울 수 없습니다"', src)
        self.assertIn('"오케스트레이션 부서에는 오케스트레이터 한 명만 둡니다"', src)

    def test_existing_agents_have_valid_avatars(self):
        n = self.h["_char_count"]()
        for f in (ROOT / "departments").glob("*/agents/*.json"):
            a = json.loads(f.read_text(encoding="utf-8-sig"))
            a["department"] = f.parent.parent.name
            if "avatar" in a:
                self.assertEqual(self.h["_clean_avatar"](a, a["avatar"]), a["avatar"], f.name)


if __name__ == "__main__":
    unittest.main()
