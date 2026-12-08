"""사무실 캐릭터(한국 전통 복식)를 그린다.   python scripts/gen_characters.py [--preview 폴더]

규격은 예전 캐릭터 팩과 같다(렌더러가 그대로 쓴다):
  characters/char_N.png  112x96  16x32 프레임 7개 x 3행(down/up/right)
                         프레임 = 걷기 0·1·2, 타자 3·4, 읽기 5·6. 왼쪽은 오른쪽을 뒤집어 쓴다.
  avatars/face_N.png     176x176 정면 둘째 칸(바로 선 자세)의 머리~가슴(22x22)을 8배로.
  src/office/characters.json  번호·이름·설명(화면의 캐릭터 고르기가 읽는다).

0번(왕: 익선관·곤룡포)은 오케스트레이터 전용이다. 나머지는 누구나 고른다.
모두 이 스크립트로 그린다 — 남의 그림을 가져오지 않는다.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
VO = ROOT / "virtual-office"
OUT_CHAR = VO / "public" / "assets" / "office" / "characters"
OUT_FACE = VO / "public" / "assets" / "avatars"
OUT_JSON = VO / "src" / "office" / "characters.json"

W, H = 16, 32


def hexc(s: str) -> tuple[int, int, int]:
    s = s.lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def shade(c, k: float):
    """k<1 어둡게, k>1 밝게."""
    if k < 1:
        return tuple(max(0, int(v * k)) for v in c)
    return tuple(min(255, int(v + (255 - v) * (k - 1))) for v in c)


INK = hexc("#241d1a")
WHITE = hexc("#f1ece0")      # 동정·버선(흰 한지 빛)
SKIN = hexc("#f2c9a0")
SKIN_OLD = hexc("#e6b98f")
HAIR = hexc("#2a2222")
GRAY_HAIR = hexc("#cfcac2")
BLACK_HAT = hexc("#232025")
GOLD = hexc("#d9a93a")
RED = hexc("#b8322e")
BLUSH = hexc("#eaa08a")


class Canvas:
    def __init__(self):
        self.p = [[None] * W for _ in range(H)]

    def px(self, x, y, c):
        if 0 <= x < W and 0 <= y < H and c is not None:
            self.p[y][x] = c

    def rect(self, x0, y0, x1, y1, c):
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                self.px(x, y, c)

    def vline_(self, x, y0, y1, c):
        """이미 칠한 칸에만 세로줄을 긋는다(주름·골)."""
        for y in range(y0, y1 + 1):
            if self.get(x, y) is not None:
                self.px(x, y, c)

    def tone_row(self, y, k):
        """한 줄의 칠한 칸을 모두 k 배로(밑단 그늘)."""
        if 0 <= y < H:
            self.p[y] = [shade(c, k) if c is not None else None for c in self.p[y]]

    def bob(self, cut: int):
        """걸음 사이의 몸 높이: cut 위쪽을 한 칸 내린다(발은 그대로)."""
        for y in range(cut, 0, -1):
            self.p[y] = list(self.p[y - 1])
        self.p[0] = [None] * W

    def get(self, x, y):
        return self.p[y][x] if 0 <= x < W and 0 <= y < H else None

    def cloth(self, x0, y0, x1, y1, c):
        """옷감: 왼쪽 위는 밝게, 오른쪽 끝은 어둡게."""
        self.rect(x0, y0, x1, y1, c)
        for y in range(y0, y1 + 1):
            self.px(x1, y, shade(c, 0.78))
        for x in range(x0, x1):
            self.px(x, y0, shade(c, 1.12))

    def outline(self):
        """빈 칸 중 그림에 붙은 칸에 진한 테두리를 친다."""
        add = []
        for y in range(H):
            for x in range(W):
                if self.p[y][x] is not None:
                    continue
                nb = [self.get(x + dx, y + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))]
                nb = [c for c in nb if c is not None]
                if nb:
                    c = min(nb, key=lambda q: sum(q))
                    add.append((x, y, tuple(int(a * 0.35 + b * 0.65) for a, b in zip(shade(c, 0.45), INK))))
        for x, y, c in add:
            self.p[y][x] = c

    def image(self) -> Image.Image:
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        for y in range(H):
            for x in range(W):
                c = self.p[y][x]
                if c is not None:
                    im.putpixel((x, y), (*c, 255))
        return im


# ── 캐릭터 정의 ─────────────────────────────────────────────────────────
# hat: 머리 모양·쓰개, outfit: baji(바지저고리) | chima(치마저고리) | robe(도포·두루마기) | dallyeong(단령) | yongpo(곤룡포)
C = [
    dict(name="임금", desc="익선관과 곤룡포. 오케스트레이터 전용", hat="ikseon", outfit="yongpo", robe="#a8262b", belt="#d9a93a"),
    dict(name="선비", desc="갓과 흰 도포, 붉은 세조대", hat="gat", outfit="robe", robe="#e8e2d2", belt="#a33b32", wide=True),
    dict(name="유생", desc="유건과 옥색 도포", hat="yugeon", outfit="robe", robe="#bcd3cf", belt="#2f4f7a", wide=True),
    dict(name="노학자", desc="정자관과 잿빛 두루마기, 흰 수염", hat="jeongja", outfit="robe", robe="#8a95a5", belt="#3b3b46", beard=True, skin="old", hair="gray"),
    dict(name="당상관", desc="사모와 붉은 단령, 쌍학 흉배", hat="samo", outfit="dallyeong", robe="#9c3b35", belt="#d9a93a"),
    dict(name="문관", desc="사모와 푸른 단령", hat="samo", outfit="dallyeong", robe="#2f4f7a", belt="#cfc6b0"),
    dict(name="참하관", desc="사모와 초록 단령", hat="samo", outfit="dallyeong", robe="#4d6b45", belt="#3a2f28"),
    dict(name="장수", desc="전립과 남색 동다리, 붉은 소매", hat="jeollip", outfit="robe", robe="#2c3a5c", sleeve="#b8322e", belt="#c9a24a"),
    dict(name="포졸", desc="벙거지와 검은 쾌자", hat="beonggeoji", outfit="robe", robe="#2b2a2e", sleeve="#7a2a2a", belt="#b8322e"),
    dict(name="도령", desc="댕기머리, 하늘빛 저고리와 흰 바지", hat="daenggi", ribbon="#2a2222", outfit="baji", top="#a9c7e0", lower="#ece6d8"),
    dict(name="아씨", desc="댕기머리, 노랑 저고리와 다홍 치마", hat="daenggi", ribbon="#c0392b", outfit="chima", top="#f0d26a", lower="#c8423a", collar="#8a3b6b", goreum="#8a3b6b", blush=True),
    dict(name="마님", desc="쪽머리와 비녀, 옥색 저고리와 쪽빛 치마", hat="jjok", outfit="chima", top="#cfe0d6", lower="#2e4a78", goreum="#7a2f4a"),
    dict(name="상궁", desc="어여머리, 초록 당의와 남색 치마", hat="gache", outfit="chima", top="#4f7d4a", lower="#25365e", goreum="#a33b32", tang=True),
    dict(name="새색시", desc="족두리, 연두 저고리와 다홍 치마", hat="jokduri", outfit="chima", top="#a8c76a", lower="#c8423a", collar="#7a2f4a", goreum="#7a2f4a", blush=True),
    dict(name="할머니", desc="남바위와 흰 저고리, 잿빛 치마", hat="nambawi", outfit="chima", top="#eee8dc", lower="#8f8a86", goreum="#6b5a8a", skin="old", hair="gray"),
    dict(name="할아버지", desc="탕건과 흰 바지저고리, 흰 수염", hat="tanggeon", outfit="baji", top="#ece6d8", lower="#ece6d8", beard=True, skin="old", hair="gray"),
    dict(name="보부상", desc="목화 단 패랭이와 베 저고리", hat="paeraengi", outfit="baji", top="#c9b48a", lower="#e6dcc6", goreum="#7a5a3a"),
    dict(name="농부", desc="삿갓과 삼베 바지저고리", hat="satgat", outfit="baji", top="#d8cdb4", lower="#d8cdb4", goreum="#9a8a6a"),
    dict(name="뱃사공", desc="흰 머릿수건과 쪽빛 저고리", hat="sugeon", outfit="baji", top="#3d5a86", lower="#e6dcc6", goreum="#e6dcc6"),
    dict(name="대장장이", desc="머리띠와 밤색 저고리", hat="headband", outfit="baji", top="#7a5236", lower="#5a4a3e", goreum="#3a2f28"),
    dict(name="의원", desc="탕건과 연두 두루마기, 약낭", hat="tanggeon", outfit="robe", robe="#9fb88a", belt="#55663f", prop="pouch", pouch_c="#a33b32"),
    dict(name="화원", desc="복건과 황토빛 도포, 붓", hat="bokgeon", outfit="robe", robe="#d6b77a", belt="#6b4a2a", prop="brush", wide=True),
    dict(name="역관", desc="갓과 보랏빛 두루마기", hat="gat", outfit="robe", robe="#7d6b98", belt="#3a2f4a"),
    dict(name="스님", desc="잿빛 장삼과 붉은 가사", hat="shaved", outfit="robe", robe="#8e8b86", belt="#8e8b86", kasa="#9a3d2c", wide=True),
    dict(name="동자", desc="쌍상투, 색동저고리", hat="dongja", outfit="baji", top="#f0d26a", lower="#e9a2a8", saekdong=True, blush=True),
    dict(name="소리꾼", desc="갓과 흰 두루마기, 합죽선", hat="gat", outfit="robe", robe="#f0ebe0", belt="#2f4f7a", prop="fan"),
    dict(name="무희", desc="화관, 색동 소매와 다홍 치마", hat="hwagwan", outfit="chima", top="#f0d26a", lower="#c8423a", saekdong=True, goreum="#2e4a78", blush=True),
    dict(name="서리", desc="초립과 잿빛 철릭", hat="chorip", outfit="robe", robe="#6f7d7a", belt="#2a2a2a"),
]


def col(v, default):
    return hexc(v) if isinstance(v, str) else default


# ── 머리 ────────────────────────────────────────────────────────────────
def head(cv: Canvas, s: dict, d: str, oy: int):
    skin = SKIN_OLD if s.get("skin") == "old" else SKIN
    hair = GRAY_HAIR if s.get("hair") == "gray" else HAIR
    hat = s["hat"]
    if hat == "shaved":
        hair = shade(skin, 0.86)
    female = s["outfit"] == "chima"
    y = oy
    if d == "down":
        cv.rect(4, y + 9, 11, y + 15, skin)                 # 얼굴
        cv.p[y + 15][4] = None; cv.p[y + 15][11] = None
        cv.rect(4, y + 6, 11, y + 9, hair)                  # 머리
        cv.rect(3, y + 7, 3, y + 12 if female else y + 11, hair)
        cv.rect(12, y + 7, 12, y + 12 if female else y + 11, hair)
        if hat != "shaved":
            cv.px(7, y + 6, shade(hair, 1.35)); cv.px(7, y + 7, shade(hair, 1.25))   # 가르마
        cv.rect(5, y + 12, 5, y + 13, INK); cv.rect(10, y + 12, 10, y + 13, INK)
        cv.px(5, y + 12, hexc("#4a3a36"))
        cv.px(10, y + 12, hexc("#4a3a36"))
        if s.get("blush"):
            cv.px(4, y + 14, BLUSH); cv.px(11, y + 14, BLUSH)
        if s.get("beard"):
            cv.px(6, y + 14, GRAY_HAIR); cv.px(9, y + 14, GRAY_HAIR)
            cv.rect(6, y + 15, 9, y + 16, GRAY_HAIR); cv.rect(7, y + 17, 8, y + 18, GRAY_HAIR)
    elif d == "up":
        cv.rect(3, y + 7, 12, y + 14, hair)
        cv.rect(4, y + 6, 11, y + 6, hair)
        cv.rect(4, y + 15, 11, y + 15, hair)
        for yy in range(y + 8, y + 14):                     # 머리결
            cv.px(5, yy, shade(hair, 1.1)); cv.px(10, yy, shade(hair, 0.85))
        cv.rect(5, y + 7, 7, y + 7, shade(hair, 1.25))
    else:  # right
        cv.rect(4, y + 7, 11, y + 15, hair)
        cv.rect(4, y + 6, 10, y + 6, hair)
        cv.rect(8, y + 9, 12, y + 15, skin)
        cv.p[y + 15][12] = None
        cv.px(7, y + 12, shade(skin, 0.9))                  # 귀
        cv.rect(11, y + 12, 11, y + 13, INK); cv.px(11, y + 12, hexc("#4a3a36"))
        if s.get("blush"):
            cv.px(10, y + 14, BLUSH)
        if s.get("beard"):
            cv.rect(10, y + 15, 12, y + 16, GRAY_HAIR); cv.rect(11, y + 17, 12, y + 18, GRAY_HAIR)
    hats(cv, s, d, oy, hair)


def gat_like(cv, d, y, crown, brim, bx0=1, bx1=14, cx0=5, cx1=10, top=2):
    cv.rect(cx0, y + top, cx1, y + 6, crown)
    cv.rect(cx0 + 1, y + top - 1, cx1 - 1, y + top - 1, crown)
    cv.px(cx1, y + top, shade(crown, 0.8))
    cv.rect(bx0, y + 7, bx1, y + 7, brim)
    cv.rect(bx0 + 1, y + 7, bx1 - 1, y + 7, shade(brim, 1.15))


def hats(cv: Canvas, s: dict, d: str, oy: int, hair):
    hat, y = s["hat"], oy
    front = d == "down"
    side = d == "right"
    if hat in ("gat", "chorip", "paeraengi", "beonggeoji"):
        crown = {"gat": BLACK_HAT, "chorip": hexc("#c9a865"), "paeraengi": hexc("#b89a62"),
                 "beonggeoji": hexc("#2a2627")}[hat]
        brim = shade(crown, 1.0)
        cv.rect(4, y + 8, 11, y + 8, hexc("#1c1a1c"))       # 망건
        if hat == "chorip":
            gat_like(cv, d, y, crown, brim, 2, 13, 5, 10, 3)
        elif hat == "beonggeoji":
            cv.rect(4, y + 3, 11, y + 7, crown); cv.rect(5, y + 2, 10, y + 2, crown)
            cv.rect(2, y + 7, 13, y + 7, crown)
            cv.px(7, y + 1, RED); cv.px(8, y + 1, RED); cv.px(8, y + 0, RED)       # 상모
        else:
            gat_like(cv, d, y, crown, brim)
        if hat == "paeraengi":
            cv.px(4, y + 5, WHITE); cv.px(3, y + 6, WHITE); cv.px(11, y + 5, WHITE)  # 목화
        if hat == "gat" and front:                          # 갓끈(구슬)
            for yy, xx in ((10, 3), (12, 3), (14, 4), (16, 5)):
                cv.px(xx, y + yy, hexc("#3b2f4a"))
            for yy, xx in ((10, 12), (12, 12), (14, 11)):
                cv.px(xx, y + yy, hexc("#3b2f4a"))
        if hat == "gat" and side:
            for yy, xx in ((10, 7), (12, 7), (14, 8), (16, 9)):
                cv.px(xx, y + yy, hexc("#3b2f4a"))
        if hat == "gat":                                    # 말총 갓: 테가 비치고 모자에 윤이 난다
            for xx in range(2, 14, 2):
                cv.px(xx, y + 7, hexc("#55505c"))
            cv.px(6, y + 2, hexc("#6a6474")); cv.px(6, y + 3, hexc("#4a4552"))
            cv.rect(5, y + 6, 10, y + 6, hexc("#4a3a36") if hat == "gat" else crown)   # 갓끈 매는 띠
        elif hat in ("chorip", "paeraengi"):                # 짚·대오리 결
            for xx in range(3, 13, 2):
                cv.px(xx, y + 7, shade(crown, 0.8))
            cv.px(6, y + 3, shade(crown, 1.3)); cv.px(6, y + 4, shade(crown, 1.15))
        elif hat == "beonggeoji":
            cv.px(5, y + 3, hexc("#4a4552"))
    elif hat == "jeollip":
        cv.rect(4, y + 3, 11, y + 7, BLACK_HAT); cv.rect(5, y + 2, 10, y + 2, BLACK_HAT)
        cv.rect(2, y + 7, 13, y + 8, shade(BLACK_HAT, 1.2))
        cv.px(8, y + 1, RED); cv.px(8, y + 0, GOLD); cv.px(9, y + 0, hexc("#3c6e8a"))   # 상모·공작깃
        cv.px(6, y + 5, GOLD); cv.px(6, y + 4, shade(GOLD, 1.4))
        cv.px(5, y + 3, hexc("#4a4552"))
        for xx in range(3, 13, 3):
            cv.px(xx, y + 8, shade(BLACK_HAT, 1.5))
    elif hat in ("samo", "ikseon"):
        c = BLACK_HAT if hat == "samo" else hexc("#2b2233")
        cv.rect(4, y + 5, 11, y + 8, c)                     # 앞 턱
        cv.rect(5, y + 2, 10, y + 4, shade(c, 1.15))        # 뒤 높은 턱
        cv.rect(6, y + 1, 9, y + 1, shade(c, 1.15))
        if hat == "samo":
            if not side:
                cv.rect(1, y + 4, 3, y + 5, c); cv.rect(12, y + 4, 14, y + 5, c)    # 양 날개
            else:
                cv.rect(1, y + 4, 4, y + 5, c)
        else:                                               # 익선관: 위로 선 매미 날개
            if not side:
                cv.rect(3, y + 0, 4, y + 3, c); cv.rect(11, y + 0, 12, y + 3, c)
                cv.px(3, y + 0, None if False else c)
            else:
                cv.rect(3, y + 0, 4, y + 3, c)
            cv.px(7, y + 6, GOLD); cv.px(8, y + 6, GOLD)
            cv.px(7, y + 5, shade(GOLD, 1.5))
        # 사모·익선관: 비단에 도는 윤과 날개의 테
        cv.px(5, y + 2, shade(c, 2.0)); cv.px(5, y + 3, shade(c, 1.6)); cv.px(4, y + 6, shade(c, 1.5))
        if hat == "samo" and not side:
            cv.px(1, y + 4, shade(c, 1.8)); cv.px(12, y + 4, shade(c, 1.8))
        if hat == "ikseon":
            cv.px(3, y + 0, shade(c, 1.9)); cv.px(11, y + 0, shade(c, 1.9))
    elif hat == "tanggeon":
        cv.rect(4, y + 8, 11, y + 8, hexc("#1c1a1c"))
        cv.rect(5, y + 4, 10, y + 7, BLACK_HAT); cv.rect(6, y + 2, 9, y + 3, shade(BLACK_HAT, 1.2))
    elif hat == "jeongja":
        cv.rect(4, y + 5, 11, y + 8, BLACK_HAT)
        cv.rect(5, y + 2, 10, y + 4, shade(BLACK_HAT, 1.15))
        cv.px(5, y + 1, BLACK_HAT); cv.px(7, y + 1, BLACK_HAT); cv.px(8, y + 1, BLACK_HAT); cv.px(10, y + 1, BLACK_HAT)
        cv.px(6, y + 3, hexc("#4a4552")); cv.px(9, y + 6, hexc("#4a4552"))
    elif hat in ("yugeon", "bokgeon"):
        c = BLACK_HAT
        cv.rect(4, y + 3, 11, y + 8, c)
        cv.rect(5, y + 2, 10, y + 2, c)
        if hat == "yugeon":
            cv.px(4, y + 2, c); cv.px(11, y + 2, c)                       # 모난 귀
        else:
            cv.rect(7, y + 1, 8, y + 1, c)                                # 뾰족한 정수리
            if d == "up":
                cv.rect(6, y + 9, 7, y + 17, c); cv.rect(8, y + 9, 9, y + 16, shade(c, 1.2))   # 뒤로 드리운 끈
        cv.px(5, y + 4, hexc("#3d3a44"))
    elif hat == "satgat":
        straw = hexc("#c4a76a")
        for i, yy in enumerate(range(y + 2, y + 9)):
            cv.rect(7 - i, yy, 8 + i, yy, straw if i % 2 == 0 else shade(straw, 0.9))
        cv.rect(7, y + 1, 8, y + 1, shade(straw, 0.8))
    elif hat == "sugeon":
        cv.rect(4, y + 7, 11, y + 8, WHITE); cv.rect(5, y + 6, 10, y + 6, WHITE)
        if not front:
            cv.px(3 if side else 12, y + 9, WHITE); cv.px(3 if side else 12, y + 10, WHITE)
        cv.rect(7, y + 4, 8, y + 5, hair)                   # 상투
    elif hat == "headband":
        cv.rect(3, y + 8, 12, y + 8, hexc("#8a3b32"))
        cv.rect(7, y + 3, 8, y + 5, hair)
        if not front:
            cv.px(3, y + 9, hexc("#8a3b32")); cv.px(2, y + 10, hexc("#8a3b32"))
    elif hat == "daenggi":
        if d == "up":
            cv.rect(7, y + 15, 8, y + 23, hair)
            for yy in range(y + 16, y + 23, 2):
                cv.px(7, yy, shade(hair, 1.3))
            cv.rect(6, y + 24, 9, y + 25, col(s.get("ribbon"), RED))
        elif side:
            cv.rect(4, y + 15, 5, y + 21, hair); cv.rect(4, y + 22, 5, y + 23, col(s.get("ribbon"), RED))
    elif hat == "jjok":
        hl = shade(GOLD, 1.5)
        if d == "up":
            cv.rect(6, y + 12, 9, y + 15, shade(hair, 1.15)); cv.rect(3, y + 13, 12, y + 13, GOLD)   # 쪽·비녀
            cv.px(7, y + 12, shade(hair, 1.4)); cv.px(4, y + 13, hl); cv.px(12, y + 13, hexc("#3c7a6a"))   # 비녀 머리는 비취
        elif side:
            cv.rect(3, y + 12, 5, y + 15, shade(hair, 1.15)); cv.rect(2, y + 13, 6, y + 13, GOLD)
            cv.px(4, y + 12, shade(hair, 1.4)); cv.px(5, y + 13, hl); cv.px(2, y + 13, hexc("#3c7a6a"))
        else:                                               # 앞에서는 비녀 양끝이 머리 뒤로 비친다
            cv.px(2, y + 12, GOLD); cv.px(13, y + 12, hexc("#3c7a6a")); cv.px(3, y + 12, hl)
    elif hat == "gache":
        c = shade(hair, 1.05)
        cv.rect(2, y + 3, 13, y + 7, c); cv.rect(3, y + 2, 12, y + 2, c)
        for xx in range(3, 13, 2):
            cv.px(xx, y + 4, shade(c, 1.5)); cv.px(xx + 1, y + 6, shade(c, 1.5))
        cv.px(7, y + 2, GOLD); cv.px(5, y + 3, GOLD); cv.px(10, y + 3, GOLD)       # 떨잠
        cv.px(7, y + 1, shade(GOLD, 1.6)); cv.px(8, y + 2, hexc("#3c7a6a"))
        cv.rect(2, y + 7, 13, y + 7, shade(c, 0.7))                                 # 가체 아래 그늘
    elif hat == "jokduri":
        cv.rect(5, y + 3, 10, y + 5, BLACK_HAT); cv.rect(6, y + 2, 9, y + 2, BLACK_HAT)
        cv.px(6, y + 3, RED); cv.px(9, y + 3, hexc("#3c6e8a")); cv.px(7, y + 1, GOLD); cv.px(8, y + 4, GOLD)
        cv.px(7, y + 0, shade(GOLD, 1.5)); cv.px(5, y + 4, hexc("#4a4552"))
        if d == "up":
            cv.rect(6, y + 12, 9, y + 15, shade(hair, 1.15)); cv.rect(3, y + 13, 12, y + 13, GOLD)
            cv.rect(7, y + 16, 8, y + 26, RED)              # 도투락댕기
    elif hat == "nambawi":
        c = hexc("#2b2c3d")
        fur = hexc("#8a6a4a")
        cv.rect(3, y + 5, 12, y + 8, c); cv.rect(4, y + 4, 11, y + 4, c)
        if d == "down":
            cv.rect(3, y + 9, 3, y + 14, c); cv.rect(12, y + 9, 12, y + 14, c)
            cv.rect(4, y + 8, 11, y + 8, fur)
        elif d == "up":
            cv.rect(3, y + 9, 12, y + 17, c)
        else:
            cv.rect(3, y + 9, 7, y + 16, c); cv.rect(8, y + 8, 12, y + 8, fur)
        cv.px(7, y + 3, RED)
    elif hat == "hwagwan":
        cv.rect(5, y + 3, 10, y + 5, GOLD); cv.rect(6, y + 2, 9, y + 2, shade(GOLD, 1.2))
        cv.px(5, y + 3, RED); cv.px(10, y + 3, hexc("#3c6e8a")); cv.px(7, y + 1, RED); cv.px(8, y + 4, hexc("#4f7d4a"))
        cv.px(6, y + 2, shade(GOLD, 1.6)); cv.rect(5, y + 5, 10, y + 5, shade(GOLD, 0.75))
        if d == "up":
            cv.rect(6, y + 12, 9, y + 15, shade(hair, 1.15))
    elif hat == "dongja":
        cv.rect(3, y + 4, 5, y + 6, hair); cv.rect(10, y + 4, 12, y + 6, hair)
        cv.px(4, y + 6, RED); cv.px(11, y + 6, RED)
    elif hat == "shaved":
        pass


# ── 몸 ──────────────────────────────────────────────────────────────────
def body(cv: Canvas, s: dict, d: str, f: int, oy: int):
    """f: 프레임 0~6. oy: 앉은 자세면 아래로 내린 만큼."""
    skin = SKIN_OLD if s.get("skin") == "old" else SKIN
    o = s["outfit"]
    seated = f >= 3
    walk = {0: -1, 1: 0, 2: 1}.get(f, 0)
    y = oy
    if o in ("robe", "dallyeong", "yongpo"):
        top = lower = hexc(s["robe"])
    else:
        top, lower = hexc(s["top"]), hexc(s["lower"])
    sleeve = col(s.get("sleeve"), top)
    belt = col(s.get("belt"), shade(top, 0.6))
    long_coat = o in ("robe", "dallyeong", "yongpo")
    wide = s.get("wide")

    if d == "right":
        # 몸통과 아래
        if long_coat:
            cv.cloth(5, y + 16, 10, y + 27 - (3 if seated else 0), top)
            if not seated:
                legs = {-1: (4, 10), 0: (6, 8), 1: (5, 9)}[walk]
                cv.rect(legs[0], y + 28, legs[0] + 1, y + 29, WHITE); cv.rect(legs[1], y + 28, legs[1] + 1, y + 29, WHITE)
                cv.rect(legs[0], y + 30, legs[0] + 2, y + 30, INK); cv.rect(legs[1], y + 30, legs[1] + 2, y + 30, INK)
                cv.rect(4 if walk else 5, y + 25, 11 if walk else 10, y + 27, top)      # 자락이 벌어짐
        elif o == "chima":
            cv.cloth(5, y + 16, 10, y + 19, top)
            hem = 0 if seated else walk
            for i, yy in enumerate(range(y + 20, y + (27 if seated else 30))):
                cv.rect(5 - min(2, i // 3) + (hem if i > 6 else 0), yy, 10 + min(2, i // 3), yy, lower)
            for yy in range(y + 21, y + (27 if seated else 30), 2):
                cv.px(7, yy, shade(lower, 0.85))
            if not seated:
                cv.rect(9 + max(0, walk), y + 30, 11 + max(0, walk), y + 30, hexc("#7a3b4a"))
        else:
            cv.cloth(5, y + 16, 10, y + 21, top)
            if seated:
                cv.cloth(5, y + 22, 12, y + 25, lower)
            else:
                legs = {-1: (4, 10), 0: (6, 8), 1: (5, 9)}[walk]
                cv.cloth(5, y + 22, 10, y + 25, lower)
                for lx in legs:
                    cv.rect(lx, y + 26, lx + 1, y + 27, lower)
                    cv.rect(lx, y + 28, lx + 1, y + 29, WHITE)
                    cv.rect(lx, y + 30, lx + 2, y + 30, INK)
        if o in ("dallyeong", "yongpo"):
            cv.rect(5, y + 21, 10, y + 21, belt)
        elif long_coat:
            cv.rect(5, y + 20, 10, y + 20, belt); cv.px(9, y + 21, belt); cv.px(9, y + 22, belt)
        # 팔
        if seated:
            cv.rect(8, y + 18, 11, y + 20, sleeve); cv.px(12, y + 20 - (f % 2), skin)
            if f >= 5:
                cv.rect(11, y + 16, 13, y + 21, hexc("#efe6cf")); cv.px(12, y + 18, INK); cv.px(12, y + 19, INK)
        else:
            ax = {-1: 9, 0: 7, 1: 6}[walk]
            aw = 2 if wide else 1
            cv.rect(ax, y + 17, ax + aw, y + 21 + (1 if wide else 0), shade(sleeve, 0.92))
            cv.px(ax + (aw // 2), y + 22 + (1 if wide else 0), skin)
        return

    # 정면·뒷면
    back = d == "up"
    if long_coat:
        bottom = y + (25 if seated else 28)
        cv.cloth(4, y + 16, 11, bottom, top)
        if not seated:
            cv.rect(3, y + 24, 12, bottom, top)
            cv.px(12, y + 26, shade(top, 0.8)); cv.px(12, y + 27, shade(top, 0.8)); cv.px(12, y + 28, shade(top, 0.8))
            # 두 발
            lo = {-1: (0, 1), 0: (0, 0), 1: (1, 0)}[walk]
            cv.rect(5, y + 29, 6, y + 29 + (0 if lo[0] else 0), WHITE); cv.rect(9, y + 29, 10, y + 29, WHITE)
            cv.rect(4, y + 30 - lo[0], 6, y + 30 - lo[0], INK); cv.rect(9, y + 30 - lo[1], 11, y + 30 - lo[1], INK)
            if not back:
                cv.rect(7, y + 22, 8, bottom, shade(top, 0.9))      # 앞섶이 겹치는 곳
                cv.vline_(6, y + 23, bottom - 1, shade(top, 1.08))  # 앞섶 가장자리의 빛
        # 주름: 허리 아래로 늘어진 두 골, 밑단은 한 단 어둡게
        for xx in ((5, 10) if not back else (5, 8, 10)):
            cv.vline_(xx, y + 24, bottom - 1, shade(top, 0.86))
        cv.rect(4, bottom, 11, bottom, shade(top, 0.8))
        if not seated:
            cv.px(3, bottom, shade(top, 0.8)); cv.px(12, bottom, shade(top, 0.7))
        if o in ("dallyeong", "yongpo"):
            cv.rect(4, y + 22, 11, y + 22, belt)
            for xx in (5, 8, 10):
                cv.px(xx, y + 22, shade(belt, 1.3))
            if o == "yongpo":
                cv.rect(6, y + 17, 9, y + 20, GOLD)                 # 보(둥근 용 무늬)
                cv.px(6, y + 17, top); cv.px(9, y + 17, top); cv.px(6, y + 20, top); cv.px(9, y + 20, top)
                cv.px(7, y + 18, RED); cv.px(8, y + 19, RED)
                cv.px(4, y + 17, GOLD); cv.px(11, y + 17, GOLD)    # 어깨의 보
            else:
                cv.rect(6, y + 17, 9, y + 20, hexc("#2c3550"))      # 흉배
                cv.px(7, y + 18, WHITE); cv.px(8, y + 19, WHITE); cv.px(6, y + 20, GOLD); cv.px(9, y + 17, GOLD)
            if not back:
                cv.rect(6, y + 16, 9, y + 16, shade(top, 0.7))     # 둥근 깃
        else:
            cv.rect(4, y + 21, 11, y + 21, shade(top, 0.82))      # 띠 아래 그늘
            cv.rect(4, y + 20, 11, y + 20, belt)
            cv.px(4, y + 20, shade(belt, 1.3))
            if not back:
                cv.px(9, y + 21, belt); cv.px(9, y + 22, belt); cv.px(10, y + 23, belt)   # 세조대 술
                cv.px(6, y + 16, WHITE); cv.px(7, y + 17, WHITE); cv.px(8, y + 16, shade(top, 0.75))   # 동정·깃
        if s.get("kasa"):
            k = hexc(s["kasa"])
            for i in range(7):
                cv.px(4 + i if not back else 11 - i, y + 16 + i, k)
                cv.px(5 + i if not back else 10 - i, y + 16 + i, k)
    elif o == "chima":
        cv.cloth(4, y + 16, 11, y + 19, top)
        end = y + (26 if seated else 29)
        for i, yy in enumerate(range(y + 20, end + 1)):
            sway = (walk if i > 5 and not seated else 0)
            x0, x1 = 4 - min(2, i // 3) + sway, 11 + min(2, i // 3) + sway
            cv.rect(x0, yy, x1, yy, lower)
            cv.px(x1, yy, shade(lower, 0.8))
        for i, yy in enumerate(range(y + 21, end + 1)):              # 치마 주름: 골은 어둡게, 마루는 밝게
            sway = (walk if i > 4 and not seated else 0)
            cv.px(6 + sway, yy, shade(lower, 0.82)); cv.px(9 + sway, yy, shade(lower, 0.82))
            cv.px(5 + sway, yy, shade(lower, 1.1))
            if i > 3:
                cv.px(8 + sway, yy, shade(lower, 1.06))
        cv.tone_row(end, 0.8)                                          # 밑단
        cv.rect(4, y + 20, 11, y + 20, shade(lower, 1.15))             # 치마 말기
        cv.rect(4, y + 19, 11, y + 19, shade(top, 0.82))               # 저고리 도련 그늘
        if not seated:
            if walk <= 0:
                cv.rect(5, y + 30, 6, y + 30, hexc("#7a3b4a"))
            if walk >= 0:
                cv.rect(9, y + 30, 10, y + 30, hexc("#7a3b4a"))
        if s.get("tang"):                                           # 당의 앞자락
            cv.rect(5, y + 20, 10, y + 22, top); cv.px(4, y + 21, top); cv.px(11, y + 21, top)
    else:  # baji
        cv.cloth(4, y + 16, 11, y + 20, top)
        cv.rect(4, y + 20, 10, y + 20, shade(top, 0.85))                # 저고리 도련
        if seated:
            cv.cloth(3, y + 21, 12, y + 25, lower)
            cv.rect(3, y + 21, 12, y + 21, shade(lower, 0.8))
        else:
            cv.cloth(4, y + 21, 11, y + 22, lower)
            cv.rect(3, y + 23, 12, y + 25, lower); cv.px(12, y + 24, shade(lower, 0.8))
            cv.rect(4, y + 21, 11, y + 21, shade(lower, 0.8))           # 저고리 밑 그늘
            cv.vline_(7, y + 23, y + 25, shade(lower, 0.84)); cv.vline_(8, y + 23, y + 25, shade(lower, 0.84))   # 가랑이 골
            cv.px(4, y + 23, shade(lower, 1.12)); cv.px(10, y + 24, shade(lower, 0.88))
            lo = {-1: (0, 1), 0: (0, 0), 1: (1, 0)}[walk]
            for (lx, up) in ((4, lo[0]), (9, lo[1])):
                cv.rect(lx, y + 26 - up, lx + 2, y + 26 - up, lower)
                cv.rect(lx, y + 27 - up, lx + 2, y + 27 - up, col(s.get("goreum"), shade(lower, 0.6)))   # 대님
                cv.rect(lx, y + 28 - up, lx + 2, y + 29 - up, WHITE)
                cv.rect(lx, y + 30 - up, lx + 2, y + 30 - up, INK)
    if o in ("chima", "baji") and not back:
        cv.px(6, y + 16, WHITE); cv.px(7, y + 16, WHITE)                    # 동정
        cv.px(8, y + 17, col(s.get("collar"), shade(top, 0.7))); cv.px(7, y + 18, col(s.get("collar"), shade(top, 0.7)))
        g = col(s.get("goreum"), RED)
        cv.px(7, y + 19, g); cv.px(8, y + 19, g); cv.rect(8, y + 20, 8, y + 22, g); cv.rect(7, y + 20, 7, y + 21, g)   # 고름
    # 팔(소매)과 손
    sw = 2 if wide else 1
    sl = y + (22 if wide else 20)
    if s.get("saekdong"):
        stripes = [hexc(c) for c in ("#c8423a", "#f0d26a", "#4f7d4a", "#2e4a78", "#e9a2a8")]
    else:
        stripes = None
    # 걸을 때 팔이 다리와 엇갈려 흔들린다: 앞으로 나온 팔은 한 칸 길어 보인다
    swing = (0, 0) if seated else ({-1: (0, 1), 0: (0, 0), 1: (1, 0)}[walk] if not back else {-1: (1, 0), 0: (0, 0), 1: (0, 1)}[walk])
    cuff = col(s.get("collar"), None) if o == "chima" else None
    hands = []
    for (x0, x1), ext in (((4 - sw, 3), swing[0]), ((12, 12 + sw - 1), swing[1])):
        end = sl + ext
        for yy in range(y + 16, end + 1):
            c = stripes[(yy - y) % 5] if stripes else (shade(sleeve, 0.9) if x0 > 8 else sleeve)
            if yy == end and not stripes:
                c = cuff or shade(c, 0.82)                                  # 소매 끝(끝동)
            elif yy == y + 16 and not stripes:
                c = shade(c, 1.12)                                          # 어깨의 빛
            cv.rect(x0, yy, x1, yy, c)
        if sw == 2 and not stripes:                                         # 넓은 소매의 안쪽 골
            cv.vline_(3 if x0 < 8 else 12, y + 18, end - 1, shade(sleeve, 0.8))
        hands.append(end + 1)
    if seated and not back:
        hy = y + 21
        if f in (3, 4):            # 타자: 손이 번갈아 오르내림
            cv.px(5, hy - (1 if f == 3 else 0), skin); cv.px(10, hy - (1 if f == 4 else 0), skin)
        else:                      # 읽기: 책(또는 부채·붓)
            p = s.get("prop", "book")
            if p == "fan":
                for i in range(4):
                    cv.rect(6 - i // 2, y + 19 + i, 9 + i // 2, y + 19 + i, hexc("#efe6cf") if i % 2 else hexc("#e2d3ae"))
                cv.px(8, y + 23, INK)
            else:
                cv.rect(5, y + 19, 10, y + 22, hexc("#efe6cf"))
                cv.rect(7, y + 19, 8, y + 22, hexc("#d9cba8"))
                for yy in (20, 21) if f == 5 else (20,):
                    cv.px(6, y + yy, hexc("#6a5f55")); cv.px(9, y + yy, hexc("#6a5f55"))
                if p == "brush":
                    cv.rect(11, y + 18, 11, y + 21, hexc("#6b4a2a")); cv.px(11, y + 22, INK)
            cv.px(4, y + 21, skin); cv.px(11, y + 21, skin)
    else:
        lx, rx = 4 - sw + (sw - 1), 12 + sw - 1
        cv.px(lx, hands[0], skin); cv.px(rx, hands[1], skin)
        if not back and not seated:                                         # 서 있을 때 든 물건
            p, hy = s.get("prop"), hands[1]
            if p == "fan":                                                  # 접은 합죽선
                cv.rect(rx + 1, hy - 4, rx + 2, hy, hexc("#c99a52"))
                cv.vline_(rx + 2, hy - 4, hy, hexc("#8a5a2a")); cv.px(rx + 1, hy - 4, hexc("#e8d6a8"))
                cv.px(rx + 1, hy + 1, INK)
            elif p == "brush":                                              # 붓
                cv.rect(rx + 1, hy - 4, rx + 1, hy, hexc("#8a6a3a")); cv.px(rx + 1, hy + 1, INK)
            elif p == "pouch":                                              # 약낭
                cv.rect(lx + 1, y + 22, lx + 2, y + 24, hexc(s.get("pouch_c", "#b8322e")))
                cv.px(lx + 1, y + 22, GOLD)


def frame(s: dict, d: str, f: int) -> Image.Image:
    cv = Canvas()
    oy = 2 if f >= 3 else 0                   # 앉으면 2칸 내려앉는다
    body(cv, s, d, f, oy)
    head(cv, s, d, oy)
    if f in (0, 2):                           # 발을 내디딘 칸은 몸이 한 칸 낮다(0-1-2-1 로 돌면 오르내린다)
        cv.bob(24)
    cv.outline()
    return cv.image()


def sheet(s: dict) -> Image.Image:
    im = Image.new("RGBA", (W * 7, H * 3), (0, 0, 0, 0))
    for r, d in enumerate(("down", "up", "right")):
        for f in range(7):
            im.paste(frame(s, d, f), (f * W, r * H))
    return im


def face(sh: Image.Image) -> Image.Image:
    box = Image.new("RGBA", (22, 22), (0, 0, 0, 0))
    box.paste(sh.crop((16, 0, 32, 22)), (3, 0))          # 1번 칸(바로 선 자세): 0·2번은 한 칸 내려앉아 있다
    return box.resize((176, 176), Image.NEAREST)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", help="여기에 한눈 보기 그림만 쓰고, 실제 자리는 건드리지 않는다")
    a = ap.parse_args()
    sheets = [sheet(s) for s in C]
    if a.preview:
        out = Path(a.preview); out.mkdir(parents=True, exist_ok=True)
        per = 7
        rows = (len(sheets) + per - 1) // per
        big = Image.new("RGBA", (per * (W * 7 + 4), rows * (H * 3 + 4)), (233, 226, 210, 255))
        for i, sh in enumerate(sheets):
            big.alpha_composite(sh, ((i % per) * (W * 7 + 4), (i // per) * (H * 3 + 4)))
        big.resize((big.width * 3, big.height * 3), Image.NEAREST).save(out / "all_sheets.png")
        fronts = Image.new("RGBA", (len(sheets) * 18, 34), (233, 226, 210, 255))
        for i, sh in enumerate(sheets):
            fronts.alpha_composite(sh.crop((0, 0, 16, 32)), (i * 18 + 1, 1))
        fronts.resize((fronts.width * 5, fronts.height * 5), Image.NEAREST).save(out / "fronts.png")
        print(out)
        return 0
    OUT_CHAR.mkdir(parents=True, exist_ok=True); OUT_FACE.mkdir(parents=True, exist_ok=True)
    for i, sh in enumerate(sheets):
        sh.save(OUT_CHAR / f"char_{i}.png")
        face(sh).save(OUT_FACE / f"face_{i}.png")
    OUT_JSON.write_text(json.dumps([{"id": i, "name": s["name"], "desc": s["desc"], "reserved": i == 0}
                                    for i, s in enumerate(C)], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"캐릭터 {len(C)}종: {OUT_CHAR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
