import React from 'react';
import { loadTitle } from './userTitle';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import App from './App';
import './styles/fonts.css';   // 셀프 호스팅 폰트 (외부 CDN 제거)
import './index.css';

/* 새로 빌드한 뒤에도 열려 있던 창은 **옛 파일 이름**으로 탭 코드를 찾는다.
 * 빌드마다 이름(해시)이 바뀌므로 404 → 서버가 index.html 을 돌려주고 →
 * 탭을 누르면 화면이 통째로 비었다(2026-11-25 실측: 프로젝트·지식베이스 탭).
 * 그럴 때 한 번만 새로고침한다. 1분 안에 또 나면 되풀이하지 않는다. */
// 새로 배포되면 알린다(12-07): 열어 둔 탭은 옛 화면을 계속 쓴다. 사장님이 고친 기능을
// 옛 화면에서 보고 "안 된다"고 한 일이 있었다. 1분마다 index.html 의 스크립트 이름을 비교한다.
(() => {
  const mine = document.querySelector<HTMLScriptElement>('script[type="module"][src*="/assets/index-"]')?.src;
  if (!mine) return;                                  // 개발 서버(vite)에서는 하지 않는다
  const name = (s: string) => /assets\/index-[^"'/]+\.js/.exec(s)?.[0];
  let shown = false;
  const check = async () => {
    if (shown || document.hidden) return;
    try {
      const html = await (await fetch('/', { cache: 'no-store' })).text();
      const now = name(html);
      if (!now || now === name(mine)) return;
      shown = true;
      const bar = document.createElement('div');
      bar.setAttribute('role', 'status');
      bar.style.cssText = 'position:fixed;left:50%;bottom:18px;transform:translateX(-50%);z-index:9999;display:flex;'
        + 'gap:12px;align-items:center;padding:10px 14px;border-radius:12px;font-size:13.5px;'
        + 'background:var(--text);color:var(--bg3);';
      bar.textContent = '스튜디오가 새로 배포됐습니다.';
      const btn = document.createElement('button');
      btn.textContent = '새로 고침';
      btn.style.cssText = 'font:inherit;font-weight:700;border:none;border-radius:8px;padding:5px 12px;cursor:pointer;'
        + 'background:var(--primary);color:var(--primary-ink);';
      btn.onclick = () => window.location.reload();
      bar.appendChild(btn);
      document.body.appendChild(bar);
    } catch { /* 서버가 잠깐 꺼져 있으면 다음에 */ }
  };
  window.setInterval(() => void check(), 60_000);
  document.addEventListener('visibilitychange', () => void check());
})();

window.addEventListener('vite:preloadError', (e) => {
  try {
    const last = Number(sessionStorage.getItem('chunk-reload') || 0);
    if (Date.now() - last < 60_000) return;
    sessionStorage.setItem('chunk-reload', String(Date.now()));
  } catch { /* 저장소를 못 써도 새로고침은 한다 */ }
  e.preventDefault();
  window.location.reload();
});

// 호칭(U16)을 먼저 읽고 그린다. 글 곳곳이 호칭을 쓰므로 그린 뒤에 바뀌면 깜빡인다.
void loadTitle().finally(() => ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </React.StrictMode>
));
