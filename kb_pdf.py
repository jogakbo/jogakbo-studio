"""PDF 원문 검색 — 위키의 raw/pdfs 원본에서 쪽 번호까지 찾는다.

kb_api 의 search_pdf · read_pdf_page 가 이것을 부른다. 마크다운 전환본(raw/papers)은 표·수식이
깨지거나 쪽 정보가 없어서, 인용할 때 "몇 쪽" 을 댈 수 없었다. 여기서는 PDF 를 쪽 단위로 읽어
캐시해 두고(graph/.pdf_pages.json, 파일 수정 시각이 바뀌면 그 파일만 다시 읽음) 쪽마다 점수를 낸다.

locator 는 "p.N" (1부터). 줄 위치처럼 지어내지 않도록 검사기는 받은 값 그대로인지만 본다.
"""
from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path

import knowledge_base as kb

PDF_DIR = "raw/pdfs"
CACHE = "graph/.pdf_pages.json"
_MEM: dict | None = None


def _pdfs() -> list[Path]:
    d = kb.KB_PATH / PDF_DIR
    return sorted(d.glob("*.pdf")) if d.is_dir() else []


def _index() -> dict:
    """{파일 이름: {identifier, title, slug, path}} — graph/pdf_index.json."""
    try:
        return json.loads((kb.KB_PATH / "graph" / "pdf_index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def pages() -> dict[str, dict]:
    """{파일 이름: {"mtime": float, "pages": [쪽 글, ...]}}. 바뀐 PDF 만 다시 읽는다."""
    global _MEM
    cache_f = kb.KB_PATH / CACHE
    if _MEM is None:
        try:
            _MEM = json.loads(cache_f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _MEM = {}
    changed = False
    names = set()
    for f in _pdfs():
        names.add(f.name)
        mt = f.stat().st_mtime
        if (_MEM.get(f.name) or {}).get("mtime") == mt:
            continue
        try:
            import pymupdf  # PyMuPDF — 필요할 때만
        except ImportError:
            import fitz as pymupdf
        with pymupdf.open(f) as doc:
            _MEM[f.name] = {"mtime": mt, "pages": [p.get_text("text") for p in doc]}
        changed = True
    for gone in set(_MEM) - names:
        _MEM.pop(gone)
        changed = True
    if changed:
        tmp = cache_f.with_suffix(".tmp")
        tmp.write_text(json.dumps(_MEM, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, cache_f)
    return _MEM


def _terms(query: str) -> list[str]:
    ts = {t.lower() for t in kb._tokenize(query) if len(t) >= 2}  # noqa: SLF001
    return sorted(kb._expand(ts))  # noqa: SLF001 — 한국어 질의를 영어 원문에 맞춘다


def _snippet(text: str, pats: list[re.Pattern], width: int = 300) -> str:
    flat = re.sub(r"\s+", " ", text.replace("­", ""))
    low = flat.lower()
    hits = [m.start() for p in pats if (m := p.search(low))]
    at = max(0, min(hits) - width // 3) if hits else 0
    return flat[at:at + width].strip()


_LOW: dict[tuple[str, int], str] = {}


def _low(name: str, i: int, text: str) -> str:
    k = (name, i)
    if k not in _LOW:
        _LOW[k] = re.sub(r"\s+", " ", text.lower().replace("­", ""))
    return _LOW[k]


def _pat(term: str) -> re.Pattern:
    """라틴 글자는 낱말 경계로 센다('lora' 가 'exploration' 에 걸리지 않게). 한글은 그대로."""
    esc = re.escape(term).replace(r"\ ", r"\s+")
    if re.search(r"[a-z0-9]", term):
        return re.compile(rf"(?<![a-z0-9]){esc}(?![a-z0-9])")
    return re.compile(esc)


def search(query: str, limit: int = 5, pdf: str = "") -> list[dict]:
    """쪽 단위 BM25 비슷한 점수. 같은 PDF 에서는 가장 좋은 쪽 두 개까지만."""
    terms = _terms(query)
    if not terms:
        return []
    pats = {t: _pat(t) for t in terms}
    allp = pages()
    docs = [(name, i, _low(name, i, t)) for name, v in allp.items() if not pdf or name == pdf
            for i, t in enumerate(v["pages"])]
    if not docs:
        return []
    n = len(docs)
    avg = sum(len(t) for _, _, t in docs) / n or 1
    tfs = [{t: len(p.findall(low)) for t, p in pats.items()} for _, _, low in docs]
    df = {t: sum(1 for c in tfs if c[t]) for t in terms}
    scored = []
    for (name, i, low), c in zip(docs, tfs):
        s = 0.0
        for t in terms:
            tf = c[t]
            if not tf:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            s += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * len(low) / avg))
        if s > 0:
            scored.append((s, name, i))
    scored.sort(key=lambda x: -x[0])
    idx, per, out = _index(), {}, []
    for s, name, i in scored:
        if per.get(name, 0) >= 2:
            continue
        per[name] = per.get(name, 0) + 1
        meta = idx.get(name) or {}
        out.append({"pdf": f"{PDF_DIR}/{name}", "page": i + 1, "pages": len(allp[name]["pages"]),
                    "score": round(s, 3), "title": meta.get("title") or name,
                    "paper_md": meta.get("path") or "", "arxiv": meta.get("identifier") or "",
                    "snippet": _snippet(allp[name]["pages"][i], list(pats.values()))})
        if len(out) >= limit:
            break
    return out


def page_text(pdf: str, page: int) -> tuple[str, int] | None:
    name = Path(pdf).name
    v = pages().get(name)
    if not v or not 1 <= page <= len(v["pages"]):
        return None
    return v["pages"][page - 1], len(v["pages"])
