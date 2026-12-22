/**
 * 노트 앱 가져오기 (12-21). Obsidian 볼트(zip, 또는 이 PC 의 폴더)를 위키의 raw/imports/<이름>/ 한 폴더에 넣는다.
 * 서버(kb_import.py)가 모델 없이 한다. 순서: 미리 보기(아무것도 쓰지 않음) → 가져오기 → 필요하면 되돌리기.
 *
 * 가져온 글은 확인되지 않은 자료다. 검색에는 나오지만 위키 문서보다 조금 낮게 매기고,
 * 근거로 쓰일 때는 「가져온 노트」로 따로 표시된다(knowledge_base.origin_of).
 */
import { useEffect, useRef, useState } from 'react';
import { api, type KbImportEntry, type KbImportPreview } from '../api';

const MAX_BYTES = 25 * 1024 * 1024;

function readAsDataUrl(f: File): Promise<string> {
  return new Promise((ok, fail) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result));
    r.onerror = () => fail(r.error);
    r.readAsDataURL(f);
  });
}

interface Props {
  /** 가져온 뒤·되돌린 뒤: 위키 목록을 다시 읽는다. path 가 있으면 그 폴더를 연다. */
  onChanged: (path?: string) => void;
  /** 「보기」: 창을 닫고 지식베이스 목록에서 그 폴더를 편다. */
  onOpen: (path: string) => void;
}

