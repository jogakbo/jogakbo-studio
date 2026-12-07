"""운영체제 수준 격리 실행 — 에이전트가 쓴 파이썬을 Windows AppContainer + 작업 묶음(Job) 안에서 돌린다.

11-26 연구 2호 보고서의 한계 "run_python 은 OS 격리가 아니다(지시로만 막음)" 를 막는다.

무엇이 막히나 (지시가 아니라 운영체제가 막는다)
  - 파일: 이 컨테이너 SID 에 권한을 준 곳만 쓸 수 있다 = 작업 폴더 하나. 사용자 폴더·D: 의 다른
    폴더(.env 포함)는 읽기도 막힌다(ALL APPLICATION PACKAGES 에 열린 시스템 폴더만 읽힘).
  - 네트워크: 능력(capability)을 하나도 주지 않아 바깥·loopback(127.0.0.1 의 조각보 스튜디오·Ollama) 모두 막힌다.
  - 레지스트리·다른 프로세스: AppContainer 토큰(낮은 무결성)이라 사용자 영역에 쓰지 못한다.
  - 자원: Job 으로 프로세스 수·메모리·시간을 묶고, 실행기가 끝나면 손주 프로세스까지 함께 죽인다.

무엇이 안 막히나
  - CPU 를 120초 동안 다 쓰는 것, 출력 파일을 크게 쓰는 것(작업 폴더 크기 상한은 없음 — 출력만 50MB 에서 끊는다).
  - 시스템 폴더(C:\\Windows 등) 읽기 — 원래 모든 앱에 열려 있다.

권한을 바꾸는 곳은 두 군데뿐: 파이썬 설치 폴더에 이 컨테이너의 읽기·실행(처음 한 번), 작업 폴더에 수정.
되돌리기: icacls <폴더> /remove *<SID> /T, 프로필은 DeleteAppContainerProfile(NAME).
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from pathlib import Path

NAME = "mt.codetask.sandbox"
OUT_MAX = 50 * 1024 * 1024
PROC_MAX = 16
MEM_MAX = 4 * 1024 ** 3

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_adv = ctypes.WinDLL("advapi32", use_last_error=True)
_uenv = ctypes.WinDLL("userenv", use_last_error=True)
_ole = ctypes.WinDLL("ole32")

_k32.CreateProcessW.argtypes = [wt.LPCWSTR, wt.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wt.BOOL, wt.DWORD,
                                ctypes.c_void_p, wt.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p]
_k32.InitializeProcThreadAttributeList.argtypes = [ctypes.c_void_p, wt.DWORD, wt.DWORD, ctypes.POINTER(ctypes.c_size_t)]
_k32.UpdateProcThreadAttribute.argtypes = [ctypes.c_void_p, wt.DWORD, ctypes.c_size_t, ctypes.c_void_p,
                                           ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p]
_k32.DeleteProcThreadAttributeList.argtypes = [ctypes.c_void_p]
_k32.CreateJobObjectW.restype = wt.HANDLE
_k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wt.LPCWSTR]
_k32.SetInformationJobObject.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
_k32.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
_k32.TerminateJobObject.argtypes = [wt.HANDLE, wt.UINT]
_k32.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
_k32.ResumeThread.argtypes = [wt.HANDLE]
_k32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
_k32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
_k32.CloseHandle.argtypes = [wt.HANDLE]
_uenv.CreateAppContainerProfile.argtypes = [wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, ctypes.c_void_p, wt.DWORD,
                                            ctypes.POINTER(ctypes.c_void_p)]
_uenv.CreateAppContainerProfile.restype = ctypes.c_long
_uenv.DeriveAppContainerSidFromAppContainerName.argtypes = [wt.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
_uenv.DeriveAppContainerSidFromAppContainerName.restype = ctypes.c_long
_uenv.GetAppContainerFolderPath.argtypes = [wt.LPCWSTR, ctypes.POINTER(wt.LPWSTR)]
_uenv.GetAppContainerFolderPath.restype = ctypes.c_long
_adv.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wt.LPWSTR)]
_k32.LocalFree.argtypes = [ctypes.c_void_p]
_ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]


class _SECURITY_CAPABILITIES(ctypes.Structure):
    _fields_ = [("AppContainerSid", ctypes.c_void_p), ("Capabilities", ctypes.c_void_p),
                ("CapabilityCount", wt.DWORD), ("Reserved", wt.DWORD)]


class _STARTUPINFOW(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("lpReserved", wt.LPWSTR), ("lpDesktop", wt.LPWSTR), ("lpTitle", wt.LPWSTR),
                ("dwX", wt.DWORD), ("dwY", wt.DWORD), ("dwXSize", wt.DWORD), ("dwYSize", wt.DWORD),
                ("dwXCountChars", wt.DWORD), ("dwYCountChars", wt.DWORD), ("dwFillAttribute", wt.DWORD),
                ("dwFlags", wt.DWORD), ("wShowWindow", wt.WORD), ("cbReserved2", wt.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", wt.HANDLE), ("hStdOutput", wt.HANDLE),
                ("hStdError", wt.HANDLE)]


class _STARTUPINFOEXW(ctypes.Structure):
    _fields_ = [("StartupInfo", _STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]


class _PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wt.HANDLE), ("hThread", wt.HANDLE), ("dwProcessId", wt.DWORD), ("dwThreadId", wt.DWORD)]


class _BASIC_LIMIT(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wt.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wt.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wt.DWORD), ("SchedulingClass", wt.DWORD)]


class _EXT_LIMIT(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _BASIC_LIMIT), ("IoInfo", ctypes.c_uint64 * 6),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


class SandboxError(RuntimeError):
    pass


_lock = threading.Lock()
_state: dict = {}


def _sid() -> tuple[ctypes.c_void_p, str]:
    """컨테이너 프로필을 (없으면) 만들고 SID 를 돌려준다. 사용자 단위라 관리자 권한이 필요 없다."""
    if "sid" in _state:
        return _state["sid"], _state["sid_str"]
    psid = ctypes.c_void_p()
    hr = _uenv.CreateAppContainerProfile(NAME, "MT codetask sandbox", "조각보 스튜디오 코드 작업 격리 실행", None, 0,
                                         ctypes.byref(psid))
    if hr != 0:
        if (hr & 0xFFFFFFFF) != 0x800700B7:          # 이미 있음
            raise SandboxError(f"CreateAppContainerProfile 실패 0x{hr & 0xFFFFFFFF:08X}")
        hr = _uenv.DeriveAppContainerSidFromAppContainerName(NAME, ctypes.byref(psid))
        if hr != 0:
            raise SandboxError(f"DeriveAppContainerSid 실패 0x{hr & 0xFFFFFFFF:08X}")
    s = wt.LPWSTR()
    if not _adv.ConvertSidToStringSidW(psid, ctypes.byref(s)):
        raise SandboxError(f"ConvertSidToStringSid 실패 {ctypes.get_last_error()}")
    sid_str = s.value
    _k32.LocalFree(s)
    _state.update(sid=psid, sid_str=sid_str)
    return psid, sid_str


def container_folder() -> Path:
    """컨테이너 자기 폴더(%LOCALAPPDATA%\\Packages\\<NAME>\\AC) — TEMP 로 쓴다."""
    _, sid_str = _sid()
    p = wt.LPWSTR()
    hr = _uenv.GetAppContainerFolderPath(sid_str, ctypes.byref(p))
    if hr != 0:
        raise SandboxError(f"GetAppContainerFolderPath 실패 0x{hr & 0xFFFFFFFF:08X}")
    path = Path(p.value)
    _ole.CoTaskMemFree(p)
    return path


def _grant(path: Path, perm: str, recursive: bool):
    _, sid_str = _sid()
    argv = ["icacls", str(path), "/grant", f"*{sid_str}:(OI)(CI){perm}", "/C", "/Q"] + (["/T"] if recursive else [])
    r = subprocess.run(argv, capture_output=True, text=True, encoding="mbcs", errors="replace",
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise SandboxError(f"icacls 실패({path}): {(r.stdout + r.stderr).strip()[:300]}")


def python_exe() -> Path:
    """가상환경 런처가 아니라 바탕 파이썬을 쓴다 — 런처는 바탕 파이썬을 다시 띄워서 읽을 폴더가 둘로 는다."""
    return Path(sys.base_prefix) / "python.exe"


def prepare() -> str:
    """처음 한 번: 파이썬 설치 폴더에 읽기·실행. 표시 파일로 다시 하지 않는다."""
    with _lock:
        if _state.get("ready"):
            return _state["sid_str"]
        _, sid_str = _sid()
        base = Path(sys.base_prefix)
        mark = container_folder() / f"py-granted-{zlib.crc32(str(base).lower().encode()):08x}.txt"  # hash() 는 프로세스마다 달라 매번 34초씩 다시 줬다
        if not mark.exists():
            _grant(base, "RX", recursive=True)
            mark.write_text(str(base), encoding="utf-8")
        tmp = container_folder() / "Temp"
        tmp.mkdir(exist_ok=True)
        _state["ready"] = True
        return sid_str


def _env_block(env: dict) -> ctypes.Array:
    s = "".join(f"{k}={v}\0" for k, v in sorted(env.items(), key=lambda kv: kv[0].upper())) + "\0"
    return ctypes.create_unicode_buffer(s, len(s))


def run(argv: list[str], cwd: Path, timeout: float, extra_env: dict | None = None) -> tuple[int | None, str, str]:
    """격리해서 실행한다. (종료 코드 | 시간 초과면 None, stdout, stderr). 준비가 안 되면 SandboxError."""
    sid_str = prepare()
    psid, _ = _sid()
    cwd = Path(cwd).resolve()
    _grant(cwd, "M", recursive=True)                       # 작업 폴더만 쓰기 가능
    sysroot = os.environ.get("SYSTEMROOT", r"C:\Windows")
    tmp = container_folder() / "Temp"
    env = {"SYSTEMROOT": sysroot, "WINDIR": sysroot, "TEMP": str(tmp), "TMP": str(tmp),
           "PATH": f"{Path(sys.base_prefix)};{sysroot}\\System32", "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    # AppContainer 로 띄울 때 CreateProcess 가 LOCALAPPDATA·TEMP 등을 컨테이너 폴더로 바꿔 쓴다 —
    # 이 변수들이 없으면 오류 203(ERROR_ENVVAR_NOT_FOUND)로 실패한다(11-27 확인). 값은 어차피 바뀐다.
    for k in ("USERPROFILE", "LOCALAPPDATA", "APPDATA", "HOMEDRIVE", "HOMEPATH", "USERNAME", "PROGRAMDATA"):
        if os.environ.get(k):
            env[k] = os.environ[k]
    env.update(extra_env or {})

    import msvcrt
    outd = Path(tempfile.mkdtemp(prefix="mt-sbx-"))        # 출력은 작업 폴더 밖 — 모델 목록에 안 보이게
    fo = open(outd / "out", "wb")
    fe = open(outd / "err", "wb")
    fi = open(os.devnull, "rb")
    hs = [msvcrt.get_osfhandle(f.fileno()) for f in (fi, fo, fe)]
    for h in hs:
        os.set_handle_inheritable(h, True)

    caps = _SECURITY_CAPABILITIES(psid, None, 0, 0)        # 능력 0개 = 네트워크 없음
    handles = (wt.HANDLE * 3)(*hs)
    size = ctypes.c_size_t()
    _k32.InitializeProcThreadAttributeList(None, 2, 0, ctypes.byref(size))
    attr = ctypes.create_string_buffer(size.value)
    job = pi = None
    try:
        if not _k32.InitializeProcThreadAttributeList(attr, 2, 0, ctypes.byref(size)):
            raise SandboxError(f"InitializeProcThreadAttributeList {ctypes.get_last_error()}")
        if not _k32.UpdateProcThreadAttribute(attr, 0, 0x00020009, ctypes.byref(caps), ctypes.sizeof(caps), None, None):
            raise SandboxError(f"SECURITY_CAPABILITIES {ctypes.get_last_error()}")
        if not _k32.UpdateProcThreadAttribute(attr, 0, 0x00020002, handles, ctypes.sizeof(handles), None, None):
            raise SandboxError(f"HANDLE_LIST {ctypes.get_last_error()}")   # 실행기의 다른 핸들은 물려주지 않는다

        si = _STARTUPINFOEXW()
        si.StartupInfo.cb = ctypes.sizeof(si)
        si.StartupInfo.dwFlags = 0x100                       # STARTF_USESTDHANDLES
        si.StartupInfo.hStdInput, si.StartupInfo.hStdOutput, si.StartupInfo.hStdError = hs
        si.lpAttributeList = ctypes.cast(attr, ctypes.c_void_p)
        pi = _PROCESS_INFORMATION()
        cmd = ctypes.create_unicode_buffer(subprocess.list2cmdline(argv))
        flags = 0x00080000 | 0x00000004 | 0x08000000 | 0x00000400   # EXTENDED_STARTUPINFO | SUSPENDED | NO_WINDOW | UNICODE_ENV
        envb = _env_block(env)
        if not _k32.CreateProcessW(None, cmd, None, None, True, flags, envb, str(cwd), ctypes.byref(si), ctypes.byref(pi)):
            raise SandboxError(f"CreateProcess 실패 {ctypes.get_last_error()}")

        job = _k32.CreateJobObjectW(None, None)
        lim = _EXT_LIMIT()
        lim.BasicLimitInformation.LimitFlags = 0x2000 | 0x0008 | 0x0200 | 0x0400  # KILL_ON_CLOSE·프로세스 수·메모리·예외 시 종료
        lim.BasicLimitInformation.ActiveProcessLimit = PROC_MAX
        lim.JobMemoryLimit = MEM_MAX
        ui = wt.DWORD(0xFF)                                  # 클립보드·데스크톱·전역 원자·시스템 설정·종료 막기
        if not (job and _k32.SetInformationJobObject(job, 9, ctypes.byref(lim), ctypes.sizeof(lim))
                and _k32.SetInformationJobObject(job, 4, ctypes.byref(ui), ctypes.sizeof(ui))
                and _k32.AssignProcessToJobObject(job, pi.hProcess)):
            err = ctypes.get_last_error()
            _k32.TerminateProcess(pi.hProcess, 1)
            raise SandboxError(f"Job 설정 실패 {err}")
        _k32.ResumeThread(pi.hThread)

        deadline = time.monotonic() + timeout
        code: int | None = None
        while True:
            if _k32.WaitForSingleObject(pi.hProcess, 250) == 0:
                c = wt.DWORD()
                _k32.GetExitCodeProcess(pi.hProcess, ctypes.byref(c))
                code = ctypes.c_int32(c.value).value
                break
            if time.monotonic() > deadline:
                break
            if (outd / "out").stat().st_size + (outd / "err").stat().st_size > OUT_MAX:
                code = -2
                break
        _k32.TerminateJobObject(job, 1)                     # 남은 손주 프로세스까지
    finally:
        if job:
            _k32.CloseHandle(job)
        if pi is not None:
            for h in (pi.hProcess, pi.hThread):
                if h:
                    _k32.CloseHandle(h)
        _k32.DeleteProcThreadAttributeList(attr)
        for f in (fi, fo, fe):
            f.close()
    out = (outd / "out").read_bytes().decode("utf-8", "replace")
    err = (outd / "err").read_bytes().decode("utf-8", "replace")
    if code == -2:
        err += f"\n[실행기] 출력이 {OUT_MAX // 1024 // 1024}MB 를 넘어 멈췄다"
    try:
        for f in outd.iterdir():
            f.unlink()
        outd.rmdir()
    except OSError:
        pass
    return code, out, err
