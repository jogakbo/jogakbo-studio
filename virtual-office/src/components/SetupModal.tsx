/**
 * 처음 설정(U14 → 12-10 S7 단계형). 내려받은 사람이 처음 열었을 때 한 번 뜬다. 메뉴의 '처음 설정'으로 다시 연다.
 *
 * 꼭 있어야 하는 것은 '쓸 수 있는 모델 하나'뿐이다. 나머지(무료 클라우드, 위키, Hermes)는
 * 없어도 돌고, 없을 때 무엇이 덜 되는지만 적는다. 로컬 모델 받기는 버튼을 눌렀을 때만 한다(수 GB).
 *
 * 12-10: 다섯 항목을 한꺼번에 보여 주는 점검표였다. 다른 PC 에 깔아 본 사람이 "무엇부터 할지
 * 모르겠다" 고 했다 — 단계마다 한 가지만 보이고, 단계마다 건너뛸 수 있게 했다.
 * FreeLLMAPI 키는 이 창 안에서 받는 곳을 안내하고 통합 키를 붙여 넣는다(모델 설정 창을 따로 열지 않게).
 */
import { useCallback, useEffect, useState } from 'react';
import Icon from './Icon';
import { setTitle } from '../userTitle';
import { api } from '../api';
import { openKbAdd } from '../kbAdd';
import { openHelp } from '../help';
import { PROJECT_TEMPLATES, openDelegate } from '../projectTemplates';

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
  /** 마친 뒤(첫 실행 말풍선으로 이어 간다) */
  onFinished?: () => void;
}

const gb = (n: number) => (n / 1e9).toFixed(1);

/* FreeLLMAPI 에 넣을 무료 키를 받는 곳(12-10 사장님 결정: 세 곳, Groq 제외).
   회사 화면은 자주 바뀌므로 자세한 순서는 도움말(docs/FREELLMAPI.md)에 두고 여기는 한 줄씩. */
const KEY_SITES = [
  { name: 'Google AI Studio', url: 'https://aistudio.google.com/apikey',
    how: 'Google 계정으로 로그인 → Create API key. 한도는 AI Studio 한도 화면에서, 태평양 시간 자정 초기화. 무료 등급 내용은 제품 개선에 쓰일 수 있음' },
  { name: 'OpenRouter', url: 'https://openrouter.ai/keys',
    how: '가입 → 키 만들기. :free 모델 1분 20번·하루 50번(크레딧 10 이상 산 계정은 1,000번)' },
  { name: 'Cloudflare Workers AI', url: 'https://dash.cloudflare.com/',
    how: '대시보드 Workers AI → Use REST API → Create a Workers AI API Token → Create API Token. 같은 화면의 Account ID 와 계정ID:토큰 한 줄로. 하루 10,000 뉴런, 한국 오전 9시 초기화' },
];

const STEPS = ['부르는 말', '모델', '무료 클라우드', '첫 자료', '시작'] as const;

