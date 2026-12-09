"""자료 넣기 시험(12-09). 빈 위키(설치판 뼈대)를 임시 폴더에 만들고 별도 프로세스에서 돌린다.

knowledge_base 는 KB_PATH 를 가져올 때 한 번 정하므로, 진짜 위키를 쓰는 다른 시험과
섞이지 않게 새 프로세스에서 GRAPHRAG_KB_PATH 로 가리킨다. 바깥 인터넷은 쓰지 않는다.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCRIPT = r'''
import io, json, zipfile
import kb_add, knowledge_base as kb
out = {}
r = kb.inject("라즈베리파이 절전 설정", "라즈베리파이 4 에서 vcgencmd 로 HDMI 를 끄고 거버너를 powersave 로 둔다.")
out["inject_hit"] = [d["path"] for d in kb.retrieve("vcgencmd 사용법", hops=0, limit=3)]
out["search_hit"] = [p for p, _ in kb.search("powersave")]
out["examples"] = kb_add.add_examples()
out["examples_again"] = kb_add.add_examples()
out["example_hit"] = [d["title"] for d in kb.retrieve("결재는 어떻게 하나", hops=0, limit=1)]
b = io.BytesIO(); z = zipfile.ZipFile(b, "w")
z.writestr("word/document.xml", "<w:p><w:t>분기 매출 보고서 초안</w:t></w:p>"); z.close()
out["docx"] = kb_add.add_file("../../매출.docx", b.getvalue())
import pymupdf
d = pymupdf.open(); d.new_page().insert_text((72, 72), "Solar panel efficiency report"); pdf = d.tobytes()
out["pdf1"] = kb_add.add_file("solar.pdf", pdf)
out["pdf2"] = kb_add.add_file("solar.pdf", pdf)
out["text"] = kb_add.add_text("", "# 회의 메모\n화요일 세 시")
blocked = []
for u in ["http://127.0.0.1:9000/", "http://192.168.0.1/", "http://localhost/", "file:///c:/x", "http://u:p@example.com/"]:
    try:
        kb_add.check_url(u)
    except kb_add.AddError:
        blocked.append(u)
out["blocked"] = blocked
try:
    kb_add.add_file("x.exe", b"1"); out["exe"] = "passed"
except kb_add.AddError:
    out["exe"] = "blocked"
out["removed"] = kb_add.remove_examples()
print(json.dumps(out, ensure_ascii=False))
'''


class AddToEmptyWiki(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="kbadd-"))
        for f in ("SCHEMA.md", "index.md", "log.md"):
            shutil.copyfile(ROOT / "knowledge_base" / f, cls.tmp / f)
        env = dict(os.environ, GRAPHRAG_KB_PATH=str(cls.tmp), PYTHONIOENCODING="utf-8")
        p = subprocess.run([sys.executable, "-c", SCRIPT], cwd=ROOT, env=env,
                           capture_output=True, text=True, encoding="utf-8", timeout=120)
        if p.returncode:
            raise AssertionError(p.stderr[-2000:])
        cls.out = json.loads(p.stdout.strip().splitlines()[-1])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_injected_text_is_found(self):
        # 12-09 전에는 raw/articles 가 검색 범위 밖이라 둘 다 빈 목록이었다
        self.assertTrue(self.out["inject_hit"] and self.out["inject_hit"][0].startswith("raw/articles/"))
        self.assertTrue(self.out["search_hit"])

    def test_examples_add_once_and_remove(self):
        self.assertEqual(len(self.out["examples"]["files"]), self.out["examples"]["total"])
        self.assertGreaterEqual(self.out["examples"]["total"], 1)
        self.assertEqual(self.out["examples_again"]["files"], [])
        self.assertTrue(self.out["example_hit"])
        self.assertEqual(self.out["removed"]["added"], 0)

    def test_files(self):
        self.assertTrue(self.out["docx"]["path"].startswith("raw/articles/"))   # 경로가 붙은 이름도 이름만 쓴다
        self.assertEqual(self.out["pdf1"]["pdf"], "raw/pdfs/solar.pdf")
        self.assertTrue(self.out["pdf2"].get("duplicate"))                     # 같은 PDF 는 한 벌만
        self.assertEqual(self.out["pdf2"]["path"], self.out["pdf1"]["path"])
        self.assertEqual(self.out["text"]["title"], "회의 메모")
        self.assertEqual(self.out["exe"], "blocked")

    def test_inner_addresses_blocked(self):
        self.assertEqual(len(self.out["blocked"]), 5)


if __name__ == "__main__":
    unittest.main()
