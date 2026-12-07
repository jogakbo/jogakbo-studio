/**
 * 처음 설정(U14). 내려받은 사람이 처음 열었을 때 한 번 뜬다. 메뉴의 '처음 설정'으로 다시 연다.
 *
 * 꼭 있어야 하는 것은 '쓸 수 있는 모델 하나'뿐이다. 나머지(위키, 무료 사용량 연결, Hermes)는
 * 없어도 돌고, 없을 때 무엇이 덜 되는지만 적는다. 로컬 모델 받기는 버튼을 눌렀을 때만 한다(수 GB).
 */
import { useCallback, useEffect, useState } from 'react';
import Icon from './Icon';
import { setTitle } from '../userTitle';

interface SetupState {
  done: boolean;
  title: string; default_title: string;
  ollama: { off: boolean; installed: boolean; running: boolean; models: string[] };
  recommend: string; recommend_size: string;
  pull: { model: string; state: '' | 'pulling' | 'done' | 'error'; done: number; total: number; error: string };
  cloud: string[];
  kb: { available: boolean; count: number };
  hermes: boolean;
  ready: boolean;
}

interface Props {
  onClose: () => void;
  onOpenModels: () => void;
}

const gb = (n: number) => (n / 1e9).toFixed(1);

export default function SetupModal({ onClose, onOpenModels }: Props) {
  const [st, setSt] = useState<SetupState | null>(null);
  const [name, setName] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const r = await fetch('/api/setup');
      if (!r.ok) throw new Error(String(r.status));
      const d = await r.json() as SetupState;
      setSt(d);
      setName(n => n || d.title);
      setErr('');
    } catch {
      setErr('상태를 읽지 못했습니다. 스튜디오 서버가 켜져 있는지 확인해 주세요.');
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  // 모델을 받는 동안에는 2초마다, 아니면 10초마다 다시 읽는다(설치하고 돌아온 경우).
  const pulling = st?.pull.state === 'pulling';
  useEffect(() => {
    const t = window.setInterval(() => void load(), pulling ? 2000 : 10000);
    return () => window.clearInterval(t);
  }, [load, pulling]);

  async function post(path: string, body: object) {
    const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    return r.json();
  }

  async function pull() {
    setBusy(true);
    try {
      const d = await post('/api/setup/pull', { model: st?.recommend });
      if (!d.ok) setErr(d.error || d.pull?.error || '받기를 시작하지 못했습니다');
      await load();
    } finally { setBusy(false); }
  }

  async function finish() {
    setBusy(true);
    try {
      const d = await post('/api/setup', { title: name.trim(), done: true });
      const changed = (d.title || '') !== (st?.title || st?.default_title || '');
      setTitle(d.title || '사용자', !!name.trim());
      // 호칭은 화면 곳곳에 이미 그려져 있다. 바뀌었으면 한 번 새로 그린다.
      if (changed) window.location.reload(); else onClose();
    } catch {
      setErr('저장하지 못했습니다');
    } finally { setBusy(false); }
  }

  const ol = st?.ollama;
  const local = !!ol?.models.length;
  const step = (ok: boolean | null, opt = false) =>
    <span className={`su-mark ${ok ? 'ok' : opt ? 'opt' : 'todo'}`} aria-hidden="true">
      {ok ? <Icon name="check" size={12} /> : opt ? '선택' : '!'}
    </span>;

  return (
    <div className="hm-backdrop" onClick={onClose}>
      <div className="hm-panel su-panel" role="dialog" aria-label="처음 설정" onClick={e => e.stopPropagation()}>
        <div className="hm-header">
          <span className="hm-title">처음 설정</span>
          <button className="hm-close" onClick={onClose} aria-label="닫기"><Icon name="close" size={14} /></button>
        </div>
        <div className="su-body">
        <p className="su-lead">
          조각보가 돌려면 <b>쓸 수 있는 모델 하나</b>만 있으면 됩니다. 나머지는 없어도 돌고, 있으면 더 잘 됩니다.
          지금 이 PC 의 상태를 읽어 보여 드립니다.
        </p>
        {err && <div className="su-err" role="alert">{err}</div>}
        {!st ? <p className="su-lead">읽는 중…</p> : (
          <ol className="su-steps">
            <li>
              {step(!!st.title, true)}
              <div>
                <b>나를 부르는 말</b>
                <p>보보와 에이전트가 나를 이렇게 부르고, 결재처럼 내가 할 일에 이 말이 붙습니다. 비우면 '{st.default_title}'입니다.</p>
                <input className="hm-input su-name" value={name} maxLength={12} placeholder={st.default_title}
                       aria-label="나를 부르는 말" onChange={e => setName(e.target.value)} />
              </div>
            </li>

            <li>
              {step(local || (st.cloud.length > 0 ? null : false), st.cloud.length > 0 && !local)}
              <div>
                <b>로컬 모델 (기본)</b>
                {ol?.off ? (
                  <p>로컬 모델을 끈 상태입니다(MT_OLLAMA=off).</p>
                ) : local ? (
                  <p>이 PC 에서 돕니다: {ol!.models.slice(0, 4).join(', ')}{ol!.models.length > 4 ? ` 외 ${ol!.models.length - 4}개` : ''}. 내용이 PC 밖으로 나가지 않습니다.</p>
                ) : !ol?.installed ? (
                  <>
                    <p>Ollama 가 없습니다. 가입도 키도 필요 없는 무료 프로그램입니다.
                       <a href="https://ollama.com/download" target="_blank" rel="noreferrer"> ollama.com</a> 에서 받아 설치한 뒤 이 창으로 돌아오세요. 자동으로 다시 확인합니다.</p>
                  </>
                ) : !ol.running ? (
                  <>
                    <p>Ollama 는 설치돼 있지만 꺼져 있습니다. 아래 버튼을 누르면 켜고 모델을 받습니다.</p>
                    <button className="hm-save-btn" disabled={busy || pulling} onClick={() => void pull()}>{st.recommend} 받기 ({st.recommend_size})</button>
                  </>
                ) : (
                  <>
                    <p>Ollama 는 돌고 있지만 받은 대화 모델이 없습니다. 권하는 모델은 {st.recommend} 입니다
                       (8GB 그래픽카드면 빠르고, 없어도 느리게 돕니다).</p>
                    {st.pull.state !== 'pulling' &&
                      <button className="hm-save-btn" disabled={busy} onClick={() => void pull()}>{st.recommend} 받기 ({st.recommend_size})</button>}
                  </>
                )}
                {st.pull.state === 'pulling' && (
                  <div className="su-pull">
                    <progress max={st.pull.total || 1} value={st.pull.done} aria-label="모델 받는 중" />
                    <span>{st.pull.model} 받는 중 {st.pull.total ? `${gb(st.pull.done)} / ${gb(st.pull.total)}GB` : '준비 중'}</span>
                  </div>
                )}
                {st.pull.state === 'error' && <p className="su-warn">{st.pull.error}</p>}
                {st.pull.state === 'done' && !local && <p>받았습니다. 목록을 다시 읽는 중입니다.</p>}
              </div>
            </li>

            <li>
              {step(st.cloud.length > 0, true)}
              <div>
                <b>클라우드 모델 연결</b>
                {st.cloud.length ? (
                  <p>연결됨: {st.cloud.join(', ')}. 일마다 로컬과 골라 쓸 수 있습니다.</p>
                ) : (
                  <p>내 계정의 API 키, 구독 플랜, 각 회사의 무료 사용량을 이을 수 있습니다. 조각보가 모델을 대신 제공하지는 않습니다.
                     여러 회사의 무료 사용량을 묶어 쓰려면 FreeLLMAPI 를 따로 설치합니다(docs/FREELLMAPI.md).</p>
                )}
                <button className="hm-save-btn su-ghost" onClick={onOpenModels}>모델 설정 열기</button>
              </div>
            </li>

            <li>
              {step(st.kb.available && st.kb.count > 0, true)}
              <div>
                <b>위키 (근거 자료)</b>
                {st.kb.available && st.kb.count > 0 ? (
                  <p>문서 {st.kb.count}개. 보보와 부서가 답할 때 여기서 근거를 찾습니다.</p>
                ) : (
                  <p>아직 문서가 없습니다. 없어도 돌지만 답에 내 자료를 근거로 달지 못합니다. 사랑방 정리나 프로젝트 산출물을
                     결재하면 쌓이고, 쓰던 마크다운 폴더가 있으면 스튜디오 옆 <code>knowledge-base</code> 폴더로 두거나
                     <code>GRAPHRAG_KB_PATH</code> 로 가리키면 됩니다.</p>
                )}
              </div>
            </li>

            <li>
              {step(st.hermes, true)}
              <div>
                <b>보보의 도구 (Hermes)</b>
                {st.hermes ? (
                  <p>Hermes 키를 찾았습니다. 보보가 Hermes 로 답하며 웹 검색, 문서 읽기, 메신저(텔레그램·디스코드)를 씁니다. Hermes 가 꺼져 있으면 메인 채팅에 연결 오류가 보입니다.</p>
                ) : (
                  <p>없으면 보보는 <b>가벼운 보보</b>로 답합니다: 대화와 위키 근거는 되지만 웹 검색 같은 도구와 메신저는 쓰지 않습니다.
                     붙이는 방법은 docs/HERMES.md 에 있습니다.</p>
                )}
              </div>
            </li>
          </ol>
        )}
        <div className="su-foot">
          <span className={st?.ready ? 'su-ok' : 'su-warn'}>
            {!st ? '' : st.ready ? '대화를 시작할 수 있습니다.' : '모델이 하나도 없어 아직 답할 수 없습니다. 로컬 모델을 받거나 클라우드를 연결해 주세요.'}
          </span>
          <button className="hm-save-btn" disabled={busy || !st} onClick={() => void finish()}>
            {st?.ready ? '시작하기' : '나중에 하기'}
          </button>
        </div>
        </div>
      </div>
    </div>
  );
}
