"""할 일 · 등록 서비스 · 승인 큐를 담는 작은 저장소.

셋 다 UI 의 React state 뿐이라 새로고침 한 번에 사라졌다. 브라우저
localStorage 로 옮겨 "적은 것이 남는" 최소한은 맞췄지만, 그래서는 에이전트가
읽을 수 없다. 태스크 보드가 "에이전트가 자동으로 쌓기도 함"이라고 말하려면,
등록한 서비스를 에이전트가 알게 하려면, 결재를 에이전트가 올리려면 서버에
있어야 한다.

DB 를 들일 만한 양이 아니다. 태스크 큐(shared_memory/tasks)와 같은 방식으로
JSON 파일 하나에 담는다. 쓰기는 원자적으로(임시 파일 → 교체) 한다 — 서버와
디스패처가 동시에 건드리기 때문이다.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any

try:                     # 평평하게 부를 때 — server.py 의 `import projects`
    import atomic_file
    import disk_guard
except ImportError:      # 패키지로 부를 때 — `from shared_memory import projects`
    from shared_memory import atomic_file, disk_guard

STORE_DIR = Path(__file__).resolve().parent / "store"
STORE_DIR.mkdir(parents=True, exist_ok=True)

# 컬렉션마다 파일 하나. 이름을 화이트리스트로 두어 경로 이탈을 원천 차단한다.
COLLECTIONS = ("tasks", "services", "approvals", "notes", "notif_state",
               "lessons")

# 읽고-고치고-저장 사이에 다른 스레드가 끼면 늦게 쓴 쪽이 덮는다. 휴지통이
# 노트를 빼는 사이 화면이 체크를 하면 빼낸 노트가 되살아난다.
#
# 스레드 잠금만으로는 모자란다. 디스패처는 **다른 프로세스**라서, 디스패처가
# 결재를 하나 더하는 사이 서버가 승인을 적으면 늦게 쓴 디스패처가 승인을
# "대기" 로 되돌린다 — 그러면 같은 결재가 두 번 승인되고 두 번 실행된다.
# 그래서 파일 잠금을 함께 건다.
class _StoreLock:
    def __init__(self) -> None:
        self._t = threading.RLock()
        self._depth = 0
        self._f = None

    def __enter__(self):
        self._t.acquire()
        try:
            if self._depth == 0:
                self._f = open(STORE_DIR / ".store.lock", "a+b")
                _lock_file(self._f)
            self._depth += 1
        except BaseException:
            if self._f is not None:
                self._f.close()
                self._f = None
            self._t.release()
            raise
        return self

    def __exit__(self, *exc):
        self._depth -= 1
        if self._depth == 0:
            _unlock_file(self._f)
            self._f.close()
            self._f = None
        self._t.release()


def _lock_file(f, wait: float = 15.0) -> None:
    end = time.time() + wait
    while True:
        try:
            f.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError:
            if time.time() > end:
                raise TimeoutError("저장소 잠금을 얻지 못했습니다") from None
            time.sleep(0.02)


def _unlock_file(f) -> None:
    f.seek(0)
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_UN)


_LOCK = _StoreLock()


def _path(collection: str) -> Path:
    if collection not in COLLECTIONS:
        raise ValueError(f"알 수 없는 컬렉션: {collection}")
    return STORE_DIR / f"{collection}.json"


def load(collection: str) -> list[dict]:
    try:
        data = json.loads(_path(collection).read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except FileNotFoundError:
        return []
    except Exception:
        # 파일이 깨졌으면 빈 목록으로 시작한다. 여기서 예외를 올리면 화면 전체가
        # 죽는데, 잃는 것은 메모 몇 줄이다.
        return []


def _save(collection: str, rows: list[dict]) -> None:
    target = _path(collection)
    # 같은 디렉터리에 임시 파일을 만들어 교체해야 os.replace 가 원자적이다.
    fd, tmp = tempfile.mkstemp(dir=str(STORE_DIR), suffix=".tmp")
    try:
        with disk_guard.writing(target):
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(rows, f, ensure_ascii=False, indent=2)
            atomic_file.replace(tmp, target)
    except Exception:
        Path(tmp).unlink(missing_ok=True)
        raise


def add(collection: str, item: dict) -> dict:
    """id 와 created_at 을 붙여 추가하고, 만들어진 항목을 돌려준다."""
    row = dict(item)
    row.setdefault("id", uuid.uuid4().hex[:12])
    row.setdefault("created_at", time.time())
    with _LOCK:
        rows = load(collection)
        rows.append(row)
        _save(collection, rows)
    return row


def update(collection: str, item_id: str, patch: dict) -> dict | None:
    with _LOCK:
        rows = load(collection)
        for row in rows:
            if row.get("id") == item_id:
                row.update(patch)
                row["updated_at"] = time.time()
                _save(collection, rows)
                return row
        return None


def decide(item_id: str, status: str, by: str = "ui") -> tuple[dict | None, bool]:
    """결재를 **한 번만** 결정한다. (행, 이번 호출이 결정했는가).

    승인이 곧 실행이다. 확인과 기록을 한 잠금 안에서 해야 같은 승인이 동시에
    두 번 와도(두 번 누르기·재전송·두 기기) 한쪽만 이긴다.
    """
    if status not in ("approved", "rejected"):
        raise ValueError(f"결정할 수 없는 상태: {status}")
    with _LOCK:
        rows = load("approvals")
        for row in rows:
            if row.get("id") != item_id:
                continue
            if (row.get("status") or "pending") != "pending":
                return row, False
            now = time.time()
            row.update({"status": status, "decided_by": by,
                        "decided_at": now, "updated_at": now})
            _save("approvals", rows)
            return row, True
    return None, False


def remove(collection: str, item_id: str) -> bool:
    with _LOCK:
        rows = load(collection)
        kept = [r for r in rows if r.get("id") != item_id]
        if len(kept) == len(rows):
            return False
        _save(collection, kept)
        return True


# ── 에이전트가 쓰는 입구 ────────────────────────────────────────────────

def add_task(text: str, source: str = "agent", department: str = "") -> dict:
    """에이전트가 할 일을 쌓는다. 화면의 태스크 보드에 그대로 뜬다."""
    return add("tasks", {"text": text, "done": False,
                         "source": source, "department": department})


def request_approval(label: str, department: str = "", detail: str = "") -> dict:
    """결재를 올린다. 사람이 승인/거절할 때까지 pending 으로 남는다."""
    return add("approvals", {"label": label, "department": department,
                             "detail": detail, "status": "pending"})


def services_brief(limit: int = 8, budget: int = 800) -> str:
    """등록된 서비스를 프롬프트에 넣을 한 덩어리로 만든다. 없으면 빈 문자열."""
    rows = load("services")[:limit]
    if not rows:
        return ""
    lines = []
    for r in rows:
        bits = [str(r.get("name") or "").strip()]
        for key, label in (("url", ""), ("github", "github: "), ("desc", "")):
            v = str(r.get(key) or "").strip()
            if v:
                bits.append(f"{label}{v}")
        line = " · ".join(b for b in bits if b)
        if line:
            lines.append(f"- {line}")
    if not lines:
        return ""
    block = "\n".join(lines)
    if len(block) > budget:
        block = block[:budget].rsplit("\n", 1)[0] + "\n- …"
    return "우리가 운영 중인 서비스:\n" + block


def as_dict() -> dict[str, Any]:
    return {c: load(c) for c in COLLECTIONS}
