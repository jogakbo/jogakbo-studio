import { useEffect, useRef, useState, useCallback } from 'react';
import { faceIndex } from './AgentFace';
import { DEPT_COLORS_OFFICE } from '../deptTheme';
import { useDepartments } from '../departments';
import {
  CHAR_H, CHAR_ROW, CHAR_W, FRAME, TILE,
  WALL_PIECE_H, WALL_PIECE_W,
  carpetPieceRect, loadOfficeAssets, tint, wallPieceRect,
  type OfficeAssets,
} from '../office/pixelAssets';
import {
  CORRIDOR, GRID_H, GRID_W, MEETING_SEATS, ROOMS as DEFAULT_ROOMS, TILE_WALL,
  buildTileMap, carpetCase, layoutFor, wallMask,
  type Facing, type RoomDef, type Seat,
} from '../office/officeLayout';

/** 발밑 좌표가 벽인가. 조작 캐릭터가 벽을 통과하지 않게 한다. */
function blockedAt(tiles: Uint8Array, x: number, y: number): boolean {
  const col = Math.floor(x / TILE);
  const row = Math.floor((y - 1) / TILE);
  if (col < 0 || col >= GRID_W || row < 0 || row >= GRID_H) return true;
  return tiles[row * GRID_W + col] === TILE_WALL;
}

interface Agent { agent_id: string; character_name: string; role: string; department?: string; status?: string; doing?: string; avatar?: number | null; }
interface TaskMsg { sender: string; target: string; payload: string; }

interface Props {
  agents: Agent[];
  cycleStatus: string;
  recentMessages: TaskMsg[];
  onAgentClick?: (agentId: string, dept: string) => void;
  /** 직접 걸어 다닐 수 있게 한다(WASD·방향키). 가상 오피스 화면에서 쓴다. */
  playable?: boolean;
}

/* 오피스 2D 렌더러.
 *
 * 예전에는 바닥·가구·사람을 전부 fillRect 로 손수 그렸다. 실루엣을 깎고
 * 외곽선을 둘러 사람처럼 보이게 하는 데까지 갔지만, 직접 그린 도형은 결국
 * 도형이었다. 이제는 검증된 픽셀 아트 스프라이트를 쓴다(출처와 라이선스는
 * public/assets/office/ATTRIBUTION.md).
 *
 * 그리는 순서가 곧 원근이다.
 *   1) 바닥 → 카펫 → 벽 : 변하지 않는다. 오프스크린에 한 번만 그려 두고 매
 *                         프레임 통째로 복사한다.
 *   2) 가구 + 사람      : 발밑 y 로 정렬해 한 번에 그린다. 그래야 책상 뒤에 선
 *                         사람이 책상에 가려진다.
 *   3) 파티클 · 라벨    : 항상 맨 위.
 */

const BASE_W = GRID_W * TILE;   // 960
const BASE_H = GRID_H * TILE;   // 544

/* 부서 색 — 지금 배치의 방 강조색, 없으면 부서 팔레트 색(deptTheme 이 서버
 * 목록을 읽어 채운다). Proxy 로 두어 아래 그리기 코드는 그대로 읽는다. */
const DEPT_COLOR: Record<string, string> = new Proxy({} as Record<string, string>, {
  get: (_t, k: string) => ROOMS.find(r => r.dept === k)?.accent ?? DEPT_COLORS_OFFICE[k],
});

// ── 에이전트 ─────────────────────────────────────────────
interface PixelAgent {
  id: string; name: string; dept: string; role: string;
  x: number; y: number;         // 발밑 좌표 (베이스 픽셀)
  tx: number; ty: number;       // 목표
  face: Facing;
  seat: Seat | null;            // 평소 자리 (없으면 서성인다)
  /** 남은 경유지. 방을 나갈 때는 문을 지나야 해서 직선으로는 못 간다. */
  path: Array<{ x: number; y: number }>;
  /** 경로 끝에서 바라볼 방향. 회의 자리로 갈 때 쓴다. */
  dest: Seat | null;
  sprite: number;               // char_N
  /** 서버가 알려 준 상태(Idle 이 아니면 일하는 중). */
  statusBusy: boolean;
  /** 서버가 알려 준 '지금 하는 일'(부서 단위). */
  doing: string;
  /** 넘겨받은 일을 자리에서 쓰는(타이핑) 남은 프레임. */
  workTimer: number;
  /** 받은 서류를 들고 읽는 남은 프레임. */
  readTimer: number;
  /** 머리 위에 띄우는 지금 하는 일. 일이 끝나면(타이머 0) 지운다. */
  task: Task | null;
  /** 들고 가는 서류. 있으면 건네러 가는 중이다. */
  carry: Delivery | null;
  /** 앞사람에게 건네는 중이면 다음 건은 기다린다. */
  queue: Delivery[];
  /** 'deliver' 건네러 감 · 'return' 자리로 돌아감 · 'stay' 제자리. */
  mode: 'stay' | 'deliver' | 'return';
  /** 돌아갈 곳: 자리, 자리가 없으면 쉬는 곳. */
  home: { x: number; y: number };
  /** 건네고 나서 잠깐 서 있는 프레임. 끝나면 돌아간다. */
  waitTimer: number;
  /** 잠깐 돌아보는 방향(서류를 받을 때). */
  turnFace: Facing | null;
  turnTimer: number;
  speechBubble?: string;
  speechTimer: number;
}

/** 머리 위 작업 표시. 제목은 나중에 프로젝트 목록에서 채울 수 있게 pid 를 같이 둔다. */
interface Task { verb: string; title: string; pid: string; timer: number; }

/** 한 사람이 다른 사람에게 건네는 일 한 건. */
interface Delivery {
  to: string;          // 받는 사람 id
  said: string;        // 건네며 하는 말
  verb: string;        // 받은 사람이 할 일: 검토·수정·작성·완료
  title: string;
  pid: string;
  color: string;
}

interface CelebParticle {
  id: string; x: number; y: number;
  vx: number; vy: number;
  life: number; maxLife: number;
  color: string; size: number;
}

/* 방 배치는 부서 목록에 따라 바뀐다(officeLayout.layoutFor). 사무실은 한 번에
 * 하나만 떠 있으므로 지금 배치를 모듈 변수로 둔다 — 길찾기·벽 판정 함수들이
 * 인자 없이 읽는다. applyLayout() 만 바꾼다. */
let ROOMS: RoomDef[] = DEFAULT_ROOMS;
let { tiles, roomAt } = buildTileMap(ROOMS);
let layoutKey = '';
function applyLayout(rooms: RoomDef[], key: string) {
  ROOMS = rooms;
  ({ tiles, roomAt } = buildTileMap(rooms));
  layoutKey = key;
}

/* 방이 없는 부서(부서가 8개를 넘을 때)는 공용 공간인 오케스트레이션 방(회의실)에
 * 앉힌다 — 예전에는 ROOMS[0](연구실)로 떨어져 연구부 자리에 겹쳐 앉았다. */
