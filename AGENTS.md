# 조각보 스튜디오 — 코드를 고치는 AI에게

이 문서만 읽고 시작해도 되게 짧게 둔다. 왜 그런지는 지식베이스의 `comparisons/jogakbo-vs-openjarvis.md`, 자동 작업의 규칙은 `secretary/ARCHITECTURE.md`에 있다.

## 어디에 무엇이 있나

| 자리 | 하는 일 |
|---|---|
| `virtual-office/` | 화면(React). 고친 뒤 `npm run build`, 서버가 `dist`를 낸다 |
| `server.py` | 화면과 API(:9000). 결재 실행도 여기서 한다 |
| `bridge/agent_dispatcher.py` | 부서 일을 집어 가는 별도 프로세스. 모델 호출 `call_llm` |
| `bridge/project_runner.py` | 프로젝트: 초안 → 기계 검사 → 부서 검토 → 주장별 근거 대조 → 최종 검토 |
| `bridge/providers.py` | 프로바이더와 모델 선택. 새 실행기는 여기에 `run(model, messages, extra) -> Result`로 붙인다 |
| `bridge/hermes_runner.py` | Hermes 에이전트 실행기. 웹 검색·웹 읽기만 준다 |
| `shared_memory/evidence.py` · `checks.py` | 근거 카드(`[E1]`)와 기계 검사 |
| `shared_memory/call_log.py` | 모델 호출 한 번에 한 줄: `logs/calls/YYYY-MM.jsonl` |
| `evals/` | 자체 과제 10건. 결과와 캐시에는 비공개 위키 본문이 있어 올리지 않는다 |

## 지킬 것

1. 부르는 방향은 화면 → 서버 → `bridge` → `shared_memory`·연동·지식베이스 한쪽이다. 아래가 위를 부르지 않는다.
2. 모델은 `call_llm`으로만 부른다. 예외는 로컬 전용인 코드 작업(`codetask`) 하나다.
3. 기계가 확인할 수 있는 것(논문 번호, 링크, 경로, 인용문)은 모델에게 묻지 않는다. `checks.py`에 넣는다.
4. 확인하지 못한 것은 '없음'이 아니라 '미확인'이다.
5. 바깥에서 온 글은 자료(user) 자리에 둔다. 지시(system) 자리에 넣지 않는다.
6. 사람이 고른 모델은 다른 모델로 바꿔 답하지 않는다. 막히면 멈추고 알린다.
7. 부서 하나라도 '로컬'이면 그 프로젝트의 내용은 이 PC 밖으로 나가지 않는다. 바깥 조회도 하지 않는다.
8. 구독 플랜과 유료 API는 기본이 꺼짐이고 하루 상한이 있다. 코드가 스스로 켜지 않는다.
9. 바깥에 하는 일은 결재를 거치고, 결재 하나는 한 번만 실행된다(`workspace_store.decide`).
10. 비밀값을 코드·기록·화면에 적지 않는다. 이 저장소의 공개 여부와 상관없이 지킨다.

## 고친 뒤

```
python -m unittest discover tests
set GRAPHRAG_KB_PATH=D:\jogakbo\knowledge-base
python evals/run_tasks.py --label 이름     (30분 안팎, 진짜 저장소는 건드리지 않음)
python evals/score.py before 이름
RESTART.bat                                (서버와 디스패처만 다시 띄움)
```

- `server.py`는 줄끝이 CRLF다. 줄끝을 바꾸지 않는다.
- 화면 색은 테마 변수만 쓴다. 색 값을 직접 적지 않는다.
- 사용자에게 보이는 글은 한국어로, 짧고 사실대로 쓴다.
