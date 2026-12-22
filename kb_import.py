"""Obsidian 볼트 가져오기 — 검사·미리 보기·넣기·되돌리기 (팩 설계안 C8 1단계, 2026-12-21).

이미 노트가 있는 사람이 조각보를 처음 열었을 때 빈 위키를 보지 않게 한다. 모델은 쓰지 않는다.
설계: research/pack-format-design-20261221.md §4.

- 볼트는 폴더나 .zip 이다. `.obsidian/`·`.trash/`·숨김 파일은 뺀다.
- 검사: 경로 벗어나기(`../`·절대 경로), 심볼릭 링크, 파일 수·크기 상한, 허용하지 않은 확장자.
  zip 은 풀지 않고 목록만 먼저 본다. 걸리면 그 파일을 넣지 않고 이유를 목록에 남긴다.
  경로 벗어나기가 하나라도 있으면 zip 전체를 거부한다 — 일부러 만든 압축일 수 있다.
- 놓는 자리: 전부 `raw/imports/<이름>/` 한 폴더. 정리된 층(concepts/ 등)에는 넣지 않는다.
  같은 이름 폴더가 있으면 덮어쓰지 않는다. 그래서 되돌리기는 그 폴더 하나를 지우는 일이다.
- 표시: 문서마다 imported_from·imported_at 을 적고, 원래 있던 확인 표시(status·confidence·
  verified·reviewed)는 claimed_ 를 붙여 보존한다. 가져온 글은 확인되지 않은 자료다.
- 이름: 파일명을 영문 slug 로 바꾸고(한글만이면 note-<해시>), 옛 이름은 aliases 에 남긴다.
- 링크: [[이름|보이는 말]]·[[이름#제목]]·![[그림]]·[글](노트.md) 를 새 이름으로 고친다.
  가리키는 노트가 볼트에 없으면 그대로 두고 '끊긴 링크' 목록에 올린다.
- 가져온 글 속의 지시는 자료일 뿐이다. 여기서는 글을 실행하거나 해석하지 않는다.

검색: 가져온 폴더(_import.json 이 있는 것)는 knowledge_base.search_dirs() 에 들어간다(12-21).
위키 사본에 노트 320개를 넣고 kb_eval 을 넣기 전후로 쟀다 — hit@3 은 그대로, 가져온 글이 상위 3위에
오른 질의 0건(research/obsidian-import-search-20261221.md). 점수는 위키 문서의 0.8배, 위키에 같은
이름이 있으면 위키 문서가 이긴다. 화면: 지식베이스 탭 「자료 넣기」→「노트 앱 가져오기」(server.py).

    python kb_import.py check   <볼트 폴더|볼트.zip>
    python kb_import.py preview <볼트> [--name 이름]
    python kb_import.py import  <볼트> [--name 이름] --yes
    python kb_import.py list
    python kb_import.py undo    <이름> [--force]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import threading
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath

import yaml

NOTE_EXT = {".md"}
ASSET_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf"}   # svg 는 스크립트를 품을 수 있어 뺀다
SKIP_DIRS = {".obsidian", ".trash", ".git", "__MACOSX"}
MAX_FILES = 5000
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_TOTAL_BYTES = 300 * 1024 * 1024
CLAIM_KEYS = ("status", "confidence", "verified", "reviewed", "contested")
MANIFEST = "_import.json"
IMPORTS = ("raw", "imports")


class ImportError_(Exception):
    """가져오기를 멈춰야 하는 문제(경로 벗어나기가 든 zip, 이미 있는 이름 등)."""


@dataclass
class Item:
    rel: str                 # 볼트 안 경로(posix)
    size: int
    kind: str                # note | asset
    data: bytes | None = None


@dataclass
class Scan:
    source: str
    items: list[Item] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)   # (경로, 이유)
    rejected: str = ""                                            # 전체 거부 사유


# ── 검사 ─────────────────────────────────────────────────────────────
def _bad_path(rel: str) -> bool:
    p = PurePosixPath(rel.replace("\\", "/"))
    return rel.startswith(("/", "\\")) or bool(re.match(r"^[A-Za-z]:", rel)) or ".." in p.parts


def _skip_reason(rel: str) -> str:
    parts = PurePosixPath(rel).parts
    if any(x in SKIP_DIRS for x in parts[:-1]):
        return "설정·휴지통 폴더"
    if any(x.startswith(".") for x in parts):
        return "숨김 파일"
    ext = PurePosixPath(rel).suffix.lower()
    if ext not in NOTE_EXT | ASSET_EXT:
        return f"허용하지 않은 확장자 {ext or '(없음)'}"
    return ""


def scan(src: str | Path) -> Scan:
    """볼트를 읽기만 한다. 아무것도 쓰지 않는다."""
    src = Path(src)
    out = Scan(source=str(src))
    total = 0
    if src.is_file() and src.suffix.lower() == ".zip":
        with zipfile.ZipFile(src) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            bad = [i.filename for i in infos if _bad_path(i.filename)]
            if bad:
                out.rejected = f"경로가 볼트 밖을 가리키는 파일이 있어 zip 전체를 넣지 않습니다: {bad[0]}"
                return out
            if len(infos) > MAX_FILES:
                out.rejected = f"파일이 {len(infos)}개로 상한 {MAX_FILES}개를 넘습니다"
                return out
            for i in infos:
                rel = i.filename.replace("\\", "/")
                if stat.S_ISLNK(i.external_attr >> 16):
                    out.skipped.append((rel, "심볼릭 링크"))
                    continue
                why = _skip_reason(rel)
                if why:
                    out.skipped.append((rel, why))
                    continue
                if i.file_size > MAX_FILE_BYTES:
                    out.skipped.append((rel, f"파일이 {MAX_FILE_BYTES // 1024 // 1024}MB 를 넘음"))
                    continue
                total += i.file_size
                if total > MAX_TOTAL_BYTES:
                    out.rejected = f"푼 크기가 상한 {MAX_TOTAL_BYTES // 1024 // 1024}MB 를 넘습니다"
                    return out
                with z.open(i) as fh:
                    data = fh.read(MAX_FILE_BYTES + 1)      # 머리 정보가 거짓이어도 상한까지만 읽는다
                if len(data) > MAX_FILE_BYTES:
                    out.skipped.append((rel, "실제 크기가 상한을 넘음"))
                    continue
                kind = "note" if PurePosixPath(rel).suffix.lower() in NOTE_EXT else "asset"
                out.items.append(Item(rel, len(data), kind, data))
        return out
    if not src.is_dir():
        out.rejected = "폴더나 .zip 이 아닙니다"
        return out
    root = src.resolve()
    n = 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        d = Path(dirpath)
        keep = []
        for name in dirnames:
            p = d / name
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                out.skipped.append((rel, "심볼릭 링크"))
            elif name in SKIP_DIRS or name.startswith("."):
                out.skipped.append((rel + "/", "설정·휴지통·숨김 폴더"))
            else:
                keep.append(name)
        dirnames[:] = keep
        for name in filenames:
            p = d / name
            rel = p.relative_to(root).as_posix()
            n += 1
            if n > MAX_FILES:
                out.rejected = f"파일이 상한 {MAX_FILES}개를 넘습니다"
                return out
            if p.is_symlink():
                out.skipped.append((rel, "심볼릭 링크"))
                continue
            why = _skip_reason(rel)
            if why:
                out.skipped.append((rel, why))
                continue
            size = p.stat().st_size
            if size > MAX_FILE_BYTES:
                out.skipped.append((rel, f"파일이 {MAX_FILE_BYTES // 1024 // 1024}MB 를 넘음"))
                continue
            total += size
            if total > MAX_TOTAL_BYTES:
                out.rejected = f"크기가 상한 {MAX_TOTAL_BYTES // 1024 // 1024}MB 를 넘습니다"
                return out
            kind = "note" if p.suffix.lower() in NOTE_EXT else "asset"
            out.items.append(Item(rel, size, kind, p.read_bytes()))
    return out


# ── 이름·링크 ───────────────────────────────────────────────────────
def slugify(s: str, limit: int = 70) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    return s[:limit].rstrip("-")


def note_slug(stem: str) -> str:
    s = slugify(stem)
    # 영문이 거의 없는 이름(한글 제목)은 해시로 — 'ai' 한 토막만 남는 이름은 서로 부딪힌다
    if len(s) < 3 or len(re.sub(r"[^a-z]", "", s)) * 2 < len(re.sub(r"\s", "", stem)):
        s = (s + "-" if len(s) >= 3 else "") + "note-" + hashlib.sha1(stem.encode("utf-8")).hexdigest()[:8]
    return s


def _decode(b: bytes) -> str:
    for enc in ("utf-8-sig", "cp949"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode("utf-8", errors="replace")


def split_fm(text: str) -> tuple[dict, str]:
    t = text.replace("\r\n", "\n")
    if t.startswith("---\n"):
        end = t.find("\n---", 4)
        if end > 0:
            try:
                fm = yaml.safe_load(t[4:end]) or {}
            except yaml.YAMLError:
                fm = None
            if isinstance(fm, dict):
                return fm, t[end + 4:].lstrip("\n")
    return {}, t


WIKILINK = re.compile(r"(!?)\[\[([^\]\|#\^]+)(#[^\]\|]*)?(?:\^[^\]\|]*)?(?:\|([^\]]*))?\]\]")
MDLINK = re.compile(r"(!?)\[([^\]]*)\]\((?!https?:|mailto:|#)([^)\s]+)\)")
CODE = re.compile(r"```.*?```|`[^`\n]*`", re.S)


@dataclass
class Plan:
    name: str
    scan: Scan
    notes: dict[str, str] = field(default_factory=dict)       # 볼트 경로 → 새 경로(가져오기 폴더 안)
    assets: dict[str, str] = field(default_factory=dict)
    broken: list[tuple[str, str]] = field(default_factory=list)  # (어느 노트, 가리킨 이름)
    same_as_kb: list[tuple[str, str]] = field(default_factory=list)   # (볼트 경로, 이미 있는 위키 문서) — 본문 같음, 건너뜀
    slug_in_kb: list[tuple[str, str]] = field(default_factory=list)   # (볼트 경로, 같은 이름의 위키 문서) — 둘 다 둠
    files: dict[str, bytes] = field(default_factory=dict)      # 새 경로 → 쓸 내용

    def summary(self) -> dict:
        return {"name": self.name, "source": self.scan.source, "rejected": self.scan.rejected,
                "notes": len(self.notes) - len(self.same_as_kb), "assets": len(self.assets),
                "skipped": [{"path": p, "why": w} for p, w in self.scan.skipped],
                "same_as_kb": [{"path": p, "existing": e} for p, e in self.same_as_kb],
                "slug_in_kb": [{"path": p, "existing": e} for p, e in self.slug_in_kb],
                "broken_links": [{"note": n, "target": t} for n, t in self.broken]}


def _body_sha(body: str) -> str:
    return hashlib.sha256((body.strip() + "\n").encode("utf-8")).hexdigest()


def _kb_index(kb: Path) -> tuple[dict[str, str], dict[str, str]]:
    """(slug → 위키 경로, 본문 sha256 → 위키 경로). 정리된 층과 이전 가져오기를 본다."""
    slugs, shas = {}, {}
    files = []
    for d in ("concepts", "comparisons", "entities", "references", "brainstorm", "raw/articles"):
        for f in sorted((kb / d).glob("*.md")) if (kb / d).is_dir() else []:
            slugs.setdefault(f.stem, f"{d}/{f.name}")
            files.append(f)
    imp = kb.joinpath(*IMPORTS)
    files += sorted(imp.rglob("*.md")) if imp.is_dir() else []
    for f in files:
        try:
            fm, body = split_fm(f.read_text(encoding="utf-8"))
        except OSError:
            continue
        rel = f.relative_to(kb).as_posix()
        shas.setdefault(_body_sha(body), rel)
        if fm.get("source_sha256"):            # 가져온 글은 링크를 고쳐 적으므로 원래 본문의 값으로도 찾는다
            shas.setdefault(str(fm["source_sha256"]), rel)
    return slugs, shas


def plan(src: str | Path, kb: Path, name: str = "", now: datetime | None = None) -> Plan:
    sc = scan(src)
    now = now or datetime.now()
    vault = Path(str(src)).stem
    name = slugify(name or f"obsidian-{vault}") or "obsidian"
    if not re.search(r"\d{8}$", name):
        name = f"{name}-{now:%Y%m%d}"
    pl = Plan(name=name, scan=sc)
    if sc.rejected:
        return pl
    kb_slugs, kb_shas = _kb_index(kb)

    # 1) 이름 정하기 — 볼트 안에서 겹치면 -2, -3
    used: set[str] = set()
    by_stem: dict[str, list[str]] = {}
    for it in sc.items:
        p = PurePosixPath(it.rel)
        if it.kind == "note":
            s = base = note_slug(p.stem)
            k = 2
            while s in used:
                s, k = f"{base}-{k}", k + 1
            used.add(s)
            pl.notes[it.rel] = f"{s}.md"
            by_stem.setdefault(p.stem.lower(), []).append(it.rel)
        else:
            s = base = slugify(p.stem) or "asset-" + hashlib.sha1(it.rel.encode()).hexdigest()[:8]
            k = 2
            while f"assets/{s}{p.suffix.lower()}" in pl.assets.values():
                s, k = f"{base}-{k}", k + 1
            pl.assets[it.rel] = f"assets/{s}{p.suffix.lower()}"
    asset_by_name = {PurePosixPath(r).name.lower(): new for r, new in pl.assets.items()}

    def resolve(target: str, here: str) -> tuple[str, str]:
        """링크 대상 → ('note'|'asset', 새 경로) 또는 ('', '')."""
        t = target.strip().replace("\\", "/")
        t = re.sub(r"%20", " ", t)
        low = t.lower()
        if PurePosixPath(low).name in asset_by_name and PurePosixPath(low).suffix in ASSET_EXT:
            return "asset", asset_by_name[PurePosixPath(low).name]
        cand = low[:-3] if low.endswith(".md") else low
        # 경로를 적은 링크: 볼트 뿌리 기준, 다음은 이 노트 폴더 기준
        for base in ("", str(PurePosixPath(here).parent).lower()):
            full = str(PurePosixPath(base) / cand) if base not in ("", ".") else cand
            for rel in pl.notes:
                if rel.lower()[:-3] == full:
                    return "note", pl.notes[rel]
        hits = by_stem.get(PurePosixPath(cand).name)
        if hits:
            return "note", pl.notes[sorted(hits, key=len)[0]]     # Obsidian 처럼 가장 짧은 경로
        return "", ""

    # 2) 위키에 같은 본문이 있는 노트는 넣지 않고, 그 노트를 가리키는 링크는 위키의 그 문서로 잇는다
    parsed: dict[str, tuple[dict, str]] = {}
    for it in sc.items:
        if it.kind != "note":
            continue
        fm, body = split_fm(_decode(it.data or b""))
        sha = _body_sha(body)
        if sha in kb_shas:
            pl.same_as_kb.append((it.rel, kb_shas[sha]))
            pl.notes[it.rel] = PurePosixPath(kb_shas[sha]).name
        else:
            parsed[it.rel] = (fm, body)

    # 3) 노트 고쳐 쓰기
    stamp = now.isoformat(timespec="seconds")
    for it in sc.items:
        if it.rel not in parsed:
            continue
        fm, body = parsed[it.rel]
        new = pl.notes[it.rel]
        if new[:-3] in kb_slugs:
            pl.slug_in_kb.append((it.rel, kb_slugs[new[:-3]]))

        def fix_wiki(m: re.Match) -> str:
            bang, target, head, label = m.group(1), m.group(2), m.group(3) or "", m.group(4)
            kind, path = resolve(target, it.rel)
            if not kind:
                pl.broken.append((it.rel, target.strip()))
                return m.group(0)
            if kind == "asset":
                return f"{bang}[{label or PurePosixPath(target).name}]({path})"
            return f"[[{path[:-3]}{head}|{label or target.strip()}]]"

        def fix_md(m: re.Match) -> str:
            bang, label, target = m.groups()
            kind, path = resolve(target.split("#")[0], it.rel)
            if not kind:
                pl.broken.append((it.rel, target))
                return m.group(0)
            return f"{bang}[{label}]({path})"

        # 코드 블록 속 [[..]] 는 고치지 않는다
        parts, last, out = [], 0, []
        for cm in CODE.finditer(body):
            parts.append((body[last:cm.start()], True))
            parts.append((cm.group(0), False))
            last = cm.end()
        parts.append((body[last:], True))
        for seg, live in parts:
            out.append(MDLINK.sub(fix_md, WIKILINK.sub(fix_wiki, seg)) if live else seg)
        body2 = "".join(out)

        meta: dict = {}
        meta["title"] = str(fm.get("title") or PurePosixPath(it.rel).stem)
        meta["type"] = "article"
        for k, v in fm.items():
            if k in ("title", "type", "imported_from", "imported_at", "sha256", "source_sha256"):
                continue
            meta[f"claimed_{k}" if k in CLAIM_KEYS else k] = v
        aliases = fm.get("aliases") or []
        if isinstance(aliases, str):
            aliases = [aliases]
        stem = PurePosixPath(it.rel).stem
        if stem not in aliases and stem != new[:-3]:
            aliases = [stem, *aliases]
        if aliases:
            meta["aliases"] = aliases
        meta["imported_from"] = f"obsidian:{vault}/{it.rel}"
        meta["imported_at"] = stamp
        meta["source_sha256"] = _body_sha(body)
        meta["sha256"] = _body_sha(body2)
        text = "---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, default_flow_style=None) \
               + "---\n\n" + body2.strip() + "\n"
        pl.files[new] = text.encode("utf-8")
    for it in sc.items:
        if it.kind == "asset":
            pl.files[pl.assets[it.rel]] = it.data or b""
    return pl


# ── 넣기·되돌리기 ───────────────────────────────────────────────────
def imports_dir(kb: Path) -> Path:
    return kb.joinpath(*IMPORTS)


# ── 화면(server.py)에서 부르는 길 ─────────────────────────────────────
_LOCK = threading.Lock()          # 넣기·되돌리기는 한 번에 하나


def short_summary(s: dict, n: int = 30) -> dict:
    """미리 보기 요약을 화면에 보낼 크기로. 목록은 앞 n개와 전체 수만."""
    out = dict(s)
    for k in ("skipped", "same_as_kb", "slug_in_kb", "broken_links"):
        items = s.get(k) or []
        out[k] = items[:n]
        out[f"{k}_count"] = len(items)
    return out


def plan_upload(data: bytes, filename: str, kb: Path, name: str = "") -> Plan:
    """올려 받은 zip 을 임시 폴더에 두고 plan() 을 부른다. 볼트 이름은 원래 파일 이름에서."""
    stem = slugify(PurePosixPath((filename or "vault.zip").replace("\\", "/")).stem) or "vault"
    if not data[:4] == b"PK\x03\x04":
        raise ImportError_("zip 파일이 아닙니다")
    with tempfile.TemporaryDirectory(prefix="kbimport-") as td:
        p = Path(td) / f"{stem}.zip"
        p.write_bytes(data)
        pl = plan(p, kb, name)
        pl.scan.source = filename or p.name     # 임시 경로는 남기지 않는다(내용은 scan 이 메모리에 읽어 둠)
    return pl


def apply_locked(pl: Plan, kb: Path) -> dict:
    with _LOCK:
        return apply(pl, kb)


def undo_locked(name: str, kb: Path, force: bool = False) -> dict:
    with _LOCK:
        return undo(name, kb, force)


def apply(pl: Plan, kb: Path) -> dict:
    """한 폴더에 쓴다. 먼저 임시 폴더에 다 쓰고 이름만 바꾼다 — 중간에 멈춰도 반쯤 들어간 폴더가 남지 않는다."""
    if pl.scan.rejected:
        raise ImportError_(pl.scan.rejected)
    root = imports_dir(kb)
    dest = root / pl.name
    if dest.exists():
        raise ImportError_(f"이미 같은 이름으로 가져온 폴더가 있습니다: raw/imports/{pl.name} (덮어쓰지 않습니다)")
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / f".{pl.name}.partial"
    if tmp.exists():
        shutil.rmtree(tmp)
    files = []
    for rel, data in sorted(pl.files.items()):
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        files.append({"path": rel, "sha256": hashlib.sha256(data).hexdigest()})
    man = {"format": "jogakbo-import", "version": 1, "adapter": "obsidian", **pl.summary(),
           "imported_at": datetime.now().isoformat(timespec="seconds"), "files": files}
    (tmp / MANIFEST).write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.rename(dest)
    return {"ok": True, "path": f"raw/imports/{pl.name}", "notes": len([f for f in files if f["path"].endswith(".md")]),
            "assets": len([f for f in files if f["path"].startswith("assets/")]), "broken_links": len(pl.broken)}


def list_imports(kb: Path) -> list[dict]:
    out = []
    root = imports_dir(kb)
    for d in sorted(root.iterdir()) if root.is_dir() else []:
        m = d / MANIFEST
        if d.is_dir() and m.is_file():
            j = json.loads(m.read_text(encoding="utf-8"))
            out.append({"name": d.name, "source": j.get("source"), "imported_at": j.get("imported_at"),
                        "notes": j.get("notes"), "assets": j.get("assets")})
    return out


def undo(name: str, kb: Path, force: bool = False) -> dict:
    """가져온 폴더 하나를 지운다. 가져온 뒤 사람이 고친 파일이 있으면 --force 없이는 지우지 않는다."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9\-]*", name or ""):
        raise ImportError_("이름이 올바르지 않습니다")
    root = imports_dir(kb).resolve()
    d = (root / name).resolve()
    if d.parent != root or not (d / MANIFEST).is_file():
        raise ImportError_(f"가져오기 기록이 없는 폴더입니다: raw/imports/{name}")
    man = json.loads((d / MANIFEST).read_text(encoding="utf-8"))
    known = {f["path"]: f["sha256"] for f in man.get("files", [])}
    changed, extra = [], []
    for p in d.rglob("*"):
        if p.is_file() and p.name != MANIFEST:
            rel = p.relative_to(d).as_posix()
            if rel not in known:
                extra.append(rel)
            elif hashlib.sha256(p.read_bytes()).hexdigest() != known[rel]:
                changed.append(rel)
    if (changed or extra) and not force:
        raise ImportError_(f"가져온 뒤 바뀐 파일 {len(changed)}개·새 파일 {len(extra)}개가 있어 지우지 않습니다"
                           f" ({', '.join((changed + extra)[:5])}). 지우려면 --force")
    shutil.rmtree(d)
    return {"ok": True, "removed": f"raw/imports/{name}", "changed": changed, "extra": extra}