const commonRoom = () => ROOMS.find(r => r.dept === 'orchestration_dept') ?? ROOMS[0];
const hasRoom = (dept: string) => ROOMS.some(r => r.dept === dept);
/** 방 없는 부서 사람의 자리 — 회의 테이블을 끝에서부터(총괄은 앞쪽 CEO 책상을 쓴다). */
const GUEST_SEATS = [...MEETING_SEATS].reverse();

function roomOf(dept: string): RoomDef {
  return ROOMS.find(r => r.dept === dept) ?? commonRoom();
}

/** 타일의 발밑 지점 — 사람은 타일 아래 모서리에 선다. */
function tileFoot(col: number, row: number): { x: number; y: number } {
  return { x: col * TILE + TILE / 2, y: row * TILE + TILE };
}

/** 자리 없는 사람이 쉬는 곳 — CEO 집무실 응접 소파 앞. 한 번 가서 머문다.
 *  (12-09) 전에는 방 안 아무 데나 골라 몇 초마다 옮겨 다녔다. 일이 없는데
 *  돌아다니면 진짜 일이 오갈 때와 구분되지 않는다. */
const REST_SPOTS: Array<[number, number]> = [[25, 12], [26, 12], [25, 13], [26, 13], [24, 13], [27, 13]];
function restSpot(n: number): { x: number; y: number } {
  const [c, r] = REST_SPOTS[n % REST_SPOTS.length];
  return tileFoot(c, r);
}

function lerp(a: number, b: number, t: number) { return a + (b - a) * t; }

/* ── 길찾기 ────────────────────────────────────────────────────────────────
 * 건네러 갈 때 방을 나가 복도를 지나 다른 방으로 들어간다. 방마다 경유지를
 * 손으로 적던 것(toMeeting)은 회의실 한 곳으로만 갔다. 타일 2천 개짜리 격자라
 * 너비 우선 탐색이면 충분하다. 가구는 피하지 않는다(벽만). */
function tileAt(x: number, y: number): [number, number] {
  return [Math.floor(x / TILE), Math.floor((y - 1) / TILE)];
}

/** 몸통 폭만큼 좌우·위를 같이 봐서 문 모서리를 깎아 지나가지 않게 한다. */
function clearAt(x: number, y: number): boolean {
  return !blockedAt(tiles, x - 4, y) && !blockedAt(tiles, x + 4, y) && !blockedAt(tiles, x, y - 6);
}

function lineClear(a: { x: number; y: number }, b: { x: number; y: number }): boolean {
  const d = Math.hypot(b.x - a.x, b.y - a.y);
  const n = Math.max(1, Math.ceil(d / 4));
  for (let i = 1; i <= n; i++) {
    if (!clearAt(lerp(a.x, b.x, i / n), lerp(a.y, b.y, i / n))) return false;
  }
  return true;
}

function findPath(fx: number, fy: number, tx: number, ty: number): Array<{ x: number; y: number }> {
  const [sc, sr] = tileAt(fx, fy);
  const [gc, gr] = tileAt(tx, ty);
  const ok = (c: number, r: number) =>
    c >= 0 && c < GRID_W && r >= 0 && r < GRID_H && tiles[r * GRID_W + c] !== TILE_WALL;
  if (!ok(sc, sr) || !ok(gc, gr)) return [{ x: tx, y: ty }];
  const prev = new Int32Array(GRID_W * GRID_H).fill(-1);
  const start = sr * GRID_W + sc, goal = gr * GRID_W + gc;
  prev[start] = start;
  const q = [start];
  for (let h = 0; h < q.length && prev[goal] < 0; h++) {
    const cur = q[h];
    const c = cur % GRID_W, r = (cur - c) / GRID_W;
    for (const [dc, dr] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      const nc = c + dc, nr = r + dr;
      if (!ok(nc, nr)) continue;
      const ni = nr * GRID_W + nc;
      if (prev[ni] >= 0) continue;
      prev[ni] = cur;
      q.push(ni);
    }
  }
  if (prev[goal] < 0) return [{ x: tx, y: ty }];
  const cells: Array<{ x: number; y: number }> = [];
  for (let i = goal; i !== start; i = prev[i]) cells.push(tileFoot(i % GRID_W, Math.floor(i / GRID_W)));
  cells.reverse();
  if (cells.length) cells[cells.length - 1] = { x: tx, y: ty };
  else cells.push({ x: tx, y: ty });
  // 계단 모양 경로를 곧게 편다: 벽에 막히지 않는 가장 먼 점으로 바로 간다.
  const out: Array<{ x: number; y: number }> = [];
  let from = { x: fx, y: fy };
  let i = 0;
  while (i < cells.length) {
    let j = cells.length - 1;
    while (j > i && !lineClear(from, cells[j])) j--;
    out.push(cells[j]);
    from = cells[j];
    i = j + 1;
  }
  return out;
}

function faceToward(fromX: number, fromY: number, toX: number, toY: number): Facing {
  const dx = toX - fromX, dy = toY - fromY;
  return Math.abs(dx) >= Math.abs(dy) ? (dx > 0 ? 'right' : 'left') : (dy > 0 ? 'down' : 'up');
}

/* ── 오간 말 읽기 ─────────────────────────────────────────────────────────
 * 프로젝트 러너의 문장(bridge/project_runner.py _say)에서 받은 사람이 무엇을
 * 할지와 작업 제목을 읽는다. 모르는 문장은 '검토'(받은 서류를 읽는다)로 본다. */
function verbOf(said: string): string {
  if (/최종 통과|2차 통과/.test(said)) return '완료';
  if (/반려|걸렸|다른 주장/.test(said)) return '수정';
  if (/작성|부탁합니다|인계|전달|착수|승인|좁혔|시작/.test(said) && !/검토 부탁/.test(said)) return '작성';
  return '검토';
}

function titleIn(said: string): string {
  const q = said.match(/'([^']{2,})'/) ?? said.match(/「([^」]{2,})」/);
  if (q) return q[1];
  const dash = said.match(/^(초안 제출|최종 통과[^—]*|요구를 좁혔습니다)\s*—\s*(.+)$/);
  return dash ? dash[2].trim() : '';
}

/** 말줄임 — 캔버스 폭 기준. */
function clip(ctx: CanvasRenderingContext2D, text: string, maxW: number): string {
  if (ctx.measureText(text).width <= maxW) return text;
  let s = text;
  while (s.length > 1 && ctx.measureText(s + '…').width > maxW) s = s.slice(0, -1);
  return s + '…';
}

