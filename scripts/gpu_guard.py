"""GPU 온도 지킴이 — RTX 3090 과열 방지 (2026-12-07 사장님 요청).

규칙
  - 10초마다 nvidia-smi 로 온도를 읽는다.
  - 80°C 를 넘는 값이 두 번 연속(약 20초) 나오면 팬 70% 프로필을 건다.
    (MSI Afterburner 프로필 2번. 관리자 권한이 필요해서, 한 번 설치해 둔
     예약 작업 "Jogakbo GPU Fan 70" 을 실행하는 방식이다 — install-gpu-guard.ps1)
  - 팬을 건 뒤 5분이 지나도 80°C 를 넘으면 디스코드로 알린다. 계속 뜨거우면 15분마다 다시.
  - 90°C 이상이면 5분을 기다리지 않고 바로 알린다(화재 방지).
  - 72°C 이하가 3분 이어지면 팬을 자동(프로필 3번)으로 돌리고, 알림을 보냈었다면 회복도 알린다.
  - nvidia-smi 가 1분 넘게 안 읽히면 한 번 알린다(감시가 눈을 감은 것).

상태는 logs/gpu_guard.log, 살아 있음은 logs/gpu_guard.heartbeat(매 측정마다 갱신)로 본다.

  python scripts/gpu_guard.py               감시 시작(계속 돈다)
  python scripts/gpu_guard.py --once        한 번 읽고 끝
  python scripts/gpu_guard.py --simulate 70,81,82,85,85,...   가짜 온도로 규칙만 시험(팬·알림은 실제로 안 함)
  python scripts/gpu_guard.py --test-discord  무음 시험 메시지 한 통
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "logs" / "gpu_guard.log"
BEAT = ROOT / "logs" / "gpu_guard.heartbeat"
LOG.parent.mkdir(exist_ok=True)

for _s in (sys.stdout, sys.stderr):     # 워치독이 cmd >> 로 띄우면 cp949 라 '—' 에서 죽었다
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

HOT = 80            # 이 값을 넘으면(초과) 뜨겁다
CRITICAL = 90       # 이 이상이면 바로 알린다
COOL = 72           # 이 이하가 COOL_HOLD 동안 이어지면 식었다
POLL = 10           # 초
HOT_CONFIRM = 2     # 연속 측정 수(순간 튐 무시)
ALERT_AFTER = 300   # 팬을 건 뒤 이만큼 지나도 뜨거우면 알림(5분)
REALERT = 900       # 계속 뜨거우면 다시 알리는 간격
COOL_HOLD = 180
BLIND_AFTER = 60    # nvidia-smi 가 이만큼 안 읽히면 알림

TASK_FAN70 = "Jogakbo GPU Fan 70"
TASK_FANAUTO = "Jogakbo GPU Fan Auto"
NO_WINDOW = 0x08000000


_SIM = False


def log(msg: str) -> None:
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    if _SIM:        # 시험 기록이 실제 로그에 섞이지 않게
        return
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def read_gpu() -> dict | None:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=temperature.gpu,fan.speed,power.draw,utilization.gpu,name",
             "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=15,
            creationflags=NO_WINDOW).stdout.strip().splitlines()[0]
        t, fan, pw, util, name = [x.strip() for x in out.split(",", 4)]
        return {"temp": int(float(t)), "fan": fan, "power": pw, "util": util, "name": name}
    except Exception:  # noqa: BLE001
        return None


def gpu_apps() -> str:
    """지금 GPU 를 쓰는 프로그램(알림에 붙인다)."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-compute-apps=process_name,used_memory",
                              "--format=csv,noheader"], capture_output=True, text=True, timeout=15,
                             creationflags=NO_WINDOW).stdout.strip()
        rows = [Path(r.split(",")[0].strip()).name + " " + r.split(",")[1].strip() for r in out.splitlines() if r.strip()]
        return ", ".join(rows[:6]) or "없음(게임·화면은 여기 안 잡힐 수 있음)"
    except Exception:  # noqa: BLE001
        return "확인 못 함"


def run_task(name: str) -> tuple[bool, str]:
    """관리자 권한 예약 작업을 실행한다. 설치가 안 됐으면 False.

    Afterburner 는 처음 띄운 예약 작업 안에 상주해서, 그 작업은 '실행 중'으로
    남고 다시 /Run 하면 무시된다(12-07 실측: 팬 자동이 안 먹음). 그래서 두 작업을
    먼저 /End(상주 Afterburner 종료 — 마지막 팬 값은 유지됨) 하고 새로 띄운다.
    """
    for t in (TASK_FAN70, TASK_FANAUTO):
        try:
            subprocess.run(["schtasks", "/End", "/TN", t], capture_output=True, timeout=20,
                           creationflags=NO_WINDOW)
        except Exception:  # noqa: BLE001
            pass
    time.sleep(2)
    try:
        r = subprocess.run(["schtasks", "/Run", "/TN", name], capture_output=True, text=True,
                           timeout=20, creationflags=NO_WINDOW, encoding="mbcs", errors="replace")
        return r.returncode == 0, (r.stdout + r.stderr).strip()[:200]
    except Exception as e:  # noqa: BLE001
        return False, str(e)[:200]


def notify(text: str, silent: bool = False) -> bool:
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "shared_memory"))
    try:
        import notify as n
        if not silent:
            return n.send(text)
        tok, _ = n.discord_credentials()
        dm, why = n._dm_channel(tok)  # noqa: SLF001
        if not dm:
            log(f"무음 시험 실패: {why}")
            return False
        ok, err = n._post(n.DISCORD_API.format(dm), {"content": text, "flags": 4096},  # noqa: SLF001
                          {"Authorization": f"Bot {tok}"})
        if not ok:
            log(f"무음 시험 실패: {err}")
        return ok
    except Exception as e:  # noqa: BLE001
        log(f"알림 실패: {e}")
        return False


