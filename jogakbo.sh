#!/usr/bin/env bash
# 조각보 켜기·끄기 (리눅스·WSL). jogakbo.ps1 의 짝이다. install.sh 가 만든 .venv 의 Python 으로 서버(:port)와 디스패처를 띄운다.
#   bash jogakbo.sh [start|stop|status] [--port 9000] [--no-browser]
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
cd "$here"

action=start; port=9000; browser=1
while [ $# -gt 0 ]; do
    case "$1" in
        start|stop|status) action="$1" ;;
        --port) port="${2:?--port 다음에 번호를 적어 주세요}"; shift ;;
        --no-browser) browser=0 ;;
        *) echo "모르는 옵션: $1  (start|stop|status, --port N, --no-browser)" >&2; exit 1 ;;
    esac
    shift
done

py="$here/.venv/bin/python"
logs="$here/logs"
url="http://127.0.0.1:$port"

alive() {      # $1 = server | dispatch. pid 파일의 프로세스가 살아 있고 이 폴더의 것인지
    local f="$logs/$1.pid" pid
    [ -f "$f" ] || return 1
    pid="$(cat "$f")"
    [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null && [ "$(readlink "/proc/$pid/cwd" 2>/dev/null)" = "$here" ]
}
up() { curl -fsS -o /dev/null --max-time 2 "$url/api/health" 2>/dev/null; }

case "$action" in
status)
    if up; then echo "  서버(:$port)  : 켜짐"; else echo "  서버(:$port)  : 꺼짐"; fi
    if alive dispatch; then echo '  디스패처     : 켜짐'; else echo '  디스패처     : 꺼짐'; fi
    exit 0 ;;
stop)
    for n in server dispatch; do
        if alive "$n"; then kill "$(cat "$logs/$n.pid")" 2>/dev/null; fi
        rm -f "$logs/$n.pid"
    done
    echo '  조각보를 껐습니다.'
    exit 0 ;;
esac

[ -x "$py" ] || { echo '  먼저 install.sh 를 실행해 주세요: bash install.sh'; exit 1; }
mkdir -p "$logs"
export PYTHONIOENCODING=utf-8 PYTHONUTF8=1 API_PORT="$port"
if ! alive server; then
    nohup "$py" -u server.py >"$logs/server.log" 2>"$logs/server.err.log" </dev/null &
    echo $! >"$logs/server.pid"
fi
if ! alive dispatch; then
    nohup "$py" -u run.py dispatch daemon >"$logs/dispatch.log" 2>"$logs/dispatch.err.log" </dev/null &
    echo $! >"$logs/dispatch.pid"
fi
ok=0
for _ in $(seq 1 40); do if up; then ok=1; break; fi; sleep 0.75; done
if [ "$ok" = 0 ]; then echo '  서버가 30초 안에 뜨지 않았습니다. logs/server.err.log 를 보세요.'; exit 1; fi
echo "  조각보가 켜졌습니다: $url"
if [ "$browser" = 1 ]; then
    if grep -qi microsoft /proc/version 2>/dev/null && command -v explorer.exe >/dev/null 2>&1; then
        explorer.exe "$url" >/dev/null 2>&1 || true          # WSL: Windows 쪽 브라우저
    elif [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v xdg-open >/dev/null 2>&1; then
        xdg-open "$url" >/dev/null 2>&1 || true
    fi
fi
