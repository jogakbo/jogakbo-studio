"""부서 산출물은 결재 승인 뒤에만 위키에 쌓는다(12-10 사장님 결정) 시험.

빈 위키와 프로젝트 저장소를 임시 폴더에 두고 별도 프로세스에서 돌린다(knowledge_base 는
KB_PATH 를 가져올 때 한 번 정한다). 진짜 위키·store 는 건드리지 않는다. 모델은 부르지 않는다.
"""
import json
import os
import re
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
import projects
tmp = Path(sys.argv[1])
projects.STORE_DIR = tmp
projects.FILE = tmp / "projects.json"
from shared_memory import experience
import knowledge_base as kb

body = "회의 안건 다섯 개를 정리한 본문이다. " * 8
def make(kind=None):
    p = projects.create("안건 초안을 써 줘", kind=kind)
    plan = {"title": "회의 안건", "deliverables": [
        {"id": "d1", "title": "안건 하나", "dept": "content_dept", "desc": "x"},
        {"id": "d2", "title": "안건 둘", "dept": "content_dept", "desc": "y"}]}
    return projects.update(p["id"], {"status": "done", "plan": plan,
                                     "artifacts": {"d1": body, "d2": body + "둘"}})

def files():
    d = kb.KB_PATH / "raw" / "projects"
    return sorted(x.name for x in d.glob("*.md")) if d.exists() else []

out = {}
p = make()
row = {"kind": "file", "project_id": p["id"], "deliverable_id": "d1", "wiki": True}
out["before"] = files()
out["first"] = experience.on_file_approved(row)              # 승인 → 기록 + 산출물
out["again"] = experience.on_file_approved(row)              # 같은 승인 다시 → 안 쌓음
out["second"] = experience.on_file_approved({**row, "deliverable_id": "d2"})   # 다른 산출물 → 그것만
out["archived"] = projects.get(p["id"]).get("wiki_archived")
out["after"] = files()
q = make()
out["no_wiki_flag"] = experience.on_file_approved({**row, "project_id": q["id"], "wiki": False})
n = make("nodata")
out["nodata"] = experience.on_file_approved({**row, "project_id": n["id"]})
out["not_project"] = experience.on_file_approved({"kind": "file", "wiki": True})
out["final"] = files()
print(json.dumps(out, ensure_ascii=False))
'''


class WikiOnApproval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="wikiappr-"))
        kbdir = cls.tmp / "kb"
        kbdir.mkdir()
        for f in ("SCHEMA.md", "index.md", "log.md"):
            shutil.copyfile(ROOT / "knowledge_base" / f, kbdir / f)
        env = dict(os.environ, GRAPHRAG_KB_PATH=str(kbdir), PYTHONIOENCODING="utf-8")
        p = subprocess.run([sys.executable, "-c", SCRIPT, str(cls.tmp)], cwd=ROOT, env=env,
                           capture_output=True, text=True, encoding="utf-8", timeout=120)
        if p.returncode:
            raise RuntimeError(p.stderr[-2000:])
        cls.out = json.loads(p.stdout.strip().splitlines()[-1])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_approval_archives_record_and_that_deliverable(self):
        o = self.out
        self.assertEqual(o["before"], [])
        self.assertEqual(len(o["first"]), 2)          # 프로젝트 기록 + d1
        self.assertEqual(o["again"], [])
        self.assertEqual(len(o["second"]), 1)         # 기록은 처음 한 번만
        self.assertEqual(o["archived"], ["d1", "d2"])
        self.assertEqual(len(o["after"]), 3)

    def test_not_archived_without_approval_flag_or_for_nodata(self):
        o = self.out
        self.assertEqual(o["no_wiki_flag"], [])
        self.assertEqual(o["nodata"], [])
        self.assertEqual(o["not_project"], [])
        self.assertEqual(len(o["final"]), 3)

    def test_finish_no_longer_archives(self):
        src = (ROOT / "bridge" / "project_runner.py").read_text(encoding="utf-8")
        fin = src[src.index("def _finish("):src.index("# ── 한 스텝")]
        self.assertNotIn("experience.archive", fin)
        self.assertIn('"deliverable_id": d["id"]', fin)
        self.assertIn('"wiki": wiki_ok', fin)

    def test_rejection_returns_before_archiving(self):
        # 반려면 파일도 위키도 쓰지 않는다: 「파일 저장」 갈래에서 거절 return 이 축적보다 앞이다
        src = (ROOT / "server.py").read_text(encoding="utf-8")
        branch = src[src.index('if row.get("kind") == "file":'):]
        branch = branch[:branch.index("experience.on_file_approved(row)")]
        self.assertTrue(re.search(r"if not approved:\s+return", branch))


if __name__ == "__main__":
    unittest.main()