# ── 명령줄 ──────────────────────────────────────────────────────────
def _kb() -> Path:
    import knowledge_base as kbm
    return kbm.KB_PATH


def _print_preview(s: dict) -> None:
    if s["rejected"]:
        print(f"거부: {s['rejected']}")
        return
    print(f"이름: raw/imports/{s['name']}  노트 {s['notes']}  그림·첨부 {s['assets']}")
    for key, head in (("skipped", "건너뜀"), ("same_as_kb", "위키에 같은 본문이 있어 넣지 않음"),
                      ("slug_in_kb", "위키에 같은 이름이 있음(둘 다 둠)"), ("broken_links", "끊긴 링크")):
        rows = s[key]
        if rows:
            print(f"\n{head} {len(rows)}건")
            for r in rows[:30]:
                print("  - " + " ← ".join(str(v) for v in r.values()))
            if len(rows) > 30:
                print(f"  … {len(rows) - 30}건 더")


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Obsidian 볼트 가져오기")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("check", "preview", "import"):
        p = sub.add_parser(c)
        p.add_argument("src")
        p.add_argument("--name", default="")
        p.add_argument("--json", action="store_true")
        if c == "import":
            p.add_argument("--yes", action="store_true", help="미리 보기를 확인했다")
    sub.add_parser("list")
    p = sub.add_parser("undo")
    p.add_argument("name")
    p.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    kb = _kb()
    try:
        if a.cmd == "list":
            print(json.dumps(list_imports(kb), ensure_ascii=False, indent=1))
            return 0
        if a.cmd == "undo":
            print(json.dumps(undo(a.name, kb, a.force), ensure_ascii=False))
            return 0
        if a.cmd == "check":
            sc = scan(a.src)
            res = {"rejected": sc.rejected, "notes": sum(i.kind == "note" for i in sc.items),
                   "assets": sum(i.kind == "asset" for i in sc.items),
                   "skipped": [{"path": p, "why": w} for p, w in sc.skipped]}
            print(json.dumps(res, ensure_ascii=False, indent=1))
            return 1 if sc.rejected else 0
        pl = plan(a.src, kb, a.name)
        s = pl.summary()
        if a.json:
            print(json.dumps(s, ensure_ascii=False, indent=1))
        else:
            _print_preview(s)
        if s["rejected"]:
            return 1
        if a.cmd == "import":
            if not a.yes:
                print("\n미리 보기만 했습니다. 넣으려면 --yes")
                return 2
            print(json.dumps(apply(pl, kb), ensure_ascii=False))
        return 0
    except ImportError_ as e:
        print(f"멈춤: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
