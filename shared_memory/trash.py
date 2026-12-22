"""휴지통 — 대시보드에서 지운 것은 여기로 온다. 영구 삭제는 보보만 한다.

## 왜 이렇게 나눴나

사장님 요구 두 가지가 서로 당긴다.

  · "삭제된 컨텐츠는 조각보 서버에도 기록이 남지 않아야 한다"
  · "대시보드에서 지우면 휴지통으로 가고, 보보가 디스코드로 알린다.
     본인이 한 게 아니면 알아챌 수 있어야 한다"

대시보드는 터널로 밖에서도 열린다. 접속 키가 새면 남이 지울 수 있다.
그 자리에서 바로 지워지면 사장님은 **무엇이 사라졌는지도 모른 채** 잃는다.
그래서 대시보드의 삭제는 되돌릴 수 있는 이동이고, 되돌릴 수 없는 일
(영구 삭제)은 사장님 본인 메신저 계정으로만 닿는 보보를 거친다.
열쇠가 하나 새도 다른 하나가 막는다.

## 영구 삭제는 정말로 지운다

프로젝트 하나가 남기는 흔적을 실측으로 전부 찾았다.

  | 어디                                     | 무엇                 |
  |------------------------------------------|----------------------|
  | store/projects.json                      | 기록 본체            |
  | store/approvals.json (+ *.bak*)          | 그 프로젝트의 결재   |
  | store/lessons.json                       | 거기서 뽑은 교훈     |
  | shared_memory/evt-*.json                 | 활동 이벤트          |
  | store/archive/<pid>/                     | 프롬프트 전문 보관   |
  | workspace/projects/<pid>/                | 저장된 산출물 파일   |
  | 위키 raw/projects/*.md (+ 임베딩 캐시)   | 완료 시 쌓인 경험    |

휴지통 기록 자신도 지운다 — "무엇을 지웠다" 는 묘비를 남기지 않는다.
그 기록은 보보가 보낸 디스코드 메시지가 대신한다(사장님 쪽에 남는다).

**위키는 git 저장소다.** 이미 커밋된 내용은 히스토리에 남는다. 작업 사본은
지우고, 그 사실을 영구 삭제 결과에 적는다. 히스토리까지 고쳐 쓰는 일은
되돌릴 수 없고 원격 저장소에도 영향을 주므로 여기서 하지 않는다.
"""
from __future__ import annotations

