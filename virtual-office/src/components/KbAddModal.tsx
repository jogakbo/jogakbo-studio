/**
 * 자료 넣기 (12-09). 파일·웹 주소·글을 위키에 넣는다. 서버(kb_add.py)가 모델 없이 읽고 저장한다.
 *
 * 처음 내려받은 사람에게는 Hermes 가 없어 "이 PDF 위키에 넣어 줘" 를 맡길 곳이 없었다.
 * 지식 주입 칸은 「지식 네트워크」 창 안에 숨어 있었고 글만 받았다.
 *
 * 12-11: 「웹 주소」 칸을 「링크」 칸으로 바꿨다. 링크 여러 개(카톡 대화를 통째로 붙여도 된다)를 받아
 * 서버의 kb_link 엔진이 읽고·요약하고·원문과 대조해 위키 문서(references/)로 만든다. 뒤에서 돌므로
 * 창을 닫아도 계속한다. 파일·글은 전처럼 모델 없이 원문 그대로 넣는다.
 */
import { useEffect, useRef, useState } from 'react';
import Icon from './Icon';
import KbLinkCards, { useLinkJob } from './KbLinkCards';
import KbImportPane from './KbImportPane';
import { api, type KbAddResult, type KbLinkJob } from '../api';

type Kind = 'file' | 'url' | 'text' | 'import';
const LINK_RE = /https?:\/\/[^\s<>"'`]+/g;
const MAX_BYTES = 25 * 1024 * 1024;
const ACCEPT = '.pdf,.docx,.md,.txt,.csv,.json,.html,.htm';

interface Props {
  onClose: () => void;
  /** 넣은 뒤: 목록을 다시 읽고 그 문서를 연다. */
  onAdded: (path: string) => void;
  /** 노트 앱을 가져오거나 되돌린 뒤: 목록을 다시 읽고, 폴더가 있으면 그 폴더를 편다. */
  onImported?: (folder?: string) => void;
}

function readAsDataUrl(f: File): Promise<string> {
  return new Promise((ok, fail) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result));
    r.onerror = () => fail(r.error);
    r.readAsDataURL(f);
  });
}

