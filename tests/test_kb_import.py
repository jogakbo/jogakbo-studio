"""Obsidian 가져오기 시험(C8 1단계, 12-21). 임시 볼트와 임시 위키만 쓴다. 진짜 위키는 건드리지 않는다."""
import hashlib
import re
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import kb_import as K  # noqa: E402


def tree(d: Path) -> dict:
    return {p.relative_to(d).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(d.rglob("*")) if p.is_file()}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.kb = self.tmp / "kb"
        for d in ("concepts", "raw/articles"):
            (self.kb / d).mkdir(parents=True)
        (self.kb / "concepts" / "home.md").write_text("---\ntitle: home\n---\n\n위키 쪽 home\n", encoding="utf-8")
        (self.kb / "raw/articles/same.md").write_text("---\ntitle: same\n---\n\n같은 본문\n", encoding="utf-8")
        v = self.vault = self.tmp / "MyVault"
        (v / "sub").mkdir(parents=True)
        (v / ".obsidian").mkdir()
        (v / ".obsidian" / "app.json").write_text("{}", encoding="utf-8")
        (v / "run.js").write_text("alert(1)", encoding="utf-8")
        (v / "img.png").write_bytes(b"\x89PNG fake")
        (v / "Home.md").write_text(
            "---\nstatus: done\nconfidence: high\ntags: [a]\n---\n\n# Intro\n"
            "[[Note A|보이는 말]] 와 [[없는노트]] 와 ![[img.png]] 와 [[Dup]]\n"
            "```\n[[Note A]]\n```\n[md](sub/Note%20A.md)\n", encoding="utf-8")
        (v / "sub" / "Note A.md").write_text("Note A 본문 [[Home#Intro]]\n", encoding="utf-8")
        (v / "한글 노트.md").write_text("한글 [[home]]\n", encoding="utf-8")
        (v / "Dup.md").write_text("같은 본문\n", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class Check(Base):
    def test_scan_skips(self):
        sc = K.scan(self.vault)
        self.assertEqual(sorted(i.rel for i in sc.items if i.kind == "note"),
                         ["Dup.md", "Home.md", "sub/Note A.md", "한글 노트.md"])
        why = dict(sc.skipped)
        self.assertIn(".obsidian/", why)
        self.assertIn("run.js", why)

    def test_zip_slip_rejected(self):
        z = self.tmp / "evil.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("ok.md", "ok")
            f.writestr("../evil.md", "x")
        pl = K.plan(z, self.kb)
        self.assertIn("볼트 밖", pl.scan.rejected)
        with self.assertRaises(K.ImportError_):
            K.apply(pl, self.kb)
        self.assertFalse((self.tmp / "evil.md").exists())

    def test_zip_same_as_folder(self):
        z = self.tmp / "MyVault.zip"
        with zipfile.ZipFile(z, "w") as f:
            for p in self.vault.rglob("*"):
                if p.is_file():
                    f.write(p, p.relative_to(self.vault).as_posix())
        a, b = K.plan(z, self.kb, name="x").summary(), K.plan(self.vault, self.kb, name="x").summary()
        self.assertEqual((a["notes"], a["assets"], len(a["broken_links"])), (b["notes"], b["assets"], len(b["broken_links"])))


class Preview(Base):
    def test_counts_and_links(self):
        pl = K.plan(self.vault, self.kb, name="t")
        s = pl.summary()
        self.assertEqual((s["notes"], s["assets"]), (3, 1))           # Dup 은 위키에 같은 본문이 있어 뺀다
        self.assertEqual([r["target"] for r in s["broken_links"]], ["없는노트"])
        self.assertEqual(s["same_as_kb"], [{"path": "Dup.md", "existing": "raw/articles/same.md"}])
        self.assertEqual([r["existing"] for r in s["slug_in_kb"]], ["concepts/home.md"])
        home = pl.files["home.md"].decode("utf-8")
        self.assertIn("[[note-a|보이는 말]]", home)
        self.assertIn("[img.png](assets/img.png)", home)
        self.assertIn("[[same|Dup]]", home)                            # 같은 본문 노트는 위키 문서로 잇는다
        self.assertIn("```\n[[Note A]]\n```", home)                    # 코드 블록은 그대로
        self.assertIn("[md](note-a.md)", home)
        self.assertIn("claimed_status: done", home)
        self.assertIn("claimed_confidence: high", home)
        self.assertNotIn("\nstatus:", home)
        self.assertIn("imported_from: obsidian:MyVault/Home.md", home)
        self.assertIn("[[home#Intro|Home]]", pl.files["note-a.md"].decode("utf-8"))
        ko = [k for k in pl.files if re.fullmatch(r"note-[0-9a-f]{8}\.md", k)]
        self.assertEqual(len(ko), 1)
        self.assertIn("한글 노트", pl.files[ko[0]].decode("utf-8"))      # 옛 이름은 aliases 에

    def test_preview_writes_nothing(self):
        before = tree(self.kb)
        K.plan(self.vault, self.kb, name="t")
        self.assertEqual(tree(self.kb), before)


class ApplyUndo(Base):
    def test_apply_then_undo_restores(self):
        before = tree(self.kb)
        r = K.apply(K.plan(self.vault, self.kb, name="t"), self.kb)
        d = self.kb / r["path"]
        self.assertEqual(r["notes"], 3)
        self.assertTrue((d / "assets" / "img.png").is_file())
        self.assertEqual(K.list_imports(self.kb)[0]["name"], "t-" + d.name[-8:])
        with self.assertRaises(K.ImportError_):                        # 같은 이름은 덮지 않는다
            K.apply(K.plan(self.vault, self.kb, name="t"), self.kb)
        K.undo(d.name, self.kb)
        self.assertFalse(d.exists())
        after = {k: v for k, v in tree(self.kb).items()}
        self.assertEqual(after, before)

    def test_undo_refuses_edited(self):
        r = K.apply(K.plan(self.vault, self.kb, name="t"), self.kb)
        d = self.kb / r["path"]
        (d / "home.md").write_text("고침", encoding="utf-8")
        with self.assertRaises(K.ImportError_):
            K.undo(d.name, self.kb)
        self.assertTrue(d.exists())
        K.undo(d.name, self.kb, force=True)
        self.assertFalse(d.exists())

    def test_undo_rejects_outside(self):
        for bad in ("..", "../kb", "concepts", "a/b"):
            with self.assertRaises(K.ImportError_):
                K.undo(bad, self.kb)
        self.assertTrue((self.kb / "concepts" / "home.md").exists())

    def test_reimport_same_bodies_skipped(self):
        K.apply(K.plan(self.vault, self.kb, name="t"), self.kb)
        s = K.plan(self.vault, self.kb, name="u").summary()
        self.assertEqual(s["notes"], 0)                                # 이미 가져온 본문은 다시 넣지 않는다


class Upload(Base):
    def test_plan_upload_zip_matches_folder(self):
        z = self.tmp / "up.zip"
        with zipfile.ZipFile(z, "w") as f:
            for p in self.vault.rglob("*"):
                if p.is_file():
                    f.write(p, p.relative_to(self.vault).as_posix())
        pl = K.plan_upload(z.read_bytes(), "My Vault.zip", self.kb, name="up")
        self.assertEqual(pl.summary()["notes"], K.plan(self.vault, self.kb, name="up").summary()["notes"])
        self.assertEqual(pl.scan.source, "My Vault.zip")              # 임시 경로를 남기지 않는다

    def test_plan_upload_rejects_non_zip(self):
        with self.assertRaises(K.ImportError_):
            K.plan_upload(b"not a zip", "x.zip", self.kb)

    def test_short_summary_caps_lists(self):
        s = {"name": "n", "skipped": [{"path": str(i), "why": "x"} for i in range(50)],
             "same_as_kb": [], "slug_in_kb": [], "broken_links": []}
        out = K.short_summary(s, n=5)
        self.assertEqual(len(out["skipped"]), 5)
        self.assertEqual(out["skipped_count"], 50)


class SearchScope(Base):
    """가져온 글이 검색에 들어가는지, 위키 문서보다 앞서지 않는지(12-21)."""

    def setUp(self):
        super().setUp()
        import knowledge_base as kbm
        from unittest import mock
        self.kbm = kbm
        self._patches = [mock.patch.object(kbm, "KB_PATH", self.kb),
                         mock.patch.object(kbm, "GRAPH_PATH", self.kb / "graph" / "graph.json"),
                         mock.patch.object(kbm, "_EXP_CACHE", None)]
        for p in self._patches:
            p.start()
        (self.kb / "SCHEMA.md").write_text("# s\n", encoding="utf-8")

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        super().tearDown()

    def test_not_searched_until_imported(self):
        self.assertEqual(self.kbm.import_dirs(), ())
        self.assertFalse(any(r.startswith("raw/imports") for r, _ in self.kbm.search("Note A", limit=50)))

    def test_imported_searchable_and_marked(self):
        r = K.apply(K.plan(self.vault, self.kb, name="t"), self.kb)
        self.assertEqual(self.kbm.import_dirs(), (r["path"],))
        hits = [p for p, _ in self.kbm.search("Note A 본문", limit=50)]
        self.assertTrue(any(p.startswith(r["path"] + "/") for p in hits))
        self.assertEqual(self.kbm.origin_of(r["path"] + "/x.md"), "imported")
        nodes = self.kbm._experience_nodes()                           # noqa: SLF001
        imp = {k: v for k, v in nodes.items() if v["type"] == "imported"}
        self.assertTrue(imp)
        self.assertTrue(all(v["weight"] < 1.0 for v in imp.values()))
        self.assertNotIn("home", imp)                                  # 위키에 같은 이름이 있으면 위키가 이긴다

    def test_folder_without_manifest_ignored(self):
        d = self.kb / "raw" / "imports" / "stray"
        d.mkdir(parents=True)
        (d / "x.md").write_text("떠돌이 글\n", encoding="utf-8")
        self.assertEqual(self.kbm.import_dirs(), ())

    def test_undo_removes_from_search(self):
        r = K.apply(K.plan(self.vault, self.kb, name="t"), self.kb)
        K.undo(r["path"].rsplit("/", 1)[-1], self.kb)
        self.assertEqual(self.kbm.import_dirs(), ())
        self.assertFalse(any(v["type"] == "imported" for v in self.kbm._experience_nodes().values()))  # noqa: SLF001


if __name__ == "__main__":
    unittest.main()