import hmac
import json
import os
import secrets
import shutil
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _p in (str(HERE), str(ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import projects                     # noqa: E402
import task_queue                   # noqa: E402
import workspace_store as ws        # noqa: E402
import atomic_file                  # noqa: E402
import disk_guard                   # noqa: E402

STORE_DIR = ws.STORE_DIR
FILE = STORE_DIR / "trash.json"
# 프로젝트와 함께 옮긴 이벤트 파일이 놓이는 곳. trash/<휴지통 id>/events/
DIR = STORE_DIR / "trash"
TOKEN_FILE = STORE_DIR / ".purge_token"
EVENTS_DIR = HERE                   # message_broker 가 evt-*.json 을 여기 쓴다
WORKSPACE = ROOT / "workspace"

# 노트 = 사장님이 쓴 것(notes) + 에이전트가 올린 것(tasks).
COLL = {"note": "notes", "task": "tasks"}
# agent_task 는 부서에 내린 지시(task_queue 의 파일 큐)다. 위의 `task`
# (= 사장님 할 일 목록)와 다른 것이라 이름을 따로 둔다.
KIND_KO = {"project": "프로젝트", "note": "노트", "task": "에이전트 노트",
           "agent_task": "태스크", "assistant_session": "보보 대화", "agent": "에이전트",
           "department": "부서"}

# 에이전트(departments/<부서>/agents/*.json). 전에는 팀에서 빼면 파일을 바로
# 지웠다 — 오래 다듬은 페르소나·지침이 ✕ 한 번에 사라졌다(12-09).
DEPARTMENTS = ROOT / "departments"
# 부서(12-09)는 폴더째 옮긴다: trash/<휴지통 id>/dept/<부서 id>/ — 딸린 에이전트도 같이.

# 보보 대화(assistant_session)는 조각보가 아니라 보보(state.db)에 산다.
# 휴지통으로 옮길 때는 **지우지 않고 가린다** — 목록에서 빠지고, 되살리면
# 그대로 돌아온다. 실제 삭제는 영구 삭제(보보 + 디스코드 확인 코드) 때만
# 이 훅으로 한다. 훅은 server.py 가 보보 중계 함수로 채운다(이 모듈은
# 보보 주소·키를 모른다). 비어 있으면 영구 삭제가 실패로 남는다.
assistant_delete = None   # callable(sid) -> bool


def hidden_sessions() -> set[str]:
    """휴지통에 있는 보보 대화 id — 대화 목록에서 가린다."""
    return {e["ref"] for e in load() if e.get("kind") == "assistant_session"}

_LOCK = threading.RLock()


# ── 저장 ────────────────────────────────────────────────────────────────
def load() -> list[dict]:
    try:
        data = json.loads(FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except FileNotFoundError:
        return []
    # 깨진 휴지통을 빈 것으로 보면 안 된다 — 다음 저장이 덮어써서 되살릴
    # 길이 사라진다. 다른 저장소와 달리 여기서는 예외를 그대로 올린다.


def _save(rows: list[dict]) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(STORE_DIR), suffix=".tmp")
    try:
        with disk_guard.writing(FILE):
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(rows, f, ensure_ascii=False, indent=2)
            atomic_file.replace(tmp, FILE)
    except Exception:
        Path(tmp).unlink(missing_ok=True)
        raise


def _summary(e: dict) -> dict:
    """화면·스크립트에 내보내는 모양. 본문(payload)은 빼고 건수만."""
    pl = e.get("payload") or {}
    return {
        "id": e["id"], "kind": e["kind"], "kind_ko": KIND_KO.get(e["kind"], e["kind"]),
        "ref": e.get("ref"), "title": e.get("title", ""),
        "deleted_at": e.get("deleted_at"), "origin": e.get("origin", ""),
        "linked": {"approvals": len(pl.get("approvals") or []),
                   "agents": len(pl.get("agents") or []),
                   "lessons": len(pl.get("lessons") or []),
                   "events": len(e.get("event_files") or [])},
    }


def listing() -> list[dict]:
    rows = sorted(load(), key=lambda e: e.get("deleted_at") or 0, reverse=True)
    return [_summary(e) for e in rows]


# ── 프로젝트에 딸린 것 찾기 ─────────────────────────────────────────────
def _mentions(row: dict, needle: str) -> bool:
    # 프로젝트 id 는 무작위 8자리라 다른 것과 우연히 겹치지 않는다. 필드
    # 이름을 하나하나 맞추는 것(project_id · file_path · label)보다 통째로
    # 찾는 쪽이 새 필드가 생겨도 놓치지 않는다.
    return needle in json.dumps(row, ensure_ascii=False)


def _pull_linked(collection: str, pid: str) -> list[dict]:
    rows = [r for r in ws.load(collection) if _mentions(r, pid)]
    for r in rows:
        ws.remove(collection, r.get("id", ""))
    return rows


def _event_files(pid: str) -> list[Path]:
    out = []
    for f in EVENTS_DIR.glob("evt-*.json"):
        try:
            if pid in f.read_text(encoding="utf-8", errors="replace"):
                out.append(f)
        except OSError:
            continue
    return out


def _clean_title(s: str) -> str:
    return " ".join(str(s or "").split())[:80] or "(제목 없음)"


# ── 휴지통으로 ──────────────────────────────────────────────────────────
def move(items: list[dict], origin: str) -> tuple[list[dict], list[str]]:
    """[{kind, id}] 를 휴지통으로 옮긴다. (옮긴 것 요약, 못 찾은 것)."""
    moved: list[dict] = []
    missing: list[str] = []
    with _LOCK:
        rows = load()
        for it in items:
            kind, ref = str(it.get("kind") or ""), str(it.get("id") or "")
            if not ref or kind not in ("project", "agent_task", "assistant_session", "agent", "department", *COLL):
                missing.append(f"{kind}:{ref}")
                continue
            tid = "trs-" + uuid.uuid4().hex[:10]
            entry = {"id": tid, "kind": kind, "ref": ref,
                     "deleted_at": time.time(), "origin": origin}
            if kind == "project":
                rec = projects.get(ref)
                if not rec or not projects.remove(ref):
                    missing.append(f"{kind}:{ref}")
                    continue
                entry["title"] = _clean_title(rec.get("title") or rec.get("idea"))
                entry["payload"] = {
                    "record": rec,
                    # 결재를 남겨 두면 지운 프로젝트의 파일 저장을 승인할 수
                    # 있게 된다. 교훈은 다음 계획을 바꾼다. 같이 옮긴다.
                    "approvals": _pull_linked("approvals", ref),
                    "lessons": _pull_linked("lessons", ref),
                }
                dest = DIR / tid / "events"
                names = []
                for f in _event_files(ref):
                    dest.mkdir(parents=True, exist_ok=True)
                    try:
                        shutil.move(str(f), str(dest / f.name))
                        names.append(f.name)
                    except OSError:
                        pass
                entry["event_files"] = names
            elif kind == "assistant_session":
                if ref in hidden_sessions():
                    missing.append(f"{kind}:{ref}")
                    continue
                entry["title"] = _clean_title(it.get("title") or it.get("preview") or ref)
                entry["payload"] = {"record": {"id": ref, "title": it.get("title") or "",
                                               "preview": str(it.get("preview") or "")[:200]}}
            elif kind == "agent_task":
                rec = task_queue.get_task(ref)
                if not rec or not task_queue.delete_task(ref):
                    missing.append(f"{kind}:{ref}")
                    continue
                entry["title"] = _clean_title(rec.get("instruction"))
                entry["payload"] = {"record": rec}
            elif kind == "agent":
                # 경로는 부르는 쪽(server)이 찾아 준다. departments 밖은 받지 않는다.
                try:
                    f = Path(str(it.get("path") or "")).resolve()
                    f.relative_to(DEPARTMENTS.resolve())
                    raw = f.read_text(encoding="utf-8-sig")
                    rec = json.loads(raw)
                except (OSError, ValueError):
                    missing.append(f"{kind}:{ref}")
                    continue
                f.unlink()
                entry["title"] = _clean_title(rec.get("character_name") or ref)
                entry["payload"] = {"record": rec, "raw": raw,
                                    "path": str(f.relative_to(ROOT)).replace("\\", "/")}
            elif kind == "department":
                import departments
                why = departments.can_remove(ref)
                if why:
                    missing.append(f"{kind}:{ref}")
                    continue
                info = departments.get(ref) or {}
                src = departments.DIR / ref
                dest = DIR / tid / "dept" / ref
                dest.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.move(str(src), str(dest))
                except OSError:
                    shutil.rmtree(DIR / tid, ignore_errors=True)
                    missing.append(f"{kind}:{ref}")
                    continue
                agents = sorted(f.stem for f in (dest / "agents").glob("*.json"))
                entry["title"] = _clean_title(info.get("name") or ref)
                entry["payload"] = {"record": info, "agents": agents}
            else:
                coll = COLL[kind]
                rec = next((r for r in ws.load(coll) if r.get("id") == ref), None)
                if not rec or not ws.remove(coll, ref):
                    missing.append(f"{kind}:{ref}")
                    continue
                entry["title"] = _clean_title(rec.get("title") or rec.get("text"))
                entry["payload"] = {"record": rec}
            rows.append(entry)
            moved.append(_summary(entry))
        if moved:
            _save(rows)
    if moved:
        _queue_notice("trash", moved, origin)
        try:
            import usage_log
            for k in sorted({m.get("kind") for m in moved}):
                usage_log.record({"type": "trash", "target": k,
                                  "meta": {"n": sum(1 for m in moved if m.get("kind") == k)}}, origin)
        except Exception:  # noqa: BLE001
            pass
    return moved, missing


# ── 되살리기 ────────────────────────────────────────────────────────────
_LIVE = ("running", "planning", "intake")


def restore(ids: list[str] | None) -> tuple[list[dict], list[str]]:
    """휴지통 id 들을 제자리로. None 이면 전부. (되살린 것, 실패 사유)."""
    done: list[dict] = []
    fails: list[str] = []
    with _LOCK:
        rows = load()
        want = set(ids) if ids is not None else {e["id"] for e in rows}
        keep: list[dict] = []
        for e in rows:
            if e["id"] not in want:
                keep.append(e)
                continue
            pl = e.get("payload") or {}
            rec = dict(pl.get("record") or {})
            if e["kind"] == "project":
                # 돌던 프로젝트를 그대로 넣으면 실행기가 곧바로 이어 돌린다.
                # 되살리는 것과 다시 시키는 것은 다른 결정이다 — 멈춰 둔다.
                if rec.get("status") in _LIVE:
                    rec["status"] = "paused"
                    rec["pause_reason"] = ("휴지통에서 되살렸습니다. 이어 가려면 "
                                           "'그대로 이어서' 를 누르세요.")
                if not projects.insert(rec):
                    fails.append(f"{e['id']}: 같은 id 의 프로젝트가 이미 있습니다")
                    keep.append(e)
                    continue
                for coll in ("approvals", "lessons"):
                    have = {r.get("id") for r in ws.load(coll)}
                    for r in pl.get(coll) or []:
                        if r.get("id") not in have:
                            ws.add(coll, r)
                src = DIR / e["id"] / "events"
                for name in e.get("event_files") or []:
                    try:
                        shutil.move(str(src / name), str(EVENTS_DIR / name))
                    except OSError:
                        pass
                shutil.rmtree(DIR / e["id"], ignore_errors=True)
            elif e["kind"] == "assistant_session":
                pass                  # 가렸던 것뿐 — 휴지통 항목만 빼면 목록에 다시 선다
            elif e["kind"] == "agent_task":
                if not task_queue.insert(rec):
                    fails.append(f"{e['id']}: 같은 id 의 태스크가 이미 있습니다")
                    keep.append(e)
                    continue
            elif e["kind"] == "agent":
                f = ROOT / str(pl.get("path") or "")
                if not pl.get("path") or f.exists():
                    fails.append(f"{e['id']}: 그 자리에 이미 파일이 있습니다")
                    keep.append(e)
                    continue
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(pl.get("raw") or json.dumps(rec, ensure_ascii=False, indent=2),
                             encoding="utf-8")
            elif e["kind"] == "department":
                import departments
                src = DIR / e["id"] / "dept" / str(e.get("ref") or "")
                dest = departments.DIR / str(e.get("ref") or "")
                if not e.get("ref") or dest.exists():
                    fails.append(f"{e['id']}: 같은 id 의 부서 폴더가 이미 있습니다")
                    keep.append(e)
                    continue
                if not src.is_dir():
                    fails.append(f"{e['id']}: 휴지통에 부서 폴더가 없습니다")
                    keep.append(e)
                    continue
                # 되살릴 때도 부서 수 한도를 지킨다(12-10). 만들기만 막으면 「없애기 → 새로 만들기
                # → 되살리기」로 한도를 넘었다. 휴지통 항목은 그대로 둔다 — 부서 하나를 줄이면 되살릴 수 있다.
                if sum(1 for d in departments.listing() if not d["system"]) >= departments.MAX_DEPTS:
                    fails.append(f"{e.get('title') or e['id']}: 부서는 오케스트레이션부 말고 "
                                 f"{departments.MAX_DEPTS}개까지 둘 수 있습니다. 부서 하나를 정리한 뒤 되살리세요")
                    keep.append(e)
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dest))
                shutil.rmtree(DIR / e["id"], ignore_errors=True)
            else:
                coll = COLL[e["kind"]]
                if any(r.get("id") == rec.get("id") for r in ws.load(coll)):
                    fails.append(f"{e['id']}: 이미 제자리에 있습니다")
                    continue          # 이미 있으면 휴지통 쪽 사본은 버린다
                ws.add(coll, rec)
            done.append(_summary(e))
        if len(keep) != len(rows):
            _save(keep)
    return done, fails


