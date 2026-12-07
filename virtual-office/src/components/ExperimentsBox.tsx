/**
 * 실험 기록 — 결재로 돌린 측정(실험 실행기)의 목록과 결과 요약 (11-26).
 *
 * 연구 1·2호의 측정은 프로젝트가 아니라 "부서 제안 → 결재 → 실험 실행기" 로 돈다.
 * 그래서 프로젝트 목록에는 "완료" 로만 남고 실제로 돌고 있는 연구가 화면 어디에도
 * 없었다. 여기에 실행 기록을 모은다 — 누르면 결과 요약(summary.md)이 펼쳐진다.
 */
import { useEffect, useState } from 'react';
import Section from './Section';
import { pollInterval } from '../poll';
import { Markdown } from './GuideModal';

type Run = {
  id: string; experiment: string; params?: Record<string, string>;
  status: 'running' | 'done' | 'failed' | string;
  started?: number; finished?: number; summary?: string;
};

const STATUS: Record<string, string> = { running: '도는 중', done: '끝남', failed: '실패' };

function when(ts?: number) {
  if (!ts) return '';
  return new Date(ts * 1000).toLocaleString('ko-KR', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

export default function ExperimentsBox() {
  const [runs, setRuns] = useState<Run[]>([]);
  const [open, setOpen] = useState(false);
  const [openId, setOpenId] = useState('');

  useEffect(() => {
    const load = () => fetch('/api/experiments').then(r => r.json())
      .then(d => setRuns(d.runs ?? [])).catch(() => {});
    load();
    const t = pollInterval(load, 15000);
    return () => clearInterval(t);
  }, []);

  const running = runs.filter(r => r.status === 'running').length;
  return (
    <Section className="ceo-experiments" icon="chart" title="실험 기록"
      count={runs.length ? `${runs.length}건${running ? ` · ${running}건 도는 중` : ''}` : '아직 없음'}
      hint="결재로 돌린 측정 — 누르면 결과 요약"
      open={open} onToggle={() => setOpen(v => !v)}>
      <div className="xb-list">
        {runs.map(r => (
          <div key={r.id} className="xb-row">
            <button className="xb-head" onClick={() => setOpenId(id => (id === r.id ? '' : r.id))}
                    aria-expanded={openId === r.id}>
              <span className={`xb-pill ${r.status}`}>{STATUS[r.status] ?? r.status}</span>
              <span className="xb-name">{r.experiment}</span>
              <span className="xb-params">
                {Object.entries(r.params ?? {}).map(([k, v]) => `${k}=${v}`).join(' · ')}
              </span>
              <span className="xb-when">{when(r.finished ?? r.started)}</span>
            </button>
            {openId === r.id && (
              <div className="xb-summary pj-art-body">
                {r.summary ? <Markdown src={r.summary} />
                  : (r.status === 'running' ? '아직 도는 중입니다.' : '결과 요약 파일이 없습니다.')}
              </div>
            )}
          </div>
        ))}
      </div>
    </Section>
  );
}
