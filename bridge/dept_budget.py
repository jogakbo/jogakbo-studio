"""부서별 비용 상한 (진실성·운영 C6, 12-17).

부서 매니페스트(`departments/<id>/department_manifest.json`)의 `cost_cap` 이 정본이다:

    "cost_cap": {"daily": 3000, "monthly": 50000}     # 원. 키가 없거나 null 이면 그 기간은 무제한

쓴 돈은 새로 세지 않고 이미 있는 호출 기록(`logs/calls/*.jsonl`, call_log)에서 계산한다.
  - 무료(cost=free) 공급자와 로컬은 0원.
  - 구독 플랜(cost=plan)도 돈으로는 0원 — 플랜은 따로 '하루 몇 번' 상한이 있다(providers.plan_state).
  - 유료 API(cost=paid)는 토큰 × 가격. 가격은 모델 설정 파일의 `prices` 에 사람이 적는다:
        "prices": {"openai/gpt-5-mini": {"in": 350, "out": 2800}, "gemini": {"in": 140, "out": 560}}
    (원 / 100만 토큰. "공급자/모델" 이 "공급자" 보다 먼저.) 가격을 지어 넣지 않는다.
  - 가격이나 토큰 수를 모르는 유료 호출은 '모름'으로 센다. 상한이 걸린 부서에 '모름'이 있으면
    상한을 지켰는지 확인할 수 없으므로 **넘은 것으로 본다**(돈은 안전한 쪽).

상한을 넘으면(agent_dispatcher.call_llm 이 부를 때마다 본다):
  - 사람이 직접 고른 모델이면 바꾸지 않는다. 그 호출을 멈추고 알린다(AGENTS.md 6번).
  - 사람이 고르지 않은 모델이면 그 부서의 로컬 모델로 넘기고 알린다.
  - 알림은 부서·날짜마다 한 번(`logs/budget_alerts.json`).
지금 유료 API 는 사람이 고를 때만 쓰이므로(자동은 무료만 고른다) 실제로는 '멈추고 알림' 쪽이 된다.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import call_log
import departments
import providers

ALERTS = Path(__file__).resolve().parent.parent / "logs" / "budget_alerts.json"
PERIODS = ("daily", "monthly")
_LOCK = threading.Lock()


class BudgetStop(providers.ProviderError):
    """사람이 고른 모델의 부서 비용 상한에 걸려 멈춤."""


# ── 상한 ────────────────────────────────────────────────────────────────
def cap_of(dept: str) -> dict | None:
    d = departments.get(dept) or {}
    try:
        return departments.clean_cap(d.get("cost_cap"))
    except ValueError:
        return None


# ── 쓴 돈 ───────────────────────────────────────────────────────────────
def _price(provider: str, model: str) -> dict | None:
    table = providers.config().get("prices") or {}
    p = table.get(f"{provider}/{model}") or table.get(provider)
    if isinstance(p, dict) and isinstance(p.get("in"), (int, float)) and isinstance(p.get("out"), (int, float)):
        return p
    return None


def cost(row: dict) -> float | None:
    """호출 한 줄의 값(원). 무료·로컬·플랜은 0, 유료인데 가격·토큰을 모르면 None."""
    prov = row.get("provider") or ""
    meta = providers.PROVIDERS.get(prov)
    if meta is None or meta.get("cost") != "paid":
        return 0.0                       # free·plan·로컬(ollama)·라우터·openrouter 무료 체인
    if not row.get("ok"):
        return 0.0                       # 실패한 호출은 값을 받지 않는다고 본다
    p = _price(prov, row.get("actual") or row.get("requested") or "")
    ti, to = row.get("tokens_in"), row.get("tokens_out")
    if p is None or ti is None or to is None:
        return None
    return (ti * p["in"] + to * p["out"]) / 1_000_000


def spent(dept: str, now: float | None = None, rows: list[dict] | None = None) -> dict:
    """{"daily": {"won", "unknown"}, "monthly": {...}} — 이 PC 시각의 오늘·이번 달."""
    now = now or time.time()
    day, month = time.strftime("%Y-%m-%d", time.localtime(now)), time.strftime("%Y-%m", time.localtime(now))
    out = {k: {"won": 0.0, "unknown": 0} for k in PERIODS}
    for r in rows if rows is not None else call_log.rows(32):
        if r.get("dept") != dept or r.get("provider") in call_log.NOT_CALLS:
            continue
        t = time.localtime(r.get("ts") or 0)
        hit = {"daily": time.strftime("%Y-%m-%d", t) == day, "monthly": time.strftime("%Y-%m", t) == month}
        c = cost(r)
        for k in PERIODS:
            if hit[k]:
                if c is None:
                    out[k]["unknown"] += 1
                else:
                    out[k]["won"] += c
    for k in PERIODS:
        out[k]["won"] = round(out[k]["won"], 2)
    return out


def over(dept: str, now: float | None = None, rows: list[dict] | None = None) -> str:
    """상한을 넘었으면 까닭(한국어), 아니면 빈 글."""
    cap = cap_of(dept)
    if not cap:
        return ""
    s = spent(dept, now, rows)
    ko = {"daily": "오늘", "monthly": "이번 달"}
    for k in PERIODS:
        if k not in cap:
            continue
        if s[k]["unknown"]:
            return (f"{ko[k]} 가격을 모르는 유료 호출 {s[k]['unknown']}건이 있어 상한 {cap[k]:,}원을 "
                    f"지켰는지 확인할 수 없습니다(모델 설정의 prices 에 가격을 적어 주세요)")
        if s[k]["won"] >= cap[k]:
            return f"{ko[k]} {s[k]['won']:,.0f}원을 써서 상한 {cap[k]:,}원에 닿았습니다"
    return ""


# ── 알림(부서·날짜마다 한 번) ──────────────────────────────────────────────
def _alert_once(dept: str, text: str, now: float | None = None) -> bool:
    day = time.strftime("%Y-%m-%d", time.localtime(now or time.time()))
    with _LOCK:
        try:
            seen = json.loads(ALERTS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            seen = {}
        if seen.get(dept) == day:
            return False
        seen[dept] = day
        try:
            ALERTS.parent.mkdir(parents=True, exist_ok=True)
            ALERTS.write_text(json.dumps(seen, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    try:
        import notify
        notify.send(text, quiet=True)
    except Exception:  # noqa: BLE001 — 알림이 안 된다고 일을 멈추지 않는다
        pass
    return True


# ── 호출 직전 관문 ────────────────────────────────────────────────────────
def gate(dept: str, backend: str, model: str, local_model) -> tuple[str, str]:
    """(backend, model) — 그대로이거나 로컬로 바뀐 것. 사람이 고른 모델이 상한에 걸리면 BudgetStop.

    local_model: 부서의 로컬 모델 이름을 돌려주는 함수(디스패처 dept_local_model).
    """
    meta = providers.PROVIDERS.get(backend) or {}
    if not dept or meta.get("cost") != "paid":
        return backend, model                 # 무료·로컬·플랜은 돈 상한과 무관
    why = over(dept)
    if not why:
        return backend, model
    name = departments.name(dept)
    picked = providers.choice_for(dept)
    if picked and picked.get("provider") == backend:
        _alert_once(dept, f"[조각보] {name} 비용 상한: {why}. 직접 고른 {meta.get('label', backend)} 모델은 "
                          "바꾸지 않고 이 부서의 호출을 멈췄습니다. 상한을 올리거나 모델을 바꿔 주세요.")
        raise BudgetStop(f"{name} 비용 상한 — {why}. 직접 고른 모델이라 바꾸지 않고 멈춥니다")
    lm = local_model(dept)
    _alert_once(dept, f"[조각보] {name} 비용 상한: {why}. 남은 호출은 로컬 모델({lm})로 넘깁니다.")
    return "ollama", lm