export default function SetupModal({ onClose, onOpenModels, onFinished }: Props) {
  const [st, setSt] = useState<SetupState | null>(null);
  const [name, setName] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState(0);
  const [routerKey, setRouterKey] = useState('');
  const [keyMsg, setKeyMsg] = useState('');
  const [exMsg, setExMsg] = useState('');

  const load = useCallback(async () => {
    try {
      const r = await fetch('/api/setup');
      if (!r.ok) throw new Error(String(r.status));
      const d = await r.json() as SetupState;
      setSt(d);
      setName(n => n || d.title);
      setErr('');
      return d;
    } catch {
      setErr('상태를 읽지 못했습니다. 스튜디오 서버가 켜져 있는지 확인해 주세요.');
      return null;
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

  async function saveRouterKey() {
    setBusy(true); setKeyMsg('');
    try {
      if (routerKey.trim()) {
        const r = await api.saveKey('FREELLMAPI_KEY', routerKey.trim());
        if (!r?.ok) { setKeyMsg(`저장하지 못했습니다: ${r?.error ?? '서버 응답 없음'}`); return; }
        setRouterKey('');
      }
      const d = await load();
      setKeyMsg(d?.cloud.length ? `연결됐습니다: ${d.cloud.join(', ')}`
        : 'FreeLLMAPI 를 찾지 못했습니다. FreeLLMAPI 가 켜져 있는지(127.0.0.1:3001) 확인해 주세요.');
    } finally { setBusy(false); }
  }

  async function addExamples() {
    setBusy(true); setExMsg('');
    try {
      const r = await api.knowledgeExamplesSet('add');
      setExMsg(r?.ok ? `예제 ${r.files?.length ?? 0}편을 넣었습니다. 지식베이스 탭의 「읽을 거리」에 있습니다.`
                     : `넣지 못했습니다: ${r?.error ?? '서버 응답 없음'}`);
      await load();
    } finally { setBusy(false); }
  }

  async function finish(after?: () => void) {
    setBusy(true);
    try {
      const d = await post('/api/setup', { title: name.trim(), done: true });
      const changed = (d.title || '') !== (st?.title || st?.default_title || '');
      setTitle(d.title || '사용자', !!name.trim());
      // 호칭은 화면 곳곳에 이미 그려져 있다. 바뀌었으면 한 번 새로 그린다(말풍선은 새로 읽은 뒤 뜬다).
      if (changed) { window.location.reload(); return; }
      onClose();
      if (after) after(); else onFinished?.();
    } catch {
      setErr('저장하지 못했습니다');
    } finally { setBusy(false); }
  }

  const ol = st?.ollama;
  const local = !!ol?.models.length;
  const doneOf = [!!st?.title, !!st?.ready, !!st?.cloud.length, !!(st?.kb.available && st.kb.count > 0), false];
  const last = step === STEPS.length - 1;
  // 첫 템플릿(회의 안건) — 작은 로컬 모델로도 결재함까지 가는 것(projectTemplates.ts 실측)
  const firstTpl = PROJECT_TEMPLATES[0];

  return (
    <div className="hm-backdrop" onClick={onClose}>
      <div className="hm-panel su-panel" role="dialog" aria-label="처음 설정" onClick={e => e.stopPropagation()}>
        <div className="hm-header">
          <span className="hm-title">처음 설정</span>
          <button className="hm-close" onClick={onClose} aria-label="닫기"><Icon name="close" size={14} /></button>
        </div>
        <div className="su-body">
        <ol className="su-dots" aria-label="단계">
          {STEPS.map((s, i) => (
            <li key={s}>
              <button className={`su-dot ${i === step ? 'on' : ''} ${doneOf[i] ? 'ok' : ''}`}
                      aria-current={i === step ? 'step' : undefined} onClick={() => setStep(i)}>
                <span className="su-dot-n">{doneOf[i] ? <Icon name="check" size={11} /> : i + 1}</span>
                <span className="su-dot-l">{s}</span>
              </button>
            </li>
          ))}
        </ol>
        {err && <div className="su-err" role="alert">{err}</div>}
        {!st ? <p className="su-lead">읽는 중…</p> : (
          <div className="su-step">
            {step === 0 && (
              <>
                <h3>나를 부르는 말</h3>
                <p>보보와 에이전트가 나를 이렇게 부르고, 결재처럼 내가 할 일에 이 말이 붙습니다. 비우면 '{st.default_title}'입니다.</p>
                <input className="hm-input su-name" value={name} maxLength={12} placeholder={st.default_title}
                       aria-label="나를 부르는 말" onChange={e => setName(e.target.value)} />
                <p className="su-note">조각보가 돌려면 <b>쓸 수 있는 모델 하나</b>만 있으면 됩니다. 나머지 단계는 건너뛰어도 됩니다.</p>
              </>
            )}

            {step === 1 && (
              <>
                <h3>모델 연결 <span className="su-tag">꼭 필요</span></h3>
                {ol?.off ? (
                  <p>로컬 모델을 끈 상태입니다(MT_OLLAMA=off). 다음 단계에서 클라우드를 연결하세요.</p>
                ) : local ? (
                  <p className="su-okline"><Icon name="check" size={13} /> 이 PC 에서 돕니다: {ol!.models.slice(0, 4).join(', ')}{ol!.models.length > 4 ? ` 외 ${ol!.models.length - 4}개` : ''}. 내용이 PC 밖으로 나가지 않습니다.</p>
                ) : !ol?.installed ? (
                  <p>Ollama 가 없습니다. 가입도 키도 필요 없는 무료 프로그램입니다.
                     <a href="https://ollama.com/download" target="_blank" rel="noreferrer"> ollama.com</a> 에서 받아 설치한 뒤 이 창으로 돌아오세요. 자동으로 다시 확인합니다.</p>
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
                <p className="su-note">내 API 키나 구독 플랜을 쓰려면 <button className="su-link" onClick={onOpenModels}>모델 설정</button>에서 연결합니다.</p>
              </>
            )}

            {step === 2 && (
              <>
                <h3>무료 클라우드 <span className="su-tag opt">선택</span></h3>
                {st.cloud.length ? (
                  <p className="su-okline"><Icon name="check" size={13} /> 연결됨: {st.cloud.join(', ')}. 일마다 로컬과 골라 쓸 수 있습니다.</p>
                ) : (
                  <p>여러 회사의 무료 사용량을 묶어 쓰면 더 큰 모델을 무료 한도 안에서 씁니다. 조각보가 모델을 주는 것이 아니라
                     <b> 내가 받은 무료 키</b>를 FreeLLMAPI 라는 별도 프로그램에 등록해 씁니다. 개인적인 내용은 로컬 모델로 다루세요.</p>
                )}
                <ol className="su-howto">
                  <li><b>FreeLLMAPI 설치·실행</b> — <a href="https://github.com/tashfeenahmed/freellmapi" target="_blank" rel="noreferrer">저장소</a>의 안내대로(Windows 앱이 가장 쉽습니다).</li>
                  <li><b>무료 키 받기</b> — 하나만 있어도 됩니다.
                    <div className="su-sites">
                      {KEY_SITES.map(k => (
                        <a key={k.name} className="su-site" href={k.url} target="_blank" rel="noreferrer">
                          <b>{k.name} ↗</b><span>{k.how}</span>
                        </a>
                      ))}
                    </div>
                  </li>
                  <li><b>FreeLLMAPI 화면에 키 등록</b></li>
                  <li><b>통합 키 붙여 넣기</b> — FreeLLMAPI 가 처음 켜질 때 보여 주는 <code>freellmapi-…</code> 키.
                    <div className="su-keyrow">
                      <input className="hm-input" type="password" autoComplete="off" value={routerKey}
                             placeholder="freellmapi-…" aria-label="FreeLLMAPI 통합 키" onChange={e => setRouterKey(e.target.value)} />
                      <button className="hm-save-btn" disabled={busy} onClick={() => void saveRouterKey()}>
                        {/* 키를 넣었으면 저장한 뒤 확인한다. 이름은 홈페이지 안내와 같게 늘 「연결 확인」 */}
                        연결 확인
                      </button>
                    </div>
                    {keyMsg && <p className="su-note" role="status">{keyMsg}</p>}
                  </li>
                </ol>
                <p className="su-note"><button className="su-link" onClick={() => openHelp('freellmapi')}>도움말: 무료 클라우드 키 받기</button> 에 단계별로 더 적어 두었습니다.</p>
              </>
            )}

            {step === 3 && (
              <>
                <h3>위키에 첫 자료 <span className="su-tag opt">선택</span></h3>
                {st.kb.available && st.kb.count > 0
                  ? <p className="su-okline"><Icon name="check" size={13} /> 문서 {st.kb.count}개. 보보와 부서가 답할 때 여기서 근거를 찾습니다.</p>
                  : <p>위키는 보보가 답할 때 근거로 찾아 쓰는 내 자료입니다. 가진 PDF·문서·웹 주소를 넣거나, 조각보 쓰는 법을 담은 예제 3편부터 넣어 보세요.</p>}
                <div className="su-acts">
                  <button className="hm-save-btn" onClick={() => { onClose(); openKbAdd(); }}><Icon name="plus" size={13} /> 자료 넣기</button>
                  <button className="hm-save-btn su-ghost" disabled={busy} onClick={() => void addExamples()}>예제 자료 넣기</button>
                </div>
                {exMsg && <p className="su-note" role="status">{exMsg}</p>}
              </>
            )}

            {step === 4 && (
              <>
                <h3>이걸 해 보세요</h3>
                {!st.ready && <p className="su-warn">아직 쓸 모델이 없습니다. 「모델」 단계에서 하나를 연결해야 답할 수 있습니다.</p>}
                <div className="su-cards">
                  <button className="su-card" disabled={busy} onClick={() => void finish()}>
                    <b>보보에게 물어보기</b><span>{st.kb.count ? '넣은 자료에 대해 물어보세요. 답에 근거가 붙습니다.' : '조각보로 무엇을 할 수 있는지 물어보세요.'}</span>
                  </button>
                  <button className="su-card" disabled={busy}
                          onClick={() => void finish(() => openDelegate(firstTpl))}>
                    <b>예제 프로젝트 맡기기</b><span>「{firstTpl.label}」 지시가 채워집니다. 결재함의 착수 승인을 눌러야 부서가 움직입니다. 다음부터는 맨 위 「＋ 새 프로젝트」로 맡깁니다.</span>
                  </button>
                </div>
                <details className="su-more">
                  <summary>더 하기: 보보에 도구 붙이기(Hermes) {st.hermes ? '— 연결됨' : ''}</summary>
                  <p>{st.hermes
                    ? 'Hermes 키를 찾았습니다. 보보가 웹 검색, 문서 읽기, 메신저(텔레그램·디스코드)를 씁니다.'
                    : '지금 보보는 기본 보보입니다: 대화와 위키 근거는 되지만 웹 검색·웹 읽기·메신저는 쓰지 않습니다. Hermes 를 설치하면 이것들이 됩니다.'}
                    {' '}<button className="su-link" onClick={() => openHelp('hermes')}>도움말: 보보에 도구 붙이기</button></p>
                </details>
              </>
            )}
          </div>
        )}
        <div className="su-foot">
          <span className={st?.ready ? 'su-ok' : 'su-warn'}>
            {!st ? '' : st.ready ? '대화를 시작할 수 있습니다.' : '모델이 하나도 없어 아직 답할 수 없습니다.'}
          </span>
          {step > 0 && <button className="hm-save-btn su-ghost" onClick={() => setStep(step - 1)}>이전</button>}
          {/* 이 단계를 마쳤으면(또는 첫 단계면) '다음', 아니면 '건너뛰기' — 둘 다 다음 단계로 간다 */}
          {!last && (doneOf[step] || step === 0
            ? <button className="hm-save-btn" onClick={() => setStep(step + 1)}>다음</button>
            : <button className="hm-save-btn su-ghost" onClick={() => setStep(step + 1)}>건너뛰기</button>)}
          {last && <button className="hm-save-btn" disabled={busy || !st} onClick={() => void finish()}>
            {st?.ready ? '시작하기' : '나중에 하기'}
          </button>}
        </div>
        </div>
      </div>
    </div>
  );
}
