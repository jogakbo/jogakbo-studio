# 조각보 스튜디오 설치 (Windows)

설치판 zip 하나로 설치합니다. 화면은 미리 빌드돼 있어 Node.js 는 필요 없습니다.
관리자 권한도 필요 없고, 모든 것은 압축을 푼 폴더 안(`.venv`)에 들어갑니다.

## 1. 받기와 풀기

`jogakbo-studio-날짜-커밋.zip` 을 받아 원하는 곳에 풉니다. 경로에 한글이나 빈칸이 있어도 됩니다.
풀면 `jogakbo-studio` 폴더가 생깁니다.

## 2. 설치

`jogakbo-studio` 폴더에서 PowerShell 을 열고:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

여섯 단계를 차례로 합니다.

| 단계 | 하는 일 | 없으면 |
|---|---|---|
| 1 Python 3.11 이상 | `py`·`python` 을 찾습니다 | winget 으로 설치할지 묻습니다 |
| 2 실행 환경 | 폴더 안에 `.venv` 를 만들고 `requirements.txt` 를 설치합니다 | 인터넷 연결이 필요합니다 |
| 3 화면 파일 | `virtual-office\dist` 가 있는지 봅니다 | 설치판에는 들어 있습니다 |
| 4 Ollama (선택) | 로컬 모델 프로그램을 찾습니다 | winget 으로 설치할지 묻습니다. 건너뛰면 클라우드 모델을 연결해 씁니다 |
| 5 바로 가기 | 바탕화면에 "조각보"를 만듭니다 | |
| 6 켜기 | 서버와 디스패처를 띄우고 브라우저를 엽니다 | |

옵션:

| 옵션 | 뜻 |
|---|---|
| `-Yes` | 묻지 않고 모두 "예" |
| `-NoOllama` | Ollama 를 설치하지 않음 |
| `-NoShortcut` | 바로 가기를 만들지 않음 |
| `-NoStart` | 설치만 하고 켜지 않음 |
| `-Port 9100` | 다른 포트로 (기본 9000) |

## 3. 처음 설정

처음 켜면 **처음 설정** 창이 뜹니다. 이 PC 에 무엇이 준비됐는지 읽어 보여 줍니다.

- **나를 부르는 말**: 비우면 '사용자'.
- **로컬 모델**: Ollama 가 있고 모델이 없으면 추천 모델(qwen2.5:7b, 약 4.7GB)을 여기서 받습니다.
- **클라우드 모델**: 내 API 키·구독·무료 사용량을 모델 설정에서 연결합니다. 조각보가 모델을 대신 제공하지는 않습니다.
- **위키·보보(Hermes)**: 없어도 됩니다. 없으면 보보는 도구 없이 답하는 '가벼운 보보'가 됩니다.

쓸 수 있는 모델이 하나라도 있으면 돌아갑니다. 이 창은 메뉴의 **처음 설정**에서 다시 열 수 있습니다.

## 4. 켜기·끄기

바탕화면의 **조각보**를 누르면 켜지고 브라우저가 열립니다. 명령으로는:

```powershell
powershell -ExecutionPolicy Bypass -File .\jogakbo.ps1 start
powershell -ExecutionPolicy Bypass -File .\jogakbo.ps1 status
powershell -ExecutionPolicy Bypass -File .\jogakbo.ps1 stop
```

`stop` 은 이 폴더의 Python 만 끕니다. 다른 곳에서 돌던 Python 은 건드리지 않습니다.
켜지지 않으면 `logs\server.err.log` 를 보세요.

## 지우기

`jogakbo.ps1 stop` 으로 끈 뒤 폴더와 바탕화면의 "조각보"를 지우면 됩니다.
Ollama 와 받은 모델은 따로 남습니다(Windows 설정 → 앱에서 지움).

## 설치판 만들기 (개발자)

```powershell
cd virtual-office; npm run build; cd ..
python scripts\make_bundle.py
```

`dist-bundle\` 에 zip 이 생깁니다. git 에 올라간 파일만 담고, 이 PC 전용 배치 파일과
비공개 위키 내용이 든 평가 자료(`evals/`, `reports/` 등)는 뺍니다.
