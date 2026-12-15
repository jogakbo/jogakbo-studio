/* 모델 설정 — 프로바이더를 고르고 그 안의 모델을 고른다.
 *
 * 세 가지를 늘 보여 준다: 돈(무료·구독·쓴 만큼), 자료가 이 PC 밖으로 나가는지, 지금 되는지.
 * 고르는 순서는 프로젝트 → 부서 → 전체 → 자동. 사람이 고른 모델은 서버가 몰래 바꾸지 않는다. */
import { useCallback, useEffect, useMemo, useState } from 'react';
import Icon from './Icon';
import { api, ModelChoice, ProviderRow, ProvidersState } from '../api';
import { deptName, useDepartments } from '../departments';
import { C } from '../theme';

const COST: Record<ProviderRow['cost'], string> = { free: '무료', plan: '구독 사용량', paid: '쓴 만큼 과금' };

export function choiceLabel(c: ModelChoice | null | undefined, rows?: ProviderRow[]): string {
  if (!c || c.provider === 'auto') return '자동';
  const p = rows?.find(r => r.id === c.provider);
  const m = p?.models.find(x => x.id === c.model);
  return `${p?.label ?? c.provider} · ${m?.label || c.model || '자동'}`;
}

interface Props {
  onClose: () => void;
  notify: (kind: 'info' | 'error', text: string) => void;
  /** 있으면 '이번 일에만 쓸 모델' 을 고르는 창이 된다(서버에 저장하지 않는다). */
  pick?: { value: ModelChoice | null; onPick: (c: ModelChoice | null, label: string) => void };
  /** 'bobo' 면 채팅창에서 연 '보보 대화 모델' 창: 그 칸만 보이고 저장한다. */
  only?: 'bobo';
  onSaved?: () => void;
  /** 로컬 기본 모델(runtime_config.json 의 global_model). 전체 설정 창에서만. */
  localDefault?: { value: string; onChange: (m: string) => void };
}

