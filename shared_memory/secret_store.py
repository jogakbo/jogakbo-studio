"""비밀값 읽기 한 곳 (C5, 12-17) — OS 자격 증명 저장소 먼저, 없으면 스튜디오 .env.

범위는 **스튜디오가 읽는 비밀값만**이다. 보보(hermes-agent)·게이트웨이의 .env 는 여기서 다루지 않는다.

    get(KEY)  →  keyring(Windows 자격 증명 관리자, 서비스 이름 SERVICE) → 스튜디오 .env
    save({K:V}) → 저장소로 옮긴 키는 저장소에만(.env 의 그 줄은 뺀다), 나머지는 .env

keyring 패키지가 없거나 저장소를 못 쓰면 조용히 .env 만 본다 — 예전과 똑같이 돈다.
옮기기는 scripts/move_secrets_to_keyring.py(기본 --dry-run, .env 는 지우지 않는다).

값은 어디에도 찍지 않는다. 이 모듈이 내는 오류·목록에는 **이름만** 있다.
저장소에 옮긴 키 이름은 INDEX(이름만, 값 없음)에 적어 둔다 — keyring 은 목록을 주지 않아서,
.env 에서 줄을 지운 뒤에도 '저장돼 있음' 을 화면이 알 수 있게.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
INDEX = ROOT / "logs" / "secret_store.index.json"
SERVICE = "jogakbo-studio"

_KR = None          # keyring 모듈(없으면 False)


def _keyring():
    """keyring 모듈 또는 None. 설치돼 있지 않으면 설치하지 않는다(설치는 사람 승인)."""
    global _KR
    if _KR is None:
        if os.environ.get("JOGAKBO_SECRET_STORE", "").lower() in ("off", "0", "env"):
            _KR = False
        else:
            try:
                import keyring  # noqa: PLC0415
                _KR = keyring
            except Exception:  # noqa: BLE001
                _KR = False
                if indexed():   # 옮긴 키가 있는데 이 Python 엔 keyring 이 없다 → .env 만 보게 된다(12-18 사고)
                    import sys  # noqa: PLC0415
                    print(f"[secret_store] 경고: 이 Python({sys.executable})에 keyring 이 없어 "
                          f"자격 증명 저장소로 옮긴 키 {len(indexed())}개를 못 읽습니다 — .env 만 봅니다.",
                          file=sys.stderr)
    return _KR or None


def available() -> bool:
    return _keyring() is not None


def _env_value(key: str, env_file: Path | None = None) -> str:
    """'.env' 에서 주석이 아닌 첫 값(빈 값은 건너뜀)."""
    try:
        for line in (env_file or ENV_FILE).read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if s.startswith("#") or not s.startswith(f"{key}="):
                continue
            v = s.split("=", 1)[1].strip().strip('"').strip("'")
            if v:
                return v
    except OSError:
        pass
    return ""


def _kr_get(key: str) -> str:
    kr = _keyring()
    if kr is None:
        return ""
    try:
        return kr.get_password(SERVICE, key) or ""
    except Exception:  # noqa: BLE001 — 저장소 고장이면 .env 로
        return ""


def get(key: str, default: str = "", env_file: Path | None = None) -> str:
    """자격 증명 저장소 → .env. 없으면 default. (환경 변수는 부르는 쪽이 먼저 본다 — 예전 순서 유지)
    env_file: 부르는 쪽이 따로 둔 .env(시험이 임시 폴더로 바꾸는 providers.ROOT 등)."""
    return _kr_get(key) or _env_value(key, env_file) or default


def indexed() -> list[str]:
    try:
        v = json.loads(INDEX.read_text(encoding="utf-8"))
        return [str(x) for x in v] if isinstance(v, list) else []
    except (OSError, ValueError):
        return []


def _index_add(keys: list[str]) -> None:
    names = sorted(set(indexed()) | set(keys))
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    INDEX.write_text(json.dumps(names, ensure_ascii=False), encoding="utf-8")


def names() -> list[str]:
    """값이 있는 키 이름(.env 의 것 + 저장소로 옮긴 것). 값은 돌려주지 않는다."""
    out = set(indexed())
    try:
        for line in ENV_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if "=" in s and not s.startswith("#") and s.split("=", 1)[1].strip().strip('"').strip("'"):
                out.add(s.split("=", 1)[0].strip())
    except OSError:
        pass
    return sorted(out)


def store(key: str, value: str) -> bool:
    """자격 증명 저장소에 넣고 다시 읽어 맞는지 본다. 이름표(INDEX)에 이름만 적는다."""
    kr = _keyring()
    if kr is None or not value:
        return False
    try:
        kr.set_password(SERVICE, key, value)
        ok = kr.get_password(SERVICE, key) == value
    except Exception:  # noqa: BLE001
        return False
    if ok:
        _index_add([key])
    return ok


def sync(given: dict[str, str]) -> list[str]:
    """.env 에 새로 쓴 값들을, 저장소에 이미 있는 키라면 저장소에도 맞춘다. 맞춘 키 이름 목록."""
    done = []
    have = set(indexed())
    for k, v in given.items():
        if k in have or _kr_get(k):
            if store(k, v):
                done.append(k)
    return done


def env_lines_without(text: str, keys) -> list[str]:
    """.env 본문에서 keys 의 줄(주석 아님)을 뺀 줄 목록."""
    keys = set(keys)
    return [ln for ln in text.splitlines()
            if ln.strip().startswith("#") or ln.split("=", 1)[0].strip() not in keys]


def save(given: dict[str, str], env_file: Path | None = None) -> list[str]:
    """새 값 저장 한 곳. 저장소로 옮긴 키는 저장소에만 쓰고 .env 에서는 그 줄을 뺀다
    (.env 에서 지운 비밀값이 토큰 갱신·설정 저장 때 되살아나지 않게). 나머지 키·저장소 실패는 .env.
    저장소에 들어간 키 이름 목록."""
    in_store = sync(given)
    path = env_file or ENV_FILE
    try:
        text = path.read_text(encoding="utf-8") if path.exists() else ""
    except OSError:
        text = ""
    lines = env_lines_without(text, given.keys())
    lines += [f'{k}="{v}"' for k, v in given.items() if k not in in_store]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return in_store


def scan_values() -> list[str]:
    """공개본 새는지 검사(scripts/make_public.py)용 — 저장소로 옮긴 값들. 화면·로그에 내지 않는다."""
    return [v for v in (_kr_get(k) for k in indexed()) if v]
