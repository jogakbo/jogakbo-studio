"""부서를 사용자가 꾸리기(12-09) 시험.  python -m unittest discover tests

진짜 departments/·store/ 는 건드리지 않는다. 모듈 경로를 임시 폴더로 바꾸고,
휴지통 알림(디스코드)과 사용 기록은 가짜로 막는다.
"""
import json
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT / "shared_memory"), str(ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import departments  # noqa: E402
import trash        # noqa: E402
import projects     # noqa: E402


class DeptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mt_dept_"))
        self.saved = (departments.DIR, trash.DIR, trash.FILE, trash.STORE_DIR,
                      trash._queue_notice, sys.modules.get("usage_log"))
        departments.DIR = self.tmp / "departments"
        store = self.tmp / "store"
        store.mkdir()
        trash.STORE_DIR = store
        trash.FILE = store / "trash.json"
        trash.DIR = store / "trash"
        trash._queue_notice = lambda *a, **k: None          # 디스코드로 보내지 않는다
        sys.modules["usage_log"] = types.SimpleNamespace(record=lambda *a, **k: None,
                                                         scrub=lambda *a, **k: 0)
        # 옛 부서 둘(시스템 부서 + 연구부)과 팀원 하나
        for did, extra in (("orchestration_dept", {}), ("research_dept", {})):
            d = departments.DIR / did / "agents"
            d.mkdir(parents=True)
            (d.parent / "department_manifest.json").write_text(
                json.dumps({"department_name": "옛 이름", **extra}, ensure_ascii=False), encoding="utf-8")
        (departments.DIR / "research_dept" / "agents" / "a.json").write_text(
            json.dumps({"agent_id": "a", "character_name": "가"}), encoding="utf-8")

    def tearDown(self):
        (departments.DIR, trash.DIR, trash.FILE, trash.STORE_DIR,
         trash._queue_notice, ul) = self.saved
        if ul is None:
            sys.modules.pop("usage_log", None)
        else:
            sys.modules["usage_log"] = ul
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_builtin_defaults(self):
        rows = departments.listing()
        self.assertEqual([d["id"] for d in rows], ["orchestration_dept", "research_dept"])
        r = departments.get("research_dept")
        self.assertEqual(r["name"], "학술연구부")         # 매니페스트에 name 이 없으면 옛 이름표
        self.assertEqual(r["agents"], 1)
        self.assertTrue(departments.get("orchestration_dept")["system"])
        self.assertEqual(departments.tier("orchestration_dept"), "local")
        self.assertIn("research_dept", departments.plan_block())
        self.assertNotIn("orchestration_dept", departments.plan_block())

    def test_create_update(self):
        d, err = departments.create({"name": "  디자인  세부팀 ", "work": "로고, 배너", "tier": "local"})
        self.assertEqual(err, "")
        self.assertRegex(d["id"], r"^[a-z0-9_]+_dept$")
        self.assertEqual(d["name"], "디자인 세부팀")
        self.assertEqual(d["tier"], "local")
        self.assertIn(d["id"], projects.known_depts())
        self.assertIn("로고, 배너", departments.plan_block())
        # 같은 이름은 거절
        _, err = departments.create({"name": "디자인 세부팀"})
        self.assertTrue(err)
        _, err = departments.create({"name": "  "})
        self.assertTrue(err)
        # 영문 이름은 id 에 반영
        e, _ = departments.create({"name": "Brand"})
        self.assertEqual(e["id"], "brand_dept")
        # 고치기 — 옛 부서도 이름·하는 일
        r, err = departments.update("research_dept", {"name": "조사팀", "work": "자료 조사"})
        self.assertEqual(err, "")
        self.assertEqual(r["name"], "조사팀")
        m = json.loads((departments.DIR / "research_dept" / "department_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(m["department_name"], "조사팀")       # 디스패처가 읽는 키도 같이
        _, err = departments.update("research_dept", {"tier": "gpu"})
        self.assertTrue(err)
        _, err = departments.update("nope_dept", {"name": "x"})
        self.assertEqual(err, "없는 부서입니다")
        # 산출물 검증: 새 부서는 통과, 없는 부서는 오케스트레이터로
        self.assertEqual(projects.sanitize_deliverable({"dept": d["id"]}, "d1")["dept"], d["id"])
        self.assertEqual(projects.sanitize_deliverable({"dept": "gone_dept"}, "d1")["dept"],
                         "orchestration_dept")

    def test_limit(self):
        """오케스트레이션부를 뺀 부서는 MAX_DEPTS 개까지(12-09)."""
        for i in range(departments.MAX_DEPTS - 1):          # 연구부가 이미 하나
            _, err = departments.create({"name": f"팀{i}"})
            self.assertEqual(err, "")
        _, err = departments.create({"name": "하나 더"})
        self.assertIn(str(departments.MAX_DEPTS), err)

    def test_checks_and_find(self):
        """기계 검사 강도와 '사람이 친 말 → 부서' 도 정본에서 읽는다(12-09)."""
        import checks
        self.assertFalse(departments.loose_checks("research_dept"))
        self.assertTrue(departments.loose_checks("dev_dept"))       # 폴더가 없어도 옛 기본값
        d, _ = departments.create({"name": "영상대본팀", "checks": "loose"})
        self.assertTrue(departments.loose_checks(d["id"]))
        self.assertTrue(checks._loose(d["id"]))
        r, err = departments.update(d["id"], {"checks": "strict"})
        self.assertEqual((err, r["checks"]), ("", "strict"))
        _, err = departments.update(d["id"], {"checks": "soft"})
        self.assertTrue(err)
        # 찾기: id·이름 앞부분·옛 줄임말(부서가 있을 때만)
        self.assertEqual(departments.find("research_dept"), "research_dept")
        self.assertEqual(departments.find("영상"), d["id"])
        self.assertEqual(departments.find("리서치"), "research_dept")
        self.assertIsNone(departments.find("개발"))                 # 개발부 폴더가 없다
        self.assertIsNone(departments.find("없는팀"))

    def test_trash_and_restore(self):
        self.assertTrue(departments.can_remove("orchestration_dept"))   # 사유가 있다 = 못 없앤다
        moved, missing = trash.move([{"kind": "department", "id": "orchestration_dept"}], "시험")
        self.assertEqual(moved, [])
        self.assertTrue((departments.DIR / "orchestration_dept").is_dir())

        moved, missing = trash.move([{"kind": "department", "id": "research_dept"}], "시험")
        self.assertEqual(len(moved), 1)
        self.assertEqual(moved[0]["linked"]["agents"], 1)
        self.assertFalse(departments.exists("research_dept"))
        self.assertNotIn("research_dept", departments.ids())
        self.assertEqual(departments.name("gone_dept"), "없어진 부서: gone_dept")

        done, fails = trash.restore([moved[0]["id"]])
        self.assertEqual(fails, [])
        self.assertTrue(departments.exists("research_dept"))
        self.assertTrue((departments.DIR / "research_dept" / "agents" / "a.json").is_file())
        self.assertEqual(trash.load(), [])

    def test_restore_keeps_limit(self):
        """없애고 새로 만들어 한도를 채운 뒤에는 되살리지 못한다 — 휴지통 항목은 남는다(12-10)."""
        moved, _ = trash.move([{"kind": "department", "id": "research_dept"}], "시험")
        for i in range(departments.MAX_DEPTS):
            _, err = departments.create({"name": f"새팀{i}"})
            self.assertEqual(err, "")
        done, fails = trash.restore([moved[0]["id"]])
        self.assertEqual(done, [])
        self.assertEqual(len(fails), 1)
        self.assertIn(str(departments.MAX_DEPTS), fails[0])
        self.assertFalse(departments.exists("research_dept"))
        self.assertEqual(len(trash.load()), 1)


if __name__ == "__main__":
    unittest.main()