/** 서류 한 장(6×8). 들고 걷거나 읽을 때 손 높이에 그린다. */
function drawPaper(ctx: CanvasRenderingContext2D, x: number, y: number) {
  ctx.fillStyle = '#f4f1e8';
  ctx.fillRect(x, y, 6, 8);
  ctx.fillStyle = '#8c8a83';
  ctx.fillRect(x + 1, y + 2, 4, 1);
  ctx.fillRect(x + 1, y + 4, 4, 1);
  ctx.fillRect(x + 1, y + 6, 3, 1);
  ctx.strokeStyle = 'rgba(0,0,0,0.35)';
  ctx.lineWidth = 1;
  ctx.strokeRect(x - 0.5, y - 0.5, 7, 9);
}

/* ── 건네기 ────────────────────────────────────────────────────────────────
 * 보내는 사람이 서류를 들고 받는 사람 자리 옆까지 걸어가 건넨다. 받은 사람은
 * 돌아보며 받고, 서류를 들고 읽은 뒤(검토) 자리에서 쓴다(작성·수정). 전에는
 * 빛 덩어리가 방 사이를 날아갔다 — 누가 누구에게 무엇을 넘겼는지 보이지 않았다. */
function startDelivery(a: PixelAgent, d: Delivery, people: PixelAgent[]) {
  const l = people.find(p => p.id === d.to);
  if (!l) return;
  const base = l.home;
  const [lc, lr] = tileAt(base.x, base.y);
  let best: { x: number; y: number } | null = null;
  let bestD = Infinity;
  for (const [dc, dr] of [[-1, 0], [1, 0], [0, 1], [0, -1]]) {
    const c = lc + dc, r = lr + dr;
    if (c < 0 || c >= GRID_W || r < 0 || r >= GRID_H || tiles[r * GRID_W + c] === TILE_WALL) continue;
    const p = tileFoot(c, r);
    const dist = Math.hypot(p.x - a.x, p.y - a.y);
    if (dist < bestD) { best = p; bestD = dist; }
  }
  const spot = best ?? base;
  a.carry = d;
  a.mode = 'deliver';
  a.dest = null;
  a.waitTimer = 0;
  a.path = findPath(a.x, a.y, spot.x, spot.y);
  a.task = { verb: '전달', title: d.title, pid: d.pid, timer: 60 * 60 };
}

/** 받은 사람이 할 일을 건다: 읽기 → 쓰기. '완료' 는 읽지 않고 기뻐한다. */
function takeWork(l: PixelAgent, verb: string, title: string, pid: string, celebs: CelebParticle[], color: string) {
  if (verb === '완료') {
    l.readTimer = 0;
    l.workTimer = 0;
    l.task = { verb, title, pid, timer: 300 };
    for (let j = 0; j < 18; j++) {
      const angle = (j / 18) * Math.PI * 2;
      const speed = 1.2 + Math.random() * 2.4;
      celebs.push({
        id: `${Date.now()}-${j}`, x: l.x, y: l.y - CHAR_H / 2,
        vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed,
        life: 60, maxLife: 60, color, size: 1.5 + Math.random() * 2.5,
      });
    }
    return;
  }
  // 검토는 오래 읽고 짧게 적는다. 작성·수정은 짧게 읽고 오래 쓴다. (60프레임 ≈ 1초)
  l.readTimer = verb === '검토' ? 480 : 150;
  l.workTimer = verb === '검토' ? 240 : 540;
  l.task = { verb, title, pid, timer: l.readTimer + l.workTimer };
}

// ── 말풍선 ───────────────────────────────────────────────
function drawSpeechBubble(ctx: CanvasRenderingContext2D, x: number, y: number, text: string, lift = 0) {
  // 한 줄(24자)로는 "초안 제출 — 첫 영상 채널…" 에서 잘려 무슨 말인지 몰랐다.
  // 두 줄까지 감싸고, 넘치면 말줄임. 전문은 오른쪽 '💬 에이전트 대화' 에 있다.
  ctx.font = '11px "Noto Sans KR", sans-serif';
  const maxW = 150;
  const lines: string[] = [];
  let cur = '';
  let used = 0;
  for (const ch of text) {
    if (cur && ctx.measureText(cur + ch).width > maxW) {
      lines.push(cur);
      cur = '';
      if (lines.length === 2) break;
    }
    cur += ch;
    used += ch.length;
  }
  if (lines.length < 2 && cur) { lines.push(cur); cur = ''; }
  if (used < text.length || cur) {
    const last = lines.length - 1;
    lines[last] = lines[last].slice(0, -1) + '…';
  }

  const w = Math.max(52, ...lines.map(l => ctx.measureText(l).width)) + 16;
  const h = 8 + lines.length * 14;
  const bx = x - w / 2;
  const by = y - CHAR_H - 11 - h - lift;

  ctx.fillStyle = 'rgba(10,13,16,0.92)';
  ctx.fillRect(bx, by, w, h);
  ctx.strokeStyle = 'rgba(255,255,255,0.22)';
  ctx.lineWidth = 1;
  ctx.strokeRect(bx + 0.5, by + 0.5, w - 1, h - 1);
  ctx.fillStyle = 'rgba(10,13,16,0.92)';
  ctx.beginPath();
  ctx.moveTo(x - 4, by + h);
  ctx.lineTo(x + 4, by + h);
  ctx.lineTo(x, by + h + 5);
  ctx.closePath();
  ctx.fill();

  ctx.fillStyle = '#dfe6eb';
  ctx.textAlign = 'center';
  lines.forEach((l, i) => ctx.fillText(l, x, by + 14 + i * 14));
  ctx.textAlign = 'left';
}

/* ── 정지 배경 ────────────────────────────────────────────────────────────
 * 바닥·카펫·벽은 한 번 그리면 변하지 않는다. 매 프레임 2천 개의 타일을 다시
 * 그리는 대신 오프스크린에 한 번 그려 두고 통째로 복사한다. */
