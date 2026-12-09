/* 에이전트의 얼굴 — **사무실 캐릭터와 같은 얼굴**.
 *
 * 캐릭터는 한국 전통 복식 28종이다(scripts/gen_characters.py 가 그린다, 12-08).
 * 얼굴 그림은 캐릭터 시트 정면 첫 칸의 머리~가슴을 8배로 키운 것(`assets/avatars/face_N.png`)이라
 * 사무실과 대화가 같은 사람으로 읽힌다.
 *
 * 누가 어느 캐릭터인지는 에이전트 파일의 `avatar` 가 정한다(편집란에서 고른다).
 * 0번(임금: 익선관·곤룡포)은 오케스트레이터 전용이다. 고르지 않은 사람은 이름으로 정한다 —
 * 매번 같은 얼굴이 나와야 하므로 목록 순서가 아니라 이름에서 뽑는다.
 *
 * 화면 곳곳이 이름만 들고 AgentFace 를 부르므로, 에이전트 목록을 받을 때(api.listAgents)
 * 이름 → 캐릭터 표를 여기에 채워 둔다. 사무실(PixelOffice)도 이 함수를 쓴다.
 */
import type { CSSProperties } from 'react';
import { C } from '../theme';
import CHARS from '../office/characters.json';
import { av } from '../assetUrl';

export interface Character { id: number; name: string; desc: string; reserved: boolean }
export const CHARACTERS: Character[] = CHARS as Character[];
export const KING = 0;

const byName = new Map<string, number>();
const keyOf = (name: string) => (name || '').trim().split(/\s+/)[0];

export function setAgentAvatars(list: { character_name: string; avatar?: number | null }[]) {
  for (const a of list) {
    const k = keyOf(a.character_name);
    if (typeof a.avatar === 'number' && a.avatar >= 0 && a.avatar < CHARACTERS.length) byName.set(k, a.avatar);
    else byName.delete(k);
  }
}

/** 이름(「박코드 사원」처럼 직함이 붙어도 된다)과, 있으면 고른 번호 → 캐릭터 번호. */
export function faceIndex(name: string, avatar?: number | null): number {
  if (typeof avatar === 'number' && avatar >= 0 && avatar < CHARACTERS.length) return avatar;
  const key = keyOf(name);
  const got = byName.get(key);
  if (got !== undefined) return got;
  let h = 0;
  for (const ch of key) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return 1 + (h % (CHARACTERS.length - 1));          // 0번(임금)은 이름으로 걸리지 않는다
}

export default function AgentFace({ name, avatar, color, size = 28, style }: {
  name: string;
  /** 고른 캐릭터 번호. 없으면 이름으로 찾는다. */
  avatar?: number | null;
  /** 부서 색. 얼굴 뒤 바탕과 테두리에 옅게 깐다. */
  color?: string;
  size?: number;
  style?: CSSProperties;
}) {
  const c = color ?? C.muted;
  return (
    <span className="agent-face" aria-hidden="true"
          style={{ width: size, height: size, background: c + '26', boxShadow: `inset 0 0 0 1px ${c}55`, ...style }}>
      <img src={av(`/assets/avatars/face_${faceIndex(name, avatar)}.png`)} alt="" draggable={false} />
    </span>
  );
}
