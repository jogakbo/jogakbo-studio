#!/usr/bin/env bash
# 컨테이너 시작 (Dockerfile 의 CMD).
# 조각보는 데이터를 프로그램 폴더 곳곳에 쓴다(departments/*/agents, shared_memory/store·tasks·evt-*, workspace, .env …).
# 그래서 프로그램 전체를 볼륨(/data/app)에서 돌리고, 새 이미지가 오면 **이미지에 든 파일(코드)만** 덮어쓴다.
# 이미지에 없는 파일 = 내가 만든 데이터라 건드리지 않는다. 기본 에이전트는 처음 한 번만 놓는다(고치거나 지운 것을 되살리지 않게).
set -uo pipefail
src=/opt/jogakbo
app=/data/app
mkdir -p "$app" "$HOME"
rsync -a --exclude '/departments/*/agents/' "$src/" "$app/"
if [ ! -e "$app/.agents-seeded" ]; then
    rsync -a --ignore-existing "$src/departments/" "$app/departments/"
    touch "$app/.agents-seeded"
fi
cd "$app"

# 서버와 디스패처를 함께 띄우고, 하나가 죽으면 컨테이너를 끝내 재시작(restart: unless-stopped)에 맡긴다
python -u run.py dispatch daemon &
disp=$!
python -u server.py &
srv=$!
trap 'kill $srv $disp 2>/dev/null; wait' TERM INT
wait -n $srv $disp
code=$?
kill $srv $disp 2>/dev/null
wait
exit $code