function paintStatic(assets: OfficeAssets): HTMLCanvasElement {
  const c = document.createElement('canvas');
  c.width = BASE_W;
  c.height = BASE_H;
  const ctx = c.getContext('2d')!;
  ctx.imageSmoothingEnabled = false;

  // 바닥
  for (let row = 0; row < GRID_H; row++) {
    for (let col = 0; col < GRID_W; col++) {
      const ri = roomAt[row * GRID_W + col];
      const room = ri >= 0 ? ROOMS[ri] : null;
      const pattern = room ? room.floorPattern : CORRIDOR.floorPattern;
      const color = room ? room.floorColor : CORRIDOR.floorColor;
      const img = assets.floors[pattern % assets.floors.length];
      ctx.drawImage(tint(img, color, `f${pattern}:${color}`), col * TILE, row * TILE);
    }
  }

  // 카펫 — 교차점 단위 오토타일. 방 색을 입힌다.
  for (const room of ROOMS) {
    const rug = room.carpet;
    if (!rug) continue;
    const inside = (col: number, row: number) =>
      col >= rug.x && col < rug.x + rug.w && row >= rug.y && row < rug.y + rug.h;
    const img = assets.carpets[rug.variant % assets.carpets.length];
    const sheet = tint(img, rug.color, `c${rug.variant}:${rug.color}`);
    for (let jr = rug.y; jr <= rug.y + rug.h; jr++) {
      for (let jc = rug.x; jc <= rug.x + rug.w; jc++) {
        const cs = carpetCase(inside, jc, jr);
        if (cs === 0) continue;
        const { sx, sy } = carpetPieceRect(cs);
        // 교차점은 타일 경계에 있으므로 반 칸씩 당겨 그린다.
        ctx.drawImage(sheet, sx, sy, TILE, TILE,
          jc * TILE - TILE / 2, jr * TILE - TILE / 2, TILE, TILE);
      }
    }
  }

  // 벽 — 이웃 비트마스크로 조각을 고른다. 조각은 타일보다 16px 위로 솟는다.
  for (let row = 0; row < GRID_H; row++) {
    for (let col = 0; col < GRID_W; col++) {
      const i = row * GRID_W + col;
      if (tiles[i] !== TILE_WALL) continue;
      const ri = roomAt[i];
      const color = ri >= 0 ? ROOMS[ri].wallColor : '#6e7c88';
      const sheet = tint(assets.wall, color, `w:${color}`);
      const { sx, sy } = wallPieceRect(wallMask(tiles, col, row));
      ctx.drawImage(sheet, sx, sy, WALL_PIECE_W, WALL_PIECE_H,
        col * TILE, row * TILE - TILE, WALL_PIECE_W, WALL_PIECE_H);
    }
  }

  return c;
}

