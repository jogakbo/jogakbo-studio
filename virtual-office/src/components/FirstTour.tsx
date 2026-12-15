/**
 * 첫 실행 말풍선 (12-10, S9). 처음 설정을 마친 뒤 한 번, 화면의 네 곳을 짚는다.
 *
 * 다 보거나 건너뛰면 서버(/api/setup tour_done)에 적는다 — 브라우저에만 적으면 다른 브라우저나
 * 폰에서 또 뜬다. 다시 보려면 도움말 → 처음 1시간 → 「화면 둘러보기」.
 * 짚을 곳을 못 찾으면(좁은 화면에서 숨은 탭 등) 그 말풍선은 화면 가운데에 띄운다.
 */
import { useEffect, useLayoutEffect, useState } from 'react';

const STEPS: { target: string; title: string; text: string }[] = [
  { target: 'chat', title: '보보에게 묻기',
    text: '여기에 물어보세요. 위키에 넣은 자료가 있으면 그것을 근거로 답하고, 어느 문서인지 밝힙니다.' },
  { target: 'tab-knowledge', title: '위키에 자료 넣기',
    text: '지식베이스 탭의 「＋ 자료 넣기」로 PDF·문서·웹 주소를 넣습니다. 넣을 것이 없으면 예제 자료부터 넣어 보세요.' },
  { target: 'new-project', title: '프로젝트 맡기기',
    text: '결과물이 필요한 일은 맨 위 「＋ 새 프로젝트」로 맡깁니다. 일을 맡기는 곳은 여기 하나입니다. 처음이면 프로젝트 탭의 템플릿 하나를 골라 보세요. 결재함의 착수 승인을 눌러야 부서가 움직입니다.' },
  { target: 'help', title: '막히면 도움말',
    text: '무료 클라우드 키 받기, 위키 쓰는 법, 자주 막히는 것이 여기 있습니다. 이 둘러보기도 여기서 다시 볼 수 있습니다.' },
];

const W = 300;

export default function FirstTour({ onDone }: { onDone: () => void }) {
  const [i, setI] = useState(0);
  const [box, setBox] = useState<DOMRect | null>(null);
  const step = STEPS[i];

  useLayoutEffect(() => {
    const el = document.querySelector(`[data-tour="${step.target}"]`) as HTMLElement | null;
    const r = el?.getBoundingClientRect();
    setBox(r && r.width > 0 && r.height > 0 ? r : null);
  }, [step.target]);

  function finish() {
    void fetch('/api/setup', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                               body: JSON.stringify({ tour_done: true }) }).catch(() => {});
    onDone();
  }

  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') finish(); };
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  });

  // 말풍선 자리: 대상 아래(공간이 없으면 위), 가로는 화면 안에 가둔다
  const vw = window.innerWidth, vh = window.innerHeight;
  let style: React.CSSProperties = { left: (vw - W) / 2, top: vh / 2 - 90 };
  if (box) {
    const below = box.bottom + 12 + 170 < vh;
    style = {
      left: Math.min(Math.max(12, box.left + box.width / 2 - W / 2), vw - W - 12),
      top: below ? box.bottom + 12 : Math.max(12, box.top - 12 - 170),
    };
  }

  return (
    <div className="ft-layer" role="dialog" aria-label={`화면 둘러보기 ${i + 1}/${STEPS.length}`}>
      {box && <div className="ft-ring" style={{ left: box.left - 6, top: box.top - 6,
                                                width: box.width + 12, height: box.height + 12 }} />}
      <div className="ft-pop" style={{ ...style, width: W }}>
        <div className="ft-count">{i + 1} / {STEPS.length}</div>
        <b>{step.title}</b>
        <p>{step.text}</p>
        <div className="ft-acts">
          <button className="ft-skip" onClick={finish}>그만 보기</button>
          {i > 0 && <button className="hm-save-btn su-ghost" onClick={() => setI(i - 1)}>이전</button>}
          {i < STEPS.length - 1
            ? <button className="hm-save-btn" onClick={() => setI(i + 1)} autoFocus>다음</button>
            : <button className="hm-save-btn" onClick={finish} autoFocus>시작하기</button>}
        </div>
      </div>
    </div>
  );
}
