import { useState, useEffect, useRef, lazy, Suspense } from 'react';
import { pollInterval } from '../poll';
import { AgentSummary, AgentDetail, deptLabels, api, type DialogueEntry, type ProjectRow } from '../api';
import { openDelegate } from '../projectTemplates';
import { deptColor, deptTint, DEPT_PALETTE } from '../deptTheme';
import { deptName, useDepartments, deptApi, deptLimit, SYSTEM_DEPT, type DeptInfo, type DeptSpend, type CostCap } from '../departments';
import AgentChat from './AgentChat';
import Icon from './Icon';
import AgentFace, { CHARACTERS, KING, faceIndex } from './AgentFace';
import { C } from '../theme';
import { av } from '../assetUrl';

/* 픽셀 오피스는 열어 볼 때까지 필요 없다.
 *
 * 사무실을 펼치면 스프라이트를 한 번에 80장 받는다. 에이전트 탭을 그냥
 * 여는 사람(대부분)에게 그 비용을 미리 받을 이유가 없다. 전에는 「사무실」
 * 탭 자체가 lazy 였고, 지금은 탭이 사라졌으니 그 경계를 여기로 옮긴다. */
const PixelOffice = lazy(() => import('./PixelOffice'));

interface Props {
  agents: AgentSummary[];
  /** 픽셀 오피스의 가동 표시. 'stopped' 가 아니면 돌고 있는 것으로 본다. */
  cycleStatus: string;
  /** 프로젝트 탭으로. 여기는 보는 곳이다 — 일은 「＋ 새 프로젝트」 하나로 맡긴다(12-10, A안). */
  onOpenProjects?: () => void;
  /** 에이전트를 만들거나 고친 뒤 목록을 다시 읽는다(사무실 캐릭터가 바로 바뀌게). */
  onAgentsChanged?: () => void;
}

interface FeedEvent {
  event_id: string; sender: string; target: string;
  payload: string; timestamp?: string;
}

interface DiskVolume {
  mount: string;
  used_by: string[];
  free_gb: number | null;
  total_gb: number | null;
  used_gb?: number;
  percent: number | null;
  level: 'ok' | 'low' | 'critical' | 'unknown';
  error?: string;
}

interface GpuStats {
  temp_c?: number | null; temp_max_1h?: number | null;
  vram_used_mb?: number | null; vram_total_mb?: number | null;
  util_pct?: number | null; power_w?: number | null; power_limit_w?: number | null;
  fan_pct?: number | null; name?: string; error?: string;
  thresholds?: { warn: number; crit: number; emerg: number };
}

interface SystemStats {
  /** GPU(11-26) — 과열 감시가 15초마다 잰 값. 메모리(GDDR6X) 온도는 GeForce 에서 안 나온다. */
  gpu?: GpuStats;
  cpu_percent: number;
  mem_percent: number;
  mem_used_gb: number;
  mem_total_gb: number;
  /** ROOT 가 사는 볼륨 하나뿐이다(= D:). 남겨 두지만 게이지는 volumes 를 쓴다. */
  disk_percent?: number;
  /** **작업** 볼륨만, 빠듯한 쪽부터. volumes[0] 이 우리 일을 먼저 막을 볼륨. */
  volumes?: DiskVolume[];
  /** 윈도우가 사는 볼륨. 조각보는 여기에 쓰지 않으므로 칸이 다르다. */
  disk_system?: DiskVolume | null;
  disk_level?: 'ok' | 'low' | 'critical' | 'unknown';
  disk_notes?: string[];
  error?: string;
}

const DISK_COLOR: Record<string, string> = {
  ok: C.orange, low: C.gold, critical: C.coral, unknown: C.muted,
};

/* 부서 메타.
 *
 * **색은 `deptTheme` 하나만 쓴다.** 전에는 이 파일이 색을 직접 들고 있어서,
 * 같은 학술연구부가 에이전트 탭에서는 청록(#4ec9b0)·사무실 방에서는
 * 파랑(#6b9bd1) 이었다. 두 화면이 한 탭으로 합쳐지면 그 불일치가 같은
 * 화면 안에서 나란히 보인다 — 위의 파란 방에 앉은 사람이 아래 카드에서는
 * 청록이 된다. 기준은 사무실 방 색이다(사용자가 가장 오래 보는 화면).
 *
 * 이름도 `deptLabels`(정본) 하나만 쓴다. 'CEO실' 같은 별칭을 부서 이름
 * 자리에 두면 CEO 가 에이전트 부서인 것처럼 읽힌다 — CEO 는 사장님이다. */
/* 설명은 각 부서가 **실제로 하는 일**로 적는다(departments/<부서>/department_manifest.json
 * 과 팀장 프롬프트 기준). 전에는 「심층 인사이트를 제공합니다」 「고품질 콘텐츠를
 * 기획하는 창의적 에이전트」 같은 소개 문구였다 — 어느 회사 어느 부서에 붙여도
 * 맞는 말이라 아무것도 알려 주지 않는다. 역할 이름도 영어 직함에서 우리말로. */
/* 12-09: 부서는 사용자가 꾸린다(departments.ts). 이 표는 옛 다섯 부서의 아이콘·
 * 한 줄 역할만 남긴다. 사용자가 만든 부서는 이름 첫 글자와 '하는 일' 을 쓴다. */
const DEPT_META: Record<string, { icon: string; role: string; desc: string }> = {
  orchestration_dept: { icon: '오', role: '총괄 · 일 나누기',   desc: '내 지시를 부서별 일로 나눠 맡기고, 결과를 모아 한 장으로 보고합니다.' },
  research_dept:      { icon: '연', role: '조사 · 분석',        desc: '논문과 웹 자료를 찾아 읽고, 근거를 붙여 정리해 금융·콘텐츠부에 넘깁니다.' },
  dev_dept:           { icon: '개', role: '코드 · 자동화',      desc: '코드와 자동화 스크립트를 짜고, 검증 담당이 돌려 본 뒤에 넘깁니다.' },
  finance_dept:       { icon: '금', role: '시장 · 투자 분석',   desc: '연구부 자료와 시장 데이터로 투자 판단의 근거와 위험을 정리합니다.' },
  content_dept:       { icon: '콘', role: '글 · 디자인',        desc: '분석 결과를 SNS 글, 카드뉴스, 화면 시안으로 바꿉니다.' },
};

/* 직함 — 영어 첫 낱말(RESEARCH · PROJECT · DATA)을 대문자로 잘라 보여 주던 것을
 * 우리말로. 'Project' 만 보고 팀장인 줄 아는 사람은 없다. 표에 없으면 원문 그대로. */
const ROLE_KO: Record<string, string> = {
  'project manager': '팀장', 'master orchestrator': '총괄',
  'research crawler': '자료 수집', 'data engineer': '데이터', 'financial analyst': '분석',
  'software engineer': '개발', 'qa engineer': '검증',
  'content writer': '글', 'visual designer': '디자인',
};
const roleKo = (r: string) => ROLE_KO[(r || '').trim().toLowerCase()] ?? r;

/** 부서의 아이콘·한 줄 역할. 옛 부서는 표에서, 새 부서는 이름과 하는 일에서. */
function metaOf(d: DeptInfo | undefined, id: string): { icon: string; role: string } {
  const m = DEPT_META[id];
  if (m) return { icon: m.icon, role: m.role };
  const name = d?.name ?? deptName(id);
  return { icon: name.slice(0, 1) || '·', role: d?.work ? d.work.split(/[,，·]/)[0].trim() : '' };
}

/** 오늘이면 시:분, 아니면 월/일 시:분. 시각만 있으면 며칠에 걸친 줄이
 *  오늘 일처럼 읽힌다(12-09). */
function fmtTime(ts?: string) {
  if (!ts) return '';
  const d = new Date(ts);
  const hm = d.toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false });
  return new Date().toDateString() === d.toDateString() ? hm : `${d.getMonth() + 1}/${d.getDate()} ${hm}`;
}

/** 사람이 볼 일이 아닌 시스템 사건. 피드에서는 한 줄로 묶는다 —
 *  40줄이 전부 "디스패처 데몬 시작" 이던 때가 있었다. */
const isSystemEvent = (e: FeedEvent) => /디스패처 데몬 시작/.test(e.payload ?? '');

