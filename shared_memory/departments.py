"""부서 — 사용자가 직접 꾸리는 팀(2026-12-09).

## 정본

부서 하나 = `departments/<id>/` 폴더 하나. 그 안의 `department_manifest.json`
이 부서의 정본이고, `agents/*.json` 이 팀원이다. 전에는 부서 다섯이 화면
(deptLabels·DEPT_META·DEPT_ORDER)·디스패처(DEPT_TIER)·러너(계획 프롬프트)
에 따로 하드코딩돼 있어, 새 부서를 만들 길이 없었다.

매니페스트에서 이 모듈이 쓰는 키:

  name   화면에 보이는 이름            (없으면 옛 기본 이름표)
  work   하는 일 — 계획 단계가 읽는다   (없으면 옛 계획 프롬프트의 설명)
  color  색 번호 0..PALETTE-1          (화면 deptTheme.ts 팔레트)
  tier   cloud | local                 (디스패처의 기본 두뇌 등급)
  order  순서(작을수록 앞)
  cost_cap {"daily": 원, "monthly": 원}  비용 상한(12-17, C6). 없거나 null 이면 무제한.
                                       집계·적용은 bridge/dept_budget.py
  checks strict | loose                (기계 검사 강도 — checks.py. loose 는
                                         대본·코드처럼 문장마다 출처를 요구하지
                                         않는 부서. 없으면 개발·콘텐츠만 loose)

옛 키(department_name·description·assigned_brain·active_skills)는 그대로
둔다 — 디스패처가 department_name 을 시스템 프롬프트에 쓴다. 이름을 고치면
둘을 같이 고친다.

## 시스템 부서

오케스트레이션부는 계획·조율·최종 검토를 맡는다. 이름·하는 일은 고칠 수
있어도 없앨 수 없다. 기존 다섯 부서의 id 는 그대로 둔다 — 옛 프로젝트
기록·모델 설정·결재가 그 id 를 가리킨다.

## 없애기

없애기는 휴지통(trash.py, kind=department)으로 폴더째 옮긴다. 영구 삭제는
다른 휴지통 항목처럼 보보만 한다.
"""
from __future__ import annotations

import json
import re
import threading
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
import sys as _sys
_SM = str(Path(__file__).resolve().parent.parent / "shared_memory")
if _SM not in _sys.path:
    _sys.path.insert(0, _SM)
import atomic_file  # noqa: E402

DIR = ROOT / "departments"            # 시험은 이 값을 임시 폴더로 바꾼다

SYSTEM = "orchestration_dept"
PALETTE = 8                           # virtual-office/src/deptTheme.ts 의 팔레트 칸 수
TIERS = ("cloud", "local")
CHECKS = ("strict", "loose")
# 오케스트레이션부를 뺀 부서 수 한도(12-09 사장님 결정). 화면 「＋ 부서」와
# 사무실 방 배치(좌우 줄)가 이 값을 읽는다 — 4 로 줄이려면 여기만 고친다.
MAX_DEPTS = 5
ID_RE = re.compile(r"[a-z0-9_]+_dept")
NAME_MAX = 20
WORK_MAX = 200

# 기존 다섯 부서의 기본값. 매니페스트에 값이 없을 때만 쓴다.
# 이름은 화면 정본이던 deptLabels, 하는 일은 계획 프롬프트의 부서 설명,
# 등급은 디스패처 DEPT_TIER, 색 번호는 deptTheme 팔레트 자리, 순서는 에이전트 탭.
BUILTIN: dict[str, dict] = {
    "orchestration_dept": {"name": "오케스트레이션부", "work": "의도 파악, 계획, 부서 조율, 최종 검토",
                           "color": 2, "tier": "local", "order": 0},
    "research_dept": {"name": "학술연구부", "work": "조사, 자료 정리, 시장·기술 분석",
                      "color": 0, "tier": "cloud", "order": 10},
    "dev_dept": {"name": "개발부", "work": "코드, 스크립트, 기술 설계",
                 "color": 3, "tier": "cloud", "order": 20, "checks": "loose"},
    "finance_dept": {"name": "금융투자부", "work": "비용, 수익 추정, 예산",
                     "color": 1, "tier": "cloud", "order": 30},
    "content_dept": {"name": "콘텐츠생산부", "work": "글, 기획서, 카피, 문서",
                     "color": 4, "tier": "cloud", "order": 40, "checks": "loose"},
}

_LOCK = threading.RLock()
COST_PERIODS = ("daily", "monthly")


