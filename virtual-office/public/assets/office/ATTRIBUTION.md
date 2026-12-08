# 오피스 픽셀 아트 출처

이 디렉터리의 스프라이트 중 일부는 가져온 것이다. 재배포 조건을 지키기 위해 출처를 남긴다.

## 조각보가 그린 것 (MIT, 저장소와 같음)

- 2026-12-08부터 바닥(`floors/floor_1..5`), 깔개(`carpets/*`), 가구(컴퓨터 `PC/*` 를 뺀 전부)는
  조각보가 한옥풍으로 다시 그린 것이다: 서안, 사방탁자, 족자, 산수화, 일월오봉도 병풍, 태극선,
  난초·대나무·매화·소나무 분재, 청사초롱, 옹기, 대바구니, 다기, 소반, 교자상, 보료, 방석, 장판·마루·박석.
  `scripts/gen_office.py` 가 코드로 그린다. 크기와 이름은 아래 팩과 같게 두어 배치가 그대로 맞는다.

## 가져온 것: 벽 · 컴퓨터 · 쓰지 않는 바닥(floor_0, floor_6..8)

- 출처: [pixel-agents](https://github.com/pixel-agents-hq/pixel-agents)
  (`webview-ui/public/assets/`)
- 저작권: Copyright (c) 2026 Pablo De Lucca
- 라이선스: **MIT**

MIT 는 저작권 고지와 라이선스 전문을 함께 배포할 것을 요구한다. 전문은 같은
디렉터리의 `LICENSE-pixel-agents.txt` 에 두었다.

## 캐릭터 (`characters/char_*.png`, `../avatars/face_*.png`)

- 2026-12-08부터 조각보가 직접 그린 한국 전통 복식 캐릭터 28종이다(임금·선비·유생·당상관·
  상궁·아씨·보부상·스님 등). `scripts/gen_characters.py` 가 코드로 그리며, 목록은
  `src/office/characters.json`. 0번(임금: 익선관·곤룡포)은 오케스트레이터 전용이다.
- 라이선스: 저장소와 같다(MIT).
- 그 전에는 JIK-A-4 MetroCity Free Topdown Character Pack(CC0)을 pixel-agents 가
  시트로 다듬은 것을 썼다. 규격(아래 표)은 그 시트를 그대로 따른다.

## 스프라이트 시트 규격

포맷을 바꾸지 않고 원본 그대로 쓴다. 렌더러가 이 규격에 의존한다.

| 종류 | 파일 | 크기 | 구성 |
|---|---|---|---|
| 캐릭터 | `characters/char_N.png` | 112×96 | 16×32 프레임 7개 × 3행. 행 = down/up/right, 프레임 = walk 0·1·2, typing 3·4, reading 5·6. left 는 right 를 좌우 반전 |
| 바닥 | `floors/floor_N.png` | 16×16 | 회색조. 방 색으로 틴트해서 쓴다 |
| 벽 | `walls/wall_0.png` | 64×128 | 16×32 스프라이트 16개(4×4). 인덱스 = N·E·S·W 4비트 마스크 |
| 카펫 | `carpets/carpet_N.png` | 64×64 | 16×16 타일 16개(4×4). 인덱스 = 이웃 마스크 |
| 가구 | `furniture/<ID>/manifest.json` | 가변 | `type: asset` 은 단일 스프라이트, `type: group` 은 방향별 members |

가구 좌표는 16px 타일 단위(`footprintW`/`footprintH`)로 표현된다.