function cleanPayload(raw: string): string {
  const s = raw.trim().replace(/^\[task-[^\]]+\]\s*/g, '');
  if (s.startsWith('{')) {
    try {
      const obj = JSON.parse(s);
      if (obj.type === 'cycle_complete') {
        const txt = (obj.analysis ?? '').replace(/#{1,4}\s+/g, '').replace(/\*\*/g, '').replace(/\n/g, ' ').trim();
        return `사이클 완료 — ${txt.slice(0, 80)}`;
      }
      if (obj.type) return `[${obj.type}]`;
    } catch { /* */ }
  }
  return s.replace(/#{1,4}\s+/g, '').replace(/\*\*/g, '').replace(/\*/g, '').replace(/`/g, '')
    .split('\n').map(l => l.trim()).find(l => l.length > 2) ?? s.slice(0, 80);
}

/* ── 페르소나 편집 모달 ── */
/** 에이전트 편집란. agent_id 가 비어 있으면 새로 만든다(그 부서에).
 *  캐릭터는 한국 전통 복식 28종에서 고른다. 0번(임금)은 오케스트레이터 전용이라 다른 사람은 고를 수 없고,
 *  오케스트레이터는 임금으로 고정이라 고르기 칸을 잠근다. */
/* 프롬프트에 들어가는 길이(bridge/agent_dispatcher.py dept_roster). 칸마다
 * 이만큼, 부서 전체 900자에서 잘린다. 넘게 쓰면 뒷부분은 조용히 버려졌다. */
const PROMPT_CUT = 260;

/* 역할은 고르기다(12-09). 프로젝트 러너가 이 영어 값으로 검토자·총괄을
 * 고른다(project_runner._who: "QA Engineer", "Project Manager" …). 자유
 * 입력이면 "검증" 으로 고쳐 쓰는 순간 검토자 선택이 조용히 바뀌었다. */
const ROLE_CHOICES = Object.keys(ROLE_KO)
  .filter(k => k !== 'master orchestrator')
  .map(k => ({ value: k.replace(/\b\w/g, c => c.toUpperCase()).replace('Qa ', 'QA '), label: ROLE_KO[k] }));

/* 부서가 자유로워지면서(12-09) 역할을 **세 갈래로 묶어** 보인다 — 러너가 실제로
 * 가르는 것도 이 셋이다(_who: maker · reviewer=QA Engineer · lead=Project Manager).
 * 값은 영어 그대로 둔다. 바꾸면 옛 에이전트의 검토자·팀장 선택이 조용히 바뀐다. */
const ROLE_GROUPS: { label: string; values: string[] }[] = [
  { label: '쓰는 사람', values: ROLE_CHOICES.map(r => r.value).filter(v => v !== 'QA Engineer' && v !== 'Project Manager') },
  { label: '검토하는 사람', values: ['QA Engineer'] },
  { label: '팀장', values: ['Project Manager'] },
];

/** 새 에이전트의 기본 역할 — 그 부서에서 실제로 쓰는 사람. 새 부서는 '글'. */
const DEFAULT_ROLE: Record<string, string> = {
  research_dept: 'Research Crawler', dev_dept: 'Software Engineer',
  finance_dept: 'Financial Analyst', content_dept: 'Content Writer',
};
const defaultRole = (d: string) => DEFAULT_ROLE[d] ?? 'Content Writer';

/* 상한 칸: 빈 칸 = 무제한(undefined), 숫자가 아니면 null. 쉼표는 봐준다. */
function parseWon(s: string): number | undefined | null {
  const t = s.replace(/[,\s원]/g, '');
  if (!t) return undefined;
  return /^\d+$/.test(t) ? Number(t) : null;
}
const wonText = (n?: number) => (n == null ? '' : n.toLocaleString('ko-KR'));

/* ── 부서 만들기·고치기 창 (12-09) ──
 * 이름 · 하는 일(계획 단계가 이걸 보고 산출물을 맡긴다) · 색(테마 팔레트 중에서). */
function DeptEditModal({ dept, onClose }: { dept: DeptInfo | null; onClose: (changed?: boolean) => void }) {
  const isNew = !dept;
  const depts = useDepartments();
  const used = new Set(depts.map(d => d.color));
  const [name, setName] = useState(dept?.name ?? '');
  const [work, setWork] = useState(dept?.work ?? '');
  const [color, setColor] = useState<number>(
    dept?.color ?? (DEPT_PALETTE.findIndex((_, i) => !used.has(i)) + 1 || 6) - 1);
  // 기계 검사 강도(12-10). 새 부서는 엄격 — 느슨함은 대본·코드처럼 문장마다 출처가 맞지 않는 일에만.
  const [checks, setChecks] = useState<'strict' | 'loose'>(dept?.checks ?? 'strict');
  // 유료 API 비용 상한(원) — 빈 칸은 무제한(C6)
  const [daily, setDaily] = useState(wonText(dept?.cost_cap?.daily));
  const [monthly, setMonthly] = useState(wonText(dept?.cost_cap?.monthly));
  const [spend, setSpend] = useState<DeptSpend | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const deptId = dept?.id;
  useEffect(() => {
    if (!deptId) return;
    let live = true;
    void deptApi.spend(deptId).then(s => { if (live) setSpend(s); });
    return () => { live = false; };
  }, [deptId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const save = async () => {
    if (!name.trim()) { setError('부서 이름을 적어 주세요.'); return; }
    const d = parseWon(daily), m = parseWon(monthly);
    if (d === null || m === null) { setError('비용 상한은 0 이상의 숫자(원)로 적어 주세요. 비워 두면 무제한입니다.'); return; }
    const cost_cap: CostCap | null = d === undefined && m === undefined ? null
      : { ...(d !== undefined && { daily: d }), ...(m !== undefined && { monthly: m }) };
    setSaving(true);
    setError('');
    const r = isNew
      ? await deptApi.create({ name: name.trim(), work: work.trim(), color, checks })
      : await deptApi.update(dept!.id, { name: name.trim(), work: work.trim(), color, checks, cost_cap });
    setSaving(false);
    if (r.ok) onClose(true);
    else setError('저장하지 못했어요 — ' + (r.error ?? '서버가 이유를 알려 주지 않았습니다'));
  };

  const c = DEPT_PALETTE[color] ?? DEPT_PALETTE[0];
  return (
    <div className="pem-bg" onClick={() => onClose()}>
      <div className="pem-modal" role="dialog" aria-label={isNew ? '새 부서' : '부서 고치기'}
           onClick={e => e.stopPropagation()}>
        <div className="pem-header" style={{ borderBottomColor: c }}>
          <span className="am-card-ico" style={{ borderColor: c, color: c }}>{name.trim().slice(0, 1) || '·'}</span>
          <div>
            <div className="pem-title">{isNew ? '새 부서' : '부서 고치기'}</div>
            <div className="pem-sub">
              {dept?.system ? '총괄 부서 — 이름과 하는 일은 고칠 수 있고, 없앨 수는 없습니다'
                : '부서를 만든 뒤 「에이전트 추가」 로 팀원을 넣으세요'}
            </div>
          </div>
          <button className="pem-close" onClick={() => onClose()}><Icon name="close" size={14} /></button>
        </div>
        <div className="pem-body">
          <div className="pem-row">
            <label className="pem-label">이름 <span className="pem-hint">{name.length}/20자</span></label>
            <input className="pem-input" value={name} maxLength={20} autoFocus
              placeholder="예: 브랜드디자인부"
              onChange={e => setName(e.target.value)} />
          </div>
          <div className="pem-row">
            <label className="pem-label">
              하는 일 <span className="pem-hint">프로젝트 계획 때 오케스트레이터가 이걸 보고 일을 맡깁니다</span>
            </label>
            <textarea className="pem-textarea" rows={3} value={work} maxLength={200}
              placeholder="예: 로고, 배너, 화면 시안"
              onChange={e => setWork(e.target.value)} />
          </div>
          <div className="pem-row">
            <label className="pem-label">색</label>
            <div className="am-color-pick" role="radiogroup" aria-label="부서 색">
              {DEPT_PALETTE.map((hex, i) => (
                <button key={i} type="button" role="radio" aria-checked={color === i}
                  aria-label={`색 ${i + 1}${used.has(i) && dept?.color !== i ? ' (다른 부서가 쓰는 중)' : ''}`}
                  className={`am-color-dot ${color === i ? 'on' : ''}`}
                  style={{ background: hex }}
                  onClick={() => setColor(i)} />
              ))}
            </div>
          </div>
          <div className="pem-row">
            <label className="pem-label">
              검사 강도 <span className="pem-hint">산출물을 결재함에 올리기 전 기계가 보는 기준</span>
            </label>
            <div className="am-seg" role="radiogroup" aria-label="검사 강도">
              {([
                ['strict', '엄격', '조사·보고서처럼 사실을 쓰는 일. 근거 없는 문장·자료에 없는 이름·원문에 없는 인용을 돌려보냅니다'],
                ['loose', '느슨', '대본·코드·카피처럼 문장마다 출처가 맞지 않는 일. 같은 것을 경고로만 남깁니다'],
              ] as const).map(([v, label, hint]) => (
                <button key={v} type="button" role="radio" aria-checked={checks === v}
                  className={`am-seg-btn ${checks === v ? 'on' : ''}`} onClick={() => setChecks(v)}>
                  <b>{label}</b><span>{hint}</span>
                </button>
              ))}
            </div>
          </div>
          {!isNew && (
            <div className="pem-row">
              <label className="pem-label">
                유료 API 비용 상한 <span className="pem-hint">원 단위. 비워 두면 무제한 · 무료·로컬·구독 플랜은 세지 않습니다</span>
              </label>
              <div className="am-cap">
                {([['daily', '하루', daily, setDaily], ['monthly', '한 달', monthly, setMonthly]] as const)
                  .map(([k, label, v, set]) => (
                    <label key={k} className="am-cap-cell">
                      <span>{label}</span>
                      <input className="pem-input" inputMode="numeric" value={v} placeholder="무제한"
                        aria-label={`${label} 비용 상한(원)`} onChange={e => set(e.target.value)} />
                      <small>
                        {spend ? `${k === 'daily' ? '오늘' : '이번 달'} ${Math.round(spend.spent[k].won).toLocaleString('ko-KR')}원 씀`
                          + (spend.spent[k].unknown ? ` · 값을 모르는 호출 ${spend.spent[k].unknown}건` : '') : '\u00a0'}
                      </small>
                    </label>
                  ))}
              </div>
              <div className="am-cap-note">
                {spend?.over ? `지금 상한에 걸려 있습니다: ${spend.over}`
                  : '가격이 등록되지 않은 유료 모델을 쓰면, 상한을 지켰는지 알 수 없어 넘은 것으로 보고 멈춥니다.'}
              </div>
            </div>
          )}
          {error && <div className="pem-error">{error}</div>}
        </div>
        <div className="pem-footer">
          <button className="pem-cancel" onClick={() => onClose()}>취소</button>
          <button className="pem-save" onClick={save} disabled={saving} style={{ background: c }}>
            {saving ? '저장하는 중…' : isNew ? '부서 만들기' : '저장'}
          </button>
        </div>
      </div>
    </div>
  );
}

/* 에이전트 편집 — 부서별로 묶은 목록(12-09).
 *
 * 비평 보고서 정리안 A: 에이전트를 다루는 창은 PersonaEditModal 하나다. 여기는
 * 고르는 곳이다 — 누가 어느 부서에 있는지 한눈에 보고, 고르면 편집 창이 열린다.
 * 다른 부서로 옮기기도 여기서 한다(폴더째 옮김: POST /api/agents/<id>/move).
 * 총괄은 옮길 수 없고, 일하는 중인 부서의 팀원은 서버가 거절한다. */
function AgentPickModal({ agents, depts, onEdit, onClose }: {
  agents: AgentSummary[];
  depts: DeptInfo[];
  onEdit: (agentId: string) => void;
  onClose: (changed?: boolean) => void;
}) {
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [changed, setChanged] = useState(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(changed); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose, changed]);

  const targets = depts.filter(d => !d.system);
  const move = async (a: AgentSummary, to: string) => {
    if (!to || to === a.department) return;
    if (!confirm(`${a.character_name} 님을 ${deptName(a.department)}에서 ${deptName(to)}(으)로 옮길까요?`)) return;
    setBusy(a.agent_id);
    setError('');
    const r = await deptApi.moveAgent(a.agent_id, to);
    setBusy('');
    if (!r.ok) { setError(`${a.character_name} — 옮기지 못했습니다: ${r.error}`); return; }
    setChanged(true);
  };

  return (
    <div className="pem-bg" onClick={() => onClose(changed)}>
      <div className="pem-modal am-pick" role="dialog" aria-label="에이전트 편집"
           onClick={e => e.stopPropagation()}>
        <div className="pem-header">
          <div>
            <div className="pem-title">에이전트 편집</div>
            <div className="pem-sub">고르면 편집 창이 열립니다. 부서 칸에서 다른 부서로 옮길 수 있습니다.</div>
          </div>
          <button className="pem-close" onClick={() => onClose(changed)}><Icon name="close" size={14} /></button>
        </div>
        <div className="pem-body">
          {error && <div className="pem-error" role="alert">{error}</div>}
          {depts.map(d => {
            const list = agents.filter(a => a.department === d.id);
            const color = deptColor(d.id);
            return (
              <div key={d.id} className="am-pick-group">
                <div className="am-pick-head" style={{ color }}>{d.name}<span>{list.length}명</span></div>
                {list.length === 0 && <div className="am-pick-empty">에이전트 없음</div>}
                {list.map(a => {
                  const king = d.id === SYSTEM_DEPT && /orchestrator/i.test(a.role ?? '');
                  return (
                    <div key={a.agent_id} className="am-pick-row">
                      <button className="am-pick-who" onClick={() => onEdit(a.agent_id)}
                              title={`${a.character_name} 편집`}>
                        <AgentFace name={a.character_name} avatar={a.avatar} color={color} size={24} />
                        <span className="am-member-name">{a.character_name}</span>
                        <span className="am-member-role">{roleKo(a.role)}</span>
                      </button>
                      {king
                        ? <span className="am-pick-note">총괄 — 옮길 수 없음</span>
                        : (
                          <select className="pem-input am-pick-move" value={a.department}
                                  disabled={busy === a.agent_id}
                                  aria-label={`${a.character_name} 부서 옮기기`}
                                  onChange={e => void move(a, e.target.value)}>
                            {targets.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
                          </select>
                        )}
                    </div>
                  );
                })}
              </div>
            );
          })}
        </div>
        <div className="pem-footer">
          <button className="pem-cancel" onClick={() => onClose(changed)}>닫기</button>
        </div>
      </div>
    </div>
  );
}

function PersonaEditModal({ agent, onClose }: { agent: AgentDetail; onClose: (updated?: AgentDetail) => void }) {
  const isNew = !agent.agent_id;
  const isKing = /orchestrator/i.test(agent.role ?? '') && agent.department === 'orchestration_dept';
  const [form, setForm] = useState({
    character_name: agent.character_name ?? '',
    // 대소문자만 다른 옛 값은 고르기 값에 맞춘다 — 러너는 대소문자까지 같아야 알아본다.
    role: ROLE_CHOICES.find(r => r.value.toLowerCase() === (agent.role ?? '').trim().toLowerCase())?.value ?? agent.role ?? '',
    persona: agent.persona ?? '',
    base_prompt: agent.base_prompt ?? '',
    preferred_model: agent.preferred_model ?? '',
    avatar: isKing ? KING : faceIndex(agent.character_name ?? '', agent.avatar),
  });
  const depts = useDepartments();
  const [dept, setDept] = useState(agent.department || (depts.find(d => !d.system)?.id ?? ''));
  const [showChars, setShowChars] = useState(isNew);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  // Escape 로 닫는다. 다른 창은 다 그런데 이 창만 안 닫혔다.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const save = async () => {
    if (!form.character_name.trim()) { setError('이름을 적어 주세요.'); return; }
    setSaving(true);
    setError('');
    try {
      const r = await fetch(isNew ? '/api/agents' : `/api/agents/${agent.agent_id}`, {
        method: isNew ? 'POST' : 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(isNew ? { ...form, department: dept } : form),
      });
      const d = await r.json();
      if (d.ok) onClose(d.agent);
      else setError('저장하지 못했어요 — ' + (d.error ?? '서버가 이유를 알려 주지 않았습니다'));
    } catch {
      setError('서버에 닿지 않아요. 조각보 서버가 켜져 있는지 봐 주세요.');
    } finally {
      setSaving(false);
    }
  };

  const deptId = isNew ? dept : (agent.department ?? 'orchestration_dept');
  const meta = metaOf(depts.find(d => d.id === deptId), deptId);
  const color = deptColor(deptId);

  return (
    <div className="pem-bg" onClick={() => onClose()}>
      <div className="pem-modal" onClick={e => e.stopPropagation()}>
        <div className="pem-header" style={{ borderBottomColor: deptTint(deptId, 0.4) }}>
          <AgentFace name={form.character_name || agent.character_name} avatar={form.avatar} color={color} size={40} />
          <div>
            <div className="pem-title">{isNew ? '새 에이전트' : '에이전트 편집'}</div>
            <div className="pem-sub" style={{ color }}>{meta.role}</div>
          </div>
          <button className="pem-close" onClick={() => onClose()}><Icon name="close" size={14} /></button>
        </div>

        <div className="pem-body">
          {isNew && (
            <div className="pem-row">
              <label className="pem-label">부서</label>
              <select className="pem-input" value={dept} onChange={e => {
                const next = e.target.value;
                // 역할을 아직 안 건드렸으면 그 부서의 일하는 역할로 맞춘다.
                setForm(f => (f.role === defaultRole(dept) ? { ...f, role: defaultRole(next) } : f));
                setDept(next);
              }}>
                {/* 실제 부서 목록(12-09). 오케스트레이션부에는 총괄 한 명만 둔다. */}
                {depts.filter(d => !d.system).map(d => {
                  const r = metaOf(d, d.id).role;
                  return <option key={d.id} value={d.id}>{d.name}{r ? ` — ${r}` : ''}</option>;
                })}
              </select>
            </div>
          )}
          <div className="pem-row">
            <label className="pem-label">이름</label>
            <input className="pem-input" value={form.character_name} maxLength={20}
              onChange={e => setForm(f => ({ ...f, character_name: e.target.value }))} />
          </div>
          <div className="pem-row">
            <label className="pem-label">
              역할 <span className="pem-hint">프로젝트에서 누가 쓰고 누가 검토할지를 이 값으로 정합니다</span>
            </label>
            {isKing
              ? <div className="pem-note">총괄(오케스트레이터)로 고정입니다.</div>
              : (
                <select className="pem-input" value={form.role}
                  onChange={e => setForm(f => ({ ...f, role: e.target.value }))}>
                  {!ROLE_CHOICES.some(r => r.value.toLowerCase() === form.role.trim().toLowerCase()) && (
                    <option value={form.role}>{form.role || '(고르세요)'}</option>
                  )}
                  {ROLE_GROUPS.map(g => (
                    <optgroup key={g.label} label={g.label}>
                      {g.values.map(v => (
                        <option key={v} value={v}>{ROLE_CHOICES.find(r => r.value === v)?.label ?? v}</option>
                      ))}
                    </optgroup>
                  ))}
                </select>
              )}
          </div>
          {/* 캐릭터는 접어 둔다 — 27칸이 창 위쪽 절반을 차지해 이름·지침을
              보려면 스크롤해야 했다. 새로 만들 때만 펼친 채로 연다. */}
          <div className="pem-row">
            <label className="pem-label">
              캐릭터 <span className="pem-hint">{CHARACTERS[form.avatar]?.name} · {CHARACTERS[form.avatar]?.desc}</span>
              {!isKing && (
                <button type="button" className="pem-link" onClick={() => setShowChars(v => !v)}>
                  {showChars ? '접기' : '바꾸기'}
                </button>
              )}
            </label>
            {isKing
              ? <div className="pem-note">오케스트레이터는 임금(익선관·곤룡포)으로 고정입니다.</div>
              : showChars && (
                <div className="pem-chars" role="radiogroup" aria-label="캐릭터">
                  {CHARACTERS.filter(c => !c.reserved).map(c => (
                    <button key={c.id} type="button" role="radio" aria-checked={form.avatar === c.id}
                      className={`pem-char ${form.avatar === c.id ? 'on' : ''}`}
                      style={form.avatar === c.id ? { borderColor: color } : undefined}
                      title={`${c.name} — ${c.desc}`}
                      onClick={() => setForm(f => ({ ...f, avatar: c.id }))}>
                      <img src={av(`/assets/avatars/face_${c.id}.png`)} alt="" draggable={false} />
                      <span>{c.name}</span>
                    </button>
                  ))}
                </div>
              )}
          </div>
          <div className="pem-row">
            <label className="pem-label">
              페르소나 <span className={`pem-hint ${form.persona.length > PROMPT_CUT ? 'over' : ''}`}>
                {form.persona.length}/{PROMPT_CUT}자 — 넘는 부분은 프롬프트에 들어가지 않습니다
              </span>
            </label>
            <textarea className="pem-textarea" rows={3} value={form.persona}
              onChange={e => setForm(f => ({ ...f, persona: e.target.value }))}
              placeholder="에이전트의 성격, 말투, 특성을 설명하세요" />
          </div>
          <div className="pem-row">
            <label className="pem-label">
              기본 지침 <span className={`pem-hint ${form.base_prompt.length > PROMPT_CUT ? 'over' : ''}`}>
                {form.base_prompt.length}/{PROMPT_CUT}자
              </span>
            </label>
            <textarea className="pem-textarea" rows={5} value={form.base_prompt}
              onChange={e => setForm(f => ({ ...f, base_prompt: e.target.value }))}
              placeholder="에이전트가 항상 따르는 지시" />
          </div>
          {/* 선호 모델 칸을 뺐다(12-09). 에이전트 한 명의 설정처럼 보였지만
              디스패처는 부서 폴더에서 처음 값이 있는 에이전트의 것을 **부서 전체**
              에 썼고, 클라우드 부서에서는 아예 쓰지 않았다. 모델은 「AI 모델」
              창에서 부서별로 고른다. 옛 값이 남아 있으면 보여 주고 지울 수 있게 한다. */}
          {!!form.preferred_model && (
            <div className="pem-row">
              <div className="pem-note">
                옛 설정 <b>{form.preferred_model}</b> 이 남아 있지만 지금은 쓰이지 않습니다.
                모델은 머리의 「AI 모델」 에서 부서별로 고르세요.
                {' '}<button type="button" className="pem-link"
                  onClick={() => setForm(f => ({ ...f, preferred_model: '' }))}>이 설정 지우기</button>
              </div>
            </div>
          )}
          {error && <div className="pem-error">{error}</div>}
        </div>

        <div className="pem-footer">
          <button className="pem-cancel" onClick={() => onClose()}>취소</button>
          <button className="pem-save" onClick={save} disabled={saving}
            style={{ background: color }}>
            {saving ? '저장하는 중…' : isNew ? '만들기' : '저장'}
          </button>
        </div>
      </div>
    </div>
  );
}

/* ═══════════════════════════════════════════════════════════════════
   에이전트 탭 — 「사무실」을 여기로 합쳤다.
   ═══════════════════════════════════════════════════════════════════

   전에는 탭이 둘이었다. 「사무실」은 픽셀 캔버스 + 부서 칩 + 대화/운영
   피드, 「에이전트」는 부서 카드 + 같은 운영 피드 + 성능 게이지. 둘 다
   `/api/events` 를 따로 폴링하고, 둘 다 "어느 부서가 일하는가" 를 보여
   주고, 부서 이름과 색이 서로 달랐다. **같은 질문에 두 화면이 서로 다른
   답을 하고 있었다.**

   한 화면은 한 질문에 답한다. 이 화면의 질문은 "누가 무엇을 하고 있나"
   하나다. 그래서:

   · 부서를 하나 고르면 **카드가 펼쳐지고 + 아래 피드가 그 부서로
     걸린다.** 고르는 동작 하나가 화면 전체를 설명한다.
   · 사무실은 같은 것을 **다르게 보는 방식**이라 접어 둔다(기본 접힘).
     픽셀 오피스에서 사람을 누르면 그 부서가 선택된다 — 캔버스가
     카드로 들어가는 또 하나의 입구다.
   · 처음엔 요약 한 줄만 보인다. 자세한 것은 고른 다음에.

   **없앤 것 하나.** 사무실의 「이 에이전트에게 직접 지시」 모달은
   사람 이름을 띄워 놓고 실제로는 `onDeptChat(그 사람의 부서, …)` 를
   불렀다 — 이름은 장식이고 말은 부서로 갔다. 서버는 애초에 부서
   단위로만 지시를 받는다. 그래서 지시 입력칸을 **부서 카드 안**으로
   옮겼다. 할 수 없는 일을 할 수 있는 것처럼 보이지 않게. */
export default function AgentManageTab({ agents, cycleStatus, onOpenProjects, onAgentsChanged }: Props) {
  const [feed, setFeed] = useState<FeedEvent[]>([]);
  const [dialogue, setDialogue] = useState<DialogueEntry[]>([]);
  const [stats, setStats] = useState<SystemStats | null>(null);
  const [editAgent, setEditAgent] = useState<AgentDetail | null>(null);
  /** 부서 창. undefined = 닫힘, null = 새 부서, DeptInfo = 고치기. */
  const [editDept, setEditDept] = useState<DeptInfo | null | undefined>(undefined);
  const depts = useDepartments();
  const deptIds = depts.map(d => d.id);
  /* 부서 폴더에는 있는데 목록에 없는 부서(목록을 아직 못 읽었을 때) — 팀원이
   * 사라져 보이지 않게 카드를 하나 더 둔다. */
  const orphanDepts = [...new Set(agents.map(a => a.department))].filter(d => d && !deptIds.includes(d));
  const cardIds = [...deptIds, ...orphanDepts];
  /** 서버에 닿지 않음. 이때 에이전트 목록이 비는 것을 "에이전트가 없다" 로
   *  말하면 안 된다(12-09). */
  const [offline, setOffline] = useState(false);

  /** 고른 부서. null 이면 전부. 카드 펼침과 피드 필터가 **같은 값**이다. */
  const [pickedDept, setPickedDept] = useState<string | null>(null);
  /** 사무실 펼침. 기본 접힘 — 스프라이트 80장은 열어 볼 때만 받는다. */
  /** 에이전트 편집(고르기) 창. */
  const [showPick, setShowPick] = useState(false);
  /** 아래 패널. 기본은 에이전트 대화 — 운영 피드는 시스템 로그에 가깝다. */
  const [panel, setPanel] = useState<'chat' | 'feed'>('chat');
  /** 성능 게이지. 평소엔 접어 둔다 — 경고는 접혀 있어도 보인다. */
  const [showPerf, setShowPerf] = useState(false);
  /** 프로젝트 목록 — 대화 패널은 **지금 돌고 있는 일**만 보인다(12-10, A안). */
  const [projs, setProjs] = useState<ProjectRow[] | null>(null);

  const chatScrollRef = useRef<HTMLDivElement>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const deptGridRef = useRef<HTMLDivElement>(null);

  const activeCount = agents.filter(a => a.status !== 'Idle').length;
  const idleCount   = agents.filter(a => a.status === 'Idle').length;

  useEffect(() => {
    const load = () => fetch('/api/events').then(r => r.json())
      .then(d => { setFeed((d.events ?? []).slice(-40).reverse()); setOffline(false); })
      .catch(() => setOffline(true));
    load();
    const t = pollInterval(load, 4000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    const load = () => api.listProjects().then(r => { if (r?.projects) setProjs(r.projects); });
    void load();
    const t = pollInterval(load, 8000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    const load = () => api.dialogue(80).then(r => { if (r?.dialogue) setDialogue(r.dialogue); });
    void load();
    const t = pollInterval(load, 4000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    const loadStats = () => fetch('/api/system/stats').then(r => r.json())
      .then(d => setStats(d)).catch(() => {});
    loadStats();
    const t = pollInterval(loadStats, 5000);
    return () => clearInterval(t);
  }, []);

  // 운영 피드는 최신이 **위**다(위의 .reverse()). 그러니 맨 위로 둔다 —
  // 전에는 맨 아래로 내려, 열면 가장 오래된 줄이 보였다(12-09).
  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = 0;
  }, [feed.length]);

  // 새 말이 오면 맨 아래(가장 최근)로. 대화는 위에서 아래로 읽는다.
  useEffect(() => {
    const el = chatScrollRef.current;
    if (el && panel === 'chat') el.scrollTop = el.scrollHeight;
  }, [dialogue.length, panel]);

  const openPersona = async (agentId: string) => {
    try {
      const r = await fetch(`/api/agents/${agentId}`);
      const d = await r.json();
      setEditAgent(d.agent ?? d);
    } catch {
      // 상세 없으면 기본값으로 열기
      const a = agents.find(x => x.agent_id === agentId);
      if (a) setEditAgent(a as AgentDetail);
    }
  };

  /** 보낸 쪽의 부서. 부서 id 가 그대로 오기도 하고 사람 이름이 오기도 한다. */
  const deptOfSender = (s: string) => {
    if (deptLabels[s]) return s;
    const a = agents.find(x => x.agent_id === s || x.character_name === s);
    return a?.department ?? 'orchestration_dept';
  };
  const senderLabel = (s: string) => {
    if (deptLabels[s] || /_dept$/.test(s)) return deptName(s);
    if (s === 'experiment') return '실험 실행기';
    if (s === 'codetask') return '코드 작업 실행기';
    const a = agents.find(x => x.agent_id === s || x.character_name === s);
    return a?.character_name ?? s;
  };

  /** 지금 돌고 있는 프로젝트. 결재·멈춤을 기다리는 것은 사장님 차례라 프로젝트 탭에 있다.
   *  전에는 전 프로젝트 80마디를 띄워 프로젝트 상세의 대화와 같은 것을 두 곳에서 보였다(I2). */
  const liveIds = new Set((projs ?? [])
    .filter(p => p.status === 'intake' || p.status === 'planning' || p.status === 'running')
    .map(p => p.id));
  const lastProj = [...(projs ?? [])]
    .sort((a, b) => (b.updated_at ?? b.created_at ?? 0) - (a.updated_at ?? a.created_at ?? 0))[0];
  const openProject = (id: string) => {
    onOpenProjects?.();
    setTimeout(() => window.dispatchEvent(new CustomEvent('mt:open-project', { detail: id })), 120);
  };
  /** 돌고 있는 일의 말만, 고른 부서만. 주고받은 쪽 어느 하나라도 걸리면 보인다. */
  const liveDialogue = dialogue.filter(d => d.project_id && liveIds.has(d.project_id));
  const shownDialogue = pickedDept
    ? liveDialogue.filter(d => d.from_dept === pickedDept || d.to_dept === pickedDept)
    : liveDialogue;
  const workFeed = feed.filter(e => !isSystemEvent(e));
  const sysFeed = feed.filter(isSystemEvent);
  const shownFeed = pickedDept
    ? workFeed.filter(e => deptOfSender(e.sender) === pickedDept || deptOfSender(e.target) === pickedDept)
    : workFeed;

  /** 부서를 고른다. 캔버스에서 눌렀을 때는 카드까지 끌어다 보여 준다. */
  const pickDept = (deptId: string, scroll = false) => {
    setPickedDept(prev => (prev === deptId ? null : deptId));
    if (scroll) {
      setTimeout(() => deptGridRef.current
        ?.querySelector(`[data-dept="${deptId}"]`)
        ?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }), 60);
    }
  };

  const agentGaugeValue = agents.length > 0 ? Math.round(activeCount / agents.length * 100) : 0;

  // 서버가 빠듯한 쪽부터 정렬해 보내므로 [0] 이 가장 급한 볼륨이다.
  // 정렬을 여기서 다시 하지 않는다 — 두 곳에서 정렬하면 한쪽만 고치고
  // 화면과 보보가 다른 볼륨을 가리키게 된다.
  const tightDisk = stats?.volumes?.[0] ?? null;
  const sysDisk = stats?.disk_system ?? null;
  const diskNotes = stats?.disk_notes ?? [];
  /** 접혀 있어도 꼭 보여야 하는 경고. 디스크가 빠듯하면 일이 멈춘다. */
  const diskAlarm = (tightDisk && (tightDisk.level === 'critical' || tightDisk.level === 'low'))
    ? `${tightDisk.mount.replace(/[\\/]+$/, '')} ${Math.round(tightDisk.percent ?? 0)}%`
    : null;

  /* 한 줄 요약. 숫자를 늘어놓지 않고 **지금 상태**를 한국말로 말한다. */
  const summary = offline
    ? '서버에 닿지 않습니다 (127.0.0.1:9000) — 조각보 서버가 켜져 있는지 봐 주세요'
    : agents.length === 0
    ? '에이전트가 없습니다 — 「＋ 에이전트」 로 만드세요'
    : activeCount === 0
      ? `${agents.length}명 모두 대기`
      : `${agents.length}명 중 ${activeCount}명 작업 중`;

  const recentFeed = feed.slice(0, 5);

  // 중요 이벤트 (실패·오류 키워드)
  // 첫 줄(머리)만 본다 — 본문 전체를 보면 실험 결과표의 "error_rate" 같은 낱말에 걸려
  // 정상 완료가 "[중요_보고] 이상 감지" 로 떴다(11-26).
  const isCritical = (e: FeedEvent) => {
    const head = (e.payload ?? '').split(/\r?\n/)[0].toLowerCase();
    if (/^(실험|코드 작업) (완료|시작|대기)/.test(head)) return false;
    return /fail|error|이상|오류|실패/.test(head);
  };

  return (
    <div className="am-root">
      <div className="am-bg-deco" />

      {/* ══ 머리: 한 줄로 끝낸다 ══ */}
      <section className="am-header">
        <div>
          <h2 className="am-title">에이전트</h2>
          <p className="am-subtitle">{summary}</p>
        </div>
        <div className="am-badges">
          {activeCount > 0 && (
            <div className="am-badge am-status">
              <span className="am-badge-dot live" style={{ background: C.primary }} />
              활성 {activeCount}
            </div>
          )}
          {idleCount > 0 && (
            <div className="am-badge am-status">
              <span className="am-badge-dot" style={{ background: C.muted }} />
              대기 {idleCount}
            </div>
          )}
          {diskAlarm && (
            <button className="am-badge am-badge-warn" onClick={() => setShowPerf(true)}
                    title="이 PC 상태 펼치기">
              디스크 {diskAlarm}
            </button>
          )}
          {/* 「신규 배포」 였다(12-09). 실제로는 아무것도 배포하지 않고 옛
              「내 AI 팀」 편집 창을 열었다. 지금은 이름 그대로 에이전트를
              새로 만든다 — 고른 부서가 있으면 그 부서로. */}
          {(() => {
            const full = depts.filter(x => !x.system).length >= deptLimit();
            return (
              <span className="am-btn-wrap">
                <button className="am-office-btn" onClick={() => setEditDept(null)} disabled={full}
                        aria-describedby={full ? 'am-dept-full' : undefined}
                        title={full ? `부서는 오케스트레이션부 말고 ${deptLimit()}개까지입니다` : '새 부서 만들기'}>
                  ＋ 부서
                </button>
                {full && <span id="am-dept-full" className="am-btn-why">부서 {deptLimit()}개 한도</span>}
              </span>
            );
          })()}
          <button className="am-deploy-btn"
                  onClick={() => {
                    const work = depts.filter(x => !x.system);
                    if (work.length === 0) { alert('에이전트를 둘 부서가 없습니다 — 「＋ 부서」 로 먼저 만드세요.'); return; }
                    const d = pickedDept && work.some(x => x.id === pickedDept) ? pickedDept : work[0].id;
                    setEditAgent({ agent_id: '', character_name: '', role: defaultRole(d), department: d,
                                   status: 'Idle', persona: '', base_prompt: '', preferred_model: '' });
                  }}>
            ＋ 에이전트
          </button>
          <button className="am-office-btn" onClick={() => setShowPick(true)}>
            에이전트 편집
          </button>
        </div>
      </section>

      {/* ══ 사무실 — 같은 것을 다르게 보는 방식 ══

          기본은 접힘이다. 보고 싶을 때만 펼친다. 캔버스에서 사람을 누르면
          그 부서가 선택되고 아래 카드로 끌어다 준다 — 모달을 띄우지
          않는다. 사무실은 보는 곳이고, 손대는 곳은 아래 카드다. */}
      <div className="am-split">
        <section className="am-office">
          <div className="ov-pixel-panel">
            <div className="ov-pixel-viewport">
              <div className="ov-dot-grid" />
              <div className="ov-canvas-inner">
                <Suspense fallback={<div className="am-office-loading">2D 사무실을 불러오는 중…</div>}>
                  <PixelOffice
                    agents={agents}
                    cycleStatus={cycleStatus}
                    recentMessages={recentFeed.map(e => ({ sender: e.sender, target: e.target, payload: e.payload }))}
                    onAgentClick={(agentId) => {
                      const a = agents.find(x => x.agent_id === agentId);
                      if (a?.department) pickDept(a.department, true);
                    }}
                  />
                </Suspense>
              </div>

              {/* 일하는 부서만 말풍선 */}
              <div className="ov-dept-overlay">
                {cardIds.map(deptId => {
                  const deptAgents = agents.filter(a => a.department === deptId);
                  if (!deptAgents.some(a => a.status !== 'Idle')) return null;
                  const color = deptColor(deptId);
                  const recentMsg = recentFeed.find(e => deptOfSender(e.sender) === deptId);
                  return (
                    <div key={deptId} className="ov-dept-bubble">
                      <div className="ov-dept-bubble-msg" style={{ borderColor: color }}>
                        <span style={{ fontSize: 12, fontFamily: 'JetBrains Mono, monospace', color }}>
                          {recentMsg ? cleanPayload(recentMsg.payload).slice(0, 40) : `${deptName(deptId)} 작업 중`}
                        </span>
                      </div>
                      <div className="ov-dept-bubble-tag"
                           style={{ background: deptTint(deptId, 0.12), borderColor: deptTint(deptId, 0.3), color }}>
                        {deptName(deptId)}
                      </div>
                    </div>
                  );
                })}
              </div>

              <div className="ov-status-overlay">
                <div className="ov-status-dot-row">
                  <div className={`ov-status-dot ${cycleStatus !== 'stopped' ? 'active' : ''}`} />
                  <span style={{ fontFamily: 'JetBrains Mono, monospace', fontSize: 12, color: cycleStatus !== 'stopped' ? C.primary : C.muted2, textTransform: 'uppercase', letterSpacing: '0.1em' }}>
                    {cycleStatus !== 'stopped' ? '일하는 중' : '모두 자리에서 대기'}
                  </span>
                </div>
                <div style={{ fontFamily: 'JetBrains Mono, monospace', fontSize: 12, color: C.muted2 }}>
                  {agents.length}명, 움직이는 사람 {activeCount}명, 최근 대화 {feed.length}건
                </div>
              </div>
            </div>

            {/* 전에는 여기 「오케스트레이터에게 지시…」 명령줄이 있었다. 보보에게 보내져
                프로젝트(검토·근거 대조·결재)를 거치지 않았다. 입구는 「＋ 새 프로젝트」
                하나로 모았다(12-10, ux-review I3 A안). */}
          </div>
        </section>

      {/* ══ 부서 카드 — 고르면 펼쳐지고, 아래 피드가 같이 걸린다 ══ */}
      <div className="am-grid am-grid-side" ref={deptGridRef}>
        {cardIds.map(deptId => {
          const info = depts.find(d => d.id === deptId);
          const meta = metaOf(info, deptId);
          const color = deptColor(deptId);
          const deptAgents = agents.filter(a => a.department === deptId);
          const busy = deptAgents.find(a => a.status !== 'Idle');
          const open = pickedDept === deptId;
          return (
            <div key={deptId} data-dept={deptId}
              className={`am-card ${busy ? 'am-card-active' : ''} ${open ? 'am-card-open' : ''}`}
              style={{ '--card-color': color, '--card-border': deptTint(deptId, 0.4) } as React.CSSProperties}>

              {/* 접힌 상태에서 보이는 전부. 이름 · 인원 · 지금 무엇을 하는가. */}
              <button className="am-card-head" onClick={() => pickDept(deptId)}
                      aria-expanded={open}>
                {/* 부서 첫 글자 대신 **팀원 얼굴을 겹쳐** 보인다 — 사무실에서 보던
                    그 사람들이다. 셋까지만, 나머지는 숫자로. */}
                <span className="am-card-faces" aria-hidden="true">
                  {deptAgents.slice(0, 3).map(a => (
                    <AgentFace key={a.agent_id} name={a.character_name} avatar={a.avatar} color={color} size={30} />
                  ))}
                  {deptAgents.length === 0 && (
                    <span className="am-card-ico" style={{ background: deptTint(deptId, 0.1), borderColor: deptTint(deptId, 0.4) }}>
                      {meta.icon}
                    </span>
                  )}
                </span>
                <span className="am-card-headtext">
                  <span className="am-card-name">{deptName(deptId)}</span>
                  <span className="am-card-line">
                    {deptAgents.length}명
                    {busy
                      ? <>, <span style={{ color }}>{busy.doing || '작업 중'}</span></>
                      : <>, 대기</>}
                  </span>
                </span>
                {busy && <span className="am-card-live" style={{ background: color }} />}
                <span className={`am-card-caret ${open ? 'on' : ''}`} aria-hidden="true">▾</span>
              </button>

              {/* 고른 다음에 나오는 것 */}
              {open && (
                <div className="am-card-detail">
                  {/* 새 부서의 역할 줄은 '하는 일' 첫 마디라 바로 아래 줄과 겹친다 — 옛 부서만 */}
                  {DEPT_META[deptId] && <div className="am-card-role" style={{ color }}>{meta.role}</div>}
                  <p className="am-card-desc">
                    {info?.work
                      ? <>하는 일: {info.work}</>
                      : info ? '하는 일이 비어 있습니다 — 적어 두면 프로젝트 계획 때 이 부서에 일이 갑니다.'
                             : '부서 목록에 없는 부서입니다.'}
                  </p>
                  {info && (
                    <div className="am-dept-tools">
                      <button className="am-filter-clear" onClick={() => setEditDept(info)}>이름·하는 일·비용 상한 고치기</button>
                      {!info.system && (
                        <button className="am-filter-clear am-dept-del"
                          onClick={async () => {
                            const n = deptAgents.length;
                            const who = deptAgents.map(a => a.character_name).join(', ');
                            if (!confirm(`${info.name}를 없앨까요?\n\n`
                              + (n ? `에이전트 ${n}명도 함께 삭제됩니다: ${who}\n\n` : '')
                              + '부서와 에이전트는 휴지통으로 옮겨집니다. 프로젝트 탭 맨 아래 휴지통에서 되살리면 함께 돌아옵니다.')) return;
                            const r = await deptApi.remove(info.id);
                            if (!r.ok) { alert(`없애지 못했습니다 — ${r.error}`); return; }
                            setPickedDept(null);
                            onAgentsChanged?.();
                          }}>부서 없애기</button>
                      )}
                    </div>
                  )}

                  <div className="am-team-label">팀원 {deptAgents.length}명 — 누르면 캐릭터·이름·페르소나 편집</div>
                  <div className="am-team-list">
                    {deptAgents.length === 0
                      ? <span className="am-chip-empty">에이전트 없음</span>
                      : deptAgents.map(a => (
                        <div key={a.agent_id} className="am-team-member-wrap">
                          <button className="am-team-member"
                            style={{
                              borderColor: a.status !== 'Idle' ? color : 'rgba(var(--fg-rgb),0.1)',
                              color: a.status !== 'Idle' ? color : C.muted,
                            }}
                            onClick={() => openPersona(a.agent_id)}
                            title={`${a.character_name} — 클릭하여 편집`}>
                            <AgentFace name={a.character_name} avatar={a.avatar} color={color} size={22} />
                            <span className="am-member-name">{a.character_name}</span>
                            <span className="am-member-role">{roleKo(a.role)}</span>
                            {a.status !== 'Idle' && <span className="am-chip-live" style={{ background: color }} />}
                          </button>
                          <button className="am-member-del"
                            title="에이전트 제거"
                            onClick={async e => {
                              e.stopPropagation();
                              if (!confirm(`${a.character_name} 님을 팀에서 뺄까요?\n\n`
                                + '휴지통으로 옮깁니다. 프로젝트 탭 맨 아래 휴지통에서 되살릴 수 있습니다.')) return;
                              // **응답을 본다.** 전에는 결과를 버리고 무조건 행을
                              // 숨겼다 — 500 이 와도 지워진 것처럼 보였다. 실패를
                              // 성공처럼 보이게 하는 것이 제일 나쁘다.
                              const row = e.currentTarget.closest('.am-team-member-wrap') as HTMLElement | null;
                              let ok = false;
                              try {
                                const r = await fetch(`/api/agents/${a.agent_id}`, { method: 'DELETE' });
                                ok = r.ok;
                                if (!ok) {
                                  const d = await r.json().catch(() => null);
                                  alert(`제거하지 못했습니다 (${r.status})`
                                        + (d?.error ? ` — ${d.error}` : ''));
                                }
                              } catch {
                                alert('제거하지 못했습니다 — 서버에 닿지 못했습니다');
                              }
                              if (!ok) return;
                              // 성공했을 때만 숨긴다. 머릿수 배지는 상위가 들고
                              // 있어 여기서 못 고치므로 새로고침해야 맞는다.
                              row?.style.setProperty('display', 'none');
                              onAgentsChanged?.();
                            }}><Icon name="close" size={14} /></button>
                        </div>
                      ))
                    }
                    {!info?.system && info && (
                      <button className="am-team-add"
                        onClick={() => setEditAgent({ agent_id: '', character_name: '', role: defaultRole(deptId), department: deptId,
                                                      status: 'Idle', persona: '', base_prompt: '', preferred_model: '' })}>
                        <Icon name="plus" size={14} /> 에이전트 추가
                      </button>
                    )}
                  </div>

                  {/* 이 부서에 맡기기(12-10, A안). 전에는 입력칸에 쓴 말이 보보에게
                      가서 프로젝트를 거치지 않았다. 이제 「＋ 새 프로젝트」 와 **같은 창**을
                      이 부서를 골라 둔 채 연다 — 계획의 산출물이 모두 이 부서로 간다. */}
                  {!info?.system && (
                    <>
                      <button className="am-give-btn" style={{ background: color }}
                              onClick={() => openDelegate({ dept: deptId })}>
                        <Icon name="send" size={14} /> 이 부서에 맡기기
                      </button>
                      <div className="am-card-hint">
                        프로젝트로 맡깁니다 — 계획이 서면 결재함에 착수 승인이 올라옵니다.
                      </div>
                    </>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
      </div>

      {/* ══ 주고받은 말 — 고른 부서만 ══ */}
      <section className="am-talk">
        <div className="am-talk-head">
          <div className="ov-panel-tabs" role="tablist">
            <button role="tab" aria-selected={panel === 'chat'}
                    className={`ov-panel-tab ${panel === 'chat' ? 'active' : ''}`}
                    onClick={() => setPanel('chat')}>
              에이전트 대화{shownDialogue.length > 0 && <span className="ov-panel-count">{shownDialogue.length}</span>}
            </button>
            <button role="tab" aria-selected={panel === 'feed'}
                    className={`ov-panel-tab ${panel === 'feed' ? 'active' : ''}`}
                    onClick={() => setPanel('feed')}>
              운영 피드
            </button>
          </div>
        </div>

        {/* 무엇을 걸러 보고 있는지 **화면에 적는다.** 걸러 놓은 것을 잊으면
            "대화가 없다" 로 읽힌다. */}
        {pickedDept && (
          <div className="am-filter-note">
            {deptName(pickedDept)} 것만 보고 있습니다
            <button className="am-filter-clear" onClick={() => setPickedDept(null)}>전체 보기</button>
          </div>
        )}

        {/* 조용하면 조용하다고 한 줄로 말한다(12-10, A안). 지난 대화는 프로젝트 상세에
            있다 — 여기에 다시 띄우면 지난 기록이 방금 일처럼 읽힌다. */}
        {panel === 'chat' && projs !== null && liveIds.size === 0 && (
          <div className="am-quiet">
            지금 조용합니다
            {lastProj && (
              <>
                {' · '}마지막 일:{' '}
                <button className="am-filter-clear" onClick={() => openProject(lastProj.id)}>
                  {lastProj.title} ({new Date(((lastProj.updated_at ?? lastProj.created_at) || 0) * 1000)
                    .toLocaleDateString('ko-KR', { month: 'numeric', day: 'numeric' })}) →
                </button>
              </>
            )}
          </div>
        )}

        {panel === 'chat' && liveIds.size > 0 && (
          <div className="am-talk-body ov-chat" ref={chatScrollRef}>
            <AgentChat entries={shownDialogue} showProject
              emptyText={pickedDept
                ? `${deptName(pickedDept)}가 주고받은 말이 아직 없습니다.`
                : '일이 막 시작됐습니다 — 에이전트끼리 주고받는 말이 곧 여기 쌓입니다(제출 · 검토 · 반려 · 인계).'} />
          </div>
        )}

        {panel === 'feed' && (
          <div className="am-talk-body am-log-body" ref={logRef}>
            {!pickedDept && sysFeed.length > 0 && (
              <div className="am-log-row am-log-sys">
                <span className="am-log-time">[{fmtTime(sysFeed[0].timestamp)}]</span>
                <span className="am-log-msg">
                  디스패처가 다시 뜸 — 최근 {sysFeed.length}번(마지막이 이 시각)
                </span>
              </div>
            )}
            {shownFeed.length === 0 && (
              <div className="am-log-empty">
                {pickedDept
                  ? `${deptName(pickedDept)} 활동 기록이 아직 없습니다.`
                  : sysFeed.length > 0
                    ? '최근 기록에는 디스패처 재시작뿐입니다 — 부서가 한 일이 없습니다.'
                    : '아직 움직인 사람이 없어요. 지시를 내리면 여기에 대화가 쌓입니다.'}
              </div>
            )}
            {shownFeed.slice(0, 40).map(e => {
              const dept = deptOfSender(e.sender);
              const color = deptColor(dept);
              const cleaned = cleanPayload(e.payload);
              if (isCritical(e)) {
                return (
                  <div key={e.event_id} className="ov-msg-critical">
                    <div className="ov-msg-critical-header">
                      <span style={{ color: C.danger, fontWeight: 700, fontSize: 12 }}>확인 필요</span>
                      <span style={{ color: C.muted3, fontSize: 12, fontFamily: 'JetBrains Mono, monospace' }}>[{fmtTime(e.timestamp)}]</span>
                    </div>
                    <div style={{ fontSize: 13, color: C.text2, lineHeight: 1.5 }}>
                      <span style={{ color, fontWeight: 700 }}>{senderLabel(e.sender)}</span>에서 이상 감지: {cleaned}
                    </div>
                  </div>
                );
              }
              return (
                <div key={e.event_id} className="am-log-row">
                  <span className="am-log-time">[{fmtTime(e.timestamp)}]</span>
                  <span className="am-log-text" style={{ color }}>{senderLabel(e.sender)}</span>
                  <span className="am-log-arrow">→</span>
                  <span className="am-log-msg">{cleaned}</span>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* ══ 이 PC 상태(옛 「클러스터 성능」 — PC 한 대에 클러스터라는 말이 맞지 않아 12-10 바꿈) — 평소엔 접어 둔다 ══

          숫자 다섯 줄이 늘 펼쳐져 있을 이유가 없다. 다만 **경고는
          접혀 있어도 나온다** — 디스크가 차면 일이 멈추니까. */}
      <section className="am-perf-sec">
        <button className="am-perf-toggle" onClick={() => setShowPerf(v => !v)}
                aria-expanded={showPerf}>
          <span>이 PC 상태</span>
          <span className="am-perf-peek">
            {stats
              ? `CPU ${Math.round(stats.cpu_percent)}%, 메모리 ${Math.round(stats.mem_percent)}%${tightDisk?.percent != null ? `, 디스크 ${Math.round(tightDisk.percent)}%` : ''}${stats.gpu?.temp_c != null ? `, GPU ${Math.round(stats.gpu.temp_c)}°C` : ''}`
              : '서버 연결 대기 중…'}
          </span>
          <span className={`am-card-caret ${showPerf ? 'on' : ''}`} aria-hidden="true">▾</span>
        </button>

        {/* GPU 가 주의 온도를 넘으면 접혀 있어도 보인다 — 과열은 화재 위험이다 */}
        {stats?.gpu?.temp_c != null && stats.gpu.thresholds && stats.gpu.temp_c >= stats.gpu.thresholds.warn && (
          <div className="am-disk-warn">
            <div className="am-disk-warn-row">
              GPU {Math.round(stats.gpu.temp_c)}°C — {stats.gpu.temp_c >= stats.gpu.thresholds.crit ? '위험' : '주의'} 온도입니다.
              {' '}{stats.gpu.thresholds.crit}°C 가 3분 넘으면 보보가 PC 종료 결재를 디스코드로 올립니다.
            </div>
          </div>
        )}

        {(diskNotes.length > 0 || (tightDisk && tightDisk.level === 'unknown')) && (
          <div className="am-disk-warn">
            {diskNotes.map((n, i) => (
              <div key={i} className="am-disk-warn-row">{n}</div>
            ))}
            {tightDisk && tightDisk.level === 'unknown' && (
              <div className="am-disk-warn-row">
                {tightDisk.mount} 조회 못 함 — 여유가 있다는 뜻이 아닙니다
              </div>
            )}
          </div>
        )}

        {showPerf && (
          <div className="am-perf-bars">
            {[
              { label: 'CPU 부하', value: stats?.cpu_percent ?? 0, color: C.primary, suffix: '%' },
              { label: '메모리', value: stats?.mem_percent ?? 0, color: C.primary,
                sub: stats ? `${stats.mem_used_gb}GB / ${stats.mem_total_gb}GB` : '' },
              // 가장 빠듯한 볼륨을 그린다. 전에는 D: 만 봤고, 그래서 C: 가
              // 92.4% 일 때 게이지는 48% 를 가리켰다 — 안심시키는 숫자였다.
              {
                label: tightDisk ? `디스크 ${tightDisk.mount.replace(/[\\/]+$/, '')}` : '디스크',
                value: tightDisk?.percent ?? stats?.disk_percent ?? 0,
                color: DISK_COLOR[tightDisk?.level ?? 'ok'] ?? C.orange,
                suffix: '%',
                sub: tightDisk?.free_gb != null ? `${tightDisk.free_gb}GB 남음` : '',
              },
              // 시스템 볼륨은 따로 칸을 준다. 게이지 하나에 섞으면 늘 92% 인
              // C: 가 작업 볼륨을 가려 버린다 — 바로 그게 처음의 버그였다.
              ...(sysDisk && sysDisk.percent != null ? [{
                label: `시스템 ${sysDisk.mount.replace(/[\\/]+$/, '')} (조각보 미사용)`,
                value: sysDisk.percent,
                color: DISK_COLOR[sysDisk.level] ?? C.muted,
                suffix: '%',
                sub: sysDisk.free_gb != null ? `${sysDisk.free_gb}GB 남음` : '',
              }] : []),
              ...(stats?.gpu && stats.gpu.temp_c != null ? (() => {
                const g = stats.gpu!;
                const th = g.thresholds ?? { warn: 84, crit: 88, emerg: 92 };
                const t = g.temp_c ?? 0;
                return [
                  { label: 'GPU 온도', value: Math.min(100, t), suffix: '°C',
                    color: t >= th.crit ? C.danger : t >= th.warn ? C.orange : C.primary,
                    sub: `1시간 최고 ${Math.round(g.temp_max_1h ?? t)}°C · 팬 ${Math.round(g.fan_pct ?? 0)}% · ${Math.round(g.power_w ?? 0)}/${Math.round(g.power_limit_w ?? 0)}W` },
                  { label: 'GPU 메모리(VRAM)',
                    value: g.vram_total_mb ? (100 * (g.vram_used_mb ?? 0)) / g.vram_total_mb : 0,
                    color: C.info, suffix: '%',
                    sub: `${((g.vram_used_mb ?? 0) / 1024).toFixed(1)}GB / ${((g.vram_total_mb ?? 0) / 1024).toFixed(1)}GB · 사용률 ${Math.round(g.util_pct ?? 0)}%` },
                ];
              })() : []),
              { label: '에이전트 가동률', value: agentGaugeValue, color: C.coral, suffix: '%' },
            ].map(bar => (
              <div key={bar.label}>
                <div className="am-bar-header">
                  <span className="am-bar-label">{bar.label}{bar.sub ? ` (${bar.sub})` : ''}</span>
                  <span className="am-bar-val" style={{ color: bar.color }}>{Math.round(bar.value)}{bar.suffix ?? '%'}</span>
                </div>
                <div className="am-bar-track">
                  <div className="am-bar-fill" style={{ width: `${bar.value}%`, background: bar.color }} />
                </div>
              </div>
            ))}
            <button className="am-optimize-btn"
              onClick={() => fetch('/api/system/stats').then(r => r.json()).then(d => setStats(d)).catch(() => {})}>
              새로고침
            </button>
          </div>
        )}
      </section>

      {editDept !== undefined && (
        <DeptEditModal dept={editDept}
          onClose={changed => { setEditDept(undefined); if (changed) onAgentsChanged?.(); }} />
      )}

      {showPick && (
        <AgentPickModal agents={agents} depts={depts}
          onEdit={id => { setShowPick(false); void openPersona(id); }}
          onClose={changed => { setShowPick(false); if (changed) onAgentsChanged?.(); }} />
      )}

      {/* 페르소나 편집 모달 */}
      {editAgent && (
        <PersonaEditModal
          agent={editAgent}
          onClose={updated => { setEditAgent(null); if (updated) onAgentsChanged?.(); }}
        />
      )}
    </div>
  );
}
