"""부서 카드의 「이 부서에 맡기기」(12-10, 입구 하나 A안) 시험.

프로젝트에 맡긴 부서를 적으면 계획의 산출물이 모두 그 부서로 가야 한다 — 모델이 다른 부서를
적어도. 없는 부서·오케스트레이터는 받지 않는다. 모델은 부르지 않는다(_ask 를 바꿔 끼운다).
프로젝트 저장소는 임시 폴더, 결재 줄·알림은 가짜로 바꿔 별도 프로세스에서 돌린다.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCRIPT = r'''
import json, sys
from pathlib import Path
sys.path.insert(0, "shared_memory")
sys.path.insert(0, "bridge")
# 러너가 쓰는 것은 shared_memory.projects 다 — 같은 모듈을 임시 폴더로 돌려야 진짜 store 를 안 건드린다.
from shared_memory import projects
tmp = Path(sys.argv[1])
projects.STORE_DIR = tmp
projects.FILE = tmp / "projects.json"
import project_runner as pr
assert pr.projects is projects
import departments

seen = {}
plan = {"title": "t", "intent": "i", "deliverables": [
    {"id": "d1", "title": "하나", "dept": "content_dept", "desc": "x"},
    {"id": "d2", "title": "둘", "dept": "orchestration_dept", "desc": "y"}]}
def fake_ask(p, dept, system, user, **kw):
    seen["user"] = user
    return json.dumps(plan, ensure_ascii=False), False
pr._ask = fake_ask
pr._grounding = lambda p, *a, **k: ""
pr._notify = lambda *a, **k: None
pr._say = lambda *a, **k: None
pr._emit = lambda *a, **k: None
pr.lessons.brief = lambda *a, **k: ""
pr.workspace_store.request_approval = lambda *a, **k: {"id": "ap-x"}
pr.workspace_store.update = lambda *a, **k: None

ids = [d for d in departments.ids() if d != projects.ORCHESTRATOR]
owner = next(d for d in ids if d != "content_dept")
out = {"owner": owner}
p = projects.create("무엇이든", dept=owner)
out["stored"] = p["dept"]
pr._do_plan(p)
out["depts"] = [d["dept"] for d in projects.get(p["id"])["plan"]["deliverables"]]
out["told"] = "[맡긴 부서]" in seen["user"] and owner in seen["user"]

q = projects.create("무엇이든")
pr._do_plan(q)
out["free_depts"] = [d["dept"] for d in projects.get(q["id"])["plan"]["deliverables"]]
out["free_told"] = "[맡긴 부서]" in seen["user"]

out["bogus"] = projects.create("x", dept="no_such_dept")["dept"]
out["orch"] = projects.create("x", dept=projects.ORCHESTRATOR)["dept"]
print(json.dumps(out, ensure_ascii=False))
'''


class ProjectDept(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_owner_wins(self):
        r = subprocess.run([sys.executable, "-c", SCRIPT, str(self.tmp)], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        out = json.loads(r.stdout.strip().splitlines()[-1])
        owner = out["owner"]
        self.assertEqual(out["stored"], owner)
        self.assertEqual(out["depts"], [owner, owner])       # 모델이 다른 부서를 적어도
        self.assertTrue(out["told"])                          # 계획 프롬프트에도 알린다
        self.assertEqual(out["free_depts"], ["content_dept", "orchestration_dept"])
        self.assertFalse(out["free_told"])
        self.assertIsNone(out["bogus"])
        self.assertIsNone(out["orch"])


if __name__ == "__main__":
    unittest.main()