# ── 영구 삭제 ───────────────────────────────────────────────────────────
def purge_token() -> str:
    """영구 삭제 열쇠. 이 PC 의 파일에만 있다 — 대시보드(브라우저)는 못 읽는다."""
    try:
        t = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if len(t) >= 32:
            return t
    except OSError:
        pass
    t = secrets.token_urlsafe(32)
    TOKEN_FILE.write_text(t, encoding="utf-8")
    return t


def token_ok(given: str) -> bool:
    return bool(given) and hmac.compare_digest(given.strip(), purge_token())


def _scrub_backups(needle: str) -> int:
    """store 의 *.bak* JSON 목록에서 이 id 가 든 행을 뺀다."""
    n = 0
    for f in STORE_DIR.glob("*.bak*"):
        try:
            rows = json.loads(f.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(rows, list):
            continue
        kept = [r for r in rows if not (isinstance(r, dict) and _mentions(r, needle))]
        if len(kept) != len(rows):
            f.write_text(json.dumps(kept, ensure_ascii=False, indent=2), encoding="utf-8")
            n += len(rows) - len(kept)
    return n


def _kb_path() -> Path | None:
    try:
        import knowledge_base as _kb       # ROOT/knowledge_base.py
        p = Path(_kb.KB_PATH)
        return p if p.is_dir() else None
    except Exception:  # noqa: BLE001
        return None


def _scrub_wiki(pid: str) -> list[str]:
    """완료 때 위키 raw/projects 에 쌓인 경험 파일과 그 임베딩을 지운다."""
    kb = _kb_path()
    if kb is None:
        return []
    folder = kb / "raw" / "projects"
    mark = f"myung-tech://project/{pid}"
    gone: list[str] = []
    for f in folder.glob("*.md") if folder.is_dir() else []:
        try:
            head = f.read_text(encoding="utf-8", errors="replace")[:1200]
        except OSError:
            continue
        # 산출물은 `.../<pid>/d1` 처럼 뒤가 붙는다. 다른 id 의 접두어와
        # 겹치지 않도록 바로 뒤 글자까지 본다.
        if mark + "\n" in head or mark + "/" in head:
            try:
                f.unlink()
                gone.append(f.stem)
            except OSError:
                pass
    if gone:
        cache = kb / ".embed_cache.json"
        try:
            d = json.loads(cache.read_text(encoding="utf-8"))
            docs = d.get("docs") or {}
            for stem in gone:
                docs.pop(stem, None)
            cache.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    return gone


def _purge_one(e: dict) -> dict:
    rep: dict = {"id": e["id"], "kind_ko": KIND_KO.get(e["kind"], e["kind"]),
                 "title": e.get("title", "")}
    ref = e.get("ref") or ""
    pl = e.get("payload") or {}
    if e["kind"] == "project" and ref:
        # 휴지통에 들어온 뒤에 실행기가 늦게 남긴 것까지 다시 훑는다.
        projects.remove(ref)
        rep["approvals"] = len(_pull_linked("approvals", ref)) + len(pl.get("approvals") or [])
        rep["lessons"] = len(_pull_linked("lessons", ref)) + len(pl.get("lessons") or [])
        late = _event_files(ref)
        for f in late:
            f.unlink(missing_ok=True)
        rep["events"] = len(e.get("event_files") or []) + len(late)
        rep["folders"] = []
        for d in (STORE_DIR / "archive" / ref, WORKSPACE / "projects" / ref):
            if d.is_dir():
                shutil.rmtree(d, ignore_errors=True)
                rep["folders"].append(str(d.relative_to(ROOT)).replace("\\", "/"))
        rep["backup_rows"] = _scrub_backups(ref)
        rep["wiki"] = _scrub_wiki(ref)
    elif e["kind"] == "assistant_session" and ref:
        ok = False
        try:
            ok = bool(assistant_delete and assistant_delete(ref))
        except Exception:  # noqa: BLE001
            ok = False
        if not ok:
            rep["failed"] = "보보에서 지우지 못했습니다 — 휴지통에 그대로 둡니다"
            return rep
    elif ref:
        rep["backup_rows"] = _scrub_backups(ref)
    if ref:
        try:                              # 사용 기록에도 그 id 를 남기지 않는다
            import usage_log
            rep["usage_rows"] = usage_log.scrub(ref)
        except Exception:  # noqa: BLE001
            pass
    shutil.rmtree(DIR / e["id"], ignore_errors=True)
    return rep


def purge(ids: list[str], origin: str = "보보") -> list[dict]:
    """휴지통 id 들을 영구 삭제. 되돌릴 수 없다. 확인 코드는 confirm() 이 본다."""
    with _LOCK:
        rows = load()
        want = set(ids)
        gone = [e for e in rows if e["id"] in want]
        if not gone:
            return []
        reps = [_purge_one(e) for e in gone]
        failed = {r["id"] for r in reps if r.get("failed")}   # 못 지운 것은 휴지통에 남긴다
        _save([e for e in rows if e["id"] not in want or e["id"] in failed])
    done = [r for r in reps if not r.get("failed")]
    if done:
        _queue_notice("purge", done, origin)
    return reps


# ── 영구 삭제 확인 코드 ─────────────────────────────────────────────────
# 열쇠 파일만으로는 부족하다. 보보는 **조각보 웹 대화창**으로도 말을 듣는데,
# 그 창은 대시보드 접속 키로 열린다. 키가 새면 남이 웹 창에서 "휴지통 비워줘"
# 를 시킬 수 있다 — 대시보드 삭제를 휴지통으로 막아 둔 의미가 사라진다.
#
# 그래서 코드를 **디스코드 DM(사장님 계정)으로만** 보낸다. 스크립트 출력에도,
# 서버 응답에도 코드는 없다. 사장님이 DM 을 보고 보보에게 코드를 말해야
# 지워진다. 웹 창에 들어온 남은 그 DM 을 볼 수 없다.
CODE_TTL = 600
CODE_TRIES = 5
_challenge: dict | None = None
_clock = threading.Lock()


def challenge(ids: list[str] | None) -> tuple[list[dict], bool]:
    """대상을 정하고 확인 코드를 DM 으로 보낸다. (대상 요약, 보냈나)."""
    global _challenge
    rows = load()
    want = set(ids) if ids is not None else {e["id"] for e in rows}
    targets = [e for e in rows if e["id"] in want]
    if not targets:
        return [], False
    code = f"{secrets.randbelow(1_000_000):06d}"
    with _clock:
        # 「전부」 도 **지금 이 목록**으로 못 박는다. 코드를 받는 사이 새로
        # 들어온 것까지 지워지면 사장님이 본 목록과 지운 목록이 달라진다.
        _challenge = {"code": code, "ids": sorted(e["id"] for e in targets),
                      "until": time.time() + CODE_TTL, "tries": 0}
    lines = [f"· {KIND_KO.get(e['kind'], e['kind'])} 「{e.get('title', '')}」"
             for e in targets[:15]]
    if len(targets) > 15:
        lines.append(f"· …외 {len(targets) - 15}건")
    text = "\n".join([
        f"🔐 영구 삭제 확인 코드: **{code}**  ({CODE_TTL // 60}분 유효)",
        f"대상 {len(targets)}건 — 되돌릴 수 없습니다",
        *lines,
        "",
        "직접 요청하신 게 맞으면 보보에게 이 코드를 말씀해 주세요.",
        "요청하신 적이 없다면 무시하세요 — 코드 없이는 지워지지 않습니다.",
    ])
    try:
        import notify
        sent = bool(notify.send(text))
    except Exception:  # noqa: BLE001
        sent = False
    if not sent:
        with _clock:
            _challenge = None       # 못 보낸 코드는 아무도 모른다 — 남겨 둘 이유가 없다
    return [_summary(e) for e in targets], sent


def confirm(code: str, ids: list[str] | None, origin: str = "보보") -> tuple[list[dict], str]:
    """코드가 맞으면 지운다. (지운 것, 실패 사유)."""
    global _challenge
    with _clock:
        ch = _challenge
        if not ch or time.time() > ch["until"]:
            _challenge = None
            return [], "유효한 확인 코드가 없습니다 — 다시 요청해 주세요."
        ch["tries"] += 1
        if ch["tries"] > CODE_TRIES:
            _challenge = None
            return [], "코드를 너무 여러 번 틀렸습니다 — 다시 요청해 주세요."
        if not hmac.compare_digest(str(code).strip(), ch["code"]):
            return [], f"코드가 맞지 않습니다 ({CODE_TRIES - ch['tries']}번 남음)."
        if ids is not None and sorted(set(ids)) != ch["ids"]:
            return [], "코드를 받은 대상과 지금 대상이 다릅니다 — 다시 요청해 주세요."
        _challenge = None
        target = ch["ids"]
    return purge(target, origin), ""


# ── 알림 ────────────────────────────────────────────────────────────────
# 한 건씩 지울 때마다 DM 이 한 통씩 오면 알림을 끄게 된다. 몇 초 모아서
# 한 통으로 보낸다.
_NOTICE_DELAY = 4.0
_pending: dict[str, list] = {"trash": [], "purge": []}
_timer: threading.Timer | None = None
_nlock = threading.Lock()


def _queue_notice(kind: str, items: list[dict], origin: str) -> None:
    global _timer
    with _nlock:
        _pending[kind].extend((origin, it) for it in items)
        if _timer is None:
            _timer = threading.Timer(_NOTICE_DELAY, _flush)
            _timer.daemon = True
            _timer.start()


def flush_now() -> None:
    """기다리지 않고 보낸다. 스크립트처럼 곧 끝나는 프로세스에서 쓴다."""
    global _timer
    with _nlock:
        if _timer is not None:
            _timer.cancel()
    _flush()


def _fmt_time(ts: float | None = None) -> str:
    return time.strftime("%m/%d %H:%M", time.localtime(ts or time.time()))


# ── 못 보낸 알림은 **버리지 않는다** ────────────────────────────────────
#
# `notify.send` 는 DM → 서버 채널 → 텔레그램 3단으로 떨어진다. 그래도
# 전부 실패할 수 있다 — 네트워크가 끊겼거나 디스코드가 죽었을 때.
#
# 그때 종전 동작은 stderr 에 한 줄 찍고 끝이었다. 그런데 **삭제는 이미
# 일어났다.** 알림이 사라지면 사장님은 무엇이 휴지통으로 갔는지 영구히
# 모른다 — 그리고 그것이 남이 지운 것이었다면, 알아챌 유일한 수단이
# 그 알림이었다.
#
# 사장님 규약은 "보보가 디스코드로 삭제되었단 이슈 알림을 **반드시**
# 발송" 이다. '반드시' 를 지키려면 실패를 저장해 다시 보내야 한다.
#
# 보관하는 것은 **보낼 문구 그 자체**다. 원본 제목이 거기 들어 있지만,
# 그것은 이미 사장님께 보내려던 내용이고 받는 사람도 사장님뿐이다.
# 보내는 데 성공하면 즉시 지운다 — 묘비를 남기지 않는다는 원칙은 그대로다.
OUTBOX = STORE_DIR / ".trash_outbox.json"
_OUTBOX_MAX = 50


def _outbox_read() -> list:
    try:
        v = json.loads(OUTBOX.read_text(encoding="utf-8"))
        return v if isinstance(v, list) else []
    except Exception:  # noqa: BLE001
        return []


def _outbox_write(rows: list) -> None:
    try:
        OUTBOX.parent.mkdir(parents=True, exist_ok=True)
        tmp = OUTBOX.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows[-_OUTBOX_MAX:], ensure_ascii=False),
                       encoding="utf-8")
        atomic_file.replace(tmp, OUTBOX)
    except OSError:
        pass


