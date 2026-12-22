"""GPU 과열 보호 — 온도를 지켜보고, 위험하면 알리고, 결재가 나면 PC 를 끈다 (11-26).

사장님은 밖에 있을 때가 많다. 평소엔 MSI Afterburner 로 보다가 뜨거우면 팬을
70~80% 로 올려 직접 잡는다. 밖에서는 그걸 못 하니 서버가 대신 본다.

단계 (GPU 코어 온도 · 15초마다 nvidia-smi):
  주의  WARN  이상이 5분 이어지면  → 디스코드 알림 (30분에 한 번)
  위험  CRIT  이상이 3분 이어지면  → 디스코드 알림 + 결재 "PC 종료" 를 올린다
  비상  EMERG 이상이 1분 이어지면  → 결재 없이 **GPU 일만** 내린다(llama.cpp 서버 종료,
                                      Ollama 모델 내리기) + 알림. PC 는 끄지 않는다.
PC 종료는 오직 결재 승인으로만 한다: 작업 정리 → 2분 뒤 종료(그 사이 `shutdown /a` 로 취소 가능).

참고: RTX 3090 은 스스로 83°C 근처에서 클럭을 낮추고, 그보다 훨씬 위에서 드라이버가
보호 종료한다. 메모리(GDDR6X) 온도는 nvidia-smi 가 GeForce 에서 내주지 않는다 —
코어 온도만 본다. 팬 속도를 바꾸는 기능은 없다(Afterburner 몫).
임계값은 환경 변수 MT_GPU_WARN · MT_GPU_CRIT · MT_GPU_EMERG 로 바꾼다.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from collections import deque

import requests

from .base import Action, Integration, Probe, register

WARN = float(os.environ.get("MT_GPU_WARN", 84))
CRIT = float(os.environ.get("MT_GPU_CRIT", 88))
EMERG = float(os.environ.get("MT_GPU_EMERG", 92))
EVERY = 15
HISTORY: deque = deque(maxlen=240)          # 1시간
_state = {"warn_at": 0.0, "crit_at": 0.0, "emerg_at": 0.0, "started": False}
_FIELDS = ["temperature.gpu", "memory.used", "memory.total", "utilization.gpu",
           "power.draw", "power.limit", "fan.speed", "name"]


def read() -> dict:
    """GPU 한 장의 지금 상태. nvidia-smi 가 없거나 실패하면 {"error"}."""
    try:
        out = subprocess.run(
            ["nvidia-smi", f"--query-gpu={','.join(_FIELDS)}", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip().splitlines()[0]
    except Exception as exc:  # noqa: BLE001
        return {"error": f"nvidia-smi 실패: {exc}"}
    v = [x.strip() for x in out.split(",")]
    if len(v) < len(_FIELDS):          # 드라이버가 없으면 nvidia-smi 가 오류 문장을 표준 출력에 쓴다
        return {"error": f"nvidia-smi 가 값을 주지 않음: {out[:120]}"}

    def num(x):
        try:
            return float(x)
        except ValueError:
            return None
    return {"temp_c": num(v[0]), "vram_used_mb": num(v[1]), "vram_total_mb": num(v[2]),
            "util_pct": num(v[3]), "power_w": num(v[4]), "power_limit_w": num(v[5]),
            "fan_pct": num(v[6]), "name": v[7], "ts": time.time()}


def _held(limit: float, seconds: float) -> bool:
    """마지막 seconds 동안의 표본이 모두 limit 이상인가(표본이 그 길이만큼 있어야 참)."""
    now = time.time()
    xs = [h for h in HISTORY if now - h["ts"] <= seconds + EVERY]
    return (len(xs) >= max(2, int(seconds / EVERY)) and
            all((h.get("temp_c") or 0) >= limit for h in xs))


def _line(g: dict) -> str:
    return (f"{g.get('temp_c'):.0f}°C · 팬 {g.get('fan_pct') or 0:.0f}% · 전력 {g.get('power_w') or 0:.0f}"
            f"/{g.get('power_limit_w') or 0:.0f}W · VRAM {(g.get('vram_used_mb') or 0) / 1024:.1f}"
            f"/{(g.get('vram_total_mb') or 0) / 1024:.1f}GB · 사용률 {g.get('util_pct') or 0:.0f}%")


def shed_gpu_load() -> list[str]:
    """GPU 를 쓰는 일만 내린다. 데이터는 지우지 않는다."""
    done = []
    r = subprocess.run(["taskkill", "/IM", "llama-server.exe", "/F"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode == 0:
        done.append("llama.cpp 서버 종료(돌던 측정은 실패로 남음)")
    try:
        for m in requests.get("http://127.0.0.1:11434/api/ps", timeout=5).json().get("models", []):
            requests.post("http://127.0.0.1:11434/api/generate",
                          json={"model": m["name"], "keep_alive": 0}, timeout=30)
            done.append(f"Ollama {m['name']} 내림")
    except Exception:  # noqa: BLE001
        pass
    return done or ["내릴 GPU 작업이 없었습니다"]


def shutdown(args: dict) -> str:
    if sys.platform != "win32":
        return "PC 종료는 Windows 에서만 합니다(리눅스·Docker 에서는 직접 끄세요)."
    """결재 승인 시: GPU 일 정리 → 2분 뒤 PC 종료."""
    g = read()
    done = shed_gpu_load()
    delay = max(60, min(int(args.get("delay", 120) or 120), 600))
    subprocess.run(["shutdown", "/s", "/t", str(delay), "/c",
                    "맹서버 과열 보호 — 결재 승인으로 종료합니다. 취소: shutdown /a"],
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return (f"PC 종료 예약 — {delay}초 뒤. 그때 GPU {_line(g) if 'error' not in g else g['error']}.\n"
            f"정리: {'; '.join(done)}\n취소하려면 보보에게 「종료 취소」 (shutdown /a).")


def shutdown_cancel(_args: dict) -> str:
    if sys.platform != "win32":
        return "PC 종료는 Windows 에서만 합니다."
    r = subprocess.run(["shutdown", "/a"], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return "종료 예약을 취소했습니다." if r.returncode == 0 else "취소할 종료 예약이 없습니다."


def _request_shutdown_approval(g: dict, notify) -> None:
    import workspace_store
    pending = [a for a in workspace_store.load("approvals")
               if a.get("status") == "pending" and a.get("integration") == "power"]
    if pending:
        return
    row = workspace_store.request_approval(
        f"PC 종료 (GPU 과열 {g.get('temp_c'):.0f}°C) — 승인하면 GPU 작업 정리 후 2분 뒤 종료",
        department="orchestration_dept",
        detail=f"GPU {_line(g)} — {CRIT:.0f}°C 이상이 3분째입니다.")
    workspace_store.update("approvals", row["id"], {
        "kind": "action", "integration": "power", "action": "shutdown", "action_args": {"delay": 120}})
    notify(f"🔥 GPU 과열 위험 — {_line(g)}\n{CRIT:.0f}°C 이상이 3분째입니다.\n"
           f"PC 를 끄려면 「결재 승인」이라고 말씀해 주십시오(작업 정리 후 2분 뒤 종료).\n"
           f"Afterburner 로 팬을 올릴 수 있으면 그게 먼저입니다. {EMERG:.0f}°C 가 1분 넘으면 "
           f"GPU 작업은 결재 없이 내립니다.")


def _tick(notify) -> None:
    g = read()
    if "error" in g or g.get("temp_c") is None:
        return
    HISTORY.append(g)
    now = time.time()
    if _held(EMERG, 60) and now - _state["emerg_at"] > 600:
        _state["emerg_at"] = now
        notify(f"🧯 GPU 비상 — {_line(g)}\n{EMERG:.0f}°C 이상 1분 — GPU 작업을 내렸습니다: "
               + "; ".join(shed_gpu_load()))
    if _held(CRIT, 180) and now - _state["crit_at"] > 3600:
        _state["crit_at"] = now
        _request_shutdown_approval(g, notify)
    elif _held(WARN, 300) and now - _state["warn_at"] > 1800:
        _state["warn_at"] = now
        notify(f"🌡 GPU 온도 주의 — {_line(g)}\n{WARN:.0f}°C 이상이 5분째입니다. "
               f"{CRIT:.0f}°C 가 3분 넘으면 PC 종료 결재를 올립니다.")


def start_guard(notify) -> None:
    """서버가 한 번 부른다. notify(text) 는 디스코드 DM 으로 간다."""
    if _state["started"]:
        return
    _state["started"] = True

    def loop():
        while True:
            try:
                _tick(notify)
            except Exception:  # noqa: BLE001
                pass
            time.sleep(EVERY)
    threading.Thread(target=loop, daemon=True, name="gpu-guard").start()


def probe() -> Probe:
    g = HISTORY[-1] if HISTORY else read()
    if "error" in g:
        return Probe(False, g["error"])
    return Probe(True, f"GPU {_line(g)} · 기준 주의 {WARN:.0f} / 위험 {CRIT:.0f} / 비상 {EMERG:.0f}°C")


register(Integration(
    name="power",
    label="PC 전원 · GPU 과열 보호 (이 PC)",
    icon="",
    required=[],
    probe=probe,
    actions={
        "shutdown": Action(id="shutdown", label="PC 종료 (GPU 작업 정리 후)", run=shutdown,
                           schema={"delay": "종료까지 초 (60~600, 기본 120)"}),
        "shutdown_cancel": Action(id="shutdown_cancel", label="PC 종료 예약 취소", run=shutdown_cancel),
    },
    docs="power",
))
