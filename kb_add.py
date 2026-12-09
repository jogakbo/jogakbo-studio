"""위키에 자료 넣기 — 파일·웹 주소·글을 모델 없이 위키 원문 층(raw/)에 적는다 (2026-12-09).

처음 내려받은 사람은 Hermes 가 없어 보보에게 "이 PDF 위키에 넣어 줘" 를 맡길 수 없었다.
위키를 채우는 일은 판단이 필요 없는 일(읽기·저장)이라 모델에 맡기지 않는다 — 작은 로컬
모델에게 도구 호출을 걸면 첫 경험이 그 성공률에 달린다. 여기서는 코드만 쓴다.

- 글은 knowledge_base.inject() 규약대로 raw/articles/ 에 적는다(검색 범위: INJECTED_DIRS).
- PDF 는 원본을 raw/pdfs/ 에도 둔다. kb_pdf 가 쪽 번호로 인용하는 길이 거기 있다.
- 웹 주소는 서버가 한 번 받는다. 이 PC 안쪽 주소(루프백·사설망·링크로컬)는 받지 않는다 —
  화면에 붙여 넣은 주소 하나로 공유기 관리 화면이나 다른 로컬 서비스를 읽어 위키에 남길 수 있어서다.
  받은 본문은 읽을거리일 뿐이다(보보 시스템 지시가 이미 그렇게 다룬다).
"""
from __future__ import annotations

import html
import ipaddress
import re
import shutil
import socket
import urllib.parse
from pathlib import Path

import knowledge_base as kb

FILE_EXT = {".pdf", ".md", ".txt", ".csv", ".json", ".html", ".htm", ".docx"}
MAX_CHARS = 400_000          # 한 문서 본문 상한. 넘으면 자르고 끝에 적는다
URL_MAX_BYTES = 8 * 1024 * 1024
URL_TIMEOUT = 20
PDF_MAX_PAGES = 300


class AddError(ValueError):
    """사용자에게 그대로 보여 줄 수 있는 실패."""


# ── 본문 뽑기 ─────────────────────────────────────────────────────────
def _clip(text: str) -> str:
    text = re.sub(r"\n{3,}", "\n\n", (text or "").replace("\r\n", "\n")).strip()
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS] + f"\n\n(본문이 길어 {MAX_CHARS:,}자에서 잘랐습니다.)"
    return text


def html_text(raw: str) -> tuple[str, str]:
    """HTML → (제목, 본문 글). 스크립트·스타일·머리·꼬리 장식은 버린다."""
    m = re.search(r"<title[^>]*>(.*?)</title>", raw, re.S | re.I)
    title = html.unescape(re.sub(r"\s+", " ", m.group(1))).strip() if m else ""
    body = re.sub(r"(?is)<(script|style|noscript|svg|nav|footer|header|form)\b.*?</\1>", " ", raw)
    body = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|tr|section|article)>", "\n", body)
    body = re.sub(r"(?i)<li[^>]*>", "- ", body)
    body = re.sub(r"<[^>]+>", " ", body)
    body = html.unescape(body)
    body = "\n".join(re.sub(r"[ \t ]+", " ", ln).strip() for ln in body.splitlines())
    return title, _clip(body)


def pdf_text(data: bytes) -> tuple[str, str]:
    """PDF → (문서 속 제목, 쪽마다 '— p.N —' 을 단 본문)."""
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            title = ((doc.metadata or {}).get("title") or "").strip()
            pages = [f"— p.{i + 1} —\n{p.get_text('text').strip()}"
                     for i, p in enumerate(doc) if i < PDF_MAX_PAGES]
            more = len(doc) - PDF_MAX_PAGES
    except Exception as e:  # noqa: BLE001
        raise AddError(f"PDF 를 읽지 못했습니다: {str(e)[:120]}") from None
    text = "\n\n".join(pages)
    if more > 0:
        text += f"\n\n(뒤의 {more}쪽은 넣지 않았습니다. 원본 PDF 는 raw/pdfs 에 있습니다.)"
    if not re.search(r"\w{2,}", text):
        raise AddError("PDF 에서 글자를 찾지 못했습니다. 스캔본(그림)이면 글자 인식(OCR)을 거친 PDF 를 넣어 주세요.")
    return title, _clip(text)


def docx_text(data: bytes) -> str:
    import io
    import zipfile
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        raise AddError("docx 를 읽지 못했습니다") from None
    xml = re.sub(r"</w:p>", "\n", xml)
    return _clip(html.unescape(re.sub(r"<[^>]+>", "", xml)))


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp949"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


