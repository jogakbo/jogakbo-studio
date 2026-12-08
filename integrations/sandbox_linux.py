"""운영체제 수준 격리 실행 (리눅스) — 에이전트가 쓴 파이썬을 bubblewrap(bwrap) 안에서 돌린다.

sandbox_win.py(AppContainer + Job)의 리눅스 짝이다. 함수 모양(python_exe·run·SandboxError)이 같아서
codetask.py 는 운영체제만 보고 둘 중 하나를 고른다 (12-08).

무엇이 막히나 (지시가 아니라 커널 이름공간이 막는다)
  - 파일: 작업 폴더 하나만 쓰기로 보인다. 홈·조각보 폴더(.env 포함)·다른 사용자 파일은 아예 보이지 않는다.
    시스템 폴더(/usr, /etc 등)와 파이썬 설치 폴더는 읽기 전용으로만 보인다.
  - 네트워크: 새 네트워크 이름공간이라 바깥·loopback(조각보 스튜디오·Ollama) 모두 막힌다.
  - 프로세스: 새 PID 이름공간이라 다른 프로세스가 보이지 않고, 실행기가 끝나면 함께 죽는다(--die-with-parent).
  - 자원: 프로세스 수·메모리(주소 공간)·출력 크기를 rlimit 로 묶는다.

무엇이 안 막히나
  - CPU 를 제한 시간 동안 다 쓰는 것, 작업 폴더에 큰 파일을 쓰는 것(출력 파일 하나는 50MB 상한).
  - 시스템 폴더 읽기 — 원래 모든 사용자에게 열려 있다.

bwrap 이 없거나(sudo apt install bubblewrap) 커널이 사용자 이름공간을 막으면 SandboxError —
codetask 는 격리 없이 돌리지 않는다(닫힌 채 실패). 끄는 스위치는 MT_CODETASK_SANDBOX=off 하나.
"""
from __future__ import annotations

import os
import resource
import shutil
import subprocess
import sys
from pathlib import Path

OUT_MAX = 50 * 1024 * 1024
PROC_MAX = 32            # 안에서 새로 띄울 수 있는 프로세스·스레드 수
MEM_MAX = 4 * 1024 ** 3

# 읽기 전용으로 보여 줄 시스템 폴더. 없는 것은 건너뛴다(배포판마다 다르다).
RO_DIRS = ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32", "/etc")


class SandboxError(RuntimeError):
    pass


def bwrap() -> str:
    exe = shutil.which("bwrap")
    if not exe:
        raise SandboxError("bubblewrap(bwrap) 이 없습니다 — sudo apt install bubblewrap")
    return exe


def python_exe() -> Path:
    """가상 환경이 아닌 원래 파이썬(윈도와 같다 — 에이전트 코드에 조각보 패키지를 보이지 않는다)."""
    for name in (f"python{sys.version_info[0]}.{sys.version_info[1]}", "python3", "python"):
        p = Path(sys.base_prefix) / "bin" / name
        if p.exists():
            return p
    return Path(sys.executable)


def _binds(cwd: Path) -> list[str]:
    args: list[str] = []
    for d in RO_DIRS:
        if os.path.islink(d):                         # 병합된 /usr 배포판: /bin → usr/bin
            args += ["--symlink", os.readlink(d), d]
        elif os.path.isdir(d):
            args += ["--ro-bind", d, d]
    base = Path(sys.base_prefix).resolve()
    if not any(str(base) == d or str(base).startswith(d + "/") for d in RO_DIRS):
        args += ["--ro-bind", str(base), str(base)]   # /opt/python 같은 따로 깐 파이썬
    args += ["--bind", str(cwd), str(cwd)]
    return args


# 프로세스 수 한도는 bwrap 안(새 사용자 이름공간)에서 건다. 바깥에서 걸면 커널이 같은 uid 의 프로세스를
# 컨테이너·WSL 을 가리지 않고 다 세어(서버 스레드, WSL 의 다른 프로그램) bwrap 이 'Resource temporarily
# unavailable' 로 못 떴다(12-08 Docker 실측). 이름공간 안에서는 그 안의 것만 센다(커널 5.14+).
_LAUNCH = ("import os, resource, sys; n = int(sys.argv[1]); "
           "resource.setrlimit(resource.RLIMIT_NPROC, (n, n)); os.execv(sys.argv[2], sys.argv[2:])")


def _limits():                                        # 자식(bwrap 과 그 안) 프로세스에서 돈다
    resource.setrlimit(resource.RLIMIT_AS, (MEM_MAX, MEM_MAX))
    resource.setrlimit(resource.RLIMIT_FSIZE, (OUT_MAX, OUT_MAX))
    os.setsid()


def run(argv: list[str], cwd: Path, timeout: float, extra_env: dict | None = None) -> tuple[int | None, str, str]:
    """격리해서 실행한다. (종료 코드 | 시간 초과면 None, stdout, stderr). 준비가 안 되면 SandboxError."""
    cwd = Path(cwd).resolve()
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(cwd), "TMPDIR": "/tmp", "LANG": "C.UTF-8",
           "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", **(extra_env or {})}
    # /tmp 를 먼저 비우고 작업 폴더를 그 위에 붙인다 — 거꾸로면 /tmp 아래 작업 폴더가 가려진다(12-08)
    cmd = [bwrap(), "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", *_binds(cwd),
           "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
           *[x for k, v in env.items() for x in ("--setenv", k, v)],
           "--chdir", str(cwd), "--", argv[0], "-c", _LAUNCH, str(PROC_MAX), *argv]
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, preexec_fn=_limits)
    except OSError as exc:
        raise SandboxError(f"bwrap 을 띄우지 못했습니다: {exc}") from exc
    try:
        out, err = p.communicate(timeout=timeout)
        code: int | None = p.returncode
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, 9)
        except OSError:
            p.kill()
        out, err = p.communicate()
        code = None
    out_s = out.decode("utf-8", "replace")
    err_s = err.decode("utf-8", "replace")
    # bwrap 자신이 실패하면(이름공간 금지 등) 'bwrap: ...' 한 줄과 코드 1 — 격리가 안 된 것이니 실행 오류가 아니다
    if code not in (None, 0) and err_s.startswith("bwrap:") and not out_s:
        raise SandboxError(err_s.strip().splitlines()[0])
    return code, out_s, err_s
