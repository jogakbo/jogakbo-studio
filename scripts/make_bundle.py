"""설치판 zip 을 만든다.   python scripts/make_bundle.py [--out 폴더]

git 에 올라간 파일(HEAD)만 담고, 빌드한 화면(virtual-office/dist)을 더한다. 받는 사람은 Node 없이 설치한다.
이 PC 전용이거나 비공개 위키 내용이 든 것은 뺀다(EXCLUDE). 결과: jogakbo-studio-YYYYMMDD-<커밋>.zip,
zip 안의 맨 위 폴더는 jogakbo-studio/ 이다. 받은 사람은 풀고 install.ps1 을 실행한다.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOP = "jogakbo-studio"
# 이 PC 전용(경로·작업 스케줄러·감시견)이거나, 비공개 위키 본문·평가 결과가 든 것
EXCLUDE_PREFIX = ("reports/", "evals/", "preprocessing/", "bridge/extension/", "tests/", ".claude/", ".github/",
                  "scripts/systemd/")   # 옛 명테크 WSL 서비스 단위(이 PC 의 WSL 경로)
EXCLUDE_FILE = {"kb_eval_baseline.json", "experiments.json", "project-log-history.md", "scripts/eval_questions.json",
                "START.bat", "RESTART.bat", "STOP.bat", "STATUS.bat", "AUTOSTART.bat", "REMOTE.bat",
                "CONNECT_AI_BENCHMARK.md",
                "scripts/playground/run-cloud.cmd", "scripts/playground/register-cloud-test.ps1",   # 이 PC 의 경로·예약
                "scripts/cron_dept_eval.cmd", "shared_memory/schedules.py",          # 이 PC 의 예약 작업
                "scripts/install_services.sh"}                       # 위 systemd 단위를 까는 스크립트


def tracked() -> list[str]:
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def keep(p: str) -> bool:
    return not p.startswith(EXCLUDE_PREFIX) and p not in EXCLUDE_FILE


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "dist-bundle"))
    a = ap.parse_args()
    dist = ROOT / "virtual-office" / "dist"
    if not (dist / "index.html").exists():
        print("virtual-office/dist 가 없습니다. 먼저 npm run build", file=sys.stderr)
        return 1
    if subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no"],
                      capture_output=True, text=True).stdout.strip():
        print("주의: 커밋하지 않은 변경이 있습니다. zip 에는 작업 폴더의 파일이 들어갑니다.", file=sys.stderr)
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    z = out / f"{TOP}-{time.strftime('%Y%m%d')}-{head}.zip"
    files = [p for p in tracked() if keep(p) and (ROOT / p).is_file()]
    n = 0
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for p in files:
            zf.write(ROOT / p, f"{TOP}/{p}"); n += 1
        for f in dist.rglob("*"):
            if f.is_file() and not f.name.endswith(".map"):      # 소스 맵은 빼서 작게
                zf.write(f, f"{TOP}/virtual-office/dist/{f.relative_to(dist).as_posix()}"); n += 1
    print(f"{z}  ({n}개 파일, {z.stat().st_size / 1e6:.1f}MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