export default function KbAddModal({ onClose, onAdded, onImported }: Props) {
  const [kind, setKind] = useState<Kind>('file');
  const [files, setFiles] = useState<File[]>([]);
  const [url, setUrl] = useState('');
  const [title, setTitle] = useState('');
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState(false);
  const [done, setDone] = useState<{ name: string; r: KbAddResult }[]>([]);
  const [linkErr, setLinkErr] = useState('');
  const [started, setStarted] = useState<KbLinkJob | null>(null);
  const job = useLinkJob(started);
  const pickRef = useRef<HTMLInputElement>(null);
  // 창을 다시 열면 가장 최근 링크 작업을 보인다(뒤에서 돌던 것)
  useEffect(() => {
    void api.kbLinkJobs().then(r => { const j = r?.jobs?.[0]; if (j) setStarted(j); });
  }, []);

  const linkCount = new Set(url.match(LINK_RE) ?? []).size;
  const ready = kind === 'file' ? files.length > 0 : kind === 'url' ? linkCount > 0 : !!text.trim();

  async function submit() {
    setBusy(true);
    const out: { name: string; r: KbAddResult }[] = [];
    try {
      if (kind === 'file') {
        for (const f of files) {
          if (f.size > MAX_BYTES) { out.push({ name: f.name, r: { ok: false, error: '25MB 보다 큽니다' } }); continue; }
          let data = '';
          try { data = await readAsDataUrl(f); } catch { out.push({ name: f.name, r: { ok: false, error: '파일을 읽지 못했습니다' } }); continue; }
          out.push({ name: f.name, r: await api.knowledgeAdd({ kind: 'file', name: f.name, data }) });
        }
        setFiles([]);
      } else if (kind === 'url') {
        setLinkErr('');
        const r = await api.kbLinksStart({ text: url });
        if (r.ok && r.id) { setStarted(r); setUrl(''); }
        else setLinkErr(r.error ?? '시작하지 못했습니다');
      } else {
        out.push({ name: title.trim() || '붙여 넣은 글', r: await api.knowledgeAdd({ kind: 'text', title: title.trim(), content: text }) });
        if (out[0].r.ok) { setText(''); setTitle(''); }
      }
    } finally {
      setBusy(false);
      setDone(prev => [...out, ...prev].slice(0, 8));
    }
  }

  const tab = (k: Kind, label: string) => (
    <button role="tab" aria-selected={kind === k} className={`ka-tab ${kind === k ? 'on' : ''}`}
            onClick={() => setKind(k)}>{label}</button>
  );

  return (
    <div className="hm-backdrop" onClick={busy ? undefined : onClose}>
      <div className="hm-panel ka-panel" role="dialog" aria-label="자료 넣기" onClick={e => e.stopPropagation()}>
        <div className="hm-header">
          <span className="hm-title">위키에 자료 넣기</span>
          <button className="hm-close" onClick={onClose} disabled={busy} aria-label="닫기"><Icon name="close" size={14} /></button>
        </div>
        <div className="ka-body">
          {kind === 'import' ? (
            <p className="ka-lead">
              Obsidian 같은 노트 앱의 볼트를 한 번에 가져옵니다. 모델 없이 노트를 옮기고 노트 사이 링크를 고쳐 잇습니다.
              먼저 <b>미리 보기</b>로 무엇이 들어갈지 보고, 나중에 <b>되돌리기</b>로 통째로 뺄 수 있습니다.
            </p>
          ) : kind === 'url' ? (
            <p className="ka-lead">
              링크의 원문은 위키 <code>raw/</code> 에 두고, 모델이 그 원문 안에서 쓴 요약을
              <b> 위키 문서</b>(<code>references/</code>)로 만듭니다. 모델은 보보와 같은 규칙으로 고릅니다.
            </p>
          ) : (
            <p className="ka-lead">
              넣은 자료는 원문 그대로 위키의 <b>읽을 거리</b>(<code>raw/articles</code>)에 저장되고,
              보보와 부서가 답할 때 근거로 찾아 씁니다. 모델이 고쳐 쓰지 않습니다.
            </p>
          )}
          <div className="ka-tabs" role="tablist">
            {tab('file', '파일')}{tab('url', '링크')}{tab('text', '글 붙여넣기')}{tab('import', '노트 앱 가져오기')}
          </div>

          {kind === 'import' && <KbImportPane onChanged={f => onImported?.(f)}
                                              onOpen={f => { onImported?.(f); onClose(); }} />}

          {kind === 'file' && (
            <div className={`ka-drop ${drag ? 'drag' : ''}`}
                 onDragOver={e => { e.preventDefault(); setDrag(true); }}
                 onDragLeave={() => setDrag(false)}
                 onDrop={e => { e.preventDefault(); setDrag(false); setFiles(Array.from(e.dataTransfer.files)); }}
                 onClick={() => pickRef.current?.click()}
                 role="button" tabIndex={0}
                 onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') pickRef.current?.click(); }}>
              <input ref={pickRef} type="file" multiple accept={ACCEPT} hidden
                     onChange={e => setFiles(Array.from(e.target.files ?? []))} />
              {files.length
                ? <span>{files.map(f => f.name).join(', ')}</span>
                : <span>파일을 끌어다 놓거나 눌러서 고르세요<br /><small>PDF, docx, md, txt, csv, json, html · 25MB 까지</small></span>}
            </div>
          )}
          {kind === 'url' && (
            <div className="ka-fields">
              <textarea className="hm-input ka-text ka-links" value={url} aria-label="링크"
                        placeholder={'https://… 한 줄에 하나씩, 또는 대화를 통째로 붙여 넣으세요'}
                        onChange={e => setUrl(e.target.value)} />
              <p className="ka-note">
                {linkCount ? `링크 ${linkCount}개를 찾았습니다. ` : ''}
                웹 글·PDF·GitHub 저장소·arXiv 논문·YouTube 영상을 읽고 요약해 위키 문서로 만듭니다.
                요약은 원문과 기계로 대조하고, 읽지 못했거나 대조하지 못한 것은 따로 적습니다.
                로그인이 필요한 페이지나 이 PC 안쪽 주소는 받지 않습니다.
              </p>
              {linkErr && <p className="ka-note ka-err">{linkErr}</p>}
              {job && job.items.length > 0 && <KbLinkCards job={job} onOpen={onAdded} />}
            </div>
          )}
          {kind === 'text' && (
            <div className="ka-fields">
              <input className="hm-input" placeholder="제목 (비우면 첫 줄)" value={title} aria-label="제목"
                     maxLength={120} onChange={e => setTitle(e.target.value)} />
              <textarea className="hm-input ka-text" placeholder="넣을 글을 붙여 넣으세요" value={text}
                        aria-label="본문" onChange={e => setText(e.target.value)} />
            </div>
          )}

          {done.length > 0 && (
            <ul className="ka-done" aria-live="polite">
              {done.map((d, i) => (
                <li key={i} className={d.r.ok ? 'ok' : 'bad'}>
                  {d.r.ok ? (
                    <>
                      <span>{d.r.duplicate ? '이미 있습니다' : '넣었습니다'}: <b>{d.r.title}</b>
                        {d.r.pdf ? ' · 원본 PDF 함께 보관' : ''}</span>
                      <button className="ka-open" onClick={() => onAdded(d.r.path!)}>열기</button>
                    </>
                  ) : <span>{d.name}: {d.r.error ?? '넣지 못했습니다'}</span>}
                </li>
              ))}
            </ul>
          )}

          {kind !== 'import' && (
            <div className="ka-foot">
              <button className="hm-save-btn su-ghost" onClick={onClose} disabled={busy}>닫기</button>
              <button className="hm-save-btn" disabled={!ready || busy} onClick={() => void submit()}>
                {busy ? '넣는 중…' : kind === 'url' && linkCount > 1 ? `${linkCount}개 넣기` : '넣기'}
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
