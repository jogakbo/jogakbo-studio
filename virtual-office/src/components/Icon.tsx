/* 선 아이콘 — 이모지를 대신한다(2026-11-25).
 *
 * 전에는 버튼·탭·알림 종을 이모지로 그렸다(353곳, 75종). 이모지는 OS 마다 모양과
 * 색이 다르고, 색이 제각각이라 상태색(정상·주의·위험)과 섞여 읽히며, "AI 가 만든
 * 화면" 의 대표 신호다. 여기 아이콘은 전부 24 격자·선 굵기 1.75·currentColor 라서
 * 글자색을 따라가고, 어느 OS 에서나 같게 보인다.
 *
 * 외부 아이콘 패키지를 들이지 않았다 — 쓰는 것이 스무 개 남짓이라 직접 그렸다.
 */
import type { CSSProperties } from 'react';

const P: Record<string, string> = {
  close: 'M6 6l12 12M18 6L6 18',
  check: 'M5 12.5l4.5 4.5L19 7',
  alert: 'M12 4l9 16H3l9-16zM12 10v4.5M12 17.5v.01',
  info: 'M12 21a9 9 0 100-18 9 9 0 000 18zM12 11v5M12 8v.01',
  bell: 'M6 16V11a6 6 0 1112 0v5l1.5 2h-15L6 16zM10 20.5a2 2 0 004 0',
  menu: 'M4 7h16M4 12h16M4 17h16',
  plus: 'M12 5v14M5 12h14',
  arrowUp: 'M12 19V5M6 11l6-6 6 6',
  arrowRight: 'M5 12h14M13 6l6 6-6 6',
  search: 'M11 18a7 7 0 100-14 7 7 0 000 14zM20 20l-4-4',
  trash: 'M4 7h16M9 7V4.5h6V7M6.5 7l1 13h9l1-13M10 11v6M14 11v6',
  pencil: 'M4 20l1-4L16 5l3 3L8 19l-4 1zM14 7l3 3',
  pin: 'M9 4h6l-1 6 3 3H7l3-3-1-6zM12 13v7',
  eye: 'M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM12 15a3 3 0 100-6 3 3 0 000 6z',
  eyeOff: 'M4 4l16 16M9.9 5.7A9.6 9.6 0 0112 5.5c6 0 9.5 6.5 9.5 6.5a16 16 0 01-3 3.7M6.2 7.4C3.9 9.2 2.5 12 2.5 12S6 18.5 12 18.5c1.4 0 2.7-.3 3.8-.9',
  file: 'M7 3h7l5 5v13H7V3zM14 3v5h5',
  image: 'M4 5h16v14H4V5zM4 16l5-5 4 4 2-2 5 5M15.5 9.5v.01',
  link: 'M10 14a4 4 0 005.7 0l3-3a4 4 0 00-5.7-5.7l-1 1M14 10a4 4 0 00-5.7 0l-3 3a4 4 0 005.7 5.7l1-1',
  clip: 'M20 11.5l-7.8 7.8a5 5 0 01-7.1-7.1l8.5-8.5a3.3 3.3 0 014.7 4.7l-8.5 8.5a1.7 1.7 0 01-2.4-2.4l7.8-7.8',
  folder: 'M3 6h6l2 2h10v11H3V6z',
  settings: 'M12 15a3 3 0 100-6 3 3 0 000 6zM19 12l2-1.5-2-3.5-2.4.6-1.6-1V4h-4l-.4 2.6-1.6 1L6.6 7 4.6 10.5 6.6 12l-2 1.5 2 3.5 2.4-.6 1.6 1 .4 2.6h4l.4-2.6 1.6-1 2.4.6 2-3.5L19 12z',
  refresh: 'M20 12a8 8 0 11-2.3-5.7M20 4v5h-5',
  upload: 'M12 16V4M7 9l5-5 5 5M4 20h16',
  clock: 'M12 21a9 9 0 100-18 9 9 0 000 18zM12 7v5l3 2',
  chevronUp: 'M6 15l6-6 6 6',
  chevronDown: 'M6 9l6 6 6-6',
  history: 'M3 12a9 9 0 103-6.7M3 4v4h4M12 8v4l3 2',
  grid: 'M4 4h6v6H4V4zM14 4h6v6h-6V4zM4 14h6v6H4v-6zM14 14h6v6h-6v-6z',
  chat: 'M4 5h16v11H9l-5 4V5z',
  user: 'M12 12a4 4 0 100-8 4 4 0 000 8zM4 21c0-4 3.6-6.5 8-6.5s8 2.5 8 6.5',
  users: 'M9 11a3.5 3.5 0 100-7 3.5 3.5 0 000 7zM2.5 20c0-3.5 3-5.5 6.5-5.5s6.5 2 6.5 5.5M16 4.6a3.5 3.5 0 010 6.3M18 14.8c2.1.6 3.5 2.4 3.5 5.2',
  book: 'M4 19V5a2 2 0 012-2h14v14H6a2 2 0 00-2 2zm0 0a2 2 0 002 2h14',
  chart: 'M4 20V11M10 20V5M16 20v-6M3 20h18',
  network: 'M12 8a2.5 2.5 0 100-5 2.5 2.5 0 000 5zM5 21a2.5 2.5 0 100-5 2.5 2.5 0 000 5zM19 21a2.5 2.5 0 100-5 2.5 2.5 0 000 5zM11 7.5l-5 9M13 7.5l5 9M7.5 18.5h9',
  cpu: 'M7 7h10v10H7V7zM10 10h4v4h-4v-4zM9 3v4M15 3v4M9 17v4M15 17v4M3 9h4M3 15h4M17 9h4M17 15h4',
  bookmark: 'M7 3h10v18l-5-4-5 4V3z',
  send: 'M4 12l16-8-6 16-3-7-7-1z',
  // 4단계(2026-11-25) — 지웠던 자리(구역 머리글·연동 카드·관리 타일)를 다시 채운다
  inbox: 'M3 13l3-8h12l3 8v6H3v-6zM3 13h5l1.5 2.5h5L16 13h5',
  bulb: 'M9 18h6M10 21h4M12 3a6 6 0 00-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0012 3z',
  code: 'M8 7l-5 5 5 5M16 7l5 5-5 5M13.5 4l-3 16',
  calendar: 'M4 6h16v14H4V6zM4 10h16M8 3v5M16 3v5',
  play: 'M4 6.5A2.5 2.5 0 016.5 4h11A2.5 2.5 0 0120 6.5v11a2.5 2.5 0 01-2.5 2.5h-11A2.5 2.5 0 014 17.5v-11zM10 9l5 3-5 3V9z',
  card: 'M3 6h18v12H3V6zM3 10h18M7 15h4',
  key: 'M8 15a4 4 0 110-8 4 4 0 010 8zM12 11h9M18 11v3M15 11v2',
  layers: 'M12 3l9 5-9 5-9-5 9-5zM3 13l9 5 9-5',
  // 5단계 — 테마 단추
  sun: 'M12 16a4 4 0 100-8 4 4 0 000 8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4',
  moon: 'M20 14.5A8 8 0 019.5 4a8 8 0 1010.5 10.5z',
  monitor: 'M3 5h18v11H3V5zM9 20h6M12 16v4',
};

export type IconName = keyof typeof P;

export default function Icon({ name, size = 16, style, title }: {
  name: IconName; size?: number; style?: CSSProperties; title?: string;
}) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
         strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round"
         aria-hidden={title ? undefined : true} role={title ? 'img' : undefined}
         style={{ flexShrink: 0, display: 'inline-block', verticalAlign: '-0.15em', ...style }}>
      {title ? <title>{title}</title> : null}
      <path d={P[name]} />
    </svg>
  );
}
