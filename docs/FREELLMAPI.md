# FreeLLMAPI 연결 (선택)

조각보는 FreeLLMAPI 없이도 돕니다. 처음 설치하면 이렇게 동작합니다.

| 있는 것 | 메인 채팅(보보) | 사랑방 기본 에이전트 | 프로젝트(부서) |
|---|---|---|---|
| 아무것도 없음 | 쓸 모델이 없다고 안내 | 모델 바꾸기 안내 | 시작하지 못함 |
| Ollama + 모델 하나 | 로컬 모델로 답함 | 로컬 모델 | 로컬 모델 |
| 내 API 키·구독 연결 | 모델 설정에서 고른 것 | 에이전트마다 고름 | 모델 설정에서 고른 것 |
| FreeLLMAPI | 자동이면 무료 클라우드 먼저 | 클라우드 모델 | 자동이면 무료 클라우드 먼저 |

FreeLLMAPI는 여러 회사가 주는 **무료 사용량**을 하나의 주소로 묶어 주는 별도 프로그램입니다
([tashfeenahmed/freellmapi](https://github.com/tashfeenahmed/freellmapi), MIT). 조각보가 모델을
대신 주는 것이 아니라, 각 회사에서 **내가 받은 무료 키**를 FreeLLMAPI에 등록해 쓰는 방식입니다.
클라우드로 나가므로 개인적인 내용은 로컬 모델로 다루세요.

## 연결하기

1. FreeLLMAPI 저장소의 안내대로 설치하고 실행합니다(Windows 앱, Docker, 또는 소스).
   조각보는 `http://127.0.0.1:3001/v1` 에서 찾습니다. 다른 주소면 환경변수
   `MYUNGTECH_ROUTER_URL` 에 적습니다.
2. FreeLLMAPI 화면에서 쓰려는 회사의 무료 키를 등록합니다.
3. FreeLLMAPI가 처음 실행될 때 보여 주는 **통합 키**(`freellmapi-…`)를 조각보
   **모델 설정 → FreeLLMAPI** 칸에 붙여 넣고 저장합니다.
   - FreeLLMAPI를 스튜디오 옆 폴더(`…/freellmapi`)에 두면 키를 로그에서 스스로 찾으므로
     이 단계가 필요 없습니다. 다른 곳에 두었다면 `FREELLMAPI_DIR` 로 알려 줄 수도 있습니다.
4. 모델 설정의 새로 고침을 누르면 FreeLLMAPI 칸에 모델 목록이 뜹니다.

## 무료 키 받기 (세 곳)

FreeLLMAPI 에 등록할 키는 각 회사에서 내 계정으로 받습니다. 셋 다 무료 사용량이 있고, 하나만 있어도 됩니다.
회사 화면은 자주 바뀝니다. 메뉴 이름이 다르면 각 회사의 안내를 따르세요(2026-12-08 각 회사 공식 문서 기준, 홈페이지 「무료 키 받기」 안내와 같은 내용).

| 회사 | 키 받는 곳 | 받는 법 | FreeLLMAPI 에 넣을 값 | 무료 한도 |
|---|---|---|---|---|
| Google AI Studio (Gemini) | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) | Google 계정으로 로그인. 처음이면 약관에 동의할 때 키가 저절로 만들어지고, 없으면 **Create API key** | 받은 키 그대로 | 모델마다 다르고 키가 아니라 프로젝트에 걸립니다. 내 한도는 AI Studio 의 [한도 화면](https://aistudio.google.com/rate-limit)에서 봅니다. 하루 한도는 미국 태평양 시간 자정(한국 오후 5시, 서머타임 때 오후 4시)에 초기화 |
| OpenRouter | [openrouter.ai/keys](https://openrouter.ai/keys) | 가입 → API 키 화면에서 키 만들기. 이름이 `:free` 로 끝나는 모델이 무료 | 받은 키 그대로(`sk-or-v1-…`) | `:free` 모델 1분에 20번, 하루 50번. 크레딧을 10 이상 산 적이 있는 계정은 하루 1,000번. 키를 더 만들어도 늘지 않음 |
| Cloudflare Workers AI | [Cloudflare 대시보드](https://dash.cloudflare.com/)의 Workers AI | **Use REST API** → **Create a Workers AI API Token** → 미리 채워진 내용 확인 → **Create API Token** → 토큰 복사. 같은 화면의 **Account ID** 도 복사 | `계정ID:토큰` 처럼 **콜론으로 이은 한 줄** | 하루 10,000 뉴런(Cloudflare 사용량 단위). 매일 00:00 UTC, 한국 시간 오전 9시 초기화. 일부 모델은 유료 플랜 전용 |

- 키는 비밀번호와 같습니다. 남에게 보여 주거나 화면을 찍어 올리지 마세요.
- Google 무료 등급에서 보낸 내용은 Google 제품 개선에 쓰일 수 있다고 Google 요금 안내에 적혀 있습니다(유료 등급은 아님). 개인적인 내용은 로컬 모델로 다루세요.
- 무료 한도가 차면 그 회사 모델은 다시 쓸 수 있을 때까지 잠시 빠지고, FreeLLMAPI 가 다른 회사로 넘깁니다.

## 확인

- 모델 설정 → 자동: "무료 클라우드(FreeLLMAPI)를 먼저 쓰고…"로 바뀌면 연결된 것입니다.
- 무료 한도가 찬 모델은 사랑방 모델 목록에서 회색으로 막히고 다시 쓸 수 있는 시각이 보입니다.
- 이미 만든 사랑방 에이전트의 모델은 그대로입니다. 바꾸려면 사랑방에서 얼굴을 눌러 바꿉니다.