export default function PixelOffice({
  agents, cycleStatus, recentMessages, onAgentClick, playable = false,
}: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const assetsRef = useRef<OfficeAssets | null>(null);
  const staticRef = useRef<HTMLCanvasElement | null>(null);
  const stateRef = useRef<{
    pixelAgents: PixelAgent[];
    celebs: CelebParticle[];
    frame: number;
    /** 이미 본 메시지. 처음 받은 묶음은 맨 위 한 건만 보여 준다. */
    seenMsgs: Set<string> | null;
    /** 회의가 끝나는 프레임. 0 이면 회의 중이 아니다. */
    meetingUntil: number;
    /** 방송을 받아 회의를 소집해야 한다는 표시. 정기 회의는 없다(12-09) —
     *  일이 없을 때 사람이 움직이지 않게. */
    meetingRequested: boolean;
    /** 프로젝트 id → 제목. 작업 표시에 쓴다. */
    titles: Map<string, string>;
    /** 프로젝트 id → 마지막으로 본 산출물 제목('초안 제출 — 제목' 등에서). */
    lastTitle: Map<string, string>;
    titlesFetchedAt: number;
  }>({
    pixelAgents: [], celebs: [], frame: 0, seenMsgs: null,
    meetingUntil: 0, meetingRequested: false,
    titles: new Map(), lastTitle: new Map(), titlesFetchedAt: 0,
  });
  const animRef = useRef<number>(0);
  /* 조작 캐릭터. 복도 한가운데에서 시작한다. 키 상태는 ref 에 둔다 —
   * state 로 두면 키를 누를 때마다 렌더가 돈다. */
  const playerRef = useRef({ x: 19.5 * TILE, y: 17 * TILE, face: 'down' as Facing, moving: false });
  const keysRef = useRef<Set<string>>(new Set());
  const [hoveredDept, setHoveredDept] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  // 키 입력 — playable 일 때만 듣는다.
  useEffect(() => {
    if (!playable) return;
    const MOVE_KEYS = new Set([
      'w', 'a', 's', 'd', 'arrowup', 'arrowdown', 'arrowleft', 'arrowright',
    ]);
    const norm = (e: KeyboardEvent) => e.key.toLowerCase();
    const down = (e: KeyboardEvent) => {
      const k = norm(e);
      if (!MOVE_KEYS.has(k)) return;
      // 입력창에 타이핑 중이면 가로채지 않는다.
      const el = document.activeElement;
      if (el && /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)) return;
      e.preventDefault();
      keysRef.current.add(k);
    };
    const up = (e: KeyboardEvent) => keysRef.current.delete(norm(e));
    const blur = () => keysRef.current.clear();
    window.addEventListener('keydown', down);
    window.addEventListener('keyup', up);
    window.addEventListener('blur', blur);
    return () => {
      window.removeEventListener('keydown', down);
      window.removeEventListener('keyup', up);
      window.removeEventListener('blur', blur);
      keysRef.current.clear();
    };
  }, [playable]);

  // 스프라이트 로드
  useEffect(() => {
    let alive = true;
    loadOfficeAssets().then(a => {
      if (!alive) return;
      assetsRef.current = a;
      staticRef.current = paintStatic(a);
      setReady(true);
    }).catch((e: Error) => {
      if (alive) setLoadError(e.message);
    });
    return () => { alive = false; };
  }, []);

  // 방 배치 — 부서 목록이 바뀌면(부서를 만들거나 없앰) 다시 나눈다.
  const depts = useDepartments();
  const deptKey = depts.map(d => `${d.id}:${d.name}:${d.color}`).join('|');
  if (deptKey !== layoutKey) {
    const names: Record<string, string> = {};
    for (const d of depts) names[d.id] = d.name;
    applyLayout(layoutFor(depts.map(d => d.id), names, DEPT_COLORS_OFFICE), deptKey);
    if (assetsRef.current) staticRef.current = paintStatic(assetsRef.current);
  }

  // 에이전트 초기화 / 갱신 — 부서 안에서 자리를 하나씩 나눠 준다.
  const placedFor = useRef('');
  useEffect(() => {
    const prev = stateRef.current.pixelAgents;
    // 방이 다시 나뉘었으면 들고 가던 일을 접고 새 자리로 옮겨 앉힌다.
    const relayout = placedFor.current !== deptKey;
    placedFor.current = deptKey;
    const taken = new Map<string, number>();
    let unseated = 0;
    stateRef.current.pixelAgents = agents.map((a) => {
      const dept = a.department ?? 'orchestration_dept';
      const room = roomOf(dept);
      // 방 없는 부서는 한 줄로 세어 서로 다른 회의석에 앉힌다. 자리가 모자라면
      // 쉬는 곳(응접 소파 앞)에 선다 — 한 자리에 겹쳐 앉히지 않는다.
      const key = hasRoom(dept) ? dept : '__guest';
      const n = taken.get(key) ?? 0;
      taken.set(key, n + 1);
      const seat = hasRoom(dept) ? (room.seats[n] ?? null) : (GUEST_SEATS[n] ?? null);
      const home = seat ? tileFoot(seat.col, seat.row) : restSpot(unseated++);

      const existing = prev.find(p => p.id === a.agent_id);
      if (existing) {
        existing.statusBusy = !!a.status && a.status !== 'Idle';
        existing.doing = a.doing ?? '';
        existing.seat = seat;
        existing.home = home;
        if (relayout) {
          existing.x = existing.tx = home.x;
          existing.y = existing.ty = home.y;
          existing.path = [];
          if (existing.carry) existing.task = null;   // '전달' 표시도 같이 접는다
          existing.carry = null;
          existing.queue = [];
          existing.mode = 'stay';
          existing.dest = null;
          existing.face = seat?.face ?? 'down';
        }
        existing.dept = dept;
        existing.name = a.character_name.split(' ')[0];
        existing.sprite = faceIndex(a.character_name, a.avatar);   // 편집란에서 바꾼 캐릭터를 바로 반영
        return existing;
      }
      const start = home;
      return {
        id: a.agent_id,
        name: a.character_name.split(' ')[0],
        dept,
        role: a.role,
        x: start.x, y: start.y,
        tx: start.x, ty: start.y,
        face: seat?.face ?? 'down',
        seat,
        path: [],
        dest: null,
        sprite: faceIndex(a.character_name, a.avatar),   // 대화·상세 창의 얼굴과 같은 캐릭터
        statusBusy: !!a.status && a.status !== 'Idle',
        doing: a.doing ?? '',
        workTimer: 0,
        readTimer: 0,
        task: null,
        carry: null,
        queue: [],
        mode: 'stay',
        home: start,
        waitTimer: 0,
        turnFace: null,
        turnTimer: 0,
        speechBubble: undefined,
        speechTimer: 0,
      };
    });
  }, [agents, deptKey]);

  // 새 메시지 → 건네기 · 작업 표시
  useEffect(() => {
    if (!recentMessages.length) return;
    const st = stateRef.current;
    const keyOf = (m: TaskMsg) => `${m.sender}${m.target}${m.payload}`;
    let fresh: TaskMsg[];
    if (!st.seenMsgs) {
      // 처음 연 순간에는 지난 일을 다시 재생하지 않는다. 맨 위 한 건만.
      st.seenMsgs = new Set(recentMessages.map(keyOf));
      fresh = [recentMessages[0]];
    } else {
      fresh = recentMessages.filter(m => !st.seenMsgs!.has(keyOf(m)));
      for (const m of fresh) st.seenMsgs.add(keyOf(m));
      if (st.seenMsgs.size > 400) st.seenMsgs = new Set(recentMessages.map(keyOf));
    }

    const fetchTitles = () => {
      if (Date.now() - st.titlesFetchedAt < 20000) return;
      st.titlesFetchedAt = Date.now();
      fetch('/api/projects').then(r => r.json()).then((d: { projects?: Array<{ id: string; title?: string }> }) => {
        for (const p of d.projects ?? []) if (p.title) st.titles.set(p.id, p.title);
      }).catch(() => {});
    };

    // 최신이 위에 있다 — 일어난 순서대로 처리한다.
    for (const last of [...fresh].reverse()) {
      const people = st.pixelAgents;
      const color = DEPT_COLOR[last.sender] ?? '#9aa8b4';
      const text = last.payload.replace(/\[task-[^\]]+\]\s*/g, '');

      /* 프로젝트 러너는 '[prj-…] 말한 사람 → 들은 사람: 내용' 으로 보낸다. */
      const talk = text.match(/^\[(prj-[\w-]+)\]\s*(\S+)\s*→\s*(\S+):\s*(.*)$/);
      const pid = talk?.[1] ?? text.match(/^\[(prj-[\w-]+)\]/)?.[1] ?? '';
      const speaker = talk ? people.find(a => a.name === talk[2]) : undefined;
      const listener = talk ? people.find(a => a.name === talk[3]) : undefined;
      const said = talk ? talk[4] : text.replace(/^\[prj-[\w-]+\]\s*/, '');
      const named = titleIn(said);
      if (named && pid) st.lastTitle.set(pid, named);
      const title = named || (pid ? st.lastTitle.get(pid) ?? '' : '');
      if (pid && !st.titles.has(pid)) fetchTitles();

      // 전체 방송·브리핑·회의는 사람들이 회의실로 모인다(건네기 대신).
      if (/전체|브리핑|회의|방송/.test(said)) {
        st.meetingRequested = true;
        if (speaker) { speaker.speechBubble = said.slice(0, 60); speaker.speechTimer = 360; }
        continue;
      }

      if (speaker && listener && speaker !== listener) {
        const d: Delivery = { to: listener.id, said: said.slice(0, 60), verb: verbOf(said), title, pid, color };
        // 이미 서류를 들고 가는 중이면 그 건을 건넨 뒤 이어서 간다.
        if (speaker.carry) { if (speaker.queue.length < 4) speaker.queue.push(d); }
        else startDelivery(speaker, d, people);
      } else if (speaker) {
        // 자기 일을 이어서 할 때(같은 사람이 다음 산출물도 맡음) — 자리에서 한다.
        speaker.speechBubble = said.slice(0, 60);
        speaker.speechTimer = 360;
        takeWork(speaker, verbOf(said), title, pid, st.celebs, color);
      } else if (!pid) {
        /* 부서 지시(디스패처: 부서 → 부서). 보내는 부서 첫 사람이 받는 부서
         * 첫 사람에게 건넨다. 시스템 알림처럼 받을 사람이 없으면 아무도
         * 움직이지 않는다. */
        const from = people.find(a => a.dept === last.sender);
        const to = people.find(a => a.dept === last.target);
        if (from && to && from !== to) {
          const d: Delivery = { to: to.id, said: text.slice(0, 60), verb: '작성', title: text, pid: '', color };
          if (from.carry) { if (from.queue.length < 4) from.queue.push(d); }
          else startDelivery(from, d, people);
        }
      } else {
        // 프로젝트 진행 알림(누가 누구에게 말한 것이 아님) — 받는 부서 사람이 자리에서 쓴다.
        const receiver = people.find(a => a.dept === last.target);
        if (receiver) {
          receiver.speechBubble = said.slice(0, 60);
          receiver.speechTimer = 240;
          receiver.workTimer = Math.max(receiver.workTimer, 240);
        }
      }
    }
  }, [recentMessages]);

  // ── 메인 루프 ───────────────────────────────────────────
  const animate = useCallback(() => {
    animRef.current = requestAnimationFrame(animate);

    const canvas = canvasRef.current;
    const assets = assetsRef.current;
    const bg = staticRef.current;
    if (!canvas || !assets || !bg) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const { pixelAgents, celebs } = stateRef.current;
    const F = ++stateRef.current.frame;

    ctx.imageSmoothingEnabled = false;
    ctx.fillStyle = '#0a0d10';
    ctx.fillRect(0, 0, BASE_W, BASE_H);
    ctx.drawImage(bg, 0, 0);

    /* ── 회의 소집 · 해산 ──
     * 전체 방송·브리핑·착수 회의 메시지를 받았을 때만 모인다. 예전에는 2분
     * 반마다 정기 회의를 열어, 할 일이 없어도 사람들이 오갔다(12-09 제거).
     * 서류를 들고 가는 사람은 건네는 일을 먼저 끝낸다. */
    const st = stateRef.current;
    let meeting = st.meetingUntil > 0 && F < st.meetingUntil;

    if (!meeting && st.meetingUntil > 0) {
      // 방금 끝났다 — 각자 제자리로.
      st.meetingUntil = 0;
      for (const a of pixelAgents) {
        if (!a.dest) continue;
        a.dest = null;
        a.path = findPath(a.x, a.y, a.home.x, a.home.y);
      }
    } else if (!meeting && st.meetingRequested) {
      st.meetingRequested = false;
      st.meetingUntil = F + 60 * 30;          // 30초쯤 앉아 있는다
      meeting = true;
      let k = 0;
      for (const a of pixelAgents) {
        if (k >= MEETING_SEATS.length) break;
        if (a.mode !== 'stay') continue;
        const target = MEETING_SEATS[k++];
        const chair = tileFoot(target.col, target.row);
        a.dest = target;
        a.path = findPath(a.x, a.y, chair.x, chair.y);
      }
    }

    // ── 조작 캐릭터 ──
    if (playable) {
      const me = playerRef.current;
      const k = keysRef.current;
      const dx = (k.has('d') || k.has('arrowright') ? 1 : 0) - (k.has('a') || k.has('arrowleft') ? 1 : 0);
      const dy = (k.has('s') || k.has('arrowdown') ? 1 : 0) - (k.has('w') || k.has('arrowup') ? 1 : 0);
      me.moving = dx !== 0 || dy !== 0;
      if (me.moving) {
        const SPEED = 1.6;
        // 축을 따로 밀어야 벽에 비스듬히 붙어도 미끄러진다.
        const nx = me.x + (dx / (Math.hypot(dx, dy) || 1)) * SPEED;
        const ny = me.y + (dy / (Math.hypot(dx, dy) || 1)) * SPEED;
        if (!blockedAt(tiles, nx, me.y)) me.x = Math.max(4, Math.min(BASE_W - 4, nx));
        if (!blockedAt(tiles, me.x, ny)) me.y = Math.max(TILE, Math.min(BASE_H - 2, ny));
        me.face = Math.abs(dx) > Math.abs(dy)
          ? (dx > 0 ? 'right' : 'left')
          : (dy > 0 ? 'down' : 'up');
      }
    }

    // ── 에이전트 이동 ──
    /* 사람은 경로(path)가 있을 때만 걷는다. 경로는 건네기·돌아가기·회의만
     * 만든다 — 일이 없는(idle) 사람은 자리(또는 쉬는 곳)에 그대로 있다.
     * 예전에는 몇 초마다 방 안 아무 데로나 걸어갔다(12-09 제거). */
    for (const a of pixelAgents) {
      if (a.path.length) { a.tx = a.path[0].x; a.ty = a.path[0].y; }
      else { a.tx = a.x; a.ty = a.y; }

      const dx = a.tx - a.x, dy = a.ty - a.y;
      const dist = Math.hypot(dx, dy);

      if (dist >= 1.5) {
        const speed = a.carry ? 0.9 : 0.75;   // 서류를 들고 갈 때는 조금 서두른다
        a.x += (dx / dist) * speed;
        a.y += (dy / dist) * speed;
        a.face = faceToward(0, 0, dx, dy);
      } else if (a.path.length) {
        a.x = a.tx; a.y = a.ty;
        a.path.shift();
        if (!a.path.length) {
          // 도착.
          if (a.mode === 'deliver' && a.carry) {
            const d = a.carry;
            const l = pixelAgents.find(p => p.id === d.to);
            a.carry = null;
            a.task = null;
            a.speechBubble = d.said;
            a.speechTimer = 360;
            if (l) {
              a.face = faceToward(a.x, a.y, l.x, l.y);
              // 받는 사람은 돌아보며 받는다.
              l.turnFace = faceToward(l.x, l.y, a.x, a.y);
              l.turnTimer = 70;
              takeWork(l, d.verb, d.title, d.pid, celebs, d.color);
            }
            a.mode = 'return';
            a.waitTimer = 60;            // 건네고 1초쯤 서 있다가 돌아간다
          } else if (a.mode === 'return') {
            a.mode = 'stay';
            a.face = a.seat?.face ?? 'down';
            const next = a.queue.shift();
            if (next) startDelivery(a, next, pixelAgents);
          } else if (a.dest) {
            a.face = a.dest.face;
          } else if (a.seat && Math.hypot(a.home.x - a.x, a.home.y - a.y) < 1.5) {
            a.face = a.seat.face;
          }
        }
      }

      if (a.waitTimer > 0 && --a.waitTimer === 0 && a.mode === 'return') {
        const next = a.queue.shift();
        if (next) startDelivery(a, next, pixelAgents);   // 들고 갈 서류가 더 있으면 바로 간다
        else a.path = findPath(a.x, a.y, a.home.x, a.home.y);
      }

      const walking = a.path.length > 0;
      if (a.turnTimer > 0 && --a.turnTimer === 0) a.turnFace = null;
      // 읽고 쓰는 것은 걷지 않을 때만 진행한다(회의 중에도 손에 든 일은 한다).
      if (!walking && !a.carry && a.turnTimer === 0) {
        if (a.readTimer > 0) a.readTimer--;
        else if (a.workTimer > 0) a.workTimer--;
      }
      if (a.task && a.task.verb !== '전달' && a.task.timer > 0 && !walking) a.task.timer--;
      if (a.task && a.task.timer <= 0) a.task = null;
      if (a.speechTimer > 0 && --a.speechTimer === 0) a.speechBubble = undefined;
      // 타이핑·읽기는 실제 이벤트(일을 넘겨받았을 때)와 서버 상태에서만 켜진다.
    }

    // ── 가구 + 사람을 발밑 y 로 정렬해 한 번에 ──
    const layer: Array<{ y: number; draw: () => void }> = [];

    for (const room of ROOMS) {
      for (const p of room.furniture) {
        const sp = assets.furniture.get(p.id);
        if (!sp) continue;
        const x = p.col * TILE;
        const y = (p.row + 1) * TILE - sp.h;
        layer.push({
          y: y + sp.h,
          draw: () => {
            if (!p.flip) { ctx.drawImage(sp.img, x, y); return; }
            ctx.save();
            ctx.translate(x + sp.w, y);
            ctx.scale(-1, 1);
            ctx.drawImage(sp.img, 0, 0);
            ctx.restore();
          },
        });
      }
    }

    for (const a of pixelAgents) {
      const moving = a.path.length > 0;
      const sheet = assets.chars[a.sprite % assets.chars.length];
      const reading = !moving && a.readTimer > 0 && a.turnTimer === 0;
      /* 읽을 때는 서류가 보이게 돌아앉는다 — 책상을 보고(뒷모습) 읽으면
       * 읽는지 아닌지 보이지 않는다. */
      const face: Facing = a.turnFace
        ?? (reading && a.face === 'up' ? 'down' : a.face);
      const flip = face === 'left';
      const rowKey: keyof typeof CHAR_ROW =
        face === 'up' ? 'up' : face === 'down' ? 'down' : 'right';
      const typing = !moving && (a.workTimer > 0 || a.statusBusy) && a.readTimer === 0;
      const frame = moving
        ? FRAME.walk[(F >> 3) % FRAME.walk.length]
        : reading
          ? FRAME.reading[(F >> 5) % FRAME.reading.length]
          : typing
            ? FRAME.typing[(F >> 4) % FRAME.typing.length]
            : FRAME.walk[0];
      // 서류: 들고 가는 중이거나 읽는 중. 뒷모습(위를 봄)이면 몸에 가려 안 그린다.
      const paper = (a.carry || reading) && face !== 'up';
      const paperX = face === 'left' ? -9 : face === 'right' ? 3 : -3;
      const sx = frame * CHAR_W;
      const sy = CHAR_ROW[rowKey] * CHAR_H;
      const ax = Math.round(a.x), ay = Math.round(a.y);
      const dx = ax - CHAR_W / 2;
      const dy = ay - CHAR_H;

      layer.push({
        y: a.y,
        draw: () => {
          // 발밑 그림자 — 없으면 인물이 바닥에서 떠 보인다.
          ctx.fillStyle = 'rgba(0,0,0,0.28)';
          ctx.beginPath();
          ctx.ellipse(ax, ay - 1, 6, 2.5, 0, 0, Math.PI * 2);
          ctx.fill();

          if (flip) {
            ctx.save();
            ctx.translate(dx + CHAR_W, dy);
            ctx.scale(-1, 1);
            ctx.drawImage(sheet, sx, sy, CHAR_W, CHAR_H, 0, 0, CHAR_W, CHAR_H);
            ctx.restore();
          } else {
            ctx.drawImage(sheet, sx, sy, CHAR_W, CHAR_H, dx, dy, CHAR_W, CHAR_H);
          }
          if (paper) drawPaper(ctx, ax + paperX, ay - 15);
        },
      });
    }

    if (playable) {
      const me = playerRef.current;
      const sheet = assets.chars[1 % assets.chars.length];   // 나는 선비. 0번(임금)은 오케스트레이터 몫
      const flip = me.face === 'left';
      const rowKey: keyof typeof CHAR_ROW =
        me.face === 'up' ? 'up' : me.face === 'down' ? 'down' : 'right';
      const frame = me.moving ? FRAME.walk[(F >> 3) % FRAME.walk.length] : FRAME.walk[0];
      const sx = frame * CHAR_W;
      const sy = CHAR_ROW[rowKey] * CHAR_H;
      const mx = Math.round(me.x), my = Math.round(me.y);

      layer.push({
        y: me.y,
        draw: () => {
          ctx.fillStyle = 'rgba(0,0,0,0.28)';
          ctx.beginPath();
          ctx.ellipse(mx, my - 1, 6, 2.5, 0, 0, Math.PI * 2);
          ctx.fill();
          // 조작 캐릭터임을 알리는 발밑 링 — 12명 사이에서 자기를 못 찾으면
          // 걸어 다닐 수가 없다.
          ctx.strokeStyle = 'rgba(169,200,234,0.85)';
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.ellipse(mx, my - 1, 8, 3.5, 0, 0, Math.PI * 2);
          ctx.stroke();

          if (flip) {
            ctx.save();
            ctx.translate(mx - CHAR_W / 2 + CHAR_W, my - CHAR_H);
            ctx.scale(-1, 1);
            ctx.drawImage(sheet, sx, sy, CHAR_W, CHAR_H, 0, 0, CHAR_W, CHAR_H);
            ctx.restore();
          } else {
            ctx.drawImage(sheet, sx, sy, CHAR_W, CHAR_H,
              mx - CHAR_W / 2, my - CHAR_H, CHAR_W, CHAR_H);
          }
        },
      });
    }

    layer.sort((p, q) => p.y - q.y);
    for (const d of layer) d.draw();

    // ── 방 강조 · 이름표 ──
    for (const room of ROOMS) {
      const rx = room.x * TILE, ry = room.y * TILE;
      const rw = room.w * TILE, rh = room.h * TILE;
      if (hoveredDept === room.dept) {
        ctx.fillStyle = room.accent + '1f';
        ctx.fillRect(rx, ry, rw, rh);
        ctx.strokeStyle = room.accent;
        ctx.lineWidth = 1;
        ctx.strokeRect(rx + 0.5, ry + 0.5, rw - 1, rh - 1);
      }
      ctx.font = 'bold 13px "Noto Sans KR", sans-serif';
      const lw = ctx.measureText(room.label).width + 16;
      ctx.fillStyle = 'rgba(8,10,12,0.88)';
      ctx.fillRect(rx + 6, ry + 3, lw, 19);
      ctx.fillStyle = room.accent;
      ctx.fillRect(rx + 6, ry + 3, 3, 19);
      ctx.fillStyle = '#ecf1f4';
      ctx.fillText(room.label, rx + 15, ry + 17);
    }

    // ── 사람 위 표시: 이름 · 작업중 · 말풍선 ──
    for (const a of pixelAgents) {
      ctx.font = '600 12px "Noto Sans KR", sans-serif';
      ctx.textAlign = 'center';
      const nw = ctx.measureText(a.name).width + 12;
      ctx.fillStyle = 'rgba(8,10,12,0.86)';
      ctx.fillRect(a.x - nw / 2, a.y + 2, nw, 16);
      ctx.fillStyle = DEPT_COLOR[a.dept] ?? '#9aa8b4';
      ctx.fillText(a.name, a.x, a.y + 14);
      ctx.textAlign = 'left';

      /* 머리 위 작업 표시: '검토 · 제목…'. 넘겨받은 일이 있으면 그것, 없으면
       * 서버가 일하는 중이라고 한 사람의 '지금 하는 일'. idle 이면 아무것도. */
      let tag = '';
      let verb = '';
      if (a.task) {
        verb = a.task.verb;
        const t = a.task.title || st.titles.get(a.task.pid) || '';
        tag = t;
      } else if (a.statusBusy) {
        verb = '작업';
        tag = a.doing;
      }
      const deptColor = DEPT_COLOR[a.dept] ?? '#9aa8b4';
      let lift = 0;
      if (verb) {
        ctx.font = 'bold 10px "Noto Sans KR", sans-serif';
        const vw = ctx.measureText(verb).width + 8;
        ctx.font = '10px "Noto Sans KR", sans-serif';
        const body = tag ? clip(ctx, tag, 84) : '';
        const bw = body ? ctx.measureText(body).width + 8 : 0;
        const w = vw + bw;
        const bx = Math.round(a.x - w / 2), by = Math.round(a.y - CHAR_H - 15);
        ctx.fillStyle = 'rgba(8,10,12,0.88)';
        ctx.fillRect(bx, by, w, 13);
        ctx.fillStyle = deptColor;
        ctx.fillRect(bx, by, vw, 13);
        ctx.fillStyle = '#0a0d10';
        ctx.font = 'bold 10px "Noto Sans KR", sans-serif';
        ctx.fillText(verb, bx + 4, by + 10);
        if (body) {
          ctx.fillStyle = '#e4eaee';
          ctx.font = '10px "Noto Sans KR", sans-serif';
          ctx.fillText(body, bx + vw + 4, by + 10);
        }
        // 쓰는 중이면 점 세 개가 깜빡인다.
        if (!a.path.length && a.readTimer === 0 && (a.workTimer > 0 || a.statusBusy)) {
          const lit = Math.floor(F / 12) % 3;
          for (let d = 0; d < 3; d++) {
            ctx.fillStyle = d === lit ? deptColor : 'rgba(255,255,255,0.22)';
            ctx.fillRect(bx + w + 3 + d * 4, by + 5, 2, 2);
          }
        }
        lift = 8;
      }

      if (a.speechBubble && a.speechTimer > 10) {
        ctx.globalAlpha = a.speechTimer < 30 ? a.speechTimer / 30 : 1;
        drawSpeechBubble(ctx, a.x, a.y, a.speechBubble, lift);
        ctx.globalAlpha = 1;
      }
    }

    if (playable) {
      const me = playerRef.current;
      ctx.font = '600 12px "Noto Sans KR", sans-serif';
      ctx.textAlign = 'center';
      const label = '나';
      const nw = ctx.measureText(label).width + 12;
      ctx.fillStyle = 'rgba(10,13,16,0.9)';
      ctx.fillRect(me.x - nw / 2, me.y + 2, nw, 16);
      ctx.fillStyle = '#a9c8ea';
      ctx.fillText(label, me.x, me.y + 14);
      ctx.textAlign = 'left';
    }

    // 메시지가 방 사이를 날아가던 빛 덩어리는 없앴다 — 이제 사람이 걸어가 건넨다.
    for (let i = celebs.length - 1; i >= 0; i--) {
      const c = celebs[i];
      c.x += c.vx; c.y += c.vy; c.vy += 0.08; c.life--;
      if (c.life <= 0) { celebs.splice(i, 1); continue; }
      ctx.globalAlpha = c.life / c.maxLife;
      ctx.fillStyle = c.color;
      ctx.beginPath(); ctx.arc(c.x, c.y, c.size, 0, Math.PI * 2); ctx.fill();
      ctx.globalAlpha = 1;
    }

    if (meeting) {
      const room = ROOMS.find(r => r.dept === 'orchestration_dept');
      if (room) {
        const label = '● 회의 중';
        ctx.font = 'bold 12px "Noto Sans KR", sans-serif';
        const lw = ctx.measureText(label).width + 16;
        const bx = (room.x + room.w / 2) * TILE - lw / 2;
        const by = 15 * TILE + 4;
        ctx.fillStyle = 'rgba(8,10,12,0.9)';
        ctx.fillRect(bx, by, lw, 18);
        ctx.fillStyle = room.accent;
        ctx.fillText(label, bx + 8, by + 13);
      }
    }

    if (cycleStatus !== 'stopped') {
      ctx.font = 'bold 12px "JetBrains Mono", monospace';
      ctx.fillStyle = 'rgba(93,179,126,0.7)';
      ctx.textAlign = 'right';
      ctx.fillText(`● LIVE · ${cycleStatus}`, BASE_W - 10, BASE_H - 10);
      ctx.textAlign = 'left';
    }
  }, [hoveredDept, cycleStatus, playable]);

  useEffect(() => {
    animRef.current = requestAnimationFrame(animate);
    return () => cancelAnimationFrame(animRef.current);
  }, [animate]);

  /* 캔버스는 논리 해상도(960×544)로 고정하고 CSS 로 늘린다. 예전에는 표시
   * 크기에 맞춰 backing store 를 바꾸고 매 프레임 scale() 을 걸었는데, 배율이
   * 정수가 아니면 타일 경계가 흐려진다. 고정 해상도 + image-rendering:pixelated
   * 로 확대하면 픽셀이 그대로 커진다. */
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    canvas.width = BASE_W;
    canvas.height = BASE_H;
    const ctx = canvas.getContext('2d');
    if (ctx) ctx.imageSmoothingEnabled = false;
  }, [ready]);

  /** 화면 좌표 → 캔버스 베이스 좌표.
   *
   *  **레터박스를 빼고 계산한다.** 캔버스는 `object-fit: contain` 이라
   *  요소 안에서 비율을 지키며 가운데 놓이고, 남는 쪽에 빈 띠가 생긴다.
   *  전에는 요소 전체를 그림 전체에 그대로 대응시켰다 — 실측으로 요소
   *  954px 안에 그림이 678px 만 그려지고 좌우 138px 씩이 빈 띠였는데,
   *  그 띠까지 그림인 셈 쳤으니 가로로 최대 139 베이스픽셀이 밀렸다.
   *  사람 판정 상자가 ±10 이므로 **아무도 집히지 않았고**, 방 강조도
   *  엉뚱한 방을 가리켰다. */
  const toBase = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const scale = Math.min(rect.width / BASE_W, rect.height / BASE_H);
    const offX = (rect.width  - BASE_W * scale) / 2;
    const offY = (rect.height - BASE_H * scale) / 2;
    return {
      mx: (e.clientX - rect.left - offX) / scale,
      my: (e.clientY - rect.top  - offY) / scale,
    };
  };

  const handleMouseMove = useCallback((e: React.MouseEvent<HTMLCanvasElement>) => {
    const { mx, my } = toBase(e);
    const col = Math.floor(mx / TILE), row = Math.floor(my / TILE);
    const ri = col >= 0 && col < GRID_W && row >= 0 && row < GRID_H
      ? roomAt[row * GRID_W + col] : -1;
    setHoveredDept(ri >= 0 ? ROOMS[ri].dept : null);
  }, []);

  const handleClick = useCallback((e: React.MouseEvent<HTMLCanvasElement>) => {
    if (!onAgentClick) return;
    const { mx, my } = toBase(e);
    const hit = stateRef.current.pixelAgents.find(a =>
      mx >= a.x - 10 && mx <= a.x + 10 && my >= a.y - CHAR_H && my <= a.y + 4);
    if (hit) onAgentClick(hit.id, hit.dept);
  }, [onAgentClick]);

  if (loadError) {
    return (
      <div className="pixel-office-fallback" role="alert">
        오피스 스프라이트를 불러오지 못했습니다 — {loadError}
      </div>
    );
  }

  return (
    <canvas
      ref={canvasRef}
      className="pixel-office-canvas"
      onMouseMove={handleMouseMove}
      onMouseLeave={() => setHoveredDept(null)}
      onClick={handleClick}
      style={{
        display: 'block',
        width: '100%',
        height: '100%',
        objectFit: 'contain',
        imageRendering: 'pixelated',
        cursor: 'pointer',
      }}
    />
  );
}