# ── 넣기 ─────────────────────────────────────────────────────────────
def _written(rel: str, title: str, text: str, **extra) -> dict:
    return {"ok": True, "path": rel, "title": title, "chars": len(text), **extra}


def _same(body: str) -> str:
    """같은 본문이 이미 raw/articles 에 있으면 그 경로. inject() 와 같은 sha256 으로 잰다."""
    import hashlib
    sha = hashlib.sha256(((body or "").strip() + "\n").encode("utf-8")).hexdigest()
    d = kb.KB_PATH / "raw" / "articles"
    for f in (d.glob("*.md") if d.is_dir() else []):
        try:
            if f"sha256: {sha}" in f.read_text(encoding="utf-8")[:1200]:
                return str(f.relative_to(kb.KB_PATH)).replace("\\", "/")
        except OSError:
            continue
    return ""


def _inject(title: str, body: str, source_url: str, text: str, **extra) -> dict:
    """같은 것을 두 번 넣으면 새로 만들지 않고 있던 문서를 알려 준다."""
    have = _same(body)
    if have:
        return _written(have, title, text, duplicate=True, **extra)
    return _written(kb.inject(title[:120], body, source_url=source_url), title, text, **extra)


def add_text(title: str, content: str, source_url: str = "") -> dict:
    title = (title or "").strip()
    content = _clip(content)
    if not content:
        raise AddError("넣을 내용이 없습니다")
    if not title:
        first = next((ln.strip("# ").strip() for ln in content.splitlines() if ln.strip()), "")
        title = first[:60] or "메모"
    return _inject(title, content, source_url, content)


def add_file(name: str, data: bytes) -> dict:
    """올린 파일 하나. name 은 사용자가 고른 파일 이름(경로 아님)."""
    name = Path(str(name or "")).name
    ext = Path(name).suffix.lower()
    if ext not in FILE_EXT:
        raise AddError(f"받지 않는 형식입니다: {ext or '(확장자 없음)'}. "
                       f"넣을 수 있는 것: {', '.join(sorted(FILE_EXT))}")
    if not data:
        raise AddError("빈 파일입니다")
    stem = Path(name).stem.strip() or "문서"
    pdf_rel = ""
    if ext == ".pdf":
        doc_title, text = pdf_text(data)
        title = stem if len(doc_title) < 4 else doc_title   # 메타 제목이 'untitled' 류로 비는 PDF 가 많다
        pdf_rel = _keep_pdf(name, data)
    elif ext == ".docx":
        title, text = stem, docx_text(data)
    elif ext in (".html", ".htm"):
        t, text = html_text(_decode(data))
        title = t or stem
    else:
        title, text = stem, _clip(_decode(data))
    if not text:
        raise AddError("파일에서 글을 찾지 못했습니다")
    head = f"원본 PDF: `{pdf_rel}`\n\n" if pdf_rel else ""
    return _inject(title, head + text, f"file:{name}", text, pdf=pdf_rel)


def _keep_pdf(name: str, data: bytes) -> str:
    stem = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", Path(name).stem).replace("..", "_").strip(" ._")[:80] or "doc"
    d = kb.KB_PATH / kb_pdf_dir()
    d.mkdir(parents=True, exist_ok=True)
    dest = d / f"{stem}.pdf"
    i = 2
    while dest.exists():
        if dest.read_bytes() == data:
            break                       # 같은 PDF 를 또 넣었다 — 원본은 하나면 된다
        dest = d / f"{stem}-{i}.pdf"
        i += 1
    else:
        dest.write_bytes(data)
    return f"{kb_pdf_dir()}/{dest.name}"


def kb_pdf_dir() -> str:
    try:
        import kb_pdf
        return kb_pdf.PDF_DIR
    except Exception:  # noqa: BLE001
        return "raw/pdfs"


