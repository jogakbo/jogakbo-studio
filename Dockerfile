# 조각보 스튜디오 (리눅스 컨테이너). Windows 설치판(install.ps1)이 기본이고, 이것은 리눅스·서버·개발용 두 번째 길이다.
#   docker compose up -d   → http://127.0.0.1:9000
# 로컬 모델(Ollama)은 PC 에 깔린 것을 host.docker.internal 로 쓴다.
# 내 데이터는 /data 볼륨에 남는다: 프로그램이 /data/app 에서 돌고, 새 이미지는 코드만 덮어쓴다(docker-start.sh).

FROM node:20-slim AS ui
WORKDIR /ui
COPY virtual-office/package.json virtual-office/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY virtual-office/ ./
RUN npm run build

FROM python:3.11-slim
# bubblewrap: 에이전트가 쓴 코드를 격리해 돌린다(integrations/sandbox_linux.py). 없으면 그 기능만 멈춘다
RUN apt-get update \
 && apt-get install -y --no-install-recommends bubblewrap curl git rsync \
 && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 1000 jogakbo
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
COPY . /opt/jogakbo
COPY --from=ui /ui/dist /opt/jogakbo/virtual-office/dist
RUN mkdir -p /data && chown jogakbo:jogakbo /data
ENV PYTHONUTF8=1 PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1 \
    HOME=/data/home API_PORT=9000 MT_BIND_HOST=0.0.0.0 \
    OLLAMA_BASE_URL=http://host.docker.internal:11434
USER jogakbo
WORKDIR /data
EXPOSE 9000
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
  CMD curl -fsS http://127.0.0.1:9000/api/health >/dev/null || exit 1
CMD ["bash", "/opt/jogakbo/docker-start.sh"]
