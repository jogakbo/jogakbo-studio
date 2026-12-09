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

/* 팔레트(12-09) — 부서를 사용자가 만든다. 부서 매니페스트의 color 번호가
 * 이 배열의 자리를 가리킨다(shared_memory/departments.py PALETTE 와 같은 수).
 * 0~4 는 옛 다섯 부서의 색 그대로: 0 연구 · 1 금융 · 2 총괄 · 3 개발 · 4 콘텐츠.
 * 5~7 은 새 부서용: 청록 · 보라 · 올리브. 밝은 테마 칸은 흰 바탕 4.5:1 이상. */
export const DEPT_PALETTE_OFFICE = [
  '#6b9bd1', '#e2b04f', '#5db37e', '#c98a5b', '#c97a9e', '#5fb3ad', '#a58bd6', '#a2ad62',
];
const DEPT_PALETTE_LIGHT = [
  '#2f68ae', '#8f6410', '#2f7a5a', '#7259a8', '#b04a76', '#1e716c', '#6a4fb0', '#5c6620',
];
export const DEPT_PALETTE: string[] = THEME === 'light' ? DEPT_PALETTE_LIGHT : DEPT_PALETTE_OFFICE;

/** 서버에서 읽은 부서의 색 번호를 색 표에 올린다. 표를 **제자리에서** 고쳐서,
 *  DEPT_COLORS 를 들고 있던 화면(사무실·대화·피드)이 새 부서 색도 그대로 읽는다. */
export function registerDeptColors(rows: { id: string; color: number }[]): void {
  for (const r of rows) {
    const i = Number.isInteger(r.color) && r.color >= 0 && r.color < DEPT_PALETTE_OFFICE.length ? r.color : 5;
    DEPT_COLORS_OFFICE[r.id] = DEPT_PALETTE_OFFICE[i];
    DEPT_COLORS_LIGHT[r.id] = DEPT_PALETTE_LIGHT[i];
  }
}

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
