import { THEME, C } from './theme';
/* 부서 색 — 이 파일 하나가 기준이다.
 *
 * 예전에는 부서 색이 세 군데에 따로 있었다. 사무실 방(officeLayout), 사무실
 * 아래 부서 칩(OfficeView), 대화·피드·팀 목록(api.ts deptColors). 같은 연구부가
 * 방에서는 파랑, 칩에서는 청록, 대화 프로필에서는 초록이었다 — 사무실에서
 * 파란 방의 사람이 대화 패널에서는 초록 동그라미로 나오니 누가 누구인지
 * 이어지지 않았다.
 *
 * 기준은 사무실 방 색이다. 사용자가 가장 오래 보는 화면이 거기라서다.
 */
/* 사무실(캔버스 그림) 색 — 테마와 무관하다. 사무실은 화면 속의 "창" 이라
 * 밝은 테마에서도 밤 사무실 그대로 둔다. */
export const DEPT_COLORS_OFFICE: Record<string, string> = {
  research_dept:      '#6b9bd1',   // 학술연구부 — 파랑
  finance_dept:       '#e2b04f',   // 금융투자부 — 금색
  orchestration_dept: '#5db37e',   // CEO실 · 회의실 — 초록
  dev_dept:           '#c98a5b',   // 개발실 — 구리
  content_dept:       '#c97a9e',   // 콘텐츠생산부 — 장미
};

/* 글자·테두리에 쓰는 부서 색. 밝은 테마에서는 흰 바탕 위 4.5:1 이 나오게
 * 한 톤씩 짙다(금색 #e2b04f 는 흰 바탕에서 1.9:1 이라 글자로 못 읽는다).
 * 같은 값이 CSS 변수 --d-* 에도 있다(hermes.css). */
const DEPT_COLORS_LIGHT: Record<string, string> = {
  research_dept: '#2f68ae', finance_dept: '#8f6410', orchestration_dept: '#2f7a5a',
  dev_dept: '#7259a8', content_dept: '#b04a76',
};

export const DEPT_COLORS: Record<string, string> =
  THEME === 'light' ? DEPT_COLORS_LIGHT : DEPT_COLORS_OFFICE;

export const DEPT_FALLBACK = C.muted;

export function deptColor(dept?: string): string {
  return (dept && DEPT_COLORS[dept]) || DEPT_FALLBACK;
}

/** 옅은 배경용. '#rrggbb' → 'rgba(r,g,b,a)' */
export function deptTint(dept: string | undefined, alpha: number): string {
  const hex = deptColor(dept).replace('#', '');
  const n = parseInt(hex, 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${alpha})`;
}