def clean_cap(v) -> dict | None:
    """{"daily": 원|None, "monthly": 원|None} 로 다듬는다. 둘 다 없으면 None(무제한). 잘못된 값은 ValueError."""
    if v in (None, "", {}):
        return None
    if not isinstance(v, dict):
        raise ValueError("cost_cap 은 {daily, monthly} 입니다")
    out = {}
    for k in COST_PERIODS:
        x = v.get(k)
        if x in (None, ""):
            continue
        try:
            n = float(x)
        except (TypeError, ValueError):
            raise ValueError(f"cost_cap.{k} 는 숫자(원)입니다") from None
        if n < 0:
            raise ValueError(f"cost_cap.{k} 는 0 이상입니다")
        out[k] = int(n) if n == int(n) else n
    return out or None




def _cap_or_none(v) -> dict | None:
    try:
        return clean_cap(v)
    except ValueError:
        return None


def _manifest_path(dept_id: str) -> Path:
    return DIR / dept_id / "department_manifest.json"


def _read(dept_id: str) -> dict:
    try:
        v = json.loads(_manifest_path(dept_id).read_text(encoding="utf-8-sig"))
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(dept_id: str, m: dict) -> None:
    p = _manifest_path(dept_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    atomic_file.replace(tmp, p)


def _clean_color(v, fallback: int) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return fallback
    return n if 0 <= n < PALETTE else fallback


def _view(dept_id: str, m: dict) -> dict:
    """화면·러너에 내보내는 모양."""
    b = BUILTIN.get(dept_id, {})
    agents_dir = DIR / dept_id / "agents"
    n = len(list(agents_dir.glob("*.json"))) if agents_dir.is_dir() else 0
    tier = m.get("tier") if m.get("tier") in TIERS else b.get("tier", "cloud")
    try:
        order = int(m.get("order", b.get("order", 100)))
    except (TypeError, ValueError):
        order = 100
    return {
        "id": dept_id,
        "name": str(m.get("name") or b.get("name") or m.get("department_name") or dept_id)[:NAME_MAX],
        "work": str(m.get("work") or b.get("work") or m.get("description") or "")[:WORK_MAX],
        "color": _clean_color(m.get("color"), b.get("color", 5)),
        "tier": tier,
        "order": order,
        "checks": m.get("checks") if m.get("checks") in CHECKS else b.get("checks", "strict"),
        "cost_cap": _cap_or_none(m.get("cost_cap")),
        "system": dept_id == SYSTEM,
        "builtin": dept_id in BUILTIN,
        "agents": n,
    }


def listing() -> list[dict]:
    """지금 있는 부서 전부, 순서대로."""
    out = []
    if DIR.is_dir():
        for d in DIR.iterdir():
            if d.is_dir() and ID_RE.fullmatch(d.name) and (d / "department_manifest.json").is_file():
                out.append(_view(d.name, _read(d.name)))
    out.sort(key=lambda x: (x["order"], x["id"]))
    return out


def ids() -> list[str]:
    return [d["id"] for d in listing()]


def exists(dept_id: str) -> bool:
    return bool(dept_id) and bool(ID_RE.fullmatch(str(dept_id))) and _manifest_path(str(dept_id)).is_file()


def get(dept_id: str) -> dict | None:
    return _view(dept_id, _read(dept_id)) if exists(dept_id) else None


def name(dept_id: str) -> str:
    d = get(dept_id)
    if d:
        return d["name"]
    return BUILTIN.get(dept_id, {}).get("name") or f"없어진 부서: {dept_id}"


def tier(dept_id: str) -> str:
    d = get(dept_id)
    if d:
        return d["tier"]
    return BUILTIN.get(dept_id, {}).get("tier", "cloud")


def loose_checks(dept_id: str) -> bool:
    """기계 검사를 느슨하게(출처 없는 문장·따옴표를 경고로만) 할 부서인가."""
    d = get(dept_id)
    if d:
        return d["checks"] == "loose"
    return BUILTIN.get(dept_id, {}).get("checks") == "loose"


# 텔레그램 /dept 등에서 쓰던 줄임말. 부서가 있을 때만 통한다.
_ALIASES = {
    "리서치": "research_dept", "연구": "research_dept",
    "금융": "finance_dept", "투자": "finance_dept",
    "개발": "dev_dept", "콘텐츠": "content_dept", "오케스": SYSTEM,
}


def find(word: str) -> str | None:
    """사람이 친 말 → 부서 id. id 그대로, 이름(앞부분·부분), 옛 줄임말 순."""
    w = " ".join(str(word or "").split()).lower()
    if not w:
        return None
    rows = listing()
    for d in rows:
        if w in (d["id"], d["id"].removesuffix("_dept")):
            return d["id"]
    for test in (lambda n: n == w, lambda n: n.startswith(w), lambda n: w in n):
        hit = [d["id"] for d in rows if test(d["name"].lower())]
        if len(hit) == 1:
            return hit[0]
    a = _ALIASES.get(w)
    return a if a and any(d["id"] == a for d in rows) else None


def plan_block() -> str:
    """계획 프롬프트에 넣을 부서 목록. 오케스트레이션부는 빼고(그건 계획하는 쪽이다)."""
    rows = [d for d in listing() if not d["system"]]
    if not rows:
        return "- (부서가 없습니다 — 산출물을 orchestration_dept 에 두세요)"
    w = max(len(d["id"]) for d in rows)
    return "\n".join(f"- {d['id'].ljust(w)} : {d['name']} — {d['work'] or '(하는 일 미기재)'}"
                     for d in rows)


# ── 만들기·고치기 ───────────────────────────────────────────────────────
def _new_id(label: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:20]
    with _LOCK:
        for _ in range(20):
            base = slug if slug and slug[0].isalpha() else "team_" + uuid.uuid4().hex[:6]
            cand = f"{base}_dept"
            if not (DIR / cand).exists():
                return cand
            slug = ""                      # 겹치면 무작위로
    raise RuntimeError("부서 id 를 만들지 못했습니다")


def _check_name(v) -> tuple[str, str]:
    s = " ".join(str(v or "").split())[:NAME_MAX]
    if not s:
        return "", "부서 이름을 적어 주세요"
    return s, ""


def _name_taken(nm: str, except_id: str = "") -> bool:
    return any(d["name"] == nm and d["id"] != except_id for d in listing())


def create(body: dict) -> tuple[dict | None, str]:
    """(부서, 사유). 사유가 있으면 거절된 것. id 는 서버가 만든다."""
    nm, err = _check_name(body.get("name"))
    if err:
        return None, err
    with _LOCK:
        if sum(1 for d in listing() if not d["system"]) >= MAX_DEPTS:
            return None, f"부서는 오케스트레이션부 말고 {MAX_DEPTS}개까지 둘 수 있습니다"
        if _name_taken(nm):
            return None, f"같은 이름의 부서가 있습니다: {nm}"
        dept_id = _new_id(nm)
        used = {d["color"] for d in listing()}
        free = next((i for i in range(PALETTE) if i not in used), len(used) % PALETTE)
        orders = [d["order"] for d in listing()]
        work = " ".join(str(body.get("work") or "").split())[:WORK_MAX]
        m = {
            "name": nm, "department_name": nm,
            "work": work, "description": work,
            "color": _clean_color(body.get("color"), free),
            "tier": body.get("tier") if body.get("tier") in TIERS else "cloud",
            "checks": body.get("checks") if body.get("checks") in CHECKS else "strict",
            "order": (max(orders) + 10) if orders else 10,
            "status": "Ready",
            "created_by": "user",
        }
        (DIR / dept_id / "agents").mkdir(parents=True, exist_ok=True)
        _write(dept_id, m)
    return get(dept_id), ""


def update(dept_id: str, patch: dict) -> tuple[dict | None, str]:
    if not exists(dept_id):
        return None, "없는 부서입니다"
    with _LOCK:
        m = _read(dept_id)
        if "name" in patch:
            nm, err = _check_name(patch.get("name"))
            if err:
                return None, err
            if _name_taken(nm, dept_id):
                return None, f"같은 이름의 부서가 있습니다: {nm}"
            m["name"] = nm
            m["department_name"] = nm
        if "work" in patch:
            w = " ".join(str(patch.get("work") or "").split())[:WORK_MAX]
            m["work"] = w
            if m.get("created_by") == "user":
                m["description"] = w     # 기존 부서의 긴 설명(description)은 두고 하는 일만 바꾼다
        if "color" in patch:
            m["color"] = _clean_color(patch.get("color"), _view(dept_id, m)["color"])
        if "tier" in patch:
            if patch.get("tier") not in TIERS:
                return None, "tier 는 cloud 또는 local 입니다"
            m["tier"] = patch["tier"]
        if "checks" in patch:
            if patch.get("checks") not in CHECKS:
                return None, "checks 는 strict 또는 loose 입니다"
            m["checks"] = patch["checks"]
        if "cost_cap" in patch:
            try:
                cap = clean_cap(patch.get("cost_cap"))
            except ValueError as e:
                return None, str(e)
            if cap:
                m["cost_cap"] = cap
            else:
                m.pop("cost_cap", None)
        if "order" in patch:
            try:
                m["order"] = int(patch["order"])
            except (TypeError, ValueError):
                return None, "order 는 숫자입니다"
        _write(dept_id, m)
    return get(dept_id), ""


def can_remove(dept_id: str) -> str:
    """없앨 수 없으면 사유, 없앨 수 있으면 빈 문자열."""
    if dept_id == SYSTEM:
        return "오케스트레이션부는 계획과 최종 검토를 맡아 없앨 수 없습니다 (이름은 바꿀 수 있습니다)"
    if not exists(dept_id):
        return "없는 부서입니다"
    return ""
