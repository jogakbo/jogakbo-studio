#!/usr/bin/env python3
"""조각보가 죽었는지 보고, 죽었으면 되살린다.

보보에는 5분마다 도는 워치독이 있는데 조각보에는 없었다. 그래서 서버가
죽으면 자율 프로젝트가 조용히 멈추고, 화면은 "백엔드 미연결"만 띄운 채
아무도 모르는 상태로 남았다. 실제로 오늘 서버·디스패처·UI 가 모두 꺼진 채
발견됐다.

작업 스케줄러가 5분마다 부른다. 살아 있으면 아무 말도 하지 않고, 되살렸을
때만 텔레그램으로 알린다 — 조용한 경보는 읽히지 않는다.

    python scripts/watchdog_myungtech.py          # 점검하고 필요하면 되살림
    python scripts/watchdog_myungtech.py --check  # 상태만 보고 아무것도 안 함
"""
from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "logs" / "watchdog.log"
STATE = ROOT / "logs" / "watchdog.state.json"

# 사람이 일부러 내렸다는 표시. STOP.bat 이 만들고 START.bat 이 지운다.
# 이게 없으면 "전체 종료" 를 눌러도 5분 뒤 워치독이 그대로 되살려서,
# 끈 것이 계속 다시 켜지는 것처럼 보인다.
STOP_FLAG = ROOT / "logs" / "watchdog.stop"

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

# (표시명, 포트, 창 제목, 실행 명령)
SERVICES = [
    ("API 서버", 9000, "mt-server", f'cd /d {ROOT} && python server.py'),
    ("UI", 5174, "mt-vite", f'cd /d {ROOT}\\virtual-office && npm run dev'),
]
# 디스패처는 포트를 쓰지 않는다. 프로세스 명령줄로 찾는다.
DISPATCH_TITLE = "mt-dispatch"
DISPATCH_CMD = f'cd /d {ROOT} && python run.py dispatch daemon'
DISPATCH_MATCH = "dispatch daemon"

# 같은 서비스를 계속 되살리기만 하면 고쳐지지 않는다. 연속 실패가 이만큼
# 쌓이면 되살리기를 멈추고 사람을 부른다 — 보보 supervisor 와 같은 규칙.
GIVE_UP_AFTER = 6