export default function KbImportPane({ onChanged, onOpen }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [folder, setFolder] = useState('');
  const [local, setLocal] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [msg, setMsg] = useState('');
  const [pv, setPv] = useState<KbImportPreview | null>(null);
  const [list, setList] = useState<KbImportEntry[]>([]);
  const [drag, setDrag] = useState(false);
  const pickRef = useRef<HTMLInputElement>(null);

  const reload = () => api.kbImports().then(r => { if (r) { setList(r.imports ?? []); setLocal(!!r.local); } });
  useEffect(() => { void reload(); }, []);

  // 고른 것이 바뀌면 이전 미리 보기는 버린다 — 다른 볼트의 숫자를 보고 넣지 않게
  useEffect(() => { setPv(null); setErr(''); }, [file, folder]);

  async function source(): Promise<{ zip?: string; filename?: string; path?: string } | null> {
    if (file) {
      if (file.size > MAX_BYTES) { setErr('25MB 보다 큽니다. 큰 볼트는 이 PC 에서 폴더 경로로 넣으세요'); return null; }
      try { return { zip: await readAsDataUrl(file), filename: file.name }; }
      catch { setErr('파일을 읽지 못했습니다'); return null; }
    }
    if (folder.trim()) return { path: folder.trim() };
    return null;
  }

  async function run(apply: boolean) {
    setBusy(true); setErr(''); setMsg('');
    try {
      const src = await source();
      if (!src) return;
      const r = await api.kbImport({ ...src, apply });
      if (!r.ok) { setErr(r.error ?? '하지 못했습니다'); if (r.preview) setPv(r.preview); return; }
      if (!apply) { setPv(r.preview ?? null); return; }
      setMsg(`${r.notes ?? 0}개 노트를 ${r.path} 에 넣었습니다` + (r.broken_links ? ` · 끊긴 링크 ${r.broken_links}개` : ''));
      setPv(null); setFile(null); setFolder('');
      await reload();
      onChanged(r.path);
    } finally {
      setBusy(false);
    }
  }

  async function undo(name: string) {
    if (!window.confirm(`가져온 묶음 「${name}」을 지웁니다. 위키의 다른 문서는 그대로입니다. 지울까요?`)) return;
    setBusy(true); setErr(''); setMsg('');
    try {
      const r = await api.kbImportUndo(name);
      if (!r.ok) { setErr(r.error ?? '지우지 못했습니다'); return; }
      setMsg(`${r.removed} 를 지웠습니다`);
      await reload();
      onChanged();
    } finally {
      setBusy(false);
    }
  }

  const ready = !!file || !!folder.trim();

  return (
    <div className="ka-fields">
      <div className={`ka-drop ${drag ? 'drag' : ''}`}
           onDragOver={e => { e.preventDefault(); setDrag(true); }}
           onDragLeave={() => setDrag(false)}
           onDrop={e => { e.preventDefault(); setDrag(false); const f = e.dataTransfer.files[0]; if (f) { setFile(f); setFolder(''); } }}
           onClick={() => pickRef.current?.click()}
           role="button" tabIndex={0}
           onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') pickRef.current?.click(); }}>
        <input ref={pickRef} type="file" accept=".zip" hidden
               onChange={e => { const f = e.target.files?.[0]; if (f) { setFile(f); setFolder(''); } }} />
        {file
          ? <span>{file.name}</span>
          : <span>볼트를 zip 으로 묶어 끌어다 놓거나 눌러서 고르세요<br /><small>.md 노트와 그림(png·jpg·gif·webp)·PDF 만 넣습니다 · 25MB 까지</small></span>}
      </div>
      {local && (
        <input className="hm-input" placeholder="또는 이 PC 의 볼트 폴더 경로 (예: D:\Obsidian\내 볼트)" value={folder}
               aria-label="볼트 폴더 경로" onChange={e => { setFolder(e.target.value); setFile(null); }} />
      )}
      <p className="ka-note">
        노트는 위키의 <code>raw/imports/</code> 아래 한 폴더에 들어갑니다. 기존 문서는 고치지 않고,
        위키에 이미 같은 내용이 있는 노트는 넣지 않습니다. 가져온 글은 확인되지 않은 자료로 표시됩니다.
      </p>

      {pv && (
        <div className="ki-preview" aria-live="polite">
          <p><b>{pv.notes}</b>개 노트{pv.assets ? `, 그림·첨부 ${pv.assets}개` : ''}를 <code>raw/imports/{pv.name}</code> 에 넣습니다.</p>
          <ul>
            {pv.same_as_kb_count > 0 && <li>위키에 같은 내용이 있어 넣지 않음: {pv.same_as_kb_count}개</li>}
            {pv.slug_in_kb_count > 0 && <li>위키 문서와 이름이 같음(둘 다 둠, 검색은 위키 문서 먼저): {pv.slug_in_kb_count}개</li>}
            {pv.skipped_count > 0 && <li>넣지 않는 파일(설정·숨김·허용 안 된 형식): {pv.skipped_count}개</li>}
            {pv.broken_links_count > 0 && (
              <li>찾지 못한 링크 {pv.broken_links_count}개
                <span className="ki-sample"> — {pv.broken_links.slice(0, 3).map(b => `${b.note} → ${b.target}`).join(', ')}</span>
              </li>
            )}
          </ul>
        </div>
      )}
      {err && <p className="ka-note ka-err">{err}</p>}
      {msg && <p className="ka-note ki-ok">{msg}</p>}

      <div className="ka-foot">
        <button className="hm-save-btn su-ghost" disabled={!ready || busy} onClick={() => void run(false)}>
          {busy && !pv ? '살펴보는 중…' : '미리 보기'}
        </button>
        <button className="hm-save-btn" disabled={!pv || busy || pv.notes === 0} onClick={() => void run(true)}>
          {busy && pv ? '넣는 중…' : pv ? `${pv.notes}개 가져오기` : '가져오기'}
        </button>
      </div>

      {list.length > 0 && (
        <div className="ki-list">
          <p className="ka-note">가져온 묶음</p>
          <ul className="ka-done">
            {list.map(it => (
              <li key={it.name} className="ok">
                <span><b>{it.name}</b> · 노트 {it.notes ?? 0}개{it.imported_at ? ` · ${it.imported_at.slice(0, 10)}` : ''}</span>
                <button className="ka-open" disabled={busy} onClick={() => onOpen(`raw/imports/${it.name}`)}>보기</button>
                <button className="ka-open" disabled={busy} onClick={() => void undo(it.name)}>되돌리기</button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
