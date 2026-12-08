"""사무실 바닥·깔개·가구를 한옥풍으로 그린다.   python scripts/gen_office.py [--preview 파일]

크기와 자리는 예전 가구 팩(pixel-agents)과 같게 둔다. 렌더러와 배치(officeLayout.ts)는 그대로 쓴다.
  floors/floor_1..5.png   16x16 회색조(방 색을 곱해 입힌다): 1 장판 큰 칸, 2 장판, 3 마루, 4 장판(굵은 이음), 5 박석 마당
  carpets/carpet_0..2.png 64x64 회색조, 교차점 4비트 조각 4x4: 0 화문석, 1 돗자리, 2 조각보
  furniture/*/*.png       서안·서가·족자·병풍·부채·난초·대나무·매화·소나무·청사초롱·옹기·소반·보료·방석 …
  floors/floor_0,6..8.png  쓰지 않는 바닥(흙바닥·우물마루·전돌·마사토) — 자리만 채운다
  walls/wall_0.png        64x128, 16x32 조각 16개: 창호지 벽(띠살·머름)과 기와 얹은 윗면
  furniture/PC/*.png      컴퓨터 자리: 서안 위 독서대·책·등잔·붓(켜짐 = 등잔불 세 칸)
바닥 가구는 발치 그림자, 벽 장식은 그늘, 청사초롱과 등잔은 불빛 무리를 반투명으로 얹는다.
모두 이 스크립트로 그린다 — 남의 그림을 가져오지 않는다.
"""
from __future__ import annotations

import argparse
import random
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OFFICE = ROOT / "virtual-office" / "public" / "assets" / "office"


def hexc(s: str):
    s = s.lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def shade(c, k: float):
    if k < 1:
        return tuple(max(0, int(v * k)) for v in c)
    return tuple(min(255, int(v + (255 - v) * (k - 1))) for v in c)


INK = hexc("#2a1f19")
WOOD = hexc("#8a5a35")
WOOD_L = hexc("#b5824f")
WOOD_D = hexc("#5c3a22")
LACQ = hexc("#8e2f25")
BRASS = hexc("#d1a548")
HANJI = hexc("#efe5cc")
HANJI_D = hexc("#d8c9a6")
JJOK = hexc("#2f4f80")
JJOK_L = hexc("#5277aa")
HONG = hexc("#b23a35")
CHIJA = hexc("#e0b13e")
YEONDU = hexc("#8db35a")
CELADON = hexc("#93bfae")
PORC = hexc("#eef0ea")
ONGGI = hexc("#6e4029")
GREEN = hexc("#4f8a3c")
GREEN_D = hexc("#2f5d2a")
PINE = hexc("#2e5b3e")
PLUM = hexc("#f2a7b8")
BAMBOO = hexc("#7fa64a")
STRAW = hexc("#c9a35d")
SHADOW = hexc("#2a1c12")
LAMP = hexc("#ffcf7a")
GIWA = hexc("#6a707b")


