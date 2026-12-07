/* 테마 — 어두운 / 밝은 / 기기 설정 따라 (2026-11-25).
 *
 * CSS 쪽은 변수만 바꾸면 되지만, 화면 코드(TSX)에는 색을 **글자로** 들고
 * 계산하는 곳이 있다 — 부서 색에 투명도를 붙이는 `color + '26'`, 캔버스의
 * fillStyle 같은 것. 그래서 JS 도 지금 테마의 색표를 하나 갖는다(C).
 *
 * 테마는 index.html 의 첫 스크립트가 그리기 전에 <html data-theme> 에 찍는다
 * (그래야 밝은 테마를 고른 사람이 어두운 화면이 번쩍 뜨는 것을 안 본다).
 * 여기서는 그 값을 읽기만 한다. 바꿀 때는 저장하고 **새로고침** 한다 —
 * 화면 곳곳이 들고 있는 색 글자를 일일이 다시 계산하게 만드는 것보다
 * 확실하고, 테마는 자주 바꾸는 것이 아니다.
 */
export type ThemePref = 'dark' | 'light' | 'system';
export type Theme = 'dark' | 'light';

const KEY = 'mt-theme';

export const THEME: Theme =
  typeof document !== 'undefined' && document.documentElement.dataset.theme === 'light' ? 'light' : 'dark';

export function getThemePref(): ThemePref {
  try {
    const v = localStorage.getItem(KEY);
    if (v === 'light' || v === 'dark' || v === 'system') return v;
  } catch { /* 저장소를 못 쓰면 기본값 */ }
  return 'light';   // 조각보는 밝은 한지색이 기본(2026-12-03, 12-07 따뜻한 한지·먹·쪽빛)
}

export function setThemePref(p: ThemePref) {
  try { localStorage.setItem(KEY, p); } catch { /* 이번 창에서만 */ }
  window.location.reload();
}

const DARK = {
  text: '#f5e9de', text2: '#dccbbe', muted: '#b8a59a', muted2: '#a08d82', muted3: '#6f5f56',
  bg: '#211b19', bg2: '#1a1514', bg3: '#2b2422', line: '#473b36',
  primary: '#8fb0dc', primary2: '#7397c9', primaryInk: '#14243b',
  ok: '#8fb48a', okText: '#b9d3b4', warn: '#e3bb6a', danger: '#e08a80', dangerText: '#f0b8b1',
  coral: '#e08a80', info: '#8fb0dc', orange: '#e0a070', gold: '#e3bb6a',
};
const LIGHT: typeof DARK = {
  text: '#2e211d', text2: '#4e3d36', muted: '#67574f', muted2: '#6f5d55', muted3: '#ab998d',
  bg: '#faf4eb', bg2: '#f3e9dc', bg3: '#fffdf8', line: '#e3d4c1',
  primary: '#2b4c7e', primary2: '#213c65', primaryInk: '#ffffff',
  ok: '#3c6e47', okText: '#335f3d', warn: '#8a5f0e', danger: '#a8423a', dangerText: '#963a33',
  coral: '#a8423a', info: '#2b4c7e', orange: '#a65a24', gold: '#8f6410',
};

/** 지금 테마의 색표. 화면 코드에서 색 글자가 필요할 때 이것을 쓴다. */
export const C = THEME === 'light' ? LIGHT : DARK;
