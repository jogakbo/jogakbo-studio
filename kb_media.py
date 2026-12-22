#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""영상의 말을 받아써서 위키 raw/transcripts/ 에 둔다 — kb_link 의 선택 기능 (2026-12-11).

knowledge-base/scripts/media_transcript.py 를 스튜디오로 옮긴 것이다. 설치판에도 위키는 있지만
knowledge-base 저장소의 scripts/ 는 없어서, 엔진은 스튜디오에 하나만 둔다.

    python kb_media.py <영상 주소나 ID> [--cpu] [--model medium] [--kb <위키 폴더>]

yt-dlp 와 faster-whisper 는 무거워 설치판의 기본 의존성이 아니다(선택 설치). 없으면 kb_link 가
이 파일을 부르지 않고, 영상은 제목·설명만 읽은 뒤 '받아쓰기 없음' 으로 적는다.

- 음성은 임시 폴더에만 받고 지운다. 위키에 넣지 않는다(저작물이고 크다).
- 받아쓰기는 원문 그대로 둔다. 용어 교정은 references 문서에서 한다.
- GPU 는 GPU 지킴이 heartbeat 가 신선할 때만 쓴다. 지킴이가 없거나 묵었으면 CPU(int8).
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
HEARTBEAT = Path(os.environ.get("GPU_GUARD_HEARTBEAT", str(HERE / "logs" / "gpu_guard.heartbeat")))
HEARTBEAT_MAX_AGE = 180.0
ID_RE = re.compile(r"(?:shorts/|watch\?v=|youtu\.be/|live/|embed/|^)([A-Za-z0-9_-]{11})(?:[?&#/]|$)")
OMIT_NOTE = "(노래만 있고 말로 된 설명이 없다. 가사는 저작물이라 싣지 않는다 — --omit-text.)"


def _configured() -> str:
    """MEDIA_PYTHON 설정값. 환경변수가 먼저, 없으면 스튜디오 .env (서버는 .env 를 환경변수로 풀지 않는다)."""
    if os.environ.get("MEDIA_PYTHON"):
        return os.environ["MEDIA_PYTHON"]
    try:
        for line in (HERE / ".env").read_text(encoding="utf-8", errors="replace").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "MEDIA_PYTHON":
                return v.strip().strip("\"'")
    except OSError:
        pass
    return ""


def media_python() -> str:
    """받아쓰기를 돌릴 파이썬. MEDIA_PYTHON 이 있으면 그것(PC1 처럼 따로 둔 환경)."""
    return _configured() or sys.executable


def available() -> tuple[bool, str]:
    """(받아쓰기를 할 수 있나, 사유). MEDIA_PYTHON 을 따로 줬으면 그쪽에 깔려 있다고 본다."""
    if _configured():
        return True, "MEDIA_PYTHON"
    missing = [m for m in ("yt_dlp", "faster_whisper") if importlib.util.find_spec(m) is None]
    if missing:
        return False, "받아쓰기 도구가 설치되어 있지 않음(" + ", ".join(m.replace("_", "-") for m in missing) + ")"
    return True, "yt-dlp·faster-whisper"


def video_id(s: str) -> str:
    m = ID_RE.search(s.strip())
    if not m:
        raise SystemExit(f"영상 ID 를 찾지 못했습니다: {s}")
    return m.group(1)


