"""공개 저장소(jogakbo/jogakbo-studio)에 올릴 사본을 만든다.   python scripts/make_public.py [--out 폴더]

jogakbo/studio 는 비공개로 둔다(옛 히스토리에 비공개 위키 내용이 섞여 있다). 공개본은 지금 코드만,
설치판(make_bundle.py)과 같은 기준으로 이 PC 전용·비공개 평가 자료를 빼고, 시험(tests/)과 릴리스 작업(.github/)은 넣는다.
만든 뒤 비밀값·개인 정보 꼴을 찾아 하나라도 있으면 실패한다. 받는 쪽 폴더의 .git 은 건드리지 않는다(이력은 거기서 쌓는다).
"""
from __future__ import annotations

import argparse
import io
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import make_bundle  # noqa: E402

KEEP_ANYWAY = ("tests/",)
# 공개본에만 있는 파일(릴리스 작업). 원본은 scripts/public/ 아래에 둔다
EXTRA = {"scripts/public/release.yml": ".github/workflows/release.yml",
         "scripts/public/test.yml": ".github/workflows/test.yml",   # 12-08 우분투 시험·Docker
         "scripts/public/install-test.yml": ".github/workflows/install-test.yml"}   # 12-09 빈 Windows 설치 시험

PATTERNS = {
    "API 키": r"((?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{20,}|gsk_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{30,}|xai-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})",
    "FreeLLMAPI 키": r"freellmapi-[A-Za-z0-9]{16,}",
    "텔레그램 봇 토큰": r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b",
    "개인 메일": r"[A-Za-z0-9._%+-]+@(gmail|naver|daum|kakao)\.(com|net)",
    "비밀번호 대입": r"(?i)(password|passwd|api_key|secret)\s*[:=]\s*['\"][^'\"\s]{6,}['\"]",
}
ALLOW = {"jogakbo.dev@gmail.com"}          # 조각보 공용 연락처(공개용)
# 비밀값 검사기(secrets_guard.py)가 스스로를 시험하는 가짜 값. 실제 .env 값과 겹치지 않음을 12-08 대조함
ALLOW_FILES = {"shared_memory/secrets_guard.py"}


def real_values() -> set[str]:
    """이 PC 의 .env 들에 든 실제 값(8자 이상). 공개본에 같은 글자가 있으면 그대로 새는 것이다.
    값을 코드에 적지 않으려고 검사할 때 읽기만 한다."""
    vals = set()
    for p in (ROOT / ".env", ROOT.parent / "secretary" / ".env", ROOT.parent / "freellmapi" / ".env"):
        try:
            for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    v = line.split("=", 1)[1].strip().strip("'\"")
                    if len(v) >= 8 and not v.lower() in ("true", "false") and not v.startswith(("http", "D:", "C:", "/")):
                        vals.add(v)
        except OSError:
            pass
    return vals


def files() -> list[str]:
    out = make_bundle.tracked()
    return [p for p in out if (make_bundle.keep(p) or p.startswith(KEEP_ANYWAY)) and (ROOT / p).is_file()]


def scan(dest: Path) -> list[str]:
    bad = []
    real = real_values()
    for f in dest.rglob("*"):
        if ".git" in f.parts or not f.is_file() or f.suffix in (".png", ".jpg", ".webp", ".ico", ".gif", ".woff2", ".pdf"):
            continue
        if f.relative_to(dest).as_posix() in ALLOW_FILES:
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for v in real:
            if v in text:
                bad.append(f"{f.relative_to(dest)}: 이 PC 의 .env 실제 값과 같은 글자({len(v)}자)")
        for name, pat in PATTERNS.items():
            for m in re.finditer(pat, text):
                if m.group(0) in ALLOW:
                    continue
                bad.append(f"{f.relative_to(dest)}: {name}: {m.group(0)[:12]}…")
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT.parent / "jogakbo-studio"))
    a = ap.parse_args()
    dest = Path(a.out)
    dest.mkdir(parents=True, exist_ok=True)
    for child in dest.iterdir():                      # .git 만 남기고 비운다
        if child.name == ".git":
            continue
        shutil.rmtree(child) if child.is_dir() else child.unlink()
    # 작업 폴더가 아니라 커밋된 HEAD 에서 꺼낸다. 작업 폴더를 복사하면 다른 작업의 커밋 안 한 수정이 섞이고,
    # 새 파일은 빠져 빌드가 깨진다(12-09: 고친 파일은 따라가고 새 departments.ts 는 빠져 tsc 실패).
    tar = subprocess.run(["git", "-C", str(ROOT), "archive", "HEAD"], capture_output=True, check=True).stdout
    want = set(files())
    extra = {src: to for src, to in EXTRA.items()}
    n = 0
    with tarfile.open(fileobj=io.BytesIO(tar)) as tf:
        for m in tf.getmembers():
            if not m.isfile():
                continue
            for to in ([m.name] if m.name in want else []) + ([extra[m.name]] if m.name in extra else []):
                t = dest / to
                t.parent.mkdir(parents=True, exist_ok=True)
                t.write_bytes(tf.extractfile(m).read()); n += 1
    dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain"], capture_output=True, text=True).stdout.strip()
    if dirty:
        print(f"참고: 작업 폴더에 커밋 안 한 변경 {len(dirty.splitlines())}건이 있어 공개본에는 넣지 않았습니다(HEAD 기준).")
    bad = scan(dest)
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    print(f"{dest}  ({n}개 파일, 원본 studio {head})")
    if bad:
        print("공개하면 안 되는 꼴을 찾았습니다:", file=sys.stderr)
        for b in bad[:50]:
            print("  " + b, file=sys.stderr)
        return 1
    print("비밀값·개인 정보 꼴: 없음")
    return 0


if __name__ == "__main__":
    sys.exit(main())