export default function ModelModal({ onClose, notify, pick, only, onSaved, localDefault }: Props) {
  const depts = useDepartments();
  const [st, setSt] = useState<ProvidersState | null>(null);
  const [failed, setFailed] = useState(false);
  const [tab, setTab] = useState<'pick' | 'calls'>('pick');
  const [scope, setScope] = useState<string>(only ?? 'default');   // 'default' | 부서 id | 'bobo'
  const [open, setOpen] = useState('auto');                 // 펼쳐 본 프로바이더
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (fresh = false) => {
    const d = await api.getProviders(fresh);
    if (d?.providers) { setSt(d); setFailed(false); } else setFailed(true);
    return d;
  }, []);

  const bobo = !pick && scope === 'bobo';
  const current: ModelChoice | null = pick ? pick.value
    : (scope === 'default' ? st?.default : bobo ? st?.bobo : st?.dept?.[scope]) ?? null;
  const usable = (id: string) => !bobo || id === 'auto' || !!st?.bobo_ok?.includes(id);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => { setOpen(current?.provider ?? 'auto'); setQ(''); },
    [scope, current?.provider]);                              // eslint-disable-line react-hooks/exhaustive-deps

  const prov = st?.providers.find(p => p.id === open);
  const models = useMemo(() => {
    const s = q.trim().toLowerCase();
    return (prov?.models ?? []).filter(m => !s || `${m.label} ${m.id}`.toLowerCase().includes(s));
  }, [prov, q]);

  const choose = async (c: ModelChoice | null) => {
    if (pick) { pick.onPick(c, choiceLabel(c, st?.providers)); onClose(); return; }
    setBusy(true);
    const r = await api.setModelChoice(scope === 'default' ? 'default' : bobo ? 'bobo' : 'dept', scope, c);
    await load();
    setBusy(false);
    const where = scope === 'default' ? '전체 기본' : bobo ? '보보 대화' : deptName(scope);
    if (r?.ok) onSaved?.();
    if (r?.ok) notify('info', `${where}: ${bobo && !c?.model ? 'Hermes 설정 그대로' : choiceLabel(c, st?.providers)}`);
    else notify('error', `바꾸지 못했습니다${r?.error ? ` — ${r.error}` : ''}`);
  };

  return (
    <div className="hm-backdrop" onClick={onClose}>
      <div className="hm-panel md-panel" role="dialog" aria-label="모델 설정" onClick={e => e.stopPropagation()}>
        <div className="hm-header">
          <span className="hm-title">{pick ? '이번 일에 쓸 모델' : only ? '보보와 대화할 모델' : '모델 설정'}</span>
          <button className="md-refresh" disabled={busy} title="목록 새로 읽기" aria-label="목록 새로 읽기"
                  onClick={() => { setBusy(true); void load(true).finally(() => setBusy(false)); }}>
            <Icon name="refresh" size={14} />
          </button>
          <button className="hm-close" onClick={onClose} aria-label="닫기"><Icon name="close" size={14} /></button>
        </div>

        {!pick && !only && (
          <div className="mem-tabs">
            <button className={`mem-tab ${tab === 'pick' ? 'active' : ''}`} onClick={() => setTab('pick')}>모델 고르기</button>
            <button className={`mem-tab ${tab === 'calls' ? 'active' : ''}`} onClick={() => setTab('calls')}>지난 7일 사용</button>
          </div>
        )}

        {!st && <div className="md-empty">{failed ? '서버가 답하지 않습니다' : '불러오는 중…'}</div>}

        {st && tab === 'calls' && !pick && <Calls st={st} />}

        {st && (tab === 'pick' || pick) && (
          <div className="mem-content">
            {!pick && !only && (
              <p className="md-note md-where">
                보보 대화, 부서, 프로젝트가 쓰는 모델입니다. 사랑방 에이전트의 모델은 여기서 바꾸지 않고,
                사랑방에서 에이전트 얼굴을 눌러 에이전트마다 따로 정합니다.
              </p>
            )}
            {!pick && !only && (
              <div className="md-scope" role="tablist" aria-label="어디에 적용할지">
                {/* 부서는 정본 목록에서(12-10) — 옛 고정 다섯이면 사용자가 만든 부서의 모델을 고를 수 없었다 */}
                {[['default', '전체 기본'], ...depts.map(d => [d.id, d.name]), ['bobo', '보보 대화']].map(([id, label]) => (
                  <button key={id} role="tab" aria-selected={scope === id}
                          className={`md-scope-btn ${scope === id ? 'on' : ''}`} onClick={() => setScope(id)}>
                    {label}
                    {id !== 'default' && (id === 'bobo' ? st.bobo : st.dept[id]) && <i className="md-dot" title="따로 지정함" />}
                  </button>
                ))}
              </div>
            )}
            {bobo && (
              <p className="md-note">
                대시보드에서 보보와 나누는 대화에 쓸 모델입니다. 보보는 도구를 쓰며 웹을 찾아 읽으므로
                로컬 모델을 골라도 조회는 밖으로 나갑니다. 고른 모델이 막히면 다른 모델로 바꾸지 않고 알립니다.
                텔레그램·디스코드는 아직 Hermes 설정을 따릅니다.
              </p>
            )}
            {!pick && st.missing?.some(m => m.where === (bobo ? 'bobo' : scope) && m.reason !== 'hidden') && (
              <p className="md-why" role="status" style={{ color: C.warn }}>
                선택한 모델이 목록에서 사라졌습니다 — 아래에서 바꿔 주세요. 그동안 호출은 자동으로 고릅니다.
              </p>
            )}
            {/* 이 판에서 뺀 공급자(Claude 플랜)를 골라 둔 곳 — 몰래 바꾸지 않고 알린다. 호출은 멈춘다. */}
            {!pick && st.missing?.filter(m => m.where === (bobo ? 'bobo' : scope) && m.reason === 'hidden').map(m => (
              <p key={m.provider} className="md-why" role="status" style={{ color: C.warn }}>
                {m.provider === 'claude' ? 'Claude 플랜' : m.provider}: {m.why} 그동안 이 자리의 호출은 멈춥니다.
              </p>
            ))}
            <p className="md-now">
              지금: <b>{bobo && !current ? '자동 (Hermes 설정 그대로)' : choiceLabel(current, st.providers)}</b>
              {!pick && scope !== 'default' && !bobo && !current && ` (전체 기본을 따름: ${choiceLabel(st.default, st.providers)})`}
              {!pick && scope !== 'default' && !bobo && current && (
                <button className="md-link" disabled={busy} onClick={() => void choose(null)}>지정 풀기</button>
              )}
            </p>

            <div className="md-cols">
              <div className="md-provs">
                {st.providers.filter(p => usable(p.id)).map(p => (
                  <button key={p.id} className={`md-prov ${open === p.id ? 'open' : ''} ${p.ready ? '' : 'off'}`}
                          aria-pressed={open === p.id} onClick={() => { setOpen(p.id); setQ(''); }}>
                    <span className="md-prov-name">
                      {p.label}
                      {(current?.provider ?? 'auto') === p.id && <Icon name="check" size={13} />}
                    </span>
                    <span className="md-tags">
                      <i className={`md-tag ${p.cost}`}>{COST[p.cost]}</i>
                      <i className={`md-tag ${p.leaves_pc ? 'out' : 'in'}`}>{p.leaves_pc ? '밖으로 나감' : '이 PC 안'}</i>
                    </span>
                  </button>
                ))}
              </div>

              <div className="md-models">
                {prov && (
                  <>
                    {prov.note && <p className="md-note">{bobo && prov.id === 'auto' ? 'Hermes 설정에 적힌 모델(무료 묶음에서 자동 선택)을 그대로 씁니다' : prov.note}</p>}
                    {prov.plan && <PlanBox key={prov.id} p={prov} st={st} reload={load} notify={notify} />}
                    {prov.key && <KeyBox key={prov.key} p={prov} reload={load} notify={notify} />}
                    {!prov.ready && <p className="md-why">{prov.why}</p>}
                    {prov.id === 'auto' && (
                      <button className="hm-save-btn md-use" disabled={busy}
                              onClick={() => void choose(pick ? null : { provider: 'auto', model: '' })}>
                        자동으로 두기
                      </button>
                    )}
                    {prov.models.length > 8 && (
                      <input className="hm-input md-search" value={q} placeholder="모델 이름으로 찾기"
                             aria-label="모델 이름으로 찾기" onChange={e => setQ(e.target.value)} />
                    )}
                    <div className="md-list">
                      {models.map(m => {
                        const on = current?.provider === prov.id && (current?.model ?? '') === m.id;
                        return (
                          <button key={m.id || '(auto)'} className={`md-model ${on ? 'on' : ''}`}
                                  disabled={busy || !prov.ready || !m.available} title={m.why || m.id}
                                  onClick={() => void choose({ provider: prov.id, model: m.id })}>
                            <span>{m.label}</span>
                            {/* 이유를 글로 보인다(12-10). 전에는 '지금 안 됨' 만 있고 이유는 마우스를 올려야 보였다. */}
                            <small className={m.warn?.length ? 'md-warn' : undefined}>
                              {!m.available ? (m.why || '지금 안 됨')
                                : m.warn?.length ? m.warn.join(' · ')
                                : m.context ? `${Math.round(m.context / 1000)}K` : ''}
                            </small>
                            {on && <Icon name="check" size={13} />}
                          </button>
                        );
                      })}
                      {prov.models.length > 0 && models.length === 0 && <p className="md-note">맞는 모델이 없습니다</p>}
                    </div>
                  </>
                )}
              </div>
            </div>

            {/* 로컬 기본 모델(공통 두뇌). 전에는 에이전트 탭 「신규 배포」 로
                여는 「내 AI 팀」 창 귀퉁이에 있었고, 고르는 순간 저장됐으며,
                글을 못 쓰는 임베딩 모델(bge-m3)까지 목록에 있었다(12-09). */}
            {!pick && !only && scope === 'default' && localDefault && (
              <LocalDefault {...localDefault} busy={busy} />
            )}
          </div>
        )}
      </div>
    </div>
  );
}