class C:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.p = [[None] * w for _ in range(h)]

    def px(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h and c is not None:
            self.p[y][x] = c

    def rect(self, x0, y0, x1, y1, c):
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                self.px(x, y, c)

    def box(self, x0, y0, x1, y1, c):
        """윗면은 밝게, 오른쪽·아래는 어둡게."""
        self.rect(x0, y0, x1, y1, c)
        for x in range(x0, x1 + 1):
            self.px(x, y0, shade(c, 1.18))
            self.px(x, y1, shade(c, 0.75))
        for y in range(y0, y1 + 1):
            self.px(x1, y, shade(c, 0.8))

    def hline(self, x0, x1, y, c):
        self.rect(x0, y, x1, y, c)

    def vline(self, x, y0, y1, c):
        self.rect(x, y0, x, y1, c)

    def ellipse(self, cx, cy, rx, ry, c):
        for y in range(int(cy - ry), int(cy + ry) + 1):
            for x in range(int(cx - rx), int(cx + rx) + 1):
                if ((x - cx) / max(rx, .5)) ** 2 + ((y - cy) / max(ry, .5)) ** 2 <= 1.0:
                    self.px(x, y, c)

    def grain(self, x0, y0, x1, y1, c, seed=1, n=0.18):
        r = random.Random(seed)
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                if self.p[y][x] is not None and r.random() < n:
                    self.px(x, y, shade(c, 0.88))

    def outline(self, c=INK):
        add = []
        for y in range(self.h):
            for x in range(self.w):
                if self.p[y][x] is None and any(
                        0 <= x + dx < self.w and 0 <= y + dy < self.h and self.p[y + dy][x + dx] not in (None, c)
                        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                    add.append((x, y))
        for x, y in add:
            self.p[y][x] = c
        return self

    def img(self):
        im = Image.new("RGBA", (self.w, self.h))
        for y in range(self.h):
            for x in range(self.w):
                v = self.p[y][x]
                if v is not None:
                    im.putpixel((x, y), v if len(v) == 4 else (*v, 255))
        return im

    # ── 반투명(그림자·불빛): 테두리(outline)를 친 뒤에 빈 칸에만 얹는다 ──
    def haze(self, x, y, rgb, a):
        if 0 <= x < self.w and 0 <= y < self.h and a > 0:
            cur = self.p[y][x]
            if cur is None:
                self.p[y][x] = (*rgb, int(a))
            elif len(cur) == 4 and cur[3] < a:
                self.p[y][x] = (*rgb, int(a))

    def floor_shadow(self, rows=3, a=92):
        """발치 그림자: 그림 폭만 한 납작한 타원을 맨 아래 몇 줄의 빈 칸에 깐다."""
        xs = [x for y in range(self.h) for x in range(self.w)
              if self.p[y][x] is not None and len(self.p[y][x]) == 3 and y >= self.h - 8]
        if not xs:
            return self
        x0, x1 = min(xs), max(xs)
        cx, rx = (x0 + x1) / 2, (x1 - x0) / 2 + 1.5
        for i in range(rows):
            y = self.h - 1 - i
            ry = rows
            for x in range(self.w):
                t = ((x - cx) / rx) ** 2 + (i / ry) ** 2
                if t <= 1:
                    self.haze(x, y, SHADOW, a * (1 - 0.5 * t))
        return self

    def drop_shadow(self, a=60):
        """벽에 건 것: 오른쪽 아래로 한 칸 비치는 그늘."""
        pts = [(x, y) for y in range(self.h) for x in range(self.w)
               if self.p[y][x] is not None and len(self.p[y][x]) == 3]
        for x, y in pts:
            self.haze(x + 1, y + 1, SHADOW, a)
        return self

    def glow(self, cx, cy, r, rgb, a):
        """둥근 불빛 무리."""
        for y in range(int(cy - r), int(cy + r) + 1):
            for x in range(int(cx - r), int(cx + r) + 1):
                d = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5 / r
                if d < 1:
                    self.haze(x, y, rgb, a * (1 - d) ** 1.4)
        return self


# ── 바닥(회색조) ─────────────────────────────────────────────────────────
def gray(v):
    return (v, v, v)


def floor_jangpan(seam=1, big=False):
    """기름 먹인 한지 장판: 밝은 바탕, 칸 이음선, 옅은 얼룩."""
    c = C(16, 16)
    r = random.Random(7 + seam)
    for y in range(16):
        for x in range(16):
            c.px(x, y, gray(236 + r.randint(-6, 4)))
    step = 16 if big else 8
    for i in range(0, 16, step):
        c.hline(0, 15, i, gray(196))
        c.vline(i, 0, 15, gray(196))
        if seam > 1:
            c.hline(0, 15, (i + 1) % 16, gray(214))
            c.vline((i + 1) % 16, 0, 15, gray(214))
    return c


def floor_maru():
    """마루: 긴 가로 널(4px), 널 사이 옅은 줄, 이음은 두 줄 건너 하나씩, 나뭇결."""
    c = C(16, 16)
    r = random.Random(3)
    for row in range(4):
        base = (222, 210, 228, 214)[row]
        for y in range(row * 4, row * 4 + 4):
            for x in range(16):
                c.px(x, y, gray(base + r.randint(-4, 4)))
        y = row * 4
        c.hline(0, 15, y + 3, gray(176))
        if row % 2 == 0:
            j = (row * 5 + 4) % 16
            c.vline(j, y, y + 2, gray(184))
        for x in range(16):
            if (x * 5 + row * 7) % 13 < 2:
                c.px(x, y + 1, gray(base - 16))
    return c


def floor_baksuk():
    """박석 마당: 크기가 다른 돌과 줄눈."""
    c = C(16, 16)
    for y in range(16):
        for x in range(16):
            c.px(x, y, gray(150))
    stones = [(0, 0, 6, 5), (8, 0, 15, 3), (8, 5, 15, 9), (0, 7, 6, 12), (8, 11, 13, 15), (0, 14, 6, 15), (15, 11, 15, 15)]
    r = random.Random(5)
    for x0, y0, x1, y1 in stones:
        v = 205 + r.randint(-14, 14)
        c.rect(x0, y0, x1 - 1, y1 - 1, gray(v))
        c.hline(x0, x1 - 1, y0, gray(min(255, v + 18)))
    return c


# ── 깔개(회색조, 교차점 4비트) ──────────────────────────────────────────
def carpet_sheet(kind: str) -> Image.Image:
    """조각 하나는 교차점을 가운데 둔 16x16. 네 사분면(NW=1, NE=2, SE=4, SW=8) 중 켜진 것만 칠하고,
    꺼진 사분면과 맞닿는 가장자리에 단을 두른다. 무늬는 전체 좌표 기준이라 이어 붙여도 맞는다."""
    sheet = Image.new("RGBA", (64, 64))
    quad = {1: (0, 0), 2: (8, 0), 4: (8, 8), 8: (0, 8)}
    for case in range(16):
        c = C(16, 16)
        on = {b: bool(case & b) for b in quad}
        for b, (qx, qy) in quad.items():
            if not on[b]:
                continue
            for y in range(qy, qy + 8):
                for x in range(qx, qx + 8):
                    c.px(x, y, gray(_carpet_tex(kind, x, y)))
        # 단: 켜진 칸의 바깥 경계(가운데 선 쪽)에 두 줄
        for y in range(16):
            for x in range(16):
                if c.p[y][x] is None:
                    continue
                bx = 1 if x < 8 else 2
                b = {(1, 0): 1, (2, 0): 2, (2, 1): 4, (1, 1): 8}[(bx, 1 if y >= 8 else 0)]
                horiz_nb = {1: 2, 2: 1, 4: 8, 8: 4}[b]
                vert_nb = {1: 8, 8: 1, 2: 4, 4: 2}[b]
                dx = abs(x - 7.5) if not on[horiz_nb] else 99
                dy = abs(y - 7.5) if not on[vert_nb] else 99
                d = min(dx, dy)
                if d <= 0.5:
                    c.px(x, y, gray(120))
                elif d <= 1.5:
                    c.px(x, y, gray(170))
                elif d <= 2.5 and kind == "hwamun":
                    c.px(x, y, gray(225))
        sheet.paste(c.img(), ((case % 4) * 16, (case // 4) * 16))
    return sheet


def _carpet_tex(kind, x, y):
    if kind == "hwamun":         # 화문석: 촘촘한 결 + 마름모 꽃무늬
        v = 214 if (x + y) % 2 == 0 else 200
        dx, dy = abs((x % 16) - 8), abs((y % 16) - 8)
        if dx + dy in (4,):
            v = 150
        if dx + dy == 0:
            v = 130
        return v
    if kind == "dot":            # 돗자리: 가로줄
        return 222 if y % 3 else 184
    # patch — 모시 조각보: 큰 조각 네 개를 밝기만 달리해 잇고, 이음선은 옅게(한 빛깔로 물들이므로)
    tiles = [(0, 0, 8, 6, 240), (9, 0, 15, 9, 218), (0, 7, 8, 15, 226), (9, 10, 15, 15, 206)]
    xx, yy = x % 16, y % 16
    for x0, y0, x1, y1, v in tiles:
        if x0 <= xx <= x1 and y0 <= yy <= y1:
            return 178 if xx == x0 or yy == y0 else v
    return 200


# ── 가구 ─────────────────────────────────────────────────────────────────
def books(c, x0, y0, x1, y1, seed):
    """누운 선장본 더미: 쪽·치자·밤색 표지, 흰 실 매듭."""
    r = random.Random(seed)
    cols = [JJOK, CHIJA, WOOD_D, hexc("#7a2f2a"), hexc("#3d5a4a")]
    x = x0
    while x <= x1:
        w = r.randint(2, 4)
        h = r.randint(max(1, (y1 - y0) // 2), y1 - y0 + 1)
        col = r.choice(cols)
        c.rect(x, y1 - h + 1, min(x + w - 1, x1), y1, col)
        c.px(x, y1 - h + 1, shade(col, 1.25))
        if h > 2:
            c.px(min(x + w - 1, x1), y1 - h // 2, HANJI)
        x += w + (1 if r.random() < 0.3 else 0)


def desk_front():
    c = C(48, 32)
    c.box(3, 12, 44, 19, WOOD_L)          # 윗판
    c.grain(4, 13, 43, 18, WOOD_L, 11)
    c.hline(2, 45, 12, shade(WOOD_L, 1.2))
    c.rect(4, 20, 43, 25, WOOD)            # 앞판(서랍 둘)
    for x0 in (8, 28):
        c.rect(x0, 21, x0 + 11, 24, shade(WOOD, 1.08))
        c.px(x0 + 5, 22, BRASS)
        c.px(x0 + 6, 22, BRASS)
    c.hline(4, 43, 25, WOOD_D)
    for x in (4, 5, 42, 43):               # 구름 다리
        c.vline(x, 26, 30, WOOD_D)
    c.px(6, 29, WOOD_D)
    c.px(41, 29, WOOD_D)
    c.px(3, 31, WOOD_D)
    c.px(44, 31, WOOD_D)
    c.rect(36, 13, 41, 16, INK)             # 벼루와 먹
    c.px(37, 14, shade(INK, 1.6))
    c.rect(33, 14, 34, 16, INK)
    return c.outline()


def desk_side():
    c = C(16, 64)
    c.box(3, 12, 12, 56, WOOD_L)
    c.grain(4, 13, 11, 55, WOOD_L, 12)
    c.rect(4, 57, 11, 58, WOOD)
    c.vline(4, 59, 62, WOOD_D)
    c.vline(11, 59, 62, WOOD_D)
    c.rect(6, 20, 9, 23, INK)
    return c.outline()


def bookshelf():
    c = C(32, 16)
    c.box(0, 6, 31, 15, WOOD)
    c.rect(2, 8, 29, 10, shade(WOOD_D, 0.8))
    c.rect(2, 12, 29, 14, shade(WOOD_D, 0.8))
    books(c, 2, 8, 29, 10, 1)
    books(c, 2, 12, 22, 14, 2)
    c.ellipse(26, 13, 2, 1.5, PORC)           # 백자 연적
    return c.outline()


def double_bookshelf():
    c = C(32, 32)
    c.box(0, 6, 31, 23, WOOD)                 # 사방탁자: 네 칸
    c.vline(15, 7, 22, WOOD_D)
    c.vline(16, 7, 22, WOOD_L)
    c.hline(1, 30, 14, WOOD_D)
    c.hline(1, 30, 15, WOOD_L)
    for x0, y0, x1, y1 in ((2, 8, 14, 13), (17, 8, 29, 13), (2, 16, 14, 21), (17, 16, 29, 21)):
        c.rect(x0, y0, x1, y1, shade(WOOD_D, 0.75))
    books(c, 2, 9, 14, 13, 3)
    c.ellipse(23, 11, 3, 2.5, PORC)            # 백자 항아리
    c.hline(21, 25, 9, shade(PORC, 0.85))
    c.px(22, 11, JJOK_L)
    c.px(24, 12, JJOK_L)
    for i, x in enumerate(range(3, 14, 3)):    # 두루마리
        c.rect(x, 18, x + 1, 21, HANJI if i % 2 == 0 else HANJI_D)
        c.px(x, 18, HONG)
    books(c, 17, 17, 29, 21, 4)
    c.rect(0, 24, 1, 25, WOOD_D)
    c.rect(30, 24, 31, 25, WOOD_D)
    return c.outline()


def large_painting():
    c = C(32, 32)
    c.box(2, 12, 29, 25, WOOD_D)              # 산수화 액자
    c.rect(4, 14, 27, 23, HANJI)
    for x, top in ((6, 19), (9, 16), (12, 18), (17, 15), (21, 17), (25, 19)):
        for y in range(top, 23):
            w = (y - top) // 2
            c.hline(max(4, x - w), min(27, x + w), y, shade(hexc("#6b6f6a"), 0.9 if y < top + 2 else 1.1))
    c.hline(4, 27, 22, hexc("#8aa0a6"))
    c.px(23, 15, HONG)
    c.px(24, 15, HONG)
    c.px(14, 21, INK)                         # 작은 정자
    c.px(15, 21, INK)
    c.px(26, 22, HONG)                        # 낙관
    return c.outline()


def scroll(kind):
    c = C(16, 32)
    c.rect(4, 12, 11, 25, HANJI)              # 족자
    c.rect(3, 11, 12, 11, WOOD_D)
    c.rect(3, 26, 12, 26, WOOD_D)
    c.px(2, 26, BRASS)
    c.px(13, 26, BRASS)
    c.vline(7, 9, 10, INK)
    c.vline(8, 9, 10, INK)
    c.rect(4, 12, 11, 13, JJOK_L)
    if kind == "plum":                        # 매화
        for x, y in ((5, 24), (6, 23), (6, 22), (7, 21), (8, 20), (8, 19), (9, 18), (7, 18), (10, 17)):
            c.px(x, y, INK)
        for x, y in ((7, 22), (9, 20), (6, 19), (10, 18), (9, 16), (5, 21)):
            c.px(x, y, PLUM)
        c.px(10, 24, HONG)
    else:                                     # 글씨
        for x, ys in ((9, (15, 16, 18, 19, 20, 22)), (6, (16, 17, 19, 21, 22, 23))):
            for y in ys:
                c.px(x, y, INK)
        c.px(5, 24, HONG)
    return c.outline()


def fan():
    """태극선(둥근 부채) — 예전 벽시계 자리."""
    c = C(16, 32)
    c.ellipse(7.5, 15.5, 5, 5, HONG)
    for y in range(10, 22):
        for x in range(2, 14):
            if c.p[y][x] is not None and (x - 7.5) + (y - 15.5) * 0.6 > 0:
                c.px(x, y, JJOK)
    c.ellipse(7.5, 15.5, 1.5, 1.5, CHIJA)
    c.vline(7, 21, 25, WOOD_D)
    c.vline(8, 21, 25, WOOD)
    c.px(7, 26, HONG)
    c.px(8, 27, HONG)
    return c.outline()


def screen():
    """일월오봉도 병풍(네 폭) — 예전 화이트보드 자리."""
    c = C(32, 32)
    c.rect(2, 8, 29, 23, hexc("#2c4a78"))
    for x in (9, 16, 23):
        c.vline(x, 8, 23, WOOD_D)
    for cx, top in ((6, 14), (12, 12), (16, 10), (20, 12), (26, 14)):
        for y in range(top, 21):
            w = (y - top)
            c.hline(max(2, cx - w), min(29, cx + w), y, hexc("#3f7d55") if y > top + 1 else hexc("#5e9c6a"))
    c.ellipse(6, 10, 1.5, 1.5, HONG)          # 해
    c.ellipse(25, 10, 1.5, 1.5, PORC)         # 달
    c.hline(2, 29, 21, hexc("#4f8fb5"))       # 물결
    c.hline(2, 29, 22, PORC)
    c.box(1, 7, 30, 7, LACQ)
    c.box(1, 24, 30, 24, LACQ)
    return c.outline()


def pot_plant(kind):
    c = C(16, 32)
    pot = {"orchid": PORC, "bamboo": CELADON, "plum": ONGGI}[kind]
    c.ellipse(7.5, 26, 4.5, 3.5, pot)
    c.hline(3, 12, 23, shade(pot, 1.1))
    c.px(5, 26, JJOK_L if kind == "orchid" else shade(pot, 1.2))
    c.hline(4, 11, 30, shade(pot, 0.7))
    if kind == "orchid":                      # 난초 잎: 길게 휘어진 선
        for pts in (((7, 22), (6, 18), (4, 14), (3, 11)), ((8, 22), (9, 17), (11, 13), (13, 11)),
                    ((7, 22), (7, 16), (8, 11), (8, 8)), ((8, 22), (10, 19), (12, 17), (14, 17))):
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                for t in range(6):
                    c.px(round(x0 + (x1 - x0) * t / 5), round(y0 + (y1 - y0) * t / 5), GREEN_D)
        c.px(9, 9, CHIJA)
        c.px(10, 10, HANJI)
    elif kind == "bamboo":                    # 대나무 세 줄기와 잎
        for x, top in ((5, 4), (8, 2), (11, 6)):
            c.vline(x, top, 22, BAMBOO)
            for y in range(top + 3, 22, 5):
                c.px(x, y, shade(BAMBOO, 0.7))
        for x, y in ((3, 6), (4, 7), (6, 4), (10, 3), (11, 4), (12, 8), (13, 9), (9, 10), (6, 12), (4, 11), (13, 14)):
            c.px(x, y, GREEN)
            c.px(x + 1, y, GREEN_D)
    else:                                     # 매화 분재
        for x, y in ((7, 22), (7, 21), (6, 20), (6, 19), (5, 18), (6, 17), (7, 16), (8, 15), (9, 14), (10, 13),
                     (4, 17), (3, 16), (9, 12), (11, 12), (12, 11), (8, 18), (10, 18)):
            c.px(x, y, WOOD_D)
        for x, y in ((3, 15), (5, 16), (8, 14), (10, 11), (12, 10), (13, 12), (11, 17), (9, 17), (6, 15), (4, 18)):
            c.px(x, y, PLUM)
        c.px(12, 10, HONG)
    return c.outline()


def large_plant():
    """소나무 분재(옹기 화분)."""
    c = C(32, 48)
    c.box(7, 38, 24, 45, ONGGI)
    c.hline(6, 25, 38, shade(ONGGI, 1.25))
    c.hline(9, 22, 41, shade(ONGGI, 1.15))
    for x, y in ((15, 37), (15, 36), (14, 35), (14, 34), (13, 33), (13, 32), (14, 31), (15, 30), (16, 29),
                 (17, 28), (17, 27), (16, 26), (15, 25), (15, 24), (16, 23), (17, 22), (16, 34), (17, 33), (18, 33)):
        c.px(x, y, WOOD_D)
        c.px(x + 1, y, WOOD)
    for cx, cy, rx, ry in ((9, 24, 6, 3), (22, 20, 7, 3.5), (15, 14, 6, 3), (24, 31, 5, 2.5), (8, 31, 4, 2)):
        c.ellipse(cx, cy, rx, ry, PINE)
        c.hline(int(cx - rx + 2), int(cx + rx - 2), int(cy - ry + 1), hexc("#4f8a5e"))
    return c.outline()


def lantern():
    """청사초롱 — 예전 걸이 화분 자리."""
    c = C(16, 32)
    c.vline(7, 2, 7, INK)
    c.rect(5, 8, 10, 9, BRASS)
    c.rect(4, 10, 11, 14, JJOK)
    c.rect(4, 15, 11, 21, HONG)
    c.vline(5, 15, 21, shade(HONG, 1.25))
    c.rect(5, 22, 10, 23, BRASS)
    for x in (6, 8, 10):
        c.vline(x, 24, 27, HONG)
    c.rect(6, 16, 9, 19, shade(HONG, 1.45))                # 안에서 비치는 촛불
    c.rect(7, 17, 8, 18, hexc("#f6c27a"))
    c.outline()
    return c.glow(7.5, 17.5, 8, LAMP, 125)                # 초롱 둘레의 불빛


def onggi():
    c = C(16, 16)
    c.ellipse(7.5, 9, 5.5, 5, ONGGI)
    c.rect(5, 3, 10, 4, shade(ONGGI, 1.15))
    c.hline(5, 10, 3, shade(ONGGI, 1.35))
    c.px(5, 8, shade(ONGGI, 1.4))
    c.px(5, 9, shade(ONGGI, 1.4))
    c.hline(4, 11, 11, shade(ONGGI, 0.75))
    return c.outline()


def basket():
    c = C(16, 16)
    c.rect(3, 4, 12, 14, STRAW)
    for y in range(4, 15):
        for x in range(3, 13):
            if (x + y) % 3 == 0:
                c.px(x, y, shade(STRAW, 0.8))
    c.hline(3, 12, 4, shade(STRAW, 1.25))
    c.hline(3, 12, 14, shade(STRAW, 0.65))
    return c.outline()


def tea():
    """찻잔 둘과 다관(탁자 위 오른쪽 위)."""
    c = C(16, 16)
    c.ellipse(12, 3, 2.5, 2, PORC)
    c.px(14, 2, PORC)
    c.px(15, 1, PORC)
    c.hline(10, 13, 1, shade(PORC, 0.85))
    c.rect(9, 5, 10, 6, CELADON)
    c.px(9, 5, shade(CELADON, 1.2))
    return c.outline()


def low_table(w, h, top_y, top_h, legs_to, seed, deco=True):
    c = C(w, h)
    c.box(1, top_y, w - 2, top_y + top_h, WOOD)
    c.grain(2, top_y + 1, w - 3, top_y + top_h - 1, WOOD, seed)
    c.hline(0, w - 1, top_y, shade(WOOD, 1.25))
    c.rect(2, top_y + top_h + 1, w - 3, top_y + top_h + 2, WOOD_D)
    for x in (2, 3, w - 4, w - 3):
        c.vline(x, top_y + top_h + 3, legs_to, WOOD_D)
    if deco:
        c.px(w // 2 - 1, top_y + top_h + 2, BRASS)
        c.px(w // 2, top_y + top_h + 2, BRASS)
    return c


def coffee_table():
    c = low_table(32, 32, 10, 12, 30, 21)
    c.ellipse(11, 14, 3, 2, PORC)              # 다관
    c.px(14, 13, PORC)
    c.ellipse(18, 16, 1.5, 1, CELADON)
    c.ellipse(22, 15, 1.5, 1, CELADON)
    return c.outline()


def small_table_front():
    c = low_table(32, 32, 13, 10, 31, 22)
    c.ellipse(15, 17, 3, 2, PORC)
    return c.outline()


def small_table_side():
    c = C(16, 48)
    c.box(2, 11, 13, 40, WOOD)
    c.grain(3, 12, 12, 39, WOOD, 23)
    c.rect(3, 41, 12, 42, WOOD_D)
    c.vline(3, 43, 47, WOOD_D)
    c.vline(12, 43, 47, WOOD_D)
    return c.outline()


def big_table():
    """회의용 큰 교자상(붉은 칠 테두리)."""
    c = C(48, 64)
    c.box(1, 12, 46, 54, WOOD_L)
    c.grain(2, 13, 45, 53, WOOD_L, 31, 0.12)
    for x in range(1, 47):
        c.px(x, 12, LACQ)
        c.px(x, 13, shade(LACQ, 1.2))
    for y in range(12, 55):
        c.px(1, y, LACQ)
        c.px(46, y, shade(LACQ, 0.8))
    c.rect(2, 55, 45, 57, shade(LACQ, 0.85))
    c.hline(2, 45, 57, shade(LACQ, 0.6))
    for x in (3, 4, 43, 44):
        c.vline(x, 58, 63, WOOD_D)
    c.ellipse(23.5, 33, 4, 3, PORC)            # 가운데 백자 화병과 매화 한 가지
    c.px(22, 29, WOOD_D)
    c.px(23, 28, WOOD_D)
    c.px(24, 27, WOOD_D)
    c.px(22, 28, PLUM)
    c.px(25, 26, PLUM)
    return c.outline()


def patchwork(c, x0, y0, x1, y1, seed):
    """조각보: 쪽·홍·치자·연두·한지 조각을 잇고 이음선을 그린다."""
    r = random.Random(seed)
    cols = [JJOK_L, HONG, CHIJA, YEONDU, HANJI, JJOK]
    x = x0
    while x <= x1:
        w = r.randint(3, 6)
        y = y0
        while y <= y1:
            h = r.randint(2, 4)
            col = r.choice(cols)
            c.rect(x, y, min(x + w - 1, x1), min(y + h - 1, y1), col)
            c.hline(x, min(x + w - 1, x1), y, shade(col, 1.2))
            y += h
        x += w


def bolster(orient):
    """보료와 안석(긴 방석과 등받이) — 예전 소파 자리."""
    if orient == "side":
        c = C(16, 32)
        c.rect(1, 2, 12, 30, JJOK)
        patchwork(c, 3, 4, 10, 28, 41)
        c.rect(1, 2, 3, 30, shade(JJOK, 0.85))     # 등받이(안석)
        c.hline(1, 12, 30, shade(JJOK, 0.6))
        return c.outline()
    c = C(32, 16)
    if orient == "front":
        c.rect(1, 1, 30, 5, shade(JJOK, 0.85))     # 안석이 뒤
        c.hline(1, 30, 1, JJOK_L)
        c.rect(1, 6, 30, 14, JJOK)
        patchwork(c, 3, 7, 28, 13, 42)
        c.hline(1, 30, 14, shade(JJOK, 0.6))
    else:
        c.rect(1, 3, 30, 10, JJOK)
        patchwork(c, 3, 4, 28, 9, 43)
        c.rect(1, 11, 30, 14, shade(JJOK, 0.85))   # 안석이 앞
        c.hline(1, 30, 11, JJOK_L)
    return c.outline()


def cushion(col, orient="front"):
    """방석: 네 귀에 술, 가운데 수 무늬."""
    c = C(16, 16)
    x0, x1 = (2, 13) if orient != "side" else (1, 11)
    c.rect(x0, 5, x1, 14, col)
    c.hline(x0, x1, 5, shade(col, 1.25))
    c.hline(x0, x1, 14, shade(col, 0.7))
    cx = (x0 + x1) // 2
    c.rect(cx - 1, 8, cx + 1, 10, CHIJA)
    c.px(cx, 9, HONG)
    for x, y in ((x0, 5), (x1, 5), (x0, 14), (x1, 14)):
        c.px(x, y, CHIJA)
    if orient == "front":
        c.rect(x0 + 1, 1, x1 - 1, 4, shade(col, 0.85))   # 뒤에 세운 등방석
        c.hline(x0 + 1, x1 - 1, 1, shade(col, 1.15))
    return c.outline()


def stool():
    c = C(16, 16)
    c.box(2, 5, 13, 9, WOOD)
    c.hline(2, 13, 5, WOOD_L)
    for x in (3, 12):
        c.vline(x, 10, 15, WOOD_D)
    c.hline(4, 11, 12, WOOD_D)
    return c.outline()


def chair(orient):
    """등받이 나무 의자(교의)."""
    c = C(16, 32)
    if orient == "back":
        c.rect(3, 16, 12, 26, WOOD)            # 등판을 뒤에서
        c.rect(5, 18, 10, 24, WOOD_D)
        c.rect(6, 19, 9, 23, shade(WOOD, 1.1))
        c.hline(2, 13, 16, LACQ)
        c.vline(3, 27, 31, WOOD_D)
        c.vline(12, 27, 31, WOOD_D)
    elif orient == "front":
        c.rect(3, 10, 12, 19, WOOD)
        c.rect(5, 12, 10, 18, shade(WOOD, 1.12))
        c.px(7, 14, LACQ)
        c.px(8, 14, LACQ)
        c.hline(2, 13, 10, LACQ)
        c.box(2, 20, 13, 24, WOOD_L)
        c.vline(3, 25, 31, WOOD_D)
        c.vline(12, 25, 31, WOOD_D)
    else:
        c.rect(2, 10, 4, 24, WOOD)
        c.hline(1, 5, 10, LACQ)
        c.box(2, 20, 11, 24, WOOD_L)
        c.vline(2, 25, 31, WOOD_D)
        c.vline(10, 25, 31, WOOD_D)
    return c.outline()


# ── 벽(창호지 벽 + 기와 얹은 윗면) ───────────────────────────────────────
WALL_EDGE = (48, 40, 36)


def wall_sheet() -> Image.Image:
    """16x32 조각 16개(4x4). 인덱스 = 이웃 벽 비트마스크(N=1 E=2 S=4 W=8).
    조각은 타일보다 16px 위로 솟는다. 남쪽이 벽이 아니면 아래 23줄이 보이는 벽면이고,
    남쪽도 벽이면 위에서 내려다본 윗면(기와)만 보인다. 방 색(wallColor)을 곱해 입힌다."""
    sheet = Image.new("RGB", (64, 128))
    for m in range(16):
        n, e, s, w = bool(m & 1), bool(m & 2), bool(m & 4), bool(m & 8)
        c = C(16, 32)
        for y in range(32):
            for x in range(16):
                face = not s and y >= 8
                edge = (y == 0 and not n) or (x == 0 and not w) or (x == 15 and not e) or (face and y == 31)
                if edge:
                    c.px(x, y, WALL_EDGE)
                elif face:
                    c.px(x, y, _wall_face(x, y - 8, w))
                else:
                    c.px(x, y, _wall_cap(x, y, eave=not s and y == 7))
        sheet.paste(c.img().convert("RGB"), ((m % 4) * 16, (m // 4) * 32))
    return sheet


def _wall_cap(x, y, eave=False):
    """기와: 수키와 골이 4칸마다, 네 줄마다 겹친 턱. 벽면 바로 위 줄은 수막새가 늘어선 처마 끝."""
    if eave:
        return (196, 190, 178) if x % 4 in (1, 2) else (52, 50, 54)
    k = x % 4
    v = {0: 0.78, 1: 1.18, 2: 1.32, 3: 0.92}[k]
    if y % 4 == 0:
        v *= 0.82
    return shade(GIWA, v) if v < 1 else shade(GIWA, 1 + (v - 1) * 0.6)


def _wall_face(x, d, has_w):
    """벽면 23줄(d=0..22): 처마 그늘, 상인방, 띠살 창호, 중인방, 머름, 하인방.
    조각마다 왼쪽 끝(x=0)에 문설주를 세워 16px 짜리 창호가 줄지어 선다."""
    beam, beam_l, beam_d = (128, 86, 52), (156, 110, 68), (92, 60, 36)
    hanji, hanji_d = (248, 242, 228), (232, 224, 204)
    bar = (176, 136, 92)
    if d == 0:
        return (70, 58, 50)                                  # 처마 그늘
    if x == 0 and has_w:
        return beam_d                                        # 문설주
    if d == 1:
        return beam_l
    if d == 2:
        return beam
    if 3 <= d <= 13:                                         # 창호: 한지에 띠살
        if x in (1, 15) or d in (3, 13):
            return beam
        if d in (5, 6, 10, 11) or x % 3 == 2:
            return bar
        return hanji if (x + d) % 7 else hanji_d
    if d == 14:
        return beam_l
    if d == 15:
        return beam
    if 16 <= d <= 20:                                        # 머름: 머름동자로 나눈 널
        if x in (1, 8, 15) or d in (16, 20):
            return beam
        return (172, 128, 84) if d != 17 else (190, 146, 100)
    if d == 21:
        return beam_d                                        # 하인방
    return (70, 48, 30)


# ── 컴퓨터 자리: 서안 위 문방구(독서대·책·등잔·붓) ────────────────────────
# 책상 스프라이트와 바닥 행이 같다. 상판은 y 12~19, 그 위로 솟는다.
def _brush_rest(c):
    c.hline(2, 9, 18, WOOD_D)                               # 필가
    c.px(2, 17, WOOD_D); c.px(9, 17, WOOD_D)
    c.hline(3, 8, 17, hexc("#d8c9a6"))                      # 붓대
    c.px(8, 17, INK); c.px(9, 16, INK)                      # 붓 끝


def _lamp(c, flame):
    c.vline(13, 10, 18, WOOD_D)                             # 등잔대
    c.hline(12, 14, 18, WOOD_D)
    c.hline(11, 15, 9, shade(PORC, 0.92))                   # 등잔(백자 접시)
    c.hline(12, 14, 10, shade(PORC, 0.75))
    if flame is not None:
        for x, y, col in flame:
            c.px(x, y, col)


FLAMES = [
    [(13, 8, LAMP), (13, 7, hexc("#ffe9b0")), (13, 6, hexc("#f5a64a"))],
    [(13, 8, LAMP), (13, 7, hexc("#ffe9b0")), (12, 6, hexc("#f5a64a")), (13, 5, hexc("#f08a3a"))],
    [(13, 8, LAMP), (14, 7, hexc("#ffe9b0")), (13, 7, LAMP), (14, 6, hexc("#f5a64a"))],
]


def pc_front(state):
    """독서대에 펼친 책과 등잔. 켜짐 = 책이 펼쳐지고 등잔불이 일렁임(세 칸), 꺼짐 = 덮은 책·꺼진 등잔."""
    c = C(16, 32)
    for i, y in enumerate(range(6, 16)):                    # 비스듬한 독서대 판
        c.hline(1 + (1 if i < 3 else 0), 10 - (1 if i < 3 else 0), y, WOOD if i % 3 else WOOD_L)
    c.vline(2, 16, 18, WOOD_D); c.vline(9, 16, 18, WOOD_D)  # 다리
    c.hline(2, 9, 16, WOOD)
    if state == "off":
        c.rect(2, 9, 9, 15, JJOK)                           # 덮은 책(쪽빛 표지, 흰 제첨)
        c.hline(2, 9, 9, JJOK_L)
        c.rect(7, 10, 8, 14, HANJI)
        for y in (10, 12, 14):
            c.px(2, y, HANJI)                               # 오침 실
        flame = None
    else:
        c.rect(2, 7, 9, 14, HANJI)                          # 펼친 책
        c.vline(5, 7, 14, HANJI_D); c.vline(6, 7, 14, shade(HANJI_D, 0.85))
        for y in (8, 10, 12):
            c.hline(3, 4, y, INK); c.px(8, y, INK); c.px(7, y + 1, INK)
        c.px(3, 13, HONG)                                   # 붉은 권점
        flame = FLAMES[{"on1": 0, "on2": 1, "on3": 2}[state]]
    _lamp(c, flame)
    _brush_rest(c)
    c.outline()
    if flame is not None:
        c.glow(13, 7, 4.5, LAMP, 120)
    return c


def pc_back():
    c = C(16, 32)
    for i, y in enumerate(range(6, 16)):                    # 독서대 뒷판과 받침살
        c.hline(2, 9, y, WOOD_D if i % 4 == 0 else WOOD)
    c.vline(4, 6, 18, WOOD_D); c.vline(7, 6, 18, WOOD_D)
    c.hline(2, 9, 6, HANJI)                                 # 책 윗머리
    _lamp(c, FLAMES[0])
    c.hline(2, 9, 18, WOOD_D)
    c.outline()
    c.glow(13, 7, 4.5, LAMP, 110)
    return c


def pc_side():
    c = C(16, 32)
    for i, y in enumerate(range(6, 16)):                    # 옆에서 본 비스듬한 판
        c.hline(3 + i // 2, 5 + i // 2, y, WOOD)
    c.vline(4, 6, 14, HANJI)                                # 책 두께
    c.vline(9, 14, 18, WOOD_D); c.vline(3, 15, 18, WOOD_D)
    c.hline(3, 9, 16, WOOD)
    _lamp(c, FLAMES[0])
    c.outline()
    c.glow(13, 7, 4.5, LAMP, 110)
    return c


def floor_plain():
    """흙바닥(회벽 마감): 고른 바탕에 잔 얼룩."""
    c = C(16, 16)
    r = random.Random(11)
    for y in range(16):
        for x in range(16):
            c.px(x, y, gray(222 + r.randint(-8, 6)))
    return c


def floor_daecheong():
    """대청마루: 짧은 널을 우물 정(井) 자로 끼운 우물마루."""
    c = C(16, 16)
    r = random.Random(13)
    for y in range(16):
        for x in range(16):
            c.px(x, y, gray(214 + r.randint(-5, 5)))
    c.vline(0, 0, 15, gray(168)); c.vline(1, 0, 15, gray(236))      # 장귀틀
    for y in (0, 5, 10):
        c.hline(2, 15, y, gray(184))
    for x in range(2, 16):
        if (x * 7) % 11 < 2:
            c.px(x, 2, gray(198)); c.px(x, 7, gray(198)); c.px(x, 13, gray(198))
    return c


def floor_jeondol():
    """전돌: 네모 벽돌을 반씩 엇갈려 깐 바닥."""
    c = C(16, 16)
    for y in range(16):
        for x in range(16):
            c.px(x, y, gray(200))
    for row, y0 in enumerate((0, 8)):
        c.hline(0, 15, y0, gray(150))
        c.hline(0, 15, y0 + 1, gray(222))
        for x in ((0, 8) if row == 0 else (4, 12)):
            c.vline(x, y0, y0 + 7, gray(150))
    return c


def floor_gravel():
    """마사토 마당: 잔돌."""
    c = C(16, 16)
    r = random.Random(17)
    for y in range(16):
        for x in range(16):
            c.px(x, y, gray(206 + r.randint(-10, 10)))
    for _ in range(14):
        x, y = r.randrange(16), r.randrange(16)
        c.px(x, y, gray(160)); c.px((x + 1) % 16, y, gray(236))
    return c


FURNITURE = {
    "DESK/DESK_FRONT": desk_front, "DESK/DESK_SIDE": desk_side,
    "BOOKSHELF/BOOKSHELF": bookshelf, "DOUBLE_BOOKSHELF/DOUBLE_BOOKSHELF": double_bookshelf,
    "LARGE_PAINTING/LARGE_PAINTING": large_painting,
    "SMALL_PAINTING/SMALL_PAINTING": lambda: scroll("plum"), "SMALL_PAINTING_2/SMALL_PAINTING_2": lambda: scroll("text"),
    "CLOCK/CLOCK": fan, "WHITEBOARD/WHITEBOARD": screen,
    "PLANT/PLANT": lambda: pot_plant("orchid"), "PLANT_2/PLANT_2": lambda: pot_plant("bamboo"),
    "CACTUS/CACTUS": lambda: pot_plant("plum"), "LARGE_PLANT/LARGE_PLANT": large_plant,
    "HANGING_PLANT/HANGING_PLANT": lantern, "POT/POT": onggi, "BIN/BIN": basket, "COFFEE/COFFEE": tea,
    "COFFEE_TABLE/COFFEE_TABLE": coffee_table, "SMALL_TABLE/SMALL_TABLE_FRONT": small_table_front,
    "SMALL_TABLE/SMALL_TABLE_SIDE": small_table_side, "TABLE_FRONT/TABLE_FRONT": big_table,
    "SOFA/SOFA_FRONT": lambda: bolster("front"), "SOFA/SOFA_BACK": lambda: bolster("back"),
    "SOFA/SOFA_SIDE": lambda: bolster("side"),
    "CUSHIONED_CHAIR/CUSHIONED_CHAIR_FRONT": lambda: cushion(HONG, "front"),
    "CUSHIONED_CHAIR/CUSHIONED_CHAIR_BACK": lambda: cushion(HONG, "back"),
    "CUSHIONED_CHAIR/CUSHIONED_CHAIR_SIDE": lambda: cushion(HONG, "side"),
    "CUSHIONED_BENCH/CUSHIONED_BENCH": lambda: cushion(JJOK, "back"), "WOODEN_BENCH/WOODEN_BENCH": stool,
    "WOODEN_CHAIR/WOODEN_CHAIR_BACK": lambda: chair("back"), "WOODEN_CHAIR/WOODEN_CHAIR_FRONT": lambda: chair("front"),
    "WOODEN_CHAIR/WOODEN_CHAIR_SIDE": lambda: chair("side"),
    "PC/PC_FRONT_ON_1": lambda: pc_front("on1"), "PC/PC_FRONT_ON_2": lambda: pc_front("on2"),
    "PC/PC_FRONT_ON_3": lambda: pc_front("on3"), "PC/PC_FRONT_OFF": lambda: pc_front("off"),
    "PC/PC_BACK": pc_back, "PC/PC_SIDE": pc_side,
}

# 바닥에 놓인 것은 발치 그림자, 벽에 건 것은 오른쪽 아래 그늘을 얹는다(테두리 뒤, 빈 칸에만).
FLOOR_SHADOW = {"DESK", "COFFEE_TABLE", "SMALL_TABLE", "TABLE_FRONT", "SOFA", "CUSHIONED_CHAIR",
                "CUSHIONED_BENCH", "WOODEN_BENCH", "WOODEN_CHAIR", "PLANT", "PLANT_2", "CACTUS",
                "LARGE_PLANT", "POT", "BIN"}
WALL_SHADOW = {"BOOKSHELF", "DOUBLE_BOOKSHELF", "LARGE_PAINTING", "SMALL_PAINTING", "SMALL_PAINTING_2",
               "CLOCK", "WHITEBOARD"}

FLOORS = {0: floor_plain, 1: lambda: floor_jangpan(1, big=True), 2: lambda: floor_jangpan(1), 3: floor_maru,
          4: lambda: floor_jangpan(2), 5: floor_baksuk, 6: floor_daecheong, 7: floor_jeondol, 8: floor_gravel}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", help="모든 그림을 한 장에 4배로 모아 저장할 파일")
    a = ap.parse_args()
    out = []
    for i, f in FLOORS.items():
        im = f().img()
        im.save(OFFICE / "floors" / f"floor_{i}.png")
        out.append(im)
    for i, kind in enumerate(("hwamun", "dot", "patch")):
        im = carpet_sheet(kind)
        im.save(OFFICE / "carpets" / f"carpet_{i}.png")
        out.append(im)
    for key, fn in FURNITURE.items():
        path = OFFICE / "furniture" / f"{key}.png"
        c = fn()
        group = key.split("/")[0]
        if group in FLOOR_SHADOW:
            c.floor_shadow()
        elif group in WALL_SHADOW:
            c.drop_shadow()
        im = c.img()
        old = Image.open(path).size
        assert im.size == old, (key, im.size, old)     # 크기가 달라지면 배치가 어긋난다
        im.save(path)
        out.append(im)
    wall = wall_sheet()
    assert wall.size == Image.open(OFFICE / "walls" / "wall_0.png").size
    wall.save(OFFICE / "walls" / "wall_0.png")
    out.append(wall)
    print(f"바닥 {len(FLOORS)}, 깔개 3, 가구 {len(FURNITURE)}, 벽 16조각")
    if a.preview:
        W = sum(i.width + 4 for i in out)
        sheet = Image.new("RGBA", (W, 128), (60, 70, 60, 255))
        x = 0
        for im in out:
            sheet.paste(im, (x, 0), im.convert("RGBA"))
            x += im.width + 4
        sheet.resize((W * 3, 128 * 3), Image.NEAREST).save(a.preview)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