def ytdlp(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "yt_dlp", "--js-runtimes", "node", *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def meta(vid: str) -> dict:
    r = ytdlp("--skip-download", "--dump-json", f"https://www.youtube.com/watch?v={vid}")
    if r.returncode:
        raise RuntimeError(f"메타 실패: {r.stderr.strip()[-300:]}")
    d = json.loads(r.stdout)
    return {k: d.get(k) for k in ("id", "title", "channel", "duration", "upload_date", "description")}


def gpu_ok() -> tuple[bool, str]:
    try:
        age = time.time() - HEARTBEAT.stat().st_mtime
    except OSError:
        return False, "GPU 지킴이 heartbeat 없음"
    if age > HEARTBEAT_MAX_AGE:
        return False, f"GPU 지킴이 heartbeat 가 {age:.0f}초 묵음"
    return True, f"GPU 지킴이 heartbeat {age:.0f}초 전"


def _cuda_dlls() -> None:
    """윈도에서 ctranslate2 가 cublas64_12.dll·cudnn 을 찾게 한다(pip 의 nvidia-* 패키지)."""
    import importlib
    for name in ("nvidia.cublas", "nvidia.cudnn"):
        try:
            mod = importlib.import_module(name)
        except ImportError:
            continue
        b = os.path.join(list(mod.__path__)[0], "bin")
        if os.path.isdir(b):
            os.add_dll_directory(b)
            os.environ["PATH"] = b + os.pathsep + os.environ.get("PATH", "")


_MODEL = None


def model(name: str, use_gpu: bool):
    global _MODEL
    if _MODEL is None:
        from faster_whisper import WhisperModel
        if use_gpu:
            _cuda_dlls()
            _MODEL = (WhisperModel(name, device="cuda", compute_type="float16"), f"whisper {name} · cuda")
        else:
            _MODEL = (WhisperModel(name, device="cpu", compute_type="int8"), f"whisper {name} · cpu")
    return _MODEL


def fetch_audio(vid: str, tmp: Path) -> Path:
    r = ytdlp("-f", "bestaudio[ext=m4a]/bestaudio", "-o", str(tmp / "%(id)s.%(ext)s"),
              f"https://www.youtube.com/watch?v={vid}")
    files = list(tmp.glob(f"{vid}.*"))
    if r.returncode or not files:
        raise RuntimeError(f"음성 받기 실패: {r.stderr.strip()[-300:]}")
    return files[0]


def write_raw(kb: Path, m: dict, segs: list[tuple[float, float, str]], lang: str, engine: str,
              omit: bool = False, form: str | None = None) -> Path:
    vid = m["id"]
    if form is None:      # ID 만 받았으면 길이로: 쇼츠는 3분까지다
        form = "shorts" if (m.get("duration") or 0) <= 180 else "watch"
    lines = [OMIT_NOTE] if omit else [f"[{int(a // 60)}:{int(a % 60):02d}] {t}" for a, _b, t in segs]
    body = (f"# {m['title']}\n\n"
            f"> 자동 받아쓰기({engine}) **원문 그대로**. 용어·수치 오류가 있을 수 있다 — "
            f"교정·대조는 references 문서에서 한다.\n\n"
            "## 받아쓰기\n\n" + "\n".join(lines) + "\n\n"
            "## 영상 설명(유튜브)\n\n" + (m.get("description") or "(비어 있음)").strip() + "\n")
    up = m.get("upload_date") or ""
    fm = {
        "source_url": (f"https://youtube.com/shorts/{vid}" if form == "shorts"
                       else f"https://www.youtube.com/watch?v={vid}"),
        "ingested": date.today().isoformat(),
        "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
        "title": m["title"],
        "channel": m.get("channel"),
        "duration_sec": m.get("duration"),
        "uploaded": f"{up[:4]}-{up[4:6]}-{up[6:8]}",
        "transcript_by": engine,
        "language": lang,
    }
    head = "---\n" + "".join(f"{k}: {json.dumps(v, ensure_ascii=False)}\n" for k, v in fm.items()) + "---\n\n"
    out = kb / "raw" / "transcripts"
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"youtube-{vid}.md"
    p.write_text(head + body, encoding="utf-8", newline="\n")
    return p


def _default_kb() -> Path:
    sys.path.insert(0, str(HERE))
    import knowledge_base
    return Path(knowledge_base.KB_PATH)


def main() -> int:
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(description="영상 받아쓰기 → <위키>/raw/transcripts/")
    ap.add_argument("videos", nargs="+", help="영상 ID 또는 주소")
    ap.add_argument("--model", default="medium")
    ap.add_argument("--cpu", action="store_true", help="GPU 를 쓰지 않는다")
    ap.add_argument("--dry-run", action="store_true", help="메타만 찍는다")
    ap.add_argument("--kb", default="", help="위키 폴더(기본: knowledge_base.KB_PATH)")
    ap.add_argument("--omit-text", action="append", default=[], metavar="ID",
                    help="이 영상은 받아쓴 글을 싣지 않는다(노래·가사)")
    a = ap.parse_args()
    kb = Path(a.kb) if a.kb else _default_kb()

    use_gpu, why = (False, "--cpu") if a.cpu else gpu_ok()
    print(f"장치: {'GPU' if use_gpu else 'CPU'} ({why})")
    tmp = Path(tempfile.mkdtemp(prefix="kb_media_"))
    fails = 0
    try:
        for v in a.videos:
            vid = video_id(v)
            try:
                m = meta(vid)
                print(f"\n■ {vid} · {m['title']} · {m.get('channel')} · {m.get('duration')}초")
                if a.dry_run:
                    continue
                audio = fetch_audio(vid, tmp)
                mdl, engine = model(a.model, use_gpu)
                t0 = time.time()
                segs, info = mdl.transcribe(str(audio), vad_filter=True)
                segs = [(s.start, s.end, s.text.strip()) for s in segs]
                form = ("shorts" if "/shorts/" in v else
                        "watch" if ("watch?" in v or "youtu.be/" in v or "/live/" in v) else None)
                p = write_raw(kb, m, segs, info.language, engine, omit=vid in a.omit_text, form=form)
                audio.unlink(missing_ok=True)
                print(f"  받아쓰기 {time.time() - t0:.1f}초 · 언어 {info.language} · 구간 {len(segs)}개 → "
                      f"{p.relative_to(kb).as_posix()}")
            except Exception as e:  # noqa: BLE001
                fails += 1
                print(f"  ✗ {vid}: {e}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)   # 음성은 남기지 않는다
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
