#!/usr/bin/env bash
# 조각보 스튜디오 설치 (리눅스·WSL). install.ps1 의 짝이다. 이 폴더 안에만 설치한다(.venv). sudo 는 직접 하지 않는다.
#   1 Python 3.11+ 확인  2 .venv 와 패키지  3 화면 파일 확인  4 Ollama(로컬 모델) 확인·설치 여부
#   5 코드 실행 격리(bubblewrap) 확인  6 켜기
# 모델 받기·호칭·클라우드 연결은 처음 켰을 때 뜨는 '처음 설정' 창에서 한다.
#   bash install.sh [--no-ollama] [--no-start] [--yes] [--port 9000]
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
cd "$here"

no_ollama=0; no_start=0; yes=0; port=9000
while [ $# -gt 0 ]; do
    case "$1" in
        --no-ollama) no_ollama=1 ;;
        --no-start) no_start=1 ;;
        --yes|-y) yes=1 ;;
        --port) port="${2:?--port 다음에 번호를 적어 주세요}"; shift ;;
        *) echo "모르는 옵션: $1  (쓸 수 있는 것: --no-ollama --no-start --yes --port N)" >&2; exit 1 ;;
    esac
    shift
done

cyan=$'\e[36m'; yellow=$'\e[33m'; green=$'\e[32m'; off=$'\e[0m'
step() { echo; echo "${cyan}[$1/6] $2${off}"; }
warn() { echo "${yellow}  $*${off}"; }
ask() {
    [ "$yes" = 1 ] && return 0
    [ -t 0 ] || return 1                 # 묻지 못하는 곳(파이프·CI)에서는 하지 않는다
    read -r -p "  $1 (Y/n) " a
    [ -z "$a" ] || [[ "$a" =~ ^[yY] ]]
}
find_py() {
    for c in python3.13 python3.12 python3.11 python3 python; do
        if command -v "$c" >/dev/null 2>&1 &&
           "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
            echo "$c"; return 0
        fi
    done
    return 1
}

echo "${cyan}조각보 스튜디오 설치${off}"
echo "  설치 위치: $here"

step 1 'Python 3.11 이상'
if ! py="$(find_py)"; then
    warn 'Python 3.11 이상이 없습니다. 예) Ubuntu 24.04: sudo apt install python3 python3-venv'
    warn '                            Ubuntu 22.04: sudo add-apt-repository ppa:deadsnakes/ppa && sudo apt install python3.11 python3.11-venv'
    exit 1
fi
echo "  찾음: $py ($("$py" -c 'import sys; print(sys.version.split()[0])'))"

step 2 '실행 환경(.venv)과 패키지'
if [ ! -x .venv/bin/python ]; then
    if ! "$py" -m venv .venv; then
        rm -rf .venv
        v="$("$py" -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')"
        warn "venv 를 만들지 못했습니다. 예) sudo apt install python${v}-venv"
        exit 1
    fi
fi
.venv/bin/python -m pip install --upgrade pip --quiet --disable-pip-version-check
if ! .venv/bin/python -m pip install -r requirements.txt --quiet --disable-pip-version-check; then
    warn '패키지를 설치하지 못했습니다. 인터넷 연결을 확인해 주세요.'
    exit 1
fi
echo '  설치했습니다.'

step 3 '화면 파일'
if [ ! -f virtual-office/dist/index.html ]; then
    if command -v npm >/dev/null 2>&1; then
        (cd virtual-office && npm ci && npm run build)
    else
        warn '화면 파일(virtual-office/dist)이 없습니다. 릴리스 zip 을 받거나 Node.js 로 빌드해 주세요.'
        exit 1
    fi
fi
echo '  있습니다.'

step 4 '로컬 모델(Ollama) - 선택'
if command -v ollama >/dev/null 2>&1; then
    echo '  설치돼 있습니다. 모델은 처음 설정 창에서 받습니다.'
elif grep -qi microsoft /proc/version 2>/dev/null && [ "$no_ollama" = 0 ]; then
    # WSL: Windows 쪽에 깐 Ollama 를 서버가 스스로 찾는다(resolv.conf 의 Windows 주소). 리눅스에 또 깔 필요가 없다
    echo '  WSL 입니다. Windows 에 Ollama 가 있으면 그것을 씁니다(https://ollama.com 에서 Windows 판).'
elif [ "$no_ollama" = 0 ] && ask 'Ollama(무료, 내 PC 에서 모델을 돌리는 프로그램)가 없습니다. 설치할까요? sudo 암호를 물을 수 있습니다'; then
    # 공식 설치 스크립트. 실패해도 설치는 계속하고, 됐는지는 처음 설정 창이 다시 본다
    curl -fsSL https://ollama.com/install.sh | sh || warn 'Ollama 설치가 끝나지 않았습니다. 나중에 https://ollama.com 에서 설치할 수 있습니다.'
else
    echo '  건너뜁니다. 나중에 https://ollama.com 에서 설치할 수 있습니다. 없으면 API 키나 구독을 연결해 씁니다.'
fi

step 5 '코드 실행 격리(bubblewrap) - 선택'
if command -v bwrap >/dev/null 2>&1 && bwrap --ro-bind / / --unshare-all --die-with-parent true 2>/dev/null; then
    echo '  있습니다. 에이전트가 쓴 코드는 작업 폴더 밖을 못 보고 네트워크도 막힌 채 돕니다.'
elif command -v bwrap >/dev/null 2>&1; then
    # Ubuntu 24.04 등은 AppArmor 로 사용자 이름공간을 막는다. 깔려 있어도 격리를 만들지 못한다
    echo '  bubblewrap 은 있지만 이 시스템이 격리를 막습니다. 에이전트가 코드를 돌리는 기능만 멈춥니다.'
    echo '  (Ubuntu 24.04 라면 AppArmor 의 사용자 이름공간 제한 때문입니다. 나머지 기능은 그대로 씁니다.)'
else
    echo '  없습니다. 에이전트가 코드를 돌리는 기능만 멈춥니다(격리 없이는 돌리지 않습니다).'
    echo '  쓰려면: sudo apt install bubblewrap'
fi

step 6 '켜기'
chmod +x jogakbo.sh 2>/dev/null || true
if [ "$no_start" = 1 ]; then
    echo "  나중에 켜려면: bash \"$here/jogakbo.sh\" start"
else
    bash "$here/jogakbo.sh" start --port "$port"
fi
echo
echo "${green}설치를 마쳤습니다. 처음 켜면 \"처음 설정\" 창이 무엇이 준비됐는지 보여 줍니다.${off}"
echo "  켜기·끄기·상태: bash jogakbo.sh start | stop | status"