def describe(g: dict) -> str:
    return f"{g['temp']}°C · 팬 {g['fan']}% · {g['power']}W · 사용률 {g['util']}%"


class Guard:
    def __init__(self, act: bool = True):
        self.act = act                  # False 면 팬·알림을 실제로 하지 않는다(시험용)
        self.hot_run = 0
        self.hot_since: float | None = None     # 팬을 건 시각
        self.last_alert: float | None = None
        self.cool_since: float | None = None
        self.blind_since: float | None = None
        self.blind_alerted = False
        self.events: list[str] = []

    def _fan(self, task: str) -> None:
        if not self.act:
            self.events.append(f"fan:{task}")
            return
        ok, msg = run_task(task)
        log(f"팬 작업 '{task}' {'실행' if ok else '실패'} {msg}")
        if not ok and task == TASK_FAN70:
            self._alert("⚠️ GPU 가 80°C 를 넘었는데 팬 70% 를 걸지 못했습니다.\n"
                        "관리자 설치(studio/scripts/install-gpu-guard.ps1)가 안 됐거나 Afterburner 경로가 바뀌었습니다.\n"
                        f"사유: {msg}")

    def _alert(self, text: str) -> None:
        self.events.append("alert:" + text.splitlines()[0])
        if self.act:
            notify(text)
        log("알림: " + text.splitlines()[0])

    def step(self, g: dict | None, now: float) -> None:
        if g is None:
            self.blind_since = self.blind_since or now
            if now - self.blind_since >= BLIND_AFTER and not self.blind_alerted:
                self.blind_alerted = True
                self._alert("⚠️ GPU 온도를 1분 넘게 읽지 못하고 있습니다(nvidia-smi 응답 없음). 온도 감시가 멈춘 상태입니다.")
            return
        if self.blind_alerted:
            self._alert(f"✅ GPU 온도를 다시 읽습니다: {describe(g)}")
        self.blind_since, self.blind_alerted = None, False
        t = g["temp"]

        if t > HOT:
            self.hot_run += 1
            self.cool_since = None
        else:
            self.hot_run = 0

        if t >= CRITICAL and (self.last_alert is None or now - self.last_alert >= REALERT):
            if self.hot_since is None:
                self.hot_since = now
                self._fan(TASK_FAN70)
            self.last_alert = now
            self._alert(f"🔥 GPU {t}°C — 위험 온도({CRITICAL}°C 이상)입니다. 팬 70% 를 걸었습니다.\n"
                        f"{describe(g)}\nGPU 사용 중: {gpu_apps()}\n로컬 모델이나 게임을 멈추는 것을 권합니다.")
            return

        if self.hot_since is None:
            if self.hot_run >= HOT_CONFIRM:
                self.hot_since = now
                log(f"{HOT}°C 초과 확인 → 팬 70% ({describe(g)})")
                self._fan(TASK_FAN70)
            return

        # 팬을 건 상태
        if t > HOT:
            if now - self.hot_since >= ALERT_AFTER and (self.last_alert is None or now - self.last_alert >= REALERT):
                self.last_alert = now
                mins = int((now - self.hot_since) // 60)
                self._alert(f"🌡️ GPU 가 팬 70% 로 {mins}분이 지났는데도 {HOT}°C 를 넘습니다.\n{describe(g)}\n"
                            f"GPU 사용 중: {gpu_apps()}\n로컬 모델·게임 부하를 줄이거나 케이스 통풍을 확인해 주세요.")
            return
        if t <= COOL:
            self.cool_since = self.cool_since or now
            if now - self.cool_since >= COOL_HOLD:
                log(f"식음({describe(g)}) → 팬 자동")
                self._fan(TASK_FANAUTO)
                if self.last_alert is not None:
                    self._alert(f"✅ GPU 가 식었습니다: {describe(g)}. 팬을 자동으로 돌렸습니다.")
                self.hot_since = self.last_alert = self.cool_since = None
        else:
            self.cool_since = None


def simulate(temps: list[int]) -> list[str]:
    global _SIM
    _SIM = True
    g = Guard(act=False)
    for i, t in enumerate(temps):
        g.step({"temp": t, "fan": "?", "power": "?", "util": "?", "name": "sim"}, i * POLL)
    return g.events


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--simulate")
    ap.add_argument("--test-discord", action="store_true")
    a = ap.parse_args()
    if a.simulate:
        print(json.dumps(simulate([int(x) for x in a.simulate.split(",")]), ensure_ascii=False, indent=1))
        return
    if a.test_discord:
        g = read_gpu()
        ok = notify("🧪 [시험·무음] GPU 온도 지킴이 알림 경로 확인입니다. 지금 "
                    f"{describe(g) if g else '온도 읽기 실패'}. 80°C 초과 5분 지속 시 이 DM 으로 알립니다.", silent=True)
        print("보냄" if ok else "실패")
        return
    if a.once:
        print(read_gpu())
        return
    log(f"시작 — 기준 {HOT}°C 초과 → 팬 70%, 5분 지속 시 디스코드, {CRITICAL}°C 즉시")
    guard = Guard()
    last_note = 0.0
    while True:
        now = time.time()
        g = read_gpu()
        guard.step(g, now)
        BEAT.write_text(json.dumps({"at": datetime.now().isoformat(timespec="seconds"), "gpu": g,
                                    "fan70_since": guard.hot_since}, ensure_ascii=False), encoding="utf-8")
        if g and now - last_note >= 3600:     # 한 시간에 한 줄, 평소 온도를 남긴다
            last_note = now
            log(f"평소 기록 {describe(g)}")
        time.sleep(POLL)


if __name__ == "__main__":
    main()
