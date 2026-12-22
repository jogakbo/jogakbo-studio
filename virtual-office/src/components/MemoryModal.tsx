import { useState, useEffect } from 'react';
import { api, KnowledgeStatus } from '../api';
import Icon from './Icon';

interface Props {
  onClose: () => void;
}

/* 단기기억 = GraphRAG(knowledge-base) 노드 카테고리 */
const KB_CATS = [
  { key: 'concepts'    as const, label: '개념',   icon: 'bulb' as const },
  { key: 'entities'    as const, label: '엔티티', icon: 'bookmark' as const },
  { key: 'comparisons' as const, label: '비교',   icon: 'layers' as const },
];

export default function MemoryModal({ onClose }: Props) {
  const [tab,       setTab]       = useState<'short' | 'long' | 'synthesis'>('short');
  const [retrieval, setRetrieval] = useState<{
    by_origin?: Record<string, number>;
    embedding?: { model?: string; dim?: number; cached?: number;
                  stale?: number; min_sim?: number; error?: string };
  } | null>(null);
  const [hfModel,   setHfModel]   = useState('');
  const [hfToken,   setHfToken]   = useState('');
  const [syncing,   setSyncing]   = useState(false);
  const [syncMsg,   setSyncMsg]   = useState('');

  /* 단기기억: 실제 GraphRAG 상태 */
  const [kb,        setKb]        = useState<KnowledgeStatus | null>(null);
  const [kbLoading, setKbLoading] = useState(false);
  const [kbQuery,   setKbQuery]   = useState('');
  const [kbHits,    setKbHits]    = useState<{ node: string; line: string }[] | null>(null);

  const runSearch = async () => {
    if (!kbQuery.trim()) { setKbHits(null); return; }
    const r = await api.knowledgeSearch(kbQuery.trim());
    setKbHits(r?.hits ?? []);
  };

  /* ⚡ 지식 주입 (raw/ 저장 + 자동 git 동기화) */
  const [injTitle,  setInjTitle]  = useState('');
  const [injBody,   setInjBody]   = useState('');
  const [injecting, setInjecting] = useState(false);

  const handleInject = async () => {
    if (!injTitle.trim() && !injBody.trim()) return;
    setInjecting(true); setSyncMsg('');
    const r = await api.knowledgeInject({ title: injTitle.trim(), content: injBody, sync: true });
    setInjecting(false);
    if (r?.ok) {
      setInjTitle(''); setInjBody('');
      if (r.status) setKb(r.status);
      const pushed = r.sync_steps?.some(s => s.cmd?.includes('push') && s.ok);
      // 위키가 git 저장소가 아니면 서버가 동기화를 하지 않는다(sync_steps 없음). 그때는 저장만 알린다.
      setSyncMsg(`주입 완료 → ${r.injected}${!r.sync_steps ? '' : pushed ? ' · GitHub 동기화됨' : ' (로컬 저장, 푸시 확인 필요)'}`);
    } else {
      setSyncMsg(`주입 실패: ${r?.error ?? '서버 응답 없음'}`);
    }
  };

  const handleBackup = async () => {
    setSyncing(true); setSyncMsg('');
    const r = await api.knowledgeSync('manual backup');
    setSyncing(false);
    if (r?.status) setKb(r.status);
    setSyncMsg(r?.ok ? 'GitHub 백업(push) 완료' : '백업 일부 실패 — 로그 확인');
  };

  /* 합성 탭이 보여 줄 '실시간' 채널 — 실제로 연결 확인된 연동만 센다. */
  const [live, setLive] = useState<{ label: string }[]>([]);
  useEffect(() => {
    fetch('/api/knowledge/retrieval').then(r => r.json())
      .then(setRetrieval).catch(() => {});
    api.listIntegrations().then(r => {
      setLive((r?.integrations ?? []).filter(i => i.ok).map(i => ({ label: i.label })));
    });
  }, []);
  const [exp, setExp] = useState<{ available: boolean; count: number; latest?: string } | null>(null);
  useEffect(() => { api.experienceStats().then(d => d && setExp(d)); }, []);
  const liveCount = live.length;
  const liveNames = live.map(l => l.label).join(', ');

  /* ── 장기기억 FT (Phase 5) ── */
  const [ltBase,   setLtBase]   = useState('unsloth/Qwen2.5-3B-Instruct');
  const [ltRepo,   setLtRepo]   = useState('username/my-brain-v1');
  const [ltRank,   setLtRank]   = useState(16);
  const [ltEpochs, setLtEpochs] = useState(3);
  const [ltBusy,   setLtBusy]   = useState(false);
  const [ltMsg,    setLtMsg]    = useState('');

  const buildDataset = async () => {
    setLtBusy(true); setLtMsg('');
    const r = await api.longtermBuildDataset('sft');
    setLtBusy(false);
    setLtMsg(r?.ok ? `SFT 데이터셋 ${r.count}건 생성 → ${r.rel}` : `실패: ${r?.error ?? '백엔드 미연결'}`);
  };

  const genColab = async () => {
    setLtBusy(true); setLtMsg('');
    const r = await api.longtermColab({ base_model: ltBase, hf_repo: ltRepo, rank: ltRank, epochs: ltEpochs });
    setLtBusy(false);
    setLtMsg(r?.ok ? `Colab 노트북 생성 → ${r.rel} (Colab에 업로드해 실행)` : `실패: ${r?.error ?? '백엔드 미연결'}`);
  };

  const loadKb = async () => {
    setKbLoading(true);
    const s = await api.knowledgeStatus();
    setKb(s);
    setKbLoading(false);
  };

  useEffect(() => { loadKb(); }, []);

  /* 단기기억 불러오기 = 깃에서 GraphRAG 최신본 참조 (git pull) */
  const handlePull = async () => {
    setSyncing(true);
    setSyncMsg('');
    const s = await api.knowledgePull();
    setKb(s);
    setSyncing(false);
    setSyncMsg(
      s?.pull_ok
        ? `최신본 참조 완료 — ${s.total_nodes} 노드 (${s.last_commit ?? ''})`
        : `가져오기 실패: ${s?.pull_output ?? s?.error ?? '서버 응답 없음'}`
    );
  };

  /* 여기 handleSync 라는 함수가 있었다. setTimeout 1.2초 뒤에 "✓ 연결"
     이라고 표시하고 실제로는 아무것도 하지 않았다. 호출하는 곳이 없어
     화면에 뜬 적은 없지만, 남겨 두면 언젠가 누가 연결한다. 지웠다. */

  return (
    <div className="hm-backdrop" onClick={onClose}>
      <div className="hm-panel" style={{ maxWidth: 620 }} onClick={e => e.stopPropagation()}>
        <div className="hm-header">
          <span className="hm-title">지식 네트워크</span>
          <span className="hm-subtitle">{kb ? `${kb.total_nodes}개` : '…'}</span>
          <button className="hm-close" onClick={onClose}><Icon name="close" size={14} /></button>
        </div>

        {/* 어떻게 찾는가 — 이 화면은 2026-09-10 에 멈춰 있었고 그 뒤로
            임베딩이 들어왔다. "몇 개" 만 말하면 그 숫자가 검색에 어떻게
            쓰이는지 알 수 없다. 특히 근거에 **이전 AI 출력이 섞인다**는
            사실은 반드시 보여야 한다. */}
        {retrieval && (
          <div className="mem-retrieval">
            <div className="mem-retrieval-title">조회 방식</div>
            <div className="mem-retrieval-rows">
              {([['node', '사람이 정리한 노드'],
                 ['reference', '수집한 논문·문헌'],
                 ['experience', '이전 프로젝트 산출물 (AI 출력)'],
                 // 11-26: 이 줄이 빠져 합이 1103 으로 보였다(머리 숫자는 1182) — 넷을 다 적는다.
                 ['injected', '직접 넣은 자료'],
                 ['imported', '다른 앱에서 가져온 노트 (확인 안 됨)']] as const)
                .map(([k, label]) => {
                  const n = retrieval.by_origin?.[k] ?? 0;
                  if (!n) return null;
                  return (
                    <div key={k} className="mem-retrieval-row">
                      <span className={k === 'experience' ? 'mem-ret-warn' : ''}>{label}</span>
                      <b>{n}건</b>
                    </div>
                  );
                })}
            </div>
            {(retrieval.by_origin?.experience ?? 0) > 0 && (
              <div className="mem-retrieval-note">
                근거에는 <b>이 시스템이 전에 쓴 글</b>도 섞입니다 — 검토는
                거쳤지만 사람이 사실을 확인한 글은 아닙니다.
              </div>
            )}
            {/* 11-26: 모델명·차원·유사도 바닥선 설명(개발자 메모)은 화면에서 뺐다. 알아야 할 것만 남긴다. */}
            {retrieval.embedding && !retrieval.embedding.error && (
              <div className="mem-retrieval-note">
                의미 검색 켜짐
                {retrieval.embedding.stale ? ` · 다시 색인할 문서 ${retrieval.embedding.stale}건` : ''}
              </div>
            )}
            {retrieval.embedding?.error && (
              <div className="mem-retrieval-note">
                뜻으로 찾기 상태를 확인하지 못했습니다 — 꺼져 있다는 뜻이
                아닙니다. ({retrieval.embedding.error})
              </div>
            )}
          </div>
        )}

        {/* tabs */}
        <div className="mem-tabs">
          {/* 11-26: '장기 기억 BETA'(LoRA 학습 노트북)는 지금 쓰지 않아 숨긴다 — 기능은 그대로 있다.
              '단기/장기 기억' 은 탭마다 뜻이 달라 헷갈렸다(위키를 단기 기억이라 부름). 하는 일로 부른다. */}
          {(['short', 'synthesis'] as const).map(t => (
            <button
              key={t}
              className={`mem-tab ${tab === t ? 'active' : ''}`}
              onClick={() => setTab(t)}
            >
              {t === 'short' ? '위키 지식베이스' : '답할 때 함께 보는 것'}
            </button>
          ))}
        </div>

        {/* short-term: GraphRAG (knowledge-base) — 깃에서 참조 */}
        {tab === 'short' && (
          <div className="mem-content">
            <div className="mem-source-card">
              <div className="mem-source-icon"><Icon name="network" size={18} /></div>
              <div className="mem-source-body">
                <div className="mem-source-title">단기 기억 = GraphRAG (GitHub)</div>
                <div className="mem-source-desc">
                  {kbLoading ? '확인 중…'
                    : kb?.available
                      ? `연결됨 · ${kb.branch ?? '?'} · ${kb.total_nodes} 노드`
                      : `미연결 (${kb?.error ?? '경로 없음'})`}
                </div>
              </div>
              <button className="mem-action-btn" onClick={handlePull} disabled={syncing}>
                {syncing ? '…' : '최신본 참조'}
              </button>
              <button className="mem-action-btn secondary" onClick={handleBackup}
                      disabled={syncing || !kb?.is_git} title="git add/commit/push">
                {syncing ? '…' : '백업'}
              </button>
            </div>

            <p className="mem-hint" style={{ marginTop: 12 }}>
              {kb?.path ?? '지식베이스 폴더를 찾지 못했습니다'}
              {kb?.last_commit ? <><br/>최근: {kb.last_commit}</> : null}
            </p>

            {/* ⚡ 지식 주입 — raw/ 저장 + 자동 git 동기화 */}
            <div className="mem-inject">
              <label className="hm-field-label">지식 주입 (두뇌에 추가 → 자동 백업)</label>
              <input
                className="hm-input"
                placeholder="제목 (예: RAG 운영 노트)"
                value={injTitle}
                onChange={e => setInjTitle(e.target.value)}
              />
              <textarea
                className="hm-input"
                style={{ marginTop: 8, minHeight: 70, resize: 'vertical' }}
                placeholder="내용 / 원시 메모 / 링크 요약을 붙여넣으세요. raw/articles/ 에 저장됩니다."
                value={injBody}
                onChange={e => setInjBody(e.target.value)}
              />
              <button className="hm-save-btn" style={{ marginTop: 12 }}
                      onClick={handleInject}
                      disabled={injecting || !kb?.available || (!injTitle.trim() && !injBody.trim())}>
                {injecting ? '주입 중…' : '주입하고 동기화'}
              </button>
            </div>

            {syncMsg && <div className="mem-sync-msg">{syncMsg}</div>}

            {/* GraphRAG 카테고리별 노드 수 */}
            <div className="mem-cats">
              {KB_CATS.map(c => {
                const n = kb?.by_category?.[c.key] ?? 0;
                return (
                  <div key={c.key} className="mem-cat-row">
                    <span className="mem-cat-icon"><Icon name={c.icon} size={14} /></span>
                    <span className="mem-cat-name">{c.label}</span>
                    <div className="mem-cat-bar">
                      <div className="mem-cat-fill" style={{ width: `${Math.min(100, n * 4)}%` }} />
                    </div>
                    <span className="mem-cat-count">{n}</span>
                  </div>
                );
              })}
            </div>

            {/* 빠른 검색 (어휘) */}
            <label className="hm-field-label" style={{ marginTop: 16 }}>지식베이스 검색</label>
            <div style={{ display: 'flex', gap: 8 }}>
              <input
                className="hm-input"
                placeholder="예: attention, cmaq, transformer…"
                value={kbQuery}
                onChange={e => setKbQuery(e.target.value)}
                onKeyDown={e => { if (e.key === 'Enter') runSearch(); }}
              />
              <button className="mem-action-btn" onClick={runSearch} disabled={!kb?.available} aria-label="찾기"><Icon name="search" size={15} /></button>
            </div>
            {kbHits && (
              <div className="mem-search-results">
                {kbHits.length === 0
                  ? <div className="mem-empty-hint">결과 없음</div>
                  : kbHits.slice(0, 12).map((h, i) => (
                      <div key={i} className="mem-hit-row">
                        <span className="mem-hit-node">{h.node}</span>
                        <span className="mem-hit-line">{h.line.slice(0, 70)}</span>
                      </div>
                    ))}
              </div>
            )}

            {!kb?.available && (
              <div className="mem-empty-hint">GraphRAG 경로를 찾을 수 없어요 — GRAPHRAG_KB_PATH 확인</div>
            )}
          </div>
        )}

        {/* long-term: SFT/DPO 파인튜닝 (GraphRAG → 데이터셋 → Colab/로컬GPU) */}
        {tab === 'long' && (
          <div className="mem-content">
            <p className="mem-hint" style={{ marginBottom: 12 }}>
              장기 기억 = 지식을 모델에 학습(LoRA SFT). GraphRAG 노드 → 학습 데이터셋 → Colab(무료 T4) 또는 로컬 GPU에서 파인튜닝.
            </p>

            <button className="mem-action-btn" onClick={buildDataset} disabled={ltBusy || !kb?.available}>
              {ltBusy ? '…' : '① 데이터셋 빌드 (GraphRAG → SFT)'}
            </button>

            <label className="hm-field-label" style={{ marginTop: 16 }}>베이스 모델</label>
            <input className="hm-input" value={ltBase} onChange={e => setLtBase(e.target.value)} />

            <label className="hm-field-label" style={{ marginTop: 12 }}>HuggingFace 업로드 repo</label>
            <input className="hm-input" placeholder="username/my-brain-v1" value={ltRepo} onChange={e => setLtRepo(e.target.value)} />

            <div style={{ display: 'flex', gap: 12, marginTop: 12 }}>
              <div style={{ flex: 1 }}>
                <label className="hm-field-label">LoRA rank</label>
                <input className="hm-input" type="number" value={ltRank}
                       onChange={e => setLtRank(+e.target.value)} />
              </div>
              <div style={{ flex: 1 }}>
                <label className="hm-field-label">epochs</label>
                <input className="hm-input" type="number" value={ltEpochs}
                       onChange={e => setLtEpochs(+e.target.value)} />
              </div>
            </div>

            <button className="hm-save-btn" style={{ marginTop: 16 }} onClick={genColab} disabled={ltBusy}>
              {ltBusy ? '생성 중…' : '② 무료로 시작 — Colab 노트북 생성'}
            </button>
            {ltMsg && <div className="mem-sync-msg">{ltMsg}</div>}

            <div className="mem-beta-note">
              생성물은 <code>workspace/training/</code>에 저장됩니다. Colab에 <code>sft_dataset.jsonl</code> + <code>finetune_colab.ipynb</code>를 올려 실행하거나, 로컬 RTX 3090에서 동일 노트북을 사용하세요. (DPO는 선호쌍 데이터 필요 — 추후)
            </div>
          </div>
        )}

        {/* synthesis */}
        {tab === 'synthesis' && (
          <div className="mem-content">
            <p className="mem-hint">
              에이전트가 답할 때 <strong>무엇을 함께 보는가</strong>입니다.
              합성이란 이 채널들을 한 프롬프트에 얹는 일입니다.
            </p>

            <div className="mem-synth-list">
              <div className={`mem-synth-row ${kb?.available ? 'on' : 'off'}`}>
                <span className="mem-synth-dot" aria-hidden="true" />
                <div className="mem-synth-body">
                  <div className="mem-synth-name">단기 — 위키 지식베이스</div>
                  <div className="mem-synth-desc">
                    {kb?.available
                      ? `켜짐 · ${kb.total_nodes}개 노드에서 질문과 관련된 문서를 찾아 근거로 붙입니다.`
                      : '꺼짐 · GRAPHRAG_KB_PATH 를 찾지 못했습니다.'}
                  </div>
                </div>
              </div>

              <div className={`mem-synth-row ${liveCount > 0 ? 'on' : 'off'}`}>
                <span className="mem-synth-dot" aria-hidden="true" />
                <div className="mem-synth-body">
                  <div className="mem-synth-name">실시간 — 연동에서 온 실제 수치</div>
                  <div className="mem-synth-desc">
                    {liveCount > 0
                      ? `켜짐 · ${liveNames} — 질문에 관련 단어가 나오면 조회해서 붙입니다.`
                      : '꺼짐 · 연결 확인된 연동이 없습니다. 관리 → 연동에서 키를 넣으세요.'}
                  </div>
                </div>
              </div>

              <div className={`mem-synth-row ${exp?.count ? 'on' : 'off'}`}>
                <span className="mem-synth-dot" aria-hidden="true" />
                <div className="mem-synth-body">
                  <div className="mem-synth-name">장기 — 축적된 경험</div>
                  <div className="mem-synth-desc">
                    {exp?.count
                      ? <>켜짐 · <strong>{exp.count}건</strong> 쌓임 (raw/projects).
                          부서 1차·오케스트레이터 2차 검토를 <strong>모두 통과</strong>하고
                          결재함에서 <strong>승인한</strong> 산출물만 들어갑니다 — 반려한 글까지 쌓으면
                          다음 일의 근거로 딸려 나오기 때문입니다.</>
                      : <>아직 없습니다. 프로젝트 결과를 결재함에서 승인하면 그 산출물과 검토 지적이
                          위키에 쌓여 다음 질문부터 검색됩니다.</>}
                    {' '}파인튜닝(장기 기억 탭)은 이렇게 모인 데이터가 수천 건이 된
                    뒤에 의미가 있습니다{kb?.total_nodes ? ` — 지금 ${kb.total_nodes}개로는 RAG 가 더 정확합니다.` : '.'}
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
