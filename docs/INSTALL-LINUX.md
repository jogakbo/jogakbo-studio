# 조각보 스튜디오 설치 (리눅스 · WSL · Docker)

기본은 Windows 설치판입니다([INSTALL.md](INSTALL.md)). 이 문서는 리눅스 PC, Windows 의 WSL, 서버에 두고 쓰는 두 번째 길입니다.
두 가지 중 하나를 고르면 됩니다.

| | 이럴 때 | 필요한 것 |
|---|---|---|
| **A. 설치 스크립트** | 리눅스 PC·WSL 에서 바로 | Python 3.11 이상 |
| **B. Docker** | 서버에 두거나, PC 를 깨끗이 두고 싶을 때 | Docker (Compose 포함) |

확인한 곳: Ubuntu 24.04 컨테이너(Python 3.12), Docker Desktop(WSL2), python:3.11-slim, GitHub 우분투 26.04 서버. 시험 111개가 리눅스에서도 통과합니다.

## A. 설치 스크립트

설치판 zip 을 풀거나 저장소를 받은 폴더에서:

```bash
bash install.sh
```

여섯 단계를 차례로 합니다. `sudo` 는 스크립트가 직접 하지 않고, 필요하면 할 명령을 알려 줍니다.

| 단계 | 하는 일 | 없으면 |
|---|---|---|
| 1 Python 3.11 이상 | `python3.13` ~ `python3` 을 찾습니다 | 설치 명령을 알려 줍니다(Ubuntu 22.04 는 deadsnakes PPA) |
| 2 실행 환경 | 폴더 안에 `.venv` 를 만들고 `requirements.txt` 를 설치합니다 | `python3-venv` 가 없으면 설치 명령을 알려 줍니다 |
| 3 화면 파일 | `virtual-office/dist` 가 있는지 봅니다 | 설치판 zip 에는 들어 있습니다. 저장소에서 받았으면 Node.js(20.19 이상 또는 22.12 이상)로 빌드합니다 |
| 4 Ollama (선택) | 로컬 모델 프로그램을 찾습니다 | 공식 설치 스크립트로 설치할지 묻습니다. WSL 이면 Windows 쪽 Ollama 를 그대로 씁니다 |
| 5 코드 실행 격리 (선택) | bubblewrap 이 있고 실제로 격리를 만들 수 있는지 봅니다 | 에이전트가 코드를 돌리는 기능만 멈춥니다 |
| 6 켜기 | 서버와 디스패처를 띄웁니다 | |

옵션: `--yes`(묻지 않고 예), `--no-ollama`, `--no-start`, `--port 9100`. 모르는 옵션은 아무것도 하지 않고 멈춥니다.

켜기·끄기·상태:

```bash
bash jogakbo.sh start      # 브라우저: http://127.0.0.1:9000
bash jogakbo.sh status
bash jogakbo.sh stop
```

켜지지 않으면 `logs/server.err.log` 를 보세요. 지우려면 `stop` 뒤 폴더를 지우면 됩니다.

## B. Docker

```bash
docker compose up -d       # 처음에는 화면 빌드까지 몇 분 걸립니다
```

브라우저에서 `http://127.0.0.1:9000` 을 엽니다. 다른 포트는 `JOGAKBO_PORT=9100 docker compose up -d`.

- **내 데이터**: 에이전트, 대화, 할 일, 설정(.env)은 `jogakbo-data` 볼륨에 남습니다. 새 버전으로 다시 빌드해도
  코드만 바뀌고 데이터는 그대로입니다. 지우려면 `docker compose down -v`.
- **바깥 노출**: 서버에는 로그인이 없어서 포트는 이 PC(127.0.0.1)에만 엽니다. 다른 PC 에서 쓰려면 바인드만 바꾸지 말고
  인증부터 붙여야 합니다.
- **로컬 모델(Ollama)**: 컨테이너에 넣지 않고 PC 에 깔린 것을 씁니다(`host.docker.internal:11434`).
  Docker Desktop(Windows·Mac)은 그대로 됩니다. 리눅스에서는 Ollama 가 127.0.0.1 에만 열려 있으면 컨테이너가 닿지 못하므로
  `sudo systemctl edit ollama` 에 `Environment="OLLAMA_HOST=0.0.0.0"` 을 넣고 다시 켜세요.
  로컬 모델 없이 API 키·구독만 쓸 때는 `docker-compose.yml` 의 `MT_OLLAMA: "off"` 주석을 풉니다.
- **코드 실행 격리**: 이미지에 bubblewrap 이 들어 있습니다. 컨테이너 안에서도 작업 폴더 밖·네트워크를 막고 돕니다.

## Windows 판과 다른 점

| | Windows | 리눅스 |
|---|---|---|
| 코드 실행 격리 | AppContainer + Job | bubblewrap (사용자 이름공간) |
| 바탕화면 바로 가기 | 만듦 | 만들지 않음 (`jogakbo.sh start`) |
| GPU 과열 시 PC 끄기 | 결재로 끔 | 하지 않음 (온도 보기만) |

Ubuntu 24.04 처럼 AppArmor 가 사용자 이름공간을 막는 시스템에서는 bubblewrap 이 있어도 격리를 만들지 못합니다.
그때 조각보는 격리 없이 코드를 돌리지 않고 멈춥니다(나머지 기능은 그대로). 설치 스크립트 5단계가 이것을 미리 알려 줍니다.
Ubuntu 26.04(이 제한이 켜진 GitHub 시험 서버)에서는 배포판이 bubblewrap 에 예외를 주어 격리가 됩니다(12-09 확인).
24.04 실제 PC 와, 그런 PC 에서 Docker 안의 격리는 아직 확인하지 못했습니다.
