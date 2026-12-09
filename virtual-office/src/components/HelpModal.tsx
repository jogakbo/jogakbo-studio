/**
 * 도움말 (12-10, S8). 언제든 머리줄의 「?」나 메뉴의 「도움말」로 연다.
 *
 * 전에는 안내가 docs/*.md 에 있었지만 화면에는 경로 글자로만 나와서, 브라우저만 쓰는
 * 사람은 열 길이 없었다. 서버가 정해 둔 문서만 내준다(/api/docs/help/<이름>).
 */
import { lazy, Suspense, useEffect, useState } from 'react';
import Icon from './Icon';
import { HELP_TOPICS, type HelpTopic } from '../help';

const Markdown = lazy(() => import('./GuideModal').then(m => ({ default: m.Markdown })));

interface Props {
  topic?: HelpTopic;
  onClose: () => void;
  /** 「처음 설정 다시 하기」 */
  onOpenSetup: () => void;
  /** 「화면 둘러보기」 (첫 실행 말풍선 다시 보기) */
  onTour: () => void;
}

export default function HelpModal({ topic = 'start', onClose, onOpenSetup, onTour }: Props) {
  const [cur, setCur] = useState<HelpTopic>(topic);
  const [md, setMd] = useState<Record<string, string>>({});
  const [err, setErr] = useState('');

  useEffect(() => { setCur(topic); }, [topic]);
  useEffect(() => {
    if (md[cur]) return;
    setErr('');
    fetch(`/api/docs/help/${cur}`)
      .then(r => r.json())
      .then(d => (d.markdown ? setMd(m => ({ ...m, [cur]: d.markdown })) : setErr(d.error || '문서를 받지 못했습니다')))
      .catch(() => setErr('스튜디오 서버에 연결하지 못했습니다'));
  }, [cur, md]);

  // 맨 위 '# 제목' 은 탭 이름과 겹치므로 뺀다
  const body = (md[cur] || '').replace(/^---[\s\S]*?---\s*/, '').replace(/^#\s.*\n/, '');

  return (
    <div className="hm-backdrop" onClick={onClose}>
      <div className="hm-panel gd-panel" role="dialog" aria-label="도움말" onClick={e => e.stopPropagation()}>
        <div className="hm-header">
          <span className="hm-title">도움말</span>
          <button className="hm-close" onClick={onClose} aria-label="닫기"><Icon name="close" size={14} /></button>
        </div>
        <div className="gd-tabs" role="tablist">
          {HELP_TOPICS.map(t => (
            <button key={t.id} role="tab" aria-selected={cur === t.id}
                    className={`gd-tab ${cur === t.id ? 'active' : ''}`} onClick={() => setCur(t.id)}>{t.label}</button>
          ))}
        </div>
        <div className="gd-body">
          {cur === 'start' && (
            <div className="hp-acts">
              <button className="hm-save-btn" onClick={() => { onClose(); onOpenSetup(); }}>처음 설정 다시 하기</button>
              <button className="hm-save-btn su-ghost" onClick={() => { onClose(); onTour(); }}>화면 둘러보기</button>
            </div>
          )}
          {err && <div className="gd-err">{err}</div>}
          {!md[cur] && !err && <div className="gd-empty">불러오는 중…</div>}
          {md[cur] && <Suspense fallback={null}><Markdown src={body} /></Suspense>}
        </div>
      </div>
    </div>
  );
}