/** 임베딩 전용 모델. 글을 쓰지 못하므로 두뇌 목록에서 뺀다. */
const EMBED_RE = /bge|embed|nomic|mxbai|e5-|minilm/i;

function LocalDefault({ value, onChange, busy }: {
  value: string; onChange: (m: string) => void; busy: boolean;
}) {
  const [models, setModels] = useState<string[]>([]);
  const [draft, setDraft] = useState(value);
  useEffect(() => {
    void api.listModels().then(d => setModels((d?.models ?? []).map(x => x.id).filter(id => !EMBED_RE.test(id))));
  }, []);
  useEffect(() => { setDraft(value); }, [value]);
  return (
    <div className="md-local">
      <p className="md-note">
        <b>로컬로 돌 때의 기본 모델</b> — 위에서 「자동」 이고 라우터를 못 쓸 때,
        또는 로컬로 지정한 부서가 모델을 따로 고르지 않았을 때 씁니다. 모든 부서에 걸립니다.
      </p>
      <div className="md-local-row">
        <select className="hm-model-select" value={draft} aria-label="로컬 기본 모델"
                onChange={e => setDraft(e.target.value)}>
          {models.length === 0 && <option value={draft}>{draft || '불러오는 중…'}</option>}
          {models.map(m => <option key={m} value={m}>{m}</option>)}
        </select>
        <button className="hm-save-btn" disabled={busy || !draft || draft === value}
                onClick={() => {
                  if (window.confirm(`로컬 기본 모델을 ${draft} 로 바꿀까요?\n모든 부서에 걸립니다.`)) onChange(draft);
                }}>
          바꾸기
        </button>
      </div>
    </div>
  );
}