def _outbox_add(text: str) -> None:
    rows = _outbox_read()
    rows.append({"at": time.time(), "text": text})
    _outbox_write(rows)


def flush_outbox() -> tuple[int, int]:
    """보관해 둔 알림을 다시 보낸다. (보낸 수, 남은 수).

    휴지통 작업이 일어날 때마다 먼저 부르고, `mt_trash.py outbox` 로
    손으로도 부를 수 있다. 성공한 것만 지우므로 여러 번 불러도 안전하다.
    """
    rows = _outbox_read()
    if not rows:
        return 0, 0
    try:
        import notify
    except Exception:  # noqa: BLE001
        return 0, len(rows)
    left, sent = [], 0
    for r in rows:
        txt = str(r.get("text") or "")
        hours = int((time.time() - float(r.get("at") or 0)) // 3600)
        head = ("⏳ (늦게 도착한 알림 — %d시간 전 일입니다)\n\n" % hours) if hours >= 1 else ""
        try:
            ok = bool(notify.send(head + txt))
        except Exception:  # noqa: BLE001
            ok = False
        if ok:
            sent += 1
        else:
            left.append(r)
    _outbox_write(left)
    return sent, len(left)


def _flush() -> None:
    global _timer
    with _nlock:
        batch = {k: list(v) for k, v in _pending.items()}
        for v in _pending.values():
            v.clear()
        _timer = None
    # 밀린 것을 먼저 보낸다 — 순서가 뒤집히면 읽는 사람이 헷갈린다.
    try:
        flush_outbox()
    except Exception:  # noqa: BLE001
        pass
    for kind, rows in batch.items():
        if not rows:
            continue
        text = notice_text(kind, rows)
        ok = False
        try:
            import notify
            ok = bool(notify.send(text))
        except Exception as exc:  # noqa: BLE001
            # 제목은 로그에 남기지 않는다 — 지운 것의 흔적이 된다.
            print(f"[trash] 알림 실패: {type(exc).__name__}", file=sys.stderr, flush=True)
        if not ok:
            _outbox_add(text)
            print("[trash] 알림을 보내지 못해 보관했습니다 — 다음 기회에 다시 "
                  "보냅니다 (`python scripts/mt_trash.py outbox` 로 즉시 재시도)",
                  file=sys.stderr, flush=True)


def notice_text(kind: str, rows: list[tuple[str, dict]]) -> str:
    origins = sorted({o for o, _ in rows})
    lines = [f"· {it.get('kind_ko')} 「{it.get('title', '')}」" for _, it in rows[:15]]
    if len(rows) > 15:
        lines.append(f"· …외 {len(rows) - 15}건")
    if kind == "trash":
        return "\n".join([
            f"🗑 조각보 대시보드에서 {len(rows)}건이 휴지통으로 옮겨졌습니다",
            *lines,
            f"시각 {_fmt_time()} · 경로: {', '.join(origins)}",
            "",
            "본인이 하신 게 아니라면 접속 키가 샜을 수 있습니다 — 조각보 .env 의 "
            "MYUNGTECH_ACCESS_KEY 를 바꾸고 `/조각보재시작` 하세요.",
            "되살리기: 프로젝트 탭 맨 아래 🗑 휴지통",
            "영구 삭제: `/휴지통` 으로 목록을 보고, 지울 것을 말씀해 주세요.",
        ])
    return "\n".join([
        f"🔥 휴지통에서 {len(rows)}건을 영구 삭제했습니다 (되돌릴 수 없음)",
        *lines,
        f"시각 {_fmt_time()} · 요청: {', '.join(origins)}",
    ])
