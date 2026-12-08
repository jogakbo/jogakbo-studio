# 오피스 픽셀 아트 출처

이 디렉터리 그림의 출처와 규격을 적는다.

## 조각보가 그린 것 (MIT, 저장소와 같음)

2026-12-09부터 이 디렉터리의 그림은 모두 조각보가 코드로 그린 것이다. 가져온 그림은 남아 있지 않다.

- 바닥(`floors/floor_0..8`): 장판·마루·박석(쓰는 것), 흙바닥·우물마루·전돌·마사토(자리만 채움).
- 깔개(`carpets/*`): 화문석, 돗자리, 모시 조각보.
- 벽(`walls/wall_0`): 띠살 창호·머름·인방으로 된 창호지 벽면과 기와 얹은 윗면.
- 가구(`furniture/*`): 서안, 사방탁자, 족자, 산수화, 일월오봉도 병풍, 태극선, 난초·대나무·매화·소나무
  분재, 청사초롱, 옹기, 대바구니, 다기, 소반, 교자상, 보료, 방석, 그리고 컴퓨터 자리(`PC/*`)의
  독서대·책·등잔·붓. 바닥 가구의 그림자와 초롱·등잔 불빛도 그림에 반투명으로 들어 있다.

`scripts/gen_office.py` 가 그린다. 크기·이름·조각 배치는 예전 팩(pixel-agents)과 같게 두어
렌더러와 배치(`src/office/officeLayout.ts`)가 그대로 맞는다.

## 예전에 가져왔던 것

- 2026-12-08까지 벽·컴퓨터·쓰지 않는 바닥은 [pixel-agents](https://github.com/pixel-agents-hq/pixel-agents)
  (`webview-ui/public/assets/`, Copyright (c) 2026 Pablo De Lucca, **MIT**)의 그림이었다.
  지금은 그림은 쓰지 않고 스프라이트 규격(아래 표)만 따른다. 라이선스 전문은 기록으로
  `LICENSE-pixel-agents.txt` 에 남겨 둔다.

## 캐릭터 (`characters/char_*.png`, `../avatars/face_*.png`)

- 2026-12-08부터 조각보가 직접 그린 한국 전통 복식 캐릭터 28종이다(임금·선비·유생·당상관·
  상궁·아씨·보부상·스님 등). `scripts/gen_characters.py` 가 코드로 그리며, 목록은
  `src/office/characters.json`. 0번(임금: 익선관·곤룡포)은 오케스트레이터 전용이다.
- 라이선스: 저장소와 같다(MIT).
- 그 전에는 JIK-A-4 MetroCity Free Topdown Character Pack(CC0)을 pixel-agents 가
  시트로 다듬은 것을 썼다. 규격(아래 표)은 그 시트를 그대로 따른다.

## 스프라이트 시트 규격

렌더러가 이 규격에 의존한다. 그림을 다시 그려도 크기·배치는 바꾸지 않는다.

| 종류 | 파일 | 크기 | 구성 |
|---|---|---|---|
| 캐릭터 | `characters/char_N.png` | 112×96 | 16×32 프레임 7개 × 3행. 행 = down/up/right, 프레임 = walk 0·1·2, typing 3·4, reading 5·6. left 는 right 를 좌우 반전 |
| 바닥 | `floors/floor_N.png` | 16×16 | 회색조. 방 색으로 틴트해서 쓴다 |
| 벽 | `walls/wall_0.png` | 64×128 | 16×32 스프라이트 16개(4×4). 인덱스 = N·E·S·W 4비트 마스크. 방 색을 곱해 입힌다 |
| 카펫 | `carpets/carpet_N.png` | 64×64 | 16×16 타일 16개(4×4). 인덱스 = 이웃 마스크 |
| 가구 | `furniture/<ID>/manifest.json` | 가변 | `type: asset` 은 단일 스프라이트, `type: group` 은 방향별 members |

가구 좌표는 16px 타일 단위(`footprintW`/`footprintH`)로 표현된다.