# ── 웹 주소 ──────────────────────────────────────────────────────────
def _public_host(host: str) -> None:
    """호스트가 가리키는 주소가 모두 바깥(공인) 주소인지. 아니면 AddError."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        raise AddError(f"주소를 찾지 못했습니다: {host}") from None
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%", 1)[0])
        if not ip.is_global or ip.is_multicast:
            raise AddError("이 PC 안쪽이나 사설망 주소는 받지 않습니다. 인터넷에 공개된 주소를 넣어 주세요.")


def check_url(url: str) -> urllib.parse.SplitResult:
    u = urllib.parse.urlsplit((url or "").strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise AddError("http:// 나 https:// 로 시작하는 주소를 넣어 주세요")
    if u.username or u.password:
        raise AddError("주소에 아이디·비밀번호를 넣지 마세요")
    _public_host(u.hostname)
    return u


def fetch(url: str) -> tuple[str, bytes, str]:
    """(최종 주소, 본문 바이트, content-type). 넘겨주기(redirect)도 한 번씩 다시 검사한다."""
    import requests
    for _ in range(5):
        check_url(url)
        try:
            r = requests.get(url, timeout=URL_TIMEOUT, stream=True, allow_redirects=False,
                             headers={"User-Agent": "Mozilla/5.0 (compatible; jogakbo-studio)"})
        except requests.RequestException as e:
            raise AddError(f"페이지를 받지 못했습니다: {type(e).__name__}") from None
        if r.is_redirect or r.is_permanent_redirect:
            url = urllib.parse.urljoin(url, r.headers.get("Location", ""))
            r.close()
            continue
        if r.status_code >= 400:
            raise AddError(f"페이지가 응답하지 않습니다 (HTTP {r.status_code})")
        buf = bytearray()
        for chunk in r.iter_content(64 * 1024):
            buf += chunk
            if len(buf) > URL_MAX_BYTES:
                r.close()
                raise AddError("페이지가 너무 큽니다 (8MB 까지)")
        return url, bytes(buf), (r.headers.get("Content-Type") or "").lower()
    raise AddError("넘겨주기가 너무 많습니다")


def add_url(url: str, title: str = "") -> dict:
    final, data, ctype = fetch(url)
    if "pdf" in ctype or data[:5] == b"%PDF-":
        name = Path(urllib.parse.urlsplit(final).path).name or "web.pdf"
        if not name.lower().endswith(".pdf"):
            name += ".pdf"
        doc_title, text = pdf_text(data)
        title = title or (doc_title if len(doc_title) >= 4 else Path(name).stem)
        pdf_rel = _keep_pdf(name, data)
        return _inject(title, f"원본 PDF: `{pdf_rel}`\n\n{text}", final, text, pdf=pdf_rel, url=final)
    if not ("html" in ctype or "text" in ctype or not ctype):
        raise AddError(f"글이 아닌 페이지입니다 ({ctype.split(';')[0]})")
    page_title, text = html_text(_decode(data)) if ("html" in ctype or b"<html" in data[:2000].lower()) \
        else ("", _clip(_decode(data)))
    if len(text) < 40:
        raise AddError("페이지에서 본문을 거의 찾지 못했습니다. 로그인이 필요하거나 화면을 스크립트로 그리는 페이지일 수 있습니다.")
    title = (title or page_title or urllib.parse.urlsplit(final).hostname or "웹 문서").strip()
    return _inject(title, f"출처: {final}\n\n{text}", final, text, url=final)


# ── 예제 자료 ────────────────────────────────────────────────────────
EXAMPLES_DIR = Path(__file__).resolve().parent / "docs" / "examples"
EXAMPLE_SUBDIR = "articles"


def examples() -> list[Path]:
    return sorted(EXAMPLES_DIR.glob("*.md")) if EXAMPLES_DIR.is_dir() else []


def _example_dest(p: Path) -> Path:
    return kb.KB_PATH / "raw" / EXAMPLE_SUBDIR / f"example-{p.stem}.md"


def examples_state() -> dict:
    have = [p for p in examples() if _example_dest(p).exists()]
    return {"total": len(examples()), "added": len(have)}


def add_examples() -> dict:
    """설치판에 든 예제 문서를 위키에 넣는다. 이미 있으면 건너뛴다. 이름은 example-*.md."""
    kb._require()  # noqa: SLF001
    out = []
    for p in examples():
        dest = _example_dest(p)
        if dest.exists():
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, dest)
        out.append(str(dest.relative_to(kb.KB_PATH)).replace("\\", "/"))
    return {"ok": True, "files": out, **examples_state()}


def remove_examples() -> dict:
    """예제로 넣은 것만 지운다. 사용자가 고쳤어도 지운다 — 이름이 example-* 인 것은 예제다."""
    gone = []
    for p in examples():
        dest = _example_dest(p)
        if dest.exists():
            dest.unlink()
            gone.append(str(dest.relative_to(kb.KB_PATH)).replace("\\", "/"))
    return {"ok": True, "files": gone, **examples_state()}
