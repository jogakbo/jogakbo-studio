"""스튜디오 .env 의 비밀값을 OS 자격 증명 저장소(Windows 자격 증명 관리자)로 옮긴다 (C5, 12-17).

    python scripts/move_secrets_to_keyring.py            # 기본: --dry-run — 옮길 키 이름만 보인다
    python scripts/move_secrets_to_keyring.py --apply    # 실제로 옮긴다(.env 는 그대로 둔다)

- 범위: 스튜디오 .env 만. 보보(secretary)·게이트웨이 .env 는 건드리지 않는다.
- 값은 어디에도 찍지 않는다. 출력은 키 이름·건수·성공/실패뿐이다.
- 옮긴 뒤에도 .env 의 줄은 지우지 않는다. 지울지는 사람이 정한다.
  (지우지 않아도 읽기는 저장소가 먼저라 저장소 값이 쓰인다. 화면에서 키를 새로 저장하면 둘 다 고친다.)
- keyring 패키지가 없으면 설치하지 않고 멈춘다 — 설치는 사람 승인.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shared_memory"))
import secret_store  # noqa: E402

# 비밀값으로 볼 이름. 설정값(MT_*, 주소, 켜기 스위치)은 옮기지 않는다.
SECRET_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|WEBHOOK|CREDENTIAL)", re.I)


def candidates(env_file: Path | None = None) -> list[str]:
    out = []
    try:
        text = (env_file or secret_store.ENV_FILE).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        k = k.strip()
        if SECRET_NAME.search(k) and v.strip().strip('"').strip("'") and k not in out:
            out.append(k)
    return out


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="실제로 옮긴다(기본은 이름만 보이는 --dry-run)")
    ap.add_argument("--dry-run", action="store_true", help="기본값. 옮길 키 이름만")
    a = ap.parse_args(argv)
    names = candidates()
    print(f"스튜디오 .env: {secret_store.ENV_FILE}")
    print(f"옮길 비밀값 {len(names)}개: " + (", ".join(names) if names else "없음"))
    print("자격 증명 저장소(keyring): " + ("쓸 수 있음" if secret_store.available()
                                         else "없음 — keyring 패키지가 설치돼 있지 않습니다(설치는 승인 필요)"))
    if not a.apply:
        print("--dry-run: 아무것도 바꾸지 않았습니다. 옮기려면 --apply")
        return 0
    if not secret_store.available():
        print("멈춤: keyring 이 없어 옮길 수 없습니다")
        return 2
    ok, bad = [], []
    for k in names:
        (ok if secret_store.store(k, secret_store._env_value(k)) else bad).append(k)  # noqa: SLF001
    print(f"옮김 {len(ok)}개" + (f": {', '.join(ok)}" if ok else ""))
    if bad:
        print(f"실패 {len(bad)}개: {', '.join(bad)}")
    print(".env 는 그대로 두었습니다(지울지는 따로 정합니다).")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