function KeyBox({ p, reload, notify }: {
  p: ProviderRow; reload: (fresh?: boolean) => Promise<unknown>; notify: Props['notify'];
}) {
  const [v, setV] = useState('');
  const save = async () => {
    const r = await api.saveKey(p.key!, v.trim());
    setV('');
    notify(r?.ok ? 'info' : 'error', r?.ok ? `${p.label} 키를 저장했습니다` : (r?.error ?? '저장하지 못했습니다'));
    await reload(true);
  };
  return (
    <form className="md-plan md-row" onSubmit={e => { e.preventDefault(); if (v.trim()) void save(); }}>
      <input className="hm-input" type="password" autoComplete="off" value={v} aria-label={`${p.label} 키`}
             placeholder={p.ready ? '키 저장됨 — 바꾸려면 새 키 입력' : `${p.label} 키 붙여 넣기`}
             onChange={e => setV(e.target.value)} />
      <button className="md-btn" disabled={!v.trim()}>저장</button>
    </form>
  );
}

function PlanBox({ p, st, reload, notify }: {
  p: ProviderRow; st: ProvidersState; reload: (fresh?: boolean) => Promise<unknown>;
  notify: Props['notify'];
}) {
  const plan = p.plan!;
  const [daily, setDaily] = useState(String(plan.daily));
  const [url, setUrl] = useState('');
  const [link, setLink] = useState('');
  const gpt = p.id === 'chatgpt' ? st.chatgpt : null;

  const save = async (enabled: boolean) => {
    const r = await api.setPlan(p.id, enabled, Number(daily) || 10);
    notify(r?.ok ? 'info' : 'error', r?.ok ? `${p.label} ${enabled ? '켬' : '끔'}` : (r?.error ?? '저장하지 못했습니다'));
    await reload(true);
  };
  const login = async (act: 'start' | 'finish' | 'logout') => {
    const r = await api.chatgpt(act, url);
    if (!r?.ok) { notify('error', r?.error ?? '서버가 답하지 않습니다'); return; }
    if (act === 'start') { setLink(r.url ?? ''); return; }
    setLink(''); setUrl('');
    notify(act === 'logout' && r.revoked === false ? 'error' : 'info',
      act === 'finish' ? 'ChatGPT 플랜을 연결했습니다'
        : r.revoked === false ? '이 PC 에서는 지웠지만 ChatGPT 쪽 해제를 확인하지 못했습니다 — ChatGPT 설정에서 끊어 주세요'
          : '연결을 끊었습니다');
    await reload(true);
  };

  return (
    <div className="md-plan">
      {gpt && !gpt.connected && (
        <>
          {!link && <button className="hm-save-btn md-use" onClick={() => void login('start')}>ChatGPT 로 계속하기</button>}
          {link && (
            <>
              <a className="hm-save-btn md-use" href={link} target="_blank" rel="noopener noreferrer">로그인 창 열기</a>
              <p className="md-note">
                이 PC 에서 로그인하면 자동으로 이어집니다. 폰이나 다른 PC 라면 로그인 뒤 열리지 않는
                127.0.0.1 주소를 복사해 여기에 붙여 넣으세요.
              </p>
              <div className="md-row">
                <input className="hm-input" value={url} placeholder="http://127.0.0.1:…/auth/callback?code=…"
                       aria-label="로그인 뒤 돌아온 주소" onChange={e => setUrl(e.target.value)} />
                <button className="md-btn" disabled={!url.trim()} onClick={() => void login('finish')}>잇기</button>
                <button className="md-btn" onClick={() => void reload(true)}>확인</button>
              </div>
            </>
          )}
          {gpt.error && <p className="md-why">{gpt.error}</p>}
        </>
      )}
      {gpt && (
        <p className="md-note">미리보기 기능입니다. 유료로 팔거나 원격으로 여러 사람에게 배포하려면 OpenAI 에 따로 신청해야 합니다.</p>
      )}
      {gpt?.connected && (
        <p className="md-note">
          {gpt.email} 로 연결됨 · <a href={gpt.usage_url} target="_blank" rel="noopener noreferrer">사용량 관리</a>
          <button className="md-link" onClick={() => void login('logout')}>연결 끊기</button>
        </p>
      )}
      <div className="md-row">
        <label>하루 최대
          <input className="hm-input md-num" type="number" min={1} max={200} value={daily}
                 onChange={e => setDaily(e.target.value)} />번
        </label>
        <span className="md-used">오늘 {plan.used}번 씀</span>
        <button className="md-btn" disabled={!!gpt && !gpt.connected} onClick={() => void save(true)}>
          {plan.enabled ? '상한 저장' : '켜기'}
        </button>
        {plan.enabled && <button className="md-btn" onClick={() => void save(false)}>끄기</button>}
      </div>
    </div>
  );
}

function Calls({ st }: { st: ProvidersState }) {
  const c = st.calls;
  if (!c?.calls) return <div className="md-empty">아직 기록이 없습니다. 조각보가 모델을 부르면 여기에 쌓입니다.</div>;
  const label = (id: string) => st.providers.find(p => p.id === id)?.label ?? id;
  return (
    <div className="mem-content">
      <p className="md-note">조각보가 부른 {c.calls}번 · 실제로 답한 모델 기준입니다. 보보 대화는 들어 있지 않습니다.</p>
      <table className="md-table">
        <thead><tr><th>모델</th><th>호출</th><th>실패</th><th>평균</th><th>읽은 토큰</th><th>쓴 토큰</th></tr></thead>
        <tbody>
          {c.models.map(m => (
            <tr key={`${m.provider}/${m.model}`}>
              <td><b>{m.model}</b><small>{label(m.provider)}</small></td>
              <td>{m.calls}</td><td className={m.failed ? 'bad' : ''}>{m.failed}</td><td>{m.avg_secs}초</td>
              <td>{m.tokens_in.toLocaleString()}</td>
              <td>{m.tokens_out.toLocaleString()}{m.unknown_tokens ? ` (+${m.unknown_tokens}번 모름)` : ''}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
