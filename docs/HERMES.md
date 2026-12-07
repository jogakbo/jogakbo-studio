# 보보에 도구 붙이기 (Hermes)

조각보의 비서 **보보**는 두 가지 모양으로 돕니다.

| | 가벼운 보보 (기본) | 보보 + Hermes |
|---|---|---|
| 필요한 것 | 없음. 스튜디오만 있으면 됩니다 | [Hermes Agent](https://github.com/NousResearch/hermes-agent) 설치 |
| 대화 | 됩니다. 모델은 입력창 옆 '보보: 모델' 칩에서 고릅니다 | 됩니다 |
| 위키 근거 | 위키가 있으면 찾아 붙입니다 | 붙입니다 |
| 웹 검색·문서 읽기 같은 도구 | 쓰지 않습니다. 필요하면 쓰지 못한다고 말합니다 | 씁니다. 바깥에 영향을 주는 일은 승인을 거칩니다 |
| 텔레그램·디스코드 | 안 됩니다 | 됩니다 |

Hermes 가 없을 때 메인 채팅에 답하는 것이 가벼운 보보입니다. 처음 설정 창과 상태판에 '가벼운 보보(도구 없음)'로 표시됩니다.

## 붙이는 순서

1. **Hermes 설치.** PowerShell 에서:

   ```powershell
   iex (irm https://hermes-agent.nousresearch.com/install.ps1)
   ```

   설치 위치는 `%LOCALAPPDATA%\hermes` 입니다. 자세한 것은 Hermes 저장소의 README 를 보세요.

2. **API 서버 켜기.** 스튜디오는 Hermes 의 OpenAI 호환 API 서버(`127.0.0.1:8642`)로 보보와 이야기합니다. Hermes 의 `.env` 에 다음을 넣습니다. 키는 아무 긴 임의 문자열이면 됩니다.

   ```
   API_SERVER_ENABLED=true
   API_SERVER_PORT=8642
   API_SERVER_KEY=여기에-긴-임의-문자열
   ```

3. **Hermes 실행.** `hermes gateway start` (메신저까지 쓰려면 먼저 `hermes gateway setup`).

4. **스튜디오 다시 시작.** `RESTART.bat`. 메인 채팅이 Hermes 로 넘어가고, 처음 설정 창의 '보보의 도구'에 'Hermes 키를 찾았습니다'가 뜹니다.

## 스튜디오가 키를 찾는 곳

차례대로 찾고, 처음 찾은 것을 씁니다.

1. 환경변수 `API_SERVER_KEY`
2. `HERMES_HOME` 이 가리키는 폴더, 없으면 스튜디오 옆 `secretary` 폴더의 `.env`
3. Hermes 기본 설치 위치: `%LOCALAPPDATA%\hermes\.env`, `~/.hermes/.env`
4. 스튜디오 폴더의 `.env`

키는 브라우저로 내려보내지 않습니다.

## 알아 둘 것

- 가벼운 보보와 나눈 대화는 스튜디오의 `workspace/lite_bobo` 에 남고, Hermes 를 붙인 뒤에도 지워지지 않습니다. Hermes 대화 목록과는 따로입니다.
- Hermes 가 꺼져 있으면 메인 채팅은 연결 오류를 보입니다. 가벼운 보보로 몰래 바꾸지 않습니다. 키를 지우면 가벼운 보보로 돌아갑니다.
- 사랑방과 프로젝트는 Hermes 와 상관없이 돕니다.
- 웹 읽기는 Hermes 플러그인 `local-reader`(키 없이 이 PC 에서 페이지·PDF 를 읽음)가 맡습니다. Hermes 안쪽 함수에 기대어 붙으므로, **hermes-agent 를 업데이트한 뒤에는** 점검을 한 번 돌립니다. 깨지면 오류 없이 검색 요약만으로 답하게 됩니다.

  ```powershell
  hermes-agent\venv\Scripts\python.exe secretary\plugins\local-reader\selfcheck.py
  ```

  실제 페이지 두 개(example.com, arXiv)를 읽어 보고 "정상" 또는 고칠 곳을 말합니다.
