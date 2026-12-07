/* 에이전트의 얼굴 — **사무실 캐릭터와 같은 얼굴**(2026-11-25).
 *
 * 전에는 대화 목록에서는 이름 첫 글자(박·최·김), 사무실에서는 픽셀 캐릭터,
 * 상세 창에서는 또 다른 옛 스프라이트(원색 모자)였다. 한 사람이 세 군데서
 * 세 얼굴이라 "사무실의 저 사람이 대화의 박코드" 로 이어지지 않았다.
 *
 * 얼굴 그림은 사무실 캐릭터 시트(`assets/office/characters/char_N.png`)의
 * 정면 첫 칸에서 머리~가슴을 잘라 8배로 키운 것이다(`assets/avatars/face_N.png`).
 * 같은 캐릭터 시트에서 나왔으니 사무실과 대화가 같은 사람으로 읽힌다.
 *
 * 누가 어느 얼굴인지는 **여기서만** 정한다. 사무실(PixelOffice)도 이 표를 쓴다.
 * 캐릭터가 여섯이고 사람이 열둘이라 한 얼굴을 둘이 쓰지만, **같은 부서 안에서는
 * 겹치지 않게** 골랐다 — 부서 색 테두리까지 같으면 구분이 안 되기 때문이다.
 */
import type { CSSProperties } from 'react';
import { C } from '../theme';

const FACE: Record<string, number> = {
  김효율: 0,                              // 오케스트레이션
  이연구: 3, 박데이터: 2, 강리서치: 4,       // 학술연구
  최투자: 0, 윤분석: 1,                    // 금융투자
  이아키: 5, 박코드: 4, 최검증: 2,          // 개발
  한콘텐츠: 1, 강작가: 3, 유디자인: 5,       // 콘텐츠생산
};

/** 이름(「박코드 사원」 처럼 직함이 붙어도 된다) → 캐릭터 번호 0~5.
 *  표에 없는 새 사람은 이름으로 정한다 — 매번 같은 얼굴이 나와야 하므로
 *  목록 순서(전에 쓰던 i % 6)가 아니라 이름에서 뽑는다. */
export function faceIndex(name: string): number {
  const key = (name || '').trim().split(/\s+/)[0];
  if (key in FACE) return FACE[key];
  let h = 0;
  for (const ch of key) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return h % 6;
}

export default function AgentFace({ name, color, size = 28, style }: {
  name: string;
  /** 부서 색. 얼굴 뒤 바탕과 테두리에 옅게 깐다. */
  color?: string;
  size?: number;
  style?: CSSProperties;
}) {
  const c = color ?? C.muted;
  return (
    <span className="agent-face" aria-hidden="true"
          style={{ width: size, height: size, background: c + '26', boxShadow: `inset 0 0 0 1px ${c}55`, ...style }}>
      <img src={`/assets/avatars/face_${faceIndex(name)}.png`} alt="" draggable={false} />
    </span>
  );
}