# **콘솔 창을 띄우지 않는다.**
#
# 이 스크립트는 작업 스케줄러가 `pythonw.exe` 로 부른다. pythonw 에는 콘솔이
# 없는데, 콘솔이 없는 프로세스가 콘솔 프로그램(wmic·cmd)을 띄우면 윈도가
# **새 콘솔을 만들고 그 창을 화면에 보여 준다.** 5분마다 cmd 창이 떴다
# 사라지던 것이 이것이다(실측: 플래그 없이 2개, 플래그 주면 1개 — 늘어난
# 하나가 보이는 창이었다).
#
# 콘솔을 가진 부모(예: START.bat 이 띄운 서버)에서는 자식이 그 콘솔을
# 물려받아 창이 생기지 않는다. 그래서 이 문제는 pythonw 로 도는 쪽에만 있다.
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def log(msg: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass
    print(line)


def port_open(port: int, host: str = "127.0.0.1") -> bool:
    """127.0.0.1 로 본다. localhost 는 ::1 이 먼저라 IPv4 바인드를 못 찾는다."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1.5)
        return s.connect_ex((host, port)) == 0


def dispatcher_alive() -> bool:
    try:
        out = subprocess.run(
            ["wmic", "process", "where", "name='python.exe'", "get", "commandline"],
            capture_output=True, text=True, timeout=20, errors="replace",
            creationflags=CREATE_NO_WINDOW).stdout
    except Exception:  # noqa: BLE001
        return True      # 확인할 수 없으면 건드리지 않는다
    return DISPATCH_MATCH in (out or "")


def start(title: str, command: str) -> None:
    """창 없이 띄운다. START.BAT 과 같은 방식이어야 한다.

    예전에는 start "제목" /min 으로 띄웠다. 최소화일 뿐 작업 표시줄에는
    그대로 남아, 워치독이 되살릴 때마다 창이 하나씩 늘었다. 이제 둘 다
    runbg.vbs 로 띄우므로 창이 생기지 않는다 — 대신 제목이 없으니
    STOP 은 명령줄로 찾아 죽인다(STOP.bat 참고).
    """
    vbs = ROOT / "scripts" / "runbg.vbs"
    log = f'>> {ROOT}\logs\{title}.log 2>&1'
    # shell=True 는 cmd.exe 를 하나 더 거친다 — 그 cmd 가 보이는 창이 된다.
    # wscript 를 바로 부르고, 그래도 혹시 모르니 창 금지 플래그를 준다.
    subprocess.Popen(
        ["wscript", "//nologo", str(vbs), f'cmd /c {command} {log}'],
        cwd=str(ROOT), creationflags=CREATE_NO_WINDOW)


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def save_state(d: dict) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def notify(text: str) -> None:
    try:
        sys.path.insert(0, str(ROOT))
        from shared_memory import notify as n
        n.send(text, quiet=True)
    except Exception as exc:  # noqa: BLE001
        log(f"알림 실패(무시): {exc}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="상태만 보고 되살리지 않는다")
    args = ap.parse_args()

    # GPU 온도 지킴이는 스튜디오를 내려도 돈다(화재 방지라 STOP 과 무관).
    gpu = ensure_gpu_guard(revive=not args.check)
    if args.check:
        print("GPU 지킴이:", gpu)

    if STOP_FLAG.exists() and not args.check:
        # 사람이 내린 것은 되살리지 않는다. 조용히 빠진다 — 5분마다
        # "내려가 있습니다" 를 알리면 그게 더 성가시다.
        return 0

    state = load_state()
    fails = dict(state.get("fails") or {})
    down: list[str] = []
    revived: list[str] = []
    gave_up: list[str] = []

    checks = [(name, port_open(port), title, cmd) for name, port, title, cmd in SERVICES]
    checks.append(("디스패처", dispatcher_alive(), DISPATCH_TITLE, DISPATCH_CMD))

    for name, alive, title, cmd in checks:
        if alive:
            fails.pop(name, None)
            continue
        down.append(name)
        n = int(fails.get(name, 0)) + 1
        fails[name] = n
        if args.check:
            continue
        if n > GIVE_UP_AFTER:
            gave_up.append(name)
            continue
        log(f"{name} 정지 감지 — 재시작 (연속 {n}회)")
        start(title, cmd)
        revived.append(name)

    save_state({"fails": fails, "at": time.time()})

    if args.check:
        print("정지:", ", ".join(down) if down else "없음")
        if STOP_FLAG.exists():
            print("(사람이 내린 상태 — 되살리지 않습니다. 켜려면 1. 전체 시작.bat)")
        return 0

    if gave_up:
        notify("🔴 [조각보] 되살리기 포기\n\n"
               + ", ".join(gave_up)
               + f"\n{GIVE_UP_AFTER}회 연속으로 다시 죽었습니다. 재시작으로 고쳐질 문제가 "
                 "아닙니다. logs/watchdog.log 를 보세요.")
    elif revived:
        # 살아난 것을 확인하고 알린다. 띄우자마자 알리면 실패해도 성공처럼 보인다.
        time.sleep(12)
        still = [n for n, _, _, _ in checks if n in revived and not _alive(n)]
        ok = [n for n in revived if n not in still]
        msg = "🔄 [조각보] 재시작"
        if ok:
            msg += "\n\n되살림: " + ", ".join(ok)
        if still:
            msg += "\n아직 죽어 있음: " + ", ".join(still)
        notify(msg)
    return 0


GPU_BEAT = ROOT / "logs" / "gpu_guard.heartbeat"
GPU_STALE = 90          # 지킴이는 10초마다 심장박동을 쓴다


def ensure_gpu_guard(revive: bool) -> str:
    """scripts/gpu_guard.py 가 살아 있게 둔다. 판정은 심장박동 파일 나이."""
    try:
        age = time.time() - GPU_BEAT.stat().st_mtime
    except OSError:
        age = None
    if age is not None and age < GPU_STALE:
        return f"정상(심장박동 {int(age)}초 전)"
    try:
        out = subprocess.run(
            ["wmic", "process", "where", "name='python.exe' or name='pythonw.exe'", "get", "commandline"],
            capture_output=True, text=True, timeout=20, errors="replace",
            creationflags=CREATE_NO_WINDOW).stdout or ""
    except Exception:  # noqa: BLE001
        out = ""
    if "gpu_guard.py" in out:
        log(f"GPU 지킴이 프로세스는 있는데 심장박동이 멈춤({age and int(age)}초) — 중복으로 띄우지 않음")
        return "멈춤(프로세스는 있음)"
    if not revive:
        return "꺼짐"
    log("GPU 지킴이 꺼짐 — 시작")
    start("mt-gpuguard", f'cd /d {ROOT} && python -u scripts\\gpu_guard.py')
    return "시작함"


def _alive(name: str) -> bool:
    for n, port, _, _ in SERVICES:
        if n == name:
            return port_open(port)
    return dispatcher_alive()


if __name__ == "__main__":
    raise SystemExit(main())
