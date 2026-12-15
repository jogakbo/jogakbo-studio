/**
 * 링크 위키화 진행·결과 카드 (12-11). 「자료 넣기」 창과 메인 채팅의 [넣기] 가 같이 쓴다.
 *
 * 링크마다: 대기 → 읽는 중 → 요약 중 → 완료 / 이미 있음 / 못 읽음 / 나중에 / 실패.
 * 완료 카드에는 요약 몇 줄, 문서 경로, 확인하지 못한 것(못 읽은 것 + 원문과 대조 안 된 줄)을 보인다.
 * 서버(kb_link)가 뒤에서 돌리므로 창을 닫아도 작업은 계속된다.
 */
import { useEffect, useRef, useState } from 'react';
import { api, type KbLinkItem, type KbLinkJob } from '../api';

const STAGE_LABEL: Record<string, string> = {
  queued: '대기', reading: '읽는 중', writing: '요약 중',
};
const STATUS_LABEL: Record<string, string> = {
  done: '완료', exists: '이미 있음', unreadable: '못 읽음', waiting: '나중에', failed: '실패', duplicate: '중복',
};

export function itemState(it: KbLinkItem): { label: string; tone: 'busy' | 'ok' | 'same' | 'bad' | 'wait' } {
  if (it.stage !== 'finished') return { label: STAGE_LABEL[it.stage] ?? '대기', tone: 'busy' };
  const label = STATUS_LABEL[it.status] ?? '실패';
  if (it.status === 'done') return { label, tone: 'ok' };
  if (it.status === 'exists' || it.status === 'duplicate') return { label, tone: 'same' };
  if (it.status === 'waiting') return { label, tone: 'wait' };
  return { label, tone: 'bad' };
}

/** 작업 하나를 끝날 때까지 2초마다 읽는다. 끝나면 멈춘다. */
export function useLinkJob(initial: KbLinkJob | null): KbLinkJob | null {
  const [job, setJob] = useState<KbLinkJob | null>(initial);
  const id = initial?.id ?? '';
  const live = useRef(true);
  useEffect(() => {
    live.current = true;
    setJob(initial);
    if (!id || initial?.finished) return () => { live.current = false; };
    let timer = 0;
    const tick = async () => {
      const j = await api.kbLinkJob(id);
      if (!live.current) return;
      if (j && !Array.isArray(j.items)) return;     // 작업이 없다(서버를 다시 띄움) — 마지막 상태를 그대로 둔다
      if (j) setJob(j);
      if (!j || !j.finished) timer = window.setTimeout(() => void tick(), 2000);
    };
    timer = window.setTimeout(() => void tick(), 800);
    return () => { live.current = false; window.clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);
  return job;
}

function hostOf(url: string): string {
  try { return new URL(url).host.replace(/^www\./, ''); } catch { return url; }
}

interface Props {
  job: KbLinkJob;
  onOpen: (path: string) => void;
  /** 채팅 안에서는 요약을 두 줄까지만 */
  compact?: boolean;
}

export default function KbLinkCards({ job, onOpen, compact }: Props) {
  const busy = job.items.filter(it => it.stage !== 'finished').length;
  return (
    <div className={`kl-list ${compact ? 'compact' : ''}`} aria-live="polite">
      <div className="kl-head">
        {busy ? `링크 ${job.items.length}개 중 ${job.items.length - busy}개 끝남 · 창을 닫아도 계속합니다`
              : `링크 ${job.items.length}개 끝남`}
        {job.model ? <span className="kl-model"> · 모델 {job.model}</span> : null}
      </div>
      <ul className="kl-items">
        {job.items.map((it, i) => {
          const st = itemState(it);
          const unchecked = [...(it.unread ?? []), ...(it.unverified ?? []).map(x => `대조 안 됨: ${x}`)];
          return (
            <li key={i} className={`kl-item ${st.tone}`}>
              <div className="kl-row">
                <span className={`kl-badge ${st.tone}`}>{st.label}</span>
                <span className="kl-title" title={it.url}>{it.title || hostOf(it.url)}</span>
                {it.path && (it.status === 'done' || it.status === 'exists') && (
                  <button className="ka-open" onClick={() => onOpen(it.path!)}>열기</button>
                )}
              </div>
              <div className="kl-url">{it.url}</div>
              {it.status === 'done' && it.summary.length > 0 && (
                <ul className="kl-summary">
                  {(compact ? it.summary.slice(0, 2) : it.summary).map((s, k) => <li key={k}>{s}</li>)}
                </ul>
              )}
              {it.path && <div className="kl-path"><code>{it.path}</code></div>}
              {it.reason && it.status !== 'done' && <div className="kl-reason">{it.reason}</div>}
              {it.status === 'done' && unchecked.length > 0 && (
                <details className="kl-unchecked">
                  <summary>확인하지 못한 것 {unchecked.length}건</summary>
                  <ul>{unchecked.map((x, k) => <li key={k}>{x}</li>)}</ul>
                </details>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
