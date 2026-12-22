import { Fragment, useState, useEffect, useMemo, useRef, useCallback, lazy, Suspense } from 'react';
import SetupModal from './components/SetupModal';
import { me, say } from './userTitle';
import { pollInterval } from './poll';
import { Routes, Route, useNavigate, useLocation } from 'react-router-dom';
import OpsMap         from './components/OpsMap';
// 2D 사무실은 Phaser(minify 후 1.5MB)를 끌고 온다. 정적으로 물리면 메인 탭만
// 볼 사람도 전부 내려받는다. 탭을 열 때만 가져오도록 지연 로드한다.

import MemoryModal     from './components/MemoryModal';
import ModelModal, { choiceLabel } from './components/ModelModal';
import type { ModelChoice, MissingModel, KbLinkJob } from './api';
import KbLinkCards, { useLinkJob } from './components/KbLinkCards';
import ManageModal     from './components/ManageModal';
import TaskDrawer      from './components/TaskDrawer';
import ExperimentsBox from './components/ExperimentsBox';
import ToastContainer, { ToastItem } from './components/Toast';
import AgentManageTab  from './components/AgentManageTab';
import CeoOverrideModal from './components/CeoOverrideModal';
import NotificationBell, { Notification } from './components/NotificationBell';
const VirtualOffice = lazy(() => import('./pages/VirtualOffice'));
const ProjectsTab = lazy(() => import('./components/ProjectsTab'));
const NotesTab = lazy(() => import('./components/NotesTab'));
const SarangbangTab = lazy(() => import('./components/SarangbangTab'));
const TrashBox = lazy(() => import('./components/TrashBox'));
import { GROUP_OF, type PjGroup } from './components/projectGroups';
const loadKnowledgeTab = () => import('./components/KnowledgeTab');
const KnowledgeTab = lazy(loadKnowledgeTab);

/* 지식베이스 탭은 처음 누를 때 화면 코드와 1,100여 건 목록을 받느라 몇 초 비었다
 * (밖에서 테일스케일로 볼 때). 앱이 뜨고 한가해지면 둘 다 미리 받아 둔다 —
 * 누를 때는 이미 와 있다. 메인 화면을 그리는 데 방해되지 않게 4초 뒤, 한가할 때. */
if (typeof window !== 'undefined') {
  window.setTimeout(() => {
    const go = () => { void loadKnowledgeTab(); void api.knowledgeTree(); };
    const ric = (window as unknown as { requestIdleCallback?: (f: () => void) => void }).requestIdleCallback;
    if (ric) ric(go); else go();
  }, 4000);
}
/* 보보의 얼굴. 얼굴이 필요한 곳은 전부 이것을 쓴다 — 이모지를
   각자 박아 두면 한 인격이 창마다 다른 얼굴로 보인다. */
import AssistantFace from './components/AssistantFace';
/* 대화 기록 서랍. 열 때까지 필요 없으므로 lazy 다. */
const SessionsDrawer = lazy(() => import('./components/SessionsDrawer'));
/* 채팅 말풍선의 마크다운. 프로젝트 탭 산출물 보기와 **같은 렌더러**를 쓴다 —
   두 벌을 두면 같은 글이 화면마다 다르게 보인다. */
const Markdown = lazy(() => import('./components/GuideModal')
  .then(m => ({ default: m.Markdown })));
const ApprovalBox = lazy(() => import('./components/ApprovalBox'));
const LessonsBox = lazy(() => import('./components/LessonsBox'));
import { api, track, AgentSummary, deptLabels, type ApprovalRow,
         type ProjectRow } from './api';
import './styles/hermes.css';
import Icon from './components/Icon';
import { trashChanged } from './components/trashEvent';
import { openKbAdd, openKbDoc, KB_ADD_EVENT, KB_OPEN_EVENT } from './kbAdd';
import { DELEGATE_EVENT, openDelegate, type DelegateDetail } from './projectTemplates';
import { HELP_EVENT, type HelpTopic } from './help';
import HelpModal from './components/HelpModal';
import FirstTour from './components/FirstTour';
import { C } from './theme';
import BrandMark from './components/BrandMark';
import { getThemePref, setThemePref, type ThemePref } from './theme';
import { deptName, loadDepartments, useDepartments } from './departments';

const themePref: ThemePref = getThemePref();
const NEXT_THEME: Record<ThemePref, ThemePref> = { dark: 'light', light: 'system', system: 'dark' };
const THEME_LABEL: Record<ThemePref, string> = { dark: '어둡게', light: '밝게', system: '기기 설정 따라' };

/* ── types ── */
interface ChatMsg {
  id:     string;
  role:   'user' | 'assistant';
  sender: string;
  text:   string;
  /** 말한 시각(epoch ms). 보여 줄 글자는 그릴 때 만든다 — 글자로 저장하면
   *  날짜를 잃어서 어제 대화가 오늘 것처럼 보인다. */
  at?:    number;
  /** 12-03 이전에 저장된 기록의 시각 글자. 새로 쓰지 않는다. */
  ts?:    string;
  /** 답을 기다리는 중인 말풍선(12-10). 이 동안만 status 를 고쳐 쓴다. */
  pending?: boolean;
  /** 말풍선 아래 작은 줄 — "답 쓰는 중 · 12초" 같은 진행. 기록에는 남지 않는다. */
  status?: string;
  /** 말풍선 아래 버튼(12-10 런타임 1단계): 막힌 모델 [다시]·[다른 모델로], 오래 걸리는 Hermes [기본 보보로 답 받기]. */
  actions?: BoboAction[];
  /** 버튼이 다시 보낼 질문 */
  question?: string;
  /** 기본 보보가 받은 링크들 — [넣기] 가 위키에 넣는다(12-11) */
  links?: string[];
  /** [넣기] 로 시작한 링크 위키화 작업. 말풍선 아래에 진행·결과 카드로 보인다. */
  linkJob?: KbLinkJob;
}
type BoboAction = 'retry' | 'other_model' | 'lite_once' | 'kb_links';
const BOBO_ACTION_LABEL: Record<BoboAction, string> = {
  retry: '다시', other_model: '다른 모델로', lite_once: '기본 보보로 답 받기', kb_links: '넣기',
};

/** 말풍선 아래 링크 위키화 카드 — 끝날 때까지 상태를 읽는다. */
function ChatLinkJob({ job }: { job: KbLinkJob }) {
  const live = useLinkJob(job);
  return live ? <KbLinkCards job={live} onOpen={openKbDoc} compact /> : null;
}
/** 확장 보보(Hermes)가 이만큼 넘게 걸리면 [기본 보보로 답 받기] 를 보인다. */
const HERMES_SLOW_SEC = 30;

interface TaskItem {
  task_id: string;
  instruction: string;
  status: 'pending' | 'in_progress' | 'done' | 'failed';
  target_dept: string;
  updated_at: string;
  /** 서버가 같이 보낸다. updated_at 이 비었을 때의 대비책. */
  created_at?: string;
  /** 실패 시 사유, 완료 시 결과. 디스패처가 `[backend/model] 오류` 형태로 남긴다. */
  result?: string | null;
}

interface HealthStatus {
  server:         { ok: boolean };
  vllm:           { ok: boolean; error?: string };
  knowledge_base: { ok: boolean; path?: string; error?: string };
  workspace:      { ok: boolean };
}

const CHAT_HISTORY_KEY = 'myungtech_chat_history_v2';
/** 보내지 않은 입력. 새로고침에도 남는다 — 긴 지시를 쓰다가 F5 를 누르면
 *  그대로 사라지던 것을 막는다(탭 전환에는 원래도 살아남았다). */
const DRAFT_KEY = 'myungtech_draft_v1';

type TabId = 'main' | 'agents' | 'projects' | 'knowledge' | 'sarangbang';

/** 없어진 탭 이름 → 지금 그 일을 하는 탭.
 *
 *  「사무실」은 「에이전트」 안으로 들어갔다(2026-10-30). 주소는 살려
 *  둔다 — 북마크·브라우저 기록·예전 대화에 적어 둔 `#office` 가 조용히
 *  메인으로 떨어지면 "탭이 사라졌다" 가 아니라 "앱이 고장났다" 로
 *  읽힌다. */
const TAB_MOVED: Record<string, TabId> = { office: 'agents' };

/** 주소창의 `#projects` ↔ 탭.
 *
 *  전에는 URL 이 늘 `/` 라서 셋이 안 됐다 — 새로고침하면 메인으로
 *  튕기고(실측), 뒤로가기가 앱을 나가고, 탭을 가리키는 링크를 줄 수 없었다.
 *
 *  라우터를 들이지 않고 해시를 쓴다. `react-router-dom` 이 설치돼 있지만
 *  이 화면은 쓰지 않고, 경로 체계를 바꾸면 서버의 `_serve_ui` 폴백과
 *  터널 설정까지 같이 봐야 한다. 해시는 서버가 아예 보지 않는다. */
const TABS: readonly TabId[] = ['main', 'agents', 'projects', 'knowledge', 'sarangbang'];

function TAB_FROM_HASH(): TabId {
  // **첫 조각만 본다.** 지식베이스가 열어 둔 문서를
  // `#knowledge/concepts/ppo.md` 로 적으므로, 해시 전체를 탭 이름과
  // 비교하면 못 찾아서 메인으로 떨어진다 — 문서를 읽다 새로고침하면
  // 그대로 튕기는 것이 그 때문이었다.
  const h = window.location.hash.replace(/^#\/?/, '').split('/')[0] as TabId;
  if (TABS.includes(h)) return h;
  return TAB_MOVED[h] ?? 'main';
}

/** 사람이 아닌 알림의 이름("조각보에 맡겼습니다" 등).
 *
 *  상태 요약(브리핑)은 **대화가 아니라 현황판**이라 여기 넣지 않는다(12-03).
 *  새로고침마다 새로 쓰는 글을 대화 맨 앞에 두니 06:15 글 아래에 06:06 글이
 *  놓여 시간이 거꾸로 흘렀다(사장님 지적). 지금은 대화 위의 StatusCard 다. */
const NOTICE_SENDER = '안내';

/** 예전에 보보가 말한 것처럼 저장된 화면 안내문. 보보의 말이 아니므로 걷어낸다. */
const OLD_PLACEHOLDERS = [
  '이 대화에는 아직 기록이 없습니다.',
  '새 대화를 시작했습니다. 무엇을 도와드릴까요?',
  '이 대화를 지웠습니다. 말을 거시면 새 대화가 시작됩니다.',
];

function loadChatHistory(): ChatMsg[] {
  try {
    const raw = localStorage.getItem(CHAT_HISTORY_KEY);
    if (raw) {
      const rows = JSON.parse(raw) as ChatMsg[];
      // 저장된 기록의 id 를 다시 매긴다.
      //
      // 예전 id 는 `Date.now()` 라 같은 밀리초의 두 줄이 겹쳐 있다. 그대로
      // 복원하면 새로고침할 때마다 "Encountered two children with the same
      // key" 가 난다 — 실제로 `1792646077002` 가 계속 찍혔다. 코드를 고쳐도
      // **이미 저장된 기록**은 그대로이므로 불러오는 자리에서 손봐야 한다.
      // 옛 기록도 여기서 손본다: 브리핑과 화면 안내문은 대화가 아니므로 빼고,
      // 옛 이름(맹비서)은 새 이름으로 보여 준다.
      return rows.filter(m => !(m.role === 'assistant' && (
        m.id === 'briefing'
        || ((m.sender === '브리핑' || m.sender === '명테크 AI')
            && /^(좋은 |새벽입니다|저녁입니다|■ 브리핑|지금 상태를|백엔드에 닿지)/.test(m.text ?? ''))
        || OLD_PLACEHOLDERS.includes(m.text)
      ))).map((m, i) => ({
        ...m,
        id: `h-${i}`,
        sender: m.sender === '브리핑' || m.sender === '명테크 AI' ? NOTICE_SENDER
          : m.sender === '맹비서' ? '보보'
          : m.role === 'user' ? me() : m.sender,    // 저장된 이름(예전 '사장님') 대신 지금 호칭
      }));
    }
  } catch { /* ignore */ }
  return [];
}

function saveChatHistory(msgs: ChatMsg[]) {
  try { localStorage.setItem(CHAT_HISTORY_KEY, JSON.stringify(msgs.slice(-100))); } catch { /* ignore */ }
}

/* 브리핑은 서버가 실제 상태로 만든다(GET /api/briefing).
 *
 * 예전에는 여기에 고정 문구가 있었다. 항상 "오전 02:20" 이고, 항상 같은 세
 * 줄이고, "GitHub 리포지토리를 연결하면" 이라고 권하는데 이미 연결돼 있었다.
 * 첫 화면에서 처음 읽는 글이 거짓이면 그 아래 숫자도 믿을 수 없게 된다.
 *
 * 아래 문구는 서버에 닿지 못했을 때만 쓴다 — 그때는 아무 말도 하지 않는 편이
 * 낫다. 없는 사실을 지어내느니 연결이 안 됐다고 말한다. */
const BRIEFING_OFFLINE = `백엔드에 닿지 못해 지금 상태를 읽을 수 없습니다.
START.bat 이 떠 있는지 확인해 주세요.`;

async function fetchBriefing(): Promise<string> {
  try {
    const r = await fetch('/api/briefing');
    if (!r.ok) return BRIEFING_OFFLINE;
    const d = await r.json();
    return (d.text as string) || BRIEFING_OFFLINE;
  } catch {
    return BRIEFING_OFFLINE;
  }
}

/* 입력창 위 칩. **누르면 바로 보내는 완결된 질문**만 둔다 — 빈칸을
   채워야 하는 것(위키에서 찾기 등)은 `+` 메뉴가 입력칸에 틀을 깔아 준다.

   전에는 셋 다 부서로 직행했다("시장 트렌드 리포트 요청" 한 줄을 주제
   없이 학술연구부에). 보보를 거치지 않아 근거 조회도 없었고, 눌러 본
   뒤 입력창이 그 부서에 묶여 보보로 돌아갈 길이 없었다. */
const QUICK_CHIPS = [
  { label: '오늘 들어온 논문',
    prompt: '오늘 위키에 새로 들어온 논문을 분야별로 묶어서 정리해줘. 각 분야에서 눈여겨볼 1편씩.' },
  { label: '위키로 할 만한 것',
    prompt: '위키로 할 만한 것 제안해줘 — 빈 곳, 교차 연결, 글감.' },
  { label: '지금 할 일 정리',
    prompt: '지금 내가 처리해야 할 것(결재·멈춘 프로젝트 포함)과 우선순위를 정리해줘.' },
];

/* 처음 쓰는 사람의 칩(12-09). 기본 보보(Hermes 없음)이거나 위키가 비었을 때 위 칩 대신 보인다.
   위 칩 셋은 보보의 도구(위키 목록·결재함 조회)와 차 있는 위키를 가정해서, 새 사용자에게는
   아무 칩도 보이지 않았다. 여기 것은 도구 없이도 되는 것만 둔다. */
const STARTER_CHIPS = [
  { label: '조각보로 무엇을 할 수 있어?',
    prompt: '조각보로 무엇을 할 수 있는지, 처음 써 보는 사람이 해 볼 만한 일 세 가지를 짧게 알려줘.' },
  { label: '＋ 위키에 자료 넣기', action: 'kb-add' as const },
  { label: '프로젝트 맡겨 보기', action: 'projects' as const },
];

/* 기본 보보가 못 하는 부탁(웹 읽기·위키에 넣기)인지. 모델 답이 아니라 사용자 말로 가린다 —
   작은 모델은 "못 합니다" 를 매번 같은 말로 하지 않는다. */
const KB_INTENT = /위키에\s*(넣|저장|추가|올려)|https?:\/\/|링크|웹\s*페이지|사이트.*(읽|요약)|(읽어|요약해).*(주소|url)/i;

function nowStr() {
  return new Date().toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit' });
}

/** 말풍선 시각. 오늘이면 시각만, 아니면 날짜까지. */
function whenStr(m: ChatMsg): string {
  if (!m.at) return m.ts ?? '';
  const d = new Date(m.at);
  const t = d.toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit' });
  return d.toDateString() === new Date().toDateString()
    ? t : `${d.getMonth() + 1}월 ${d.getDate()}일 ${t}`;
}

/** 지금 상태. 대화와 섞지 않고 대화 **위에** 한 장만 둔다.
 *  대화가 없으면 펼치고, 대화 중에는 한 줄로 접는다. */
function StatusCard({ brief, open, onRefresh }: {
  brief: { text: string; at: number } | null; open: boolean; onRefresh: () => void;
}) {
  const [show, setShow] = useState(open);
  useEffect(() => { setShow(open); }, [open]);
  // 인사말은 첫 화면이 이미 한다.
  const body = (brief?.text ?? '지금 상태를 읽고 있습니다…').replace(/^(새벽입니다|좋은 아침입니다|좋은 오후입니다|저녁입니다),[^\n]*\n?\s*/, '');
  return (
    <section className="jb-status" aria-label="지금 상태">
      <div className="jb-status-head">
        <button className="jb-status-toggle" aria-expanded={show} onClick={() => setShow(v => !v)}>
          <Icon name="file" size={14} />
          <strong>지금 상태</strong>
          {brief && <span>{whenStr({ at: brief.at } as ChatMsg)} 기준</span>}
          <span className="jb-status-more">{show ? '접기' : '펼치기'}</span>
        </button>
        <button className="hs-msg-tool" onClick={onRefresh}>새로 읽기</button>
      </div>
      {show && (
        <div className="jb-status-body">
          <Suspense fallback={<div style={{ whiteSpace: 'pre-line' }}>{body}</div>}>
            <Markdown src={body} />
          </Suspense>
        </div>
      )}
    </section>
  );
}

/** '3분 전' · '엿새 전'. 못 읽는 값이면 빈 문자열 — 날짜 자리에
 *  'Invalid Date' 를 적느니 아무것도 안 적는 편이 낫다. */
function timeAgo(iso?: string): string {
  if (!iso) return '';
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return '';
  const s = Math.max(0, (Date.now() - ms) / 1000);
  if (s < 60) return '방금';
  if (s < 3600) return `${Math.floor(s / 60)}분 전`;
  if (s < 86400) return `${Math.floor(s / 3600)}시간 전`;
  return `${Math.floor(s / 86400)}일 전`;
}

/** 말풍선 본문. 조판 · 접기 · 복사를 맡는다.
 *
 *  전에는 `<div style={{whiteSpace:'pre-line'}}>{text}</div>` 한 줄이었다.
 *  그래서 셋이 한꺼번에 문제였다:
 *
 *    · 에이전트가 쓴 `### 제목`·`**굵게**`·`- 목록` 이 날글자로 보였다
 *      (실측: 렌더된 strong/ul/h3 가 0개)
 *    · 2,540자 답변이 2,022px 이라 채팅 영역(644px)의 3.1배를 덮었다
 *    · 4,000자 보고서를 옮기려면 손으로 드래그해야 했다
 *
 *  **사용자 말풍선은 조판하지 않는다.** 내가 친 `**강조**` 가 굵게 바뀌면,
 *  보낸 글과 보이는 글이 달라진다. */
const LONG_CHARS = 700;        // 이 아래는 접지 않는다 — 짧은 답까지 접으면 성가시다
const FOLD_PX = 420;           // 접었을 때 보여 주는 높이. 대략 12~14줄

function ChatBody({ text, role }: { text: string; role: ChatMsg['role'] }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const long = text.length > LONG_CHARS;

  const copy = async () => {
    try {
      // **원문(마크다운)을 복사한다.** 조판된 글자를 복사하면 붙여 넣는
      // 곳에서 제목·목록 구조가 사라진다.
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      setCopied(false);
    }
  };

  // 사용자가 친 글은 그대로. 대기 문구(… 로 시작)도 조판할 것이 없다.
  const plain = role === 'user' || text.startsWith('… ');

  return (
    <div className={`hs-msg-content ${long && !open ? 'folded' : ''}`}>
      <div className="hs-msg-text">
        {plain
          ? <div style={{ whiteSpace: 'pre-line' }}>{text}</div>
          : <Suspense fallback={<div style={{ whiteSpace: 'pre-line' }}>{text}</div>}>
              <Markdown src={text} />
            </Suspense>}
      </div>

      {long && !open && <div className="hs-msg-fade" />}

      <div className="hs-msg-tools">
        {long && (
          <button className="hs-msg-tool" onClick={() => setOpen(v => !v)}>
            {open ? '▴ 접기' : `▾ 전체 보기 (${text.length.toLocaleString()}자)`}
          </button>
        )}
        <button className="hs-msg-tool" onClick={() => void copy()}
                title="원문(마크다운)을 복사합니다">
          {copied ? '복사됨' : '⧉ 복사'}
        </button>
      </div>
    </div>
  );
}

/* ═══════════════════════════════════════════════════════════ */
function MainScreen() {
  // 부서 목록이 바뀌면(만들기·이름 고치기·없애기) 화면 전체를 다시 그린다 —
  // 이름표(deptLabels)·색 표를 제자리에서 고치므로 그것만으로는 다시 그려지지 않는다.
  useDepartments();
  const [agents,      setAgents]      = useState<AgentSummary[]>([]);
  const [messages,    setMessages]    = useState<ChatMsg[]>(loadChatHistory);
  const [brief, setBrief] = useState<{ text: string; at: number } | null>(null);
  // 새로고침에도 남는다. 보낼 때 지운다(send 안쪽).
  const [input, setInput] = useState(() => {
    try { return localStorage.getItem(DRAFT_KEY) ?? ''; } catch { return ''; }
  });
  useEffect(() => {
    try {
      if (input) localStorage.setItem(DRAFT_KEY, input);
      else localStorage.removeItem(DRAFT_KEY);
    } catch { /* 사생활 보호 모드에서는 저장이 막힌다 — 그래도 입력은 된다 */ }
  }, [input]);
  // 보보 세션. 메인 채팅이 여기로 간다 — 전에는 /api/workflow/run 으로
  // 부서 태스크를 큐에 넣었고, 그 경로는 근거·검토·방법 절을 우회했다.
  const [assistantSid, setAssistantSid] = useState<string>('');
  const [sessionsOpen, setSessionsOpen] = useState(false);
  const [assistantUp, setAssistantUp] = useState<boolean | null>(null);
  // Hermes 가 없으면 서버의 기본 보보가 답한다(도구 없음). 모델이 하나도 없으면 hint 가 온다.
  const [assistantLite, setAssistantLite] = useState<{ lite: boolean; hint: string }>({ lite: false, hint: '' });
  // 기본 대화 상대는 보보다. 부서는 "일을 시키는" 쪽이라 성격이 다르다.
  const [dept,        setDept]        = useState('assistant');
  const [running,     setRunning]     = useState(false);
  // 이름은 cycleStatus 그대로다 — 사무실·OpsMap·PixelOffice 등 여섯 곳이
  // 이 문자열을 받아 '살아 있나' 를 판정한다. 뜻만 바뀌었다: 사장님이
  // 버튼을 눌렀나 → **정말로 일이 돌고 있나**.
  const [cycleStatus, setCycleStatus] = useState<string>('stopped');
  const [activity, setActivity] = useState<{
    projects_running?: number; projects_waiting?: number;
    tasks_busy?: number; approvals_pending?: number;
    jobs?: { kind: string; id: string; name: string; started?: number }[];
  }>({});
  const [showSidebar, setShowSidebar] = useState(true);
  /* 폰 전용 이동 드로어. 앱 수준에 있으므로 **어느 탭에서나** 열린다. */
  const [navOpen, setNavOpen] = useState(false);
  const [taskSummary, setTaskSummary] = useState({ pending: 0, in_progress: 0, done: 0, failed: 0 });
  /* 태스크는 목록 하나만 받아 와서 화면 두 곳이 같은 답을 하게 한다.
   * 예전에는 사이드바가 /tasks/summary(전체), CEO 룸이 /tasks/list(상위 20건)
   * 을 따로 세서 서로 다른 숫자를 보여 줬고, 어느 쪽이 맞는지 알 수 없었다. */
  const refreshTasks = useCallback(() => {
    fetch('/api/tasks/list?limit=200').then(r => r.json()).then(d => {
      const rows: TaskItem[] = d.tasks ?? [];
      setTaskList(rows);
      setTaskSummary({
        pending:     rows.filter(t => t.status === 'pending').length,
        in_progress: rows.filter(t => t.status === 'in_progress').length,
        done:        rows.filter(t => t.status === 'done').length,
        failed:      rows.filter(t => t.status === 'failed').length,
      });
    }).catch(() => {});
  }, []);
  const [backendOk,   setBackendOk]   = useState(false);
  const [healthDetail, setHealthDetail] = useState<HealthStatus | null>(null);
  /** 상태를 한 번이라도 물어봤는가. 그 전에는 '점검 필요' 가 아니라 '확인 중' 이다 —
   *  켤 때마다 멀쩡한 서버를 두고 연결할 수 없다고 적었다(12-22). */
  const [healthKnown, setHealthKnown] = useState(false);
  const healthWhy = !healthKnown ? '확인 중' : healthDetail ? '' : '서버가 응답하지 않아 확인하지 못했습니다';
  const [taskList,     setTaskList]   = useState<TaskItem[]>([]);
  const [drawerTaskId, setDrawerTaskId] = useState<string | null>(null);
  const [notifDetail, setNotifDetail] = useState<{ title: string; text: string } | null>(null);
  useEffect(() => { if (drawerTaskId) track('task_open', drawerTaskId); }, [drawerTaskId]);
  /* 태스크 현황에서 고른 상태. null 이면 전부.

     전에는 숫자를 누르면 그 상태의 **첫 태스크 하나**를 열었다. 둘이
     잘못이었다 — 0건이면 find 가 undefined 라 아무 일도 안 일어났고
     (지금 대기 0 · 처리중 0 이라 넷 중 둘이 죽은 버튼이었다), 10건일 때
     그중 하나를 임의로 여는 것도 "10건" 을 누른 사람이 기대하는 동작이
     아니다. 바로 아래 미니 리스트의 필터로 쓴다. */
  const [taskFilter, setTaskFilter] = useState<string | null>(null);
  // 태스크 여러 개를 골라 한 번에 휴지통으로(11-26 사장님 요청). null 이면 고르기 모드가 아니다.
  const [taskPick, setTaskPick] = useState<Set<string> | null>(null);
  const [taskPickBusy, setTaskPickBusy] = useState(false);
  const [toasts,       setToasts]     = useState<ToastItem[]>([]);
  const [notifications, setNotifications] = useState<Notification[]>([]);
  /* 알림의 읽음·삭제는 서버에 남긴다.
   *
   * 알림 자체는 이벤트에서 매번 다시 만들어진다. 읽음·삭제가 React 상태에만
   * 있으면 새로고침할 때마다 되살아난다 — 실제로 "모두 읽음·모두 삭제" 를
   * 눌러도 새로고침하면 그대로 돌아왔다.
   *
   * localStorage 에 두면 폰과 PC 가 각자 다른 상태를 갖는다. 밖에서 폰으로
   * 읽은 알림이 PC 에서 다시 안 읽음으로 뜨면 같은 문제가 된다. */
  const notifSeenRef = useRef<{ read: string[]; dismissed: string[] }>({ read: [], dismissed: [] });
  const [notifSeen, setNotifSeen] = useState<{ read: Set<string>; dismissed: Set<string> }>(
    { read: new Set(), dismissed: new Set() });

  const saveNotifSeen = useCallback((next: { read: string[]; dismissed: string[] }) => {
    // 무한정 쌓이지 않게 최근 것만 남긴다. 오래된 알림은 어차피 목록에서
    // 밀려나므로 그 id 를 계속 들고 있을 이유가 없다.
    const trim = (a: string[]) => a.slice(-300);
    const body = { read: trim(next.read), dismissed: trim(next.dismissed) };
    notifSeenRef.current = body;
    setNotifSeen({ read: new Set(body.read), dismissed: new Set(body.dismissed) });
    void api.storeUpdate('notif_state', 'state', body).then(r => {
      // 행이 아직 없으면 만든다. 서버에 없는 걸 PUT 하면 404 가 온다.
      if (!r?.ok) void api.storeAdd('notif_state', { id: 'state', ...body });
    });
  }, []);

  useEffect(() => {
    void api.storeList<{ id: string; read?: string[]; dismissed?: string[] }>('notif_state')
      .then(r => {
        const row = (r?.items ?? []).find(x => x.id === 'state');
        const body = { read: row?.read ?? [], dismissed: row?.dismissed ?? [] };
        notifSeenRef.current = body;
        setNotifSeen({ read: new Set(body.read), dismissed: new Set(body.dismissed) });
      });
  }, []);
  const [showNotifications, setShowNotifications] = useState(false);
  const [recentNotif,  setRecentNotif] = useState<Notification | null>(null);
  const notifRef = useRef<HTMLDivElement>(null);
  const recentNotifTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const [showMemory,  setShowMemory]  = useState(false);
  const [showModel,   setShowModel]   = useState(false);
  const [showSetup,   setShowSetup]   = useState(false);   // 처음 설정(U14)
  const [helpTopic,   setHelpTopic]   = useState<HelpTopic | null>(null);   // 도움말(S8)
  const [showTour,    setShowTour]    = useState(false);   // 첫 실행 말풍선(S9)
  // 처음 연 PC 면 처음 설정을 띄운다. 끝냄(setup_done)은 runtime_config.json 에 남는다.
  useEffect(() => {
    void fetch('/api/setup').then(r => r.ok ? r.json() : null)
      .then((d: { done?: boolean; tour_done?: boolean } | null) => {
        if (d && !d.done) setShowSetup(true);
        else if (d && !d.tour_done) setShowTour(true);   // 처음 설정을 마친 뒤 한 번
      })
      .catch(() => { /* 서버가 아직이면 다음에 */ });
  }, []);
  /* 맡기기 한 건에만 쓸 모델. null 이면 부서·전체 설정을 따른다. */
  const [pickModel,   setPickModel]   = useState(false);
  // 보보 대화 모델: 채팅창에서 바로 보고 바꾼다(모델 설정의 '보보 대화' 칸과 같은 값). 12-07
  const [boboPick,    setBoboPick]    = useState(false);
  const [boboLabel,   setBoboLabel]   = useState('');
  // 저장된 보보·기본 모델이 공급자 목록에서 사라졌으면(12-10) 채팅 첫 줄에 알린다. 호출은 서버가 자동으로 돌린다.
  const [boboMissing, setBoboMissing] = useState<MissingModel[]>([]);
  const loadBobo = useCallback(async () => {
    const d = await api.getProviders();
    if (d?.providers) setBoboLabel(d.bobo ? choiceLabel(d.bobo, d.providers) : '자동');
    if (d) setBoboMissing(d.missing ?? []);
  }, []);
  useEffect(() => { void loadBobo(); }, [loadBobo]);
  const [jobModel,    setJobModel]    = useState<{ c: ModelChoice; label: string } | null>(null);
  const [showManage,  setShowManage]  = useState(false);
  const [activeTab,   setActiveTab]   = useState<TabId>(TAB_FROM_HASH);
  useEffect(() => { track('tab', activeTab); }, [activeTab]);
  // CEO 룸 KPI 용. 결재·프로젝트는 태스크 큐와 다른 컬렉션이라, 이걸 세지
  // 않으면 프로젝트가 셋 돌아가는 중에도 대시보드가 전부 0 으로 보인다.
  const [ceoApprovals, setCeoApprovals] = useState<ApprovalRow[]>([]);

  /* 브라우저 탭 제목에 결재 대기 건수를 띄운다.
   *
   * 제목이 "조각보 스튜디오 v1.3" 로 **고정**이었다. 결재 2건이
   * 사장님을 기다리고 있어도 탭에서는 보이지 않는다 — 다른 창을 보고
   * 있으면 알 길이 없다. 버전 번호는 탭에서 할 일이 없으므로 뺐다
   * (index.html 의 제목도 같이 줄였다).
   *
   * 지금 어느 탭을 보고 있는지도 붙인다. 조각보를 두 창 띄워 두면
   * 제목이 같아서 구분이 안 됐다. */
  /* 탭 ↔ 주소창을 맞춘다.
   *
   *  `replaceState` 가 아니라 `hash` 대입을 쓴다 — 히스토리에 쌓여야
   *  **뒤로가기가 이전 탭으로** 간다. 그게 이 수정의 절반이다.
   *  첫 렌더에서는 건드리지 않는다(주소에 이미 그 탭이 들어 있다). */
  const hashSynced = useRef(false);
  useEffect(() => {
    if (!hashSynced.current) { hashSynced.current = true; return; }
    if (TAB_FROM_HASH() !== activeTab) window.location.hash = activeTab;
  }, [activeTab]);

  /* 뒤로/앞으로 버튼. 주소가 바뀌면 탭도 따라간다. */
  useEffect(() => {
    const onHash = () => setActiveTab(TAB_FROM_HASH());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  /* 사장님 손이 필요한 것의 내역.
   *
   *  **결재만이 아니다.** 멈춘 프로젝트도 사장님이 보셔야 다시 간다.
   *  그래서 `사장님 차례` 는 둘의 합이다 — 옆의 "결재 대기 3" 과 숫자가
   *  다른 이유가 그것이고, 전에는 화면이 그 이유를 어디에도 적지 않았다.
   *
   *  한 군데서 세어 버튼·툴팁·브라우저 탭이 **같은 값**을 쓰게 한다.
   *  전에는 브라우저 탭이 결재만 세어 "(3)" 인데 버튼은 "4" 였다. */
  const waitAppr = activity.approvals_pending ?? 0;
  const waitProj = activity.projects_waiting ?? 0;
  const waitTotal = waitAppr + waitProj;
  const waitParts = [
    waitAppr ? `결재 ${waitAppr}` : '',
    waitProj ? `멈춘 프로젝트 ${waitProj}` : '',
  ].filter(Boolean);

  useEffect(() => {
    const where = ({ main: '메인', agents: '에이전트',
                     projects: '프로젝트', knowledge: '지식베이스', sarangbang: '사랑방' } as const)[activeTab];
    document.title = `${waitTotal > 0 ? `(${waitTotal}) ` : ''}조각보 · ${where}`;
  }, [waitTotal, activeTab]);
  const [ceoProjectList, setCeoProjectList] = useState<ProjectRow[]>([]);
  const [projectsKnown, setProjectsKnown] = useState(false);   // 읽기 전에 '없습니다' 라고 적지 않으려고
  /* 카드를 눌렀을 때 '그것' 이 열리게 하는 표식. 예전에는 결재 카드는 아무
   * 반응이 없었고, 프로젝트 카드는 셋 다 똑같이 프로젝트 탭만 열어서 어느
   * 카드를 눌러도 같은 화면이 나왔다. */
  const [focusApproval, setFocusApproval] = useState<string | null>(null);
  // 프로젝트 목록 필터. KPI 숫자를 누르면 여기가 바뀐다.
  const [pjGroup, setPjGroup] = useState<PjGroup>('all');
  const [focusProject, setFocusProject] = useState<string | null>(null);
  /* 옆판의 부서 태스크 펼침. 접혀 있어도 처리중·실패 수는 제목 줄에 보인다 */
  const [showTasks, setShowTasks] = useState(false);
  const [approvalOpen, setApprovalOpen] = useState(true);   // 결재함은 펼친 채 시작
  // 배운 것은 접은 채 시작한다 — 지금 막고 있는 일이 아니라 배경이다.
  const [lessonsOpen, setLessonsOpen] = useState(false);
  const [overrideTask, setOverrideTask] = useState<TaskItem | null>(null);
  const [showGridMenu, setShowGridMenu] = useState(false);

  /* Escape 로 닫는다.
   *
   * 모달 여섯 개(관리·지식 네트워크·LLM 모델·팀·CEO 개입·가이드)와 태스크
   * 상세·알림·메뉴 **어느 것도** Escape 를 받지 않았다. 노트 에디터만
   * 처리하고 있었다(NotesTab). 열고 나면 ✕ 를 찾아 누르는 수밖에 없었는데,
   * 모달이 화면을 덮는 동안 ✕ 는 구석에 있고 크기도 작다.
   *
   * 각 모달을 고치는 대신 여기 한 곳에서 받는다 — 모달 상태가 전부 이
   * 컴포넌트에 있으므로, 여섯 파일을 건드릴 이유가 없다.
   *
   * **덮인 순서의 역순으로 하나씩** 닫는다. 한 번에 다 닫으면, 관리 탭에서
   * 가이드를 열어 둔 사람이 Escape 한 번에 둘 다 잃는다. */
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      // 글을 쓰는 중이면 그쪽이 먼저다(노트 에디터가 자기 Escape 를 쓴다).
      const el = document.activeElement as HTMLElement | null;
      if (el && /^(INPUT|TEXTAREA)$/.test(el.tagName)) return;

      if (showGridMenu)           { setShowGridMenu(false); return; }
      if (notifDetail)            { setNotifDetail(null); return; }   // 알림 전문 창(맨 위에 뜬다)
      if (showNotifications)      { setShowNotifications(false); return; }
      if (drawerTaskId)           { setDrawerTaskId(null); return; }
      if (overrideTask)           { setOverrideTask(null); return; }
      if (pickModel)              { setPickModel(false); return; }
      if (showModel)              { setShowModel(false); return; }
      if (helpTopic)              { setHelpTopic(null); return; }
      if (showSetup)              { setShowSetup(false); return; }
      if (showMemory)             { setShowMemory(false); return; }

      if (showManage)             { setShowManage(false); return; }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [showGridMenu, notifDetail, showNotifications, drawerTaskId, overrideTask,
      showModel, showSetup, helpTopic, pickModel, showMemory, showManage]);
  const gridMenuRef = useRef<HTMLDivElement>(null);
  /* 공통 두뇌. 예전에는 여기 하드코딩된 값이 전부라 새로고침하면 사라졌고
   * 추론에는 아무 영향도 없었다. 이제 서버(runtime_config.json)에서 읽고,
   * 바꾸면 서버에 저장한다 — 디스패처가 같은 파일을 본다. */
  const [globalModel, setGlobalModelState] = useState('');
  useEffect(() => {
    api.getGlobalModel().then(d => { if (d?.global_model) setGlobalModelState(d.global_model); });
  }, []);

  /* 현황판은 1분마다 새로 읽는다. 「기준」 시각이 화면 위 시계와 벌어지지 않게. */
  const refreshBrief = useCallback(async () => {
    const text = await fetchBriefing();
    setBrief({ text, at: Date.now() });
  }, []);
  useEffect(() => {
    void refreshBrief();
    const t = pollInterval(() => { void refreshBrief(); }, 60000);
    const onShow = () => { if (!document.hidden) void refreshBrief(); };
    document.addEventListener('visibilitychange', onShow);
    return () => { clearInterval(t); document.removeEventListener('visibilitychange', onShow); };
  }, [refreshBrief]);
  const setGlobalModel = useCallback(async (model: string) => {
    const prev = globalModel;
    setGlobalModelState(model);           // 낙관적 반영
    const r = await api.setGlobalModel(model);
    if (!r?.ok) {
      setGlobalModelState(prev);
      pushNotif('error', `공통 두뇌 변경 실패${r?.error ? ` — ${r.error}` : ''}`);
      return;
    }
    pushNotif('info', `공통 두뇌를 ${model} 로 바꿨습니다`);
  }, [globalModel]);
  const [time,        setTime]        = useState(nowStr());
  const [sidebarW,    setSidebarW]    = useState(220);   // 사이드바 너비 (px)
  const [isMobile,    setIsMobile]    = useState(() => window.innerWidth < 768);
  const navigate = useNavigate();
  const chatEndRef = useRef<HTMLDivElement>(null);
  // 스크롤 컨테이너. 끝 표시(높이 0)의 위치에 기대지 않고 직접 내린다 —
  // scrollIntoView({block:'nearest'}) 는 "이미 가깝다" 고 보고 긴 답에서
  // 안 움직였다.
  const chatBoxRef = useRef<HTMLDivElement>(null);
  // 사장님이 위로 올려 읽는 중이면 끌어내리지 않는다. 긴 답을 읽는 도중에
  // 화면이 튀면 그게 더 나쁘다.
  const chatAtBottom = useRef(true);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  // `+` 메뉴. 부서 선택기가 입력줄을 늘 차지하던 것을 여기로 옮겼다.
  const [plusOpen, setPlusOpen] = useState(false);

  /** 쓰는 만큼 늘리고, 상한을 넘으면 안에서 스크롤한다.
   *
   *  `height='auto'` 로 **먼저 되돌려야** 한다 — 그러지 않으면 scrollHeight 가
   *  현재 높이에 갇혀 줄어들지 않는다(지웠는데 커진 채로 남는다).
   *
   *  상한 전에는 overflow 를 숨긴다. 켜 두면 한 줄짜리에도 가느다란 바가
   *  깜빡인다. */
  const growTextarea = useCallback(() => {
    const el = textareaRef.current;
    if (!el) return;
    const MAX = 200;                 // 약 8줄. 그 이상은 읽기도 쓰기도 불편하다
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, MAX)}px`;
    el.style.overflowY = el.scrollHeight > MAX ? 'auto' : 'hidden';
  }, []);

  useEffect(() => { growTextarea(); }, [input, growTextarea]);
  const sidebarResizeRef = useRef<{ dragging: boolean; startX: number; startW: number }>({ dragging: false, startX: 0, startW: 220 });

  // 뷰포트 변화 감지 — matchMedia로 신뢰성 보장
  useEffect(() => {
    const mq = window.matchMedia('(max-width: 767px)');
    const onChange = (e: MediaQueryListEvent | MediaQueryList) => {
      setIsMobile(e.matches);
      if (e.matches) setShowSidebar(false);
    };
    onChange(mq); // 초기 상태 적용
    mq.addEventListener('change', onChange as (e: MediaQueryListEvent) => void);
    return () => mq.removeEventListener('change', onChange as (e: MediaQueryListEvent) => void);
  }, []);

  // 사이드바 드래그 리사이즈
  useEffect(() => {
    const onMove = (e: MouseEvent) => {
      const r = sidebarResizeRef.current;
      if (!r.dragging) return;
      const delta = e.clientX - r.startX;
      const next  = Math.min(360, Math.max(140, r.startW + delta));
      setSidebarW(next);
    };
    const onUp = () => { sidebarResizeRef.current.dragging = false; document.body.style.cursor = ''; document.body.style.userSelect = ''; };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup',   onUp);
    return () => { window.removeEventListener('mousemove', onMove); window.removeEventListener('mouseup', onUp); };
  }, []);

  const onResizeHandleDown = useCallback((e: React.MouseEvent) => {
    e.preventDefault();
    sidebarResizeRef.current = { dragging: true, startX: e.clientX, startW: sidebarW };
    document.body.style.cursor     = 'col-resize';
    document.body.style.userSelect = 'none';
  }, [sidebarW]);

  useEffect(() => {
    const fetchAgents = () => {
      void loadDepartments();
      return api.listAgents().then(d => setAgents(d?.agents ?? [])).catch(() => {});
    };
    const fetchHealth = () =>
      fetch('/api/health').then(r => r.json()).then(d => {
        setBackendOk(d.server?.ok ?? false);
        setHealthDetail(d as HealthStatus);
        // KB 오류 알림 (최초 1회)
        if (d.knowledge_base && !d.knowledge_base.ok && d.knowledge_base.error) {
          setNotifications(prev => {
            if (prev.some(n => n.id === 'kb-err')) return prev;
            const n: Notification = { id: 'kb-err', type: 'warning', message: `지식 네트워크: ${d.knowledge_base.error.slice(0, 60)}`, time: new Date(), read: false };
            setRecentNotif(n);
            if (recentNotifTimerRef.current) clearTimeout(recentNotifTimerRef.current);
            recentNotifTimerRef.current = setTimeout(() => setRecentNotif(null), 5000);
            return [n, ...prev];
          });
        }
      }).catch(() => { setBackendOk(false); setHealthDetail(null); }).finally(() => setHealthKnown(true));
    fetchAgents(); fetchHealth(); refreshTasks();
    const t  = pollInterval(() => setTime(nowStr()), 30000);
    const ag = pollInterval(fetchAgents, 15000);
    const hc = pollInterval(fetchHealth, 10000);
    const ts = pollInterval(refreshTasks, 8000);
    const cs = pollInterval(() => {
      fetch('/api/cycle/status')
        .then(r => r.json())
        .then(d => { setCycleStatus(d.status); setActivity(d); })
        .catch(() => {});
    }, 5000);
    return () => { clearInterval(t); clearInterval(ag); clearInterval(hc); clearInterval(ts); clearInterval(cs); };
  }, [refreshTasks]);

  // 채팅 히스토리 localStorage 저장
  useEffect(() => { saveChatHistory(messages); }, [messages]);

  // 그리드 메뉴 외부 클릭 닫기
  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (gridMenuRef.current && !gridMenuRef.current.contains(e.target as Node)) {
        setShowGridMenu(false);
      }
    };
    if (showGridMenu) document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, [showGridMenu]);

  // 이벤트 폴링 → 알림 변환
  useEffect(() => {
    const seenIds = new Set<string>();

    // 첫 폴링은 **밀린 것 채우기**다. `/api/events` 는 지난 50건을 돌려주고,
    // seenIds 는 화면을 열 때마다 비어 있으므로 그 50건이 전부 '새 것' 으로
    // 보인다. 목록에는 넣되 눈앞에 띄우지는 않는다 — 엿새 전 일이 오늘
    // 토스트로 튀면 사장님은 방금 무슨 일이 난 줄 아신다.
    let firstPass = true;

    /** 토스트는 **진짜 새 소식일 때만.** 벨 목록은 이미 지운 것을 거르는데
     *  토스트는 그 보호 밖에 있었다. */
    const toast = (n: Notification, catchUp: boolean) => {
      if (catchUp) return;
      if (notifSeenRef.current.read.includes(n.id)) return;
      if (notifSeenRef.current.dismissed.includes(n.id)) return;
      setRecentNotif(n);
      if (recentNotifTimerRef.current) clearTimeout(recentNotifTimerRef.current);
      recentNotifTimerRef.current = setTimeout(() => setRecentNotif(null), 5000);
    };

    /* 알림을 누르면 그 일이 있는 자리로 간다(11-26). 전에는 모두 프로젝트 탭으로만 갔다.
       서버가 이벤트에 ref 꼬리표를 붙인다: task_id → 태스크 상세 / approval_id → 결재함 /
       experiment_run·codetask_run·오류 → 알림 전문 창. 프로젝트 id 가 보이면 그 카드를 연다. */
    const routeFor = (e: { sender: string; payload: string; ref?: Record<string, string> }) => {
      const go = routeInner(e);
      const ref = e.ref ?? {};
      const kind = ref.approval_id ? 'approval' : ref.task_id ? 'task' : ref.experiment_run ? 'experiment'
        : ref.codetask_run ? 'codetask' : 'detail';
      return () => { track('notif_open', kind, { sender: e.sender }); go(); };
    };
    const routeInner = (e: { sender: string; payload: string; ref?: Record<string, string> }) => {
      const ref = e.ref ?? {};
      const prj = /prj-[0-9a-f]{6,}/.exec(e.payload ?? '')?.[0];
      if (ref.approval_id) return () => {
        setActiveTab('projects');
        setTimeout(() => document.querySelector('.ceo-approval')
          ?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 120);
      };
      if (ref.task_id) return () => setDrawerTaskId(ref.task_id);
      if (prj) return () => {
        setActiveTab('projects');
        setTimeout(() => window.dispatchEvent(new CustomEvent('mt:open-project', { detail: prj })), 120);
      };
      const title = ref.experiment_run ? `실험 ${ref.experiment_run}`
        : ref.codetask_run ? `코드 작업 ${ref.codetask_run}` : `${deptName(e.sender)} 알림`;
      return () => setNotifDetail({ title, text: e.payload ?? '' });
    };
    /** 알림 한 줄에 실을 첫 줄. "개발부 보고" 만으로는 무슨 보고인지 모른다(12-09). */
    const headLine = (p: string) => (p.replace(/^\[task-[^\]]+\]\s*/, '').replace(/[#*`]/g, '')
      .split(/\r?\n/).map(l => l.trim()).find(l => l.length > 2) ?? '').slice(0, 60);
    const poll = () => fetch('/api/events').then(r => r.json()).then((d: { events?: Array<{ event_id: string; sender: string; target: string; payload: string; timestamp?: string; ref?: Record<string, string> }> }) => {
      const events = d.events ?? [];
      const newEvents = events.filter(e => e.event_id && !seenIds.has(e.event_id));
      newEvents.forEach(e => seenIds.add(e.event_id));
      const catchUp = firstPass;
      firstPass = false;
      if (newEvents.length === 0) return;
      // 중요 이벤트만 알림으로 변환
      newEvents.forEach(e => {
        const p = e.payload ?? '';
        // 첫 줄(머리)로 판정한다 — 본문까지 보면 실험 결과표의 "error_rate"·"실패" 칸 때문에
        // 정상 완료가 오류 알림으로 떴다(11-26).
        const head = p.split(/\r?\n/)[0];
        const okHead = /^(실험|코드 작업) (완료|시작)|^완료 \(/.test(head);
        const isError = !okHead && /error|fail|오류|실패/i.test(head);
        const isDone = okHead || p.includes('cycle_complete') || head.includes('완료') || (p.startsWith('{') && (() => { try { return JSON.parse(p).type === 'cycle_complete'; } catch { return false; } })());
        const isWarn = /이상|감지|대기/.test(head);
        if (isError) {
          const msg = p.replace(/#{1,4}\s+/g, '').replace(/\*\*/g, '').replace(/\n/g, ' ').slice(0, 80);
          const n: Notification = { id: `notif-${e.event_id}`, type: 'error', message: `[${e.sender}] ${msg}`, time: new Date(e.timestamp ?? Date.now()), read: false, link: routeFor(e) };
          setNotifications(prev => {
            if (notifSeenRef.current.dismissed.includes(n.id)) return prev;   // 지운 것은 다시 만들지 않는다
            if (prev.some(x => x.id === n.id)) return prev;
            const row = notifSeenRef.current.read.includes(n.id) ? { ...n, read: true } : n;
            return [row, ...prev].slice(0, 50);
          });
          toast(n, catchUp);
        } else if (isDone) {
          const n: Notification = { id: `notif-${e.event_id}`, type: 'success', message: `${deptName(e.sender)} 보고 — ${headLine(p)}`, time: new Date(e.timestamp ?? Date.now()), read: false, link: routeFor(e) };
          setNotifications(prev => {
            if (notifSeenRef.current.dismissed.includes(n.id)) return prev;   // 지운 것은 다시 만들지 않는다
            if (prev.some(x => x.id === n.id)) return prev;
            const row = notifSeenRef.current.read.includes(n.id) ? { ...n, read: true } : n;
            return [row, ...prev].slice(0, 50);
          });
          toast(n, catchUp);
        } else if (isWarn) {
          const n: Notification = { id: `notif-${e.event_id}`, type: 'warning', message: `[${e.sender}] ${p.slice(0, 70)}`, time: new Date(e.timestamp ?? Date.now()), read: false, link: routeFor(e) };
          setNotifications(prev => {
            if (notifSeenRef.current.dismissed.includes(n.id)) return prev;   // 지운 것은 다시 만들지 않는다
            if (prev.some(x => x.id === n.id)) return prev;
            const row = notifSeenRef.current.read.includes(n.id) ? { ...n, read: true } : n;
            return [row, ...prev].slice(0, 50);
          });
          toast(n, catchUp);
        }
      });
    }).catch(() => {});
    poll();
    const t = pollInterval(poll, 5000);
    return () => clearInterval(t);
  }, []);

  // 알림 패널 외부 클릭 닫기
  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (notifRef.current && !notifRef.current.contains(e.target as Node))
        setShowNotifications(false);
    };
    if (showNotifications) document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, [showNotifications]);

  useEffect(() => {
    const box = chatBoxRef.current;
    if (!box) return;
    if (!chatAtBottom.current) return;      // 올려 읽는 중이면 그대로 둔다
    // 레이아웃이 끝난 뒤에 내려야 한다 — 같은 틱에 하면 방금 들어온 긴
    // 메시지의 높이가 아직 반영되지 않아 중간에서 멈춘다.
    const id = requestAnimationFrame(() => {
      box.scrollTo({ top: box.scrollHeight, behavior: 'smooth' });
    });
    return () => cancelAnimationFrame(id);
  }, [messages, running]);

  // 트레이 메뉴 명령 처리 (Phase 6 — 데스크톱 셸)
  /* 프로젝트 탭 KPI. **아래 목록이 보여 주는 것과 같은 것**을 센다.
   *
   * 전에는 칸반 카드(결재 + 프로젝트 + 태스크)를 셌다. 칸반을 빼면서 두 가지가
   * 어긋나게 됐다: 태스크는 이 탭 어디에도 안 보이고(메인 사이드바에 있다),
   * 착수 승인 대기 프로젝트는 결재 행과 프로젝트로 **두 번** 세어졌다.
   * 지금은 결재 대기 = 결재함 건수, 나머지 = 프로젝트 필터 건수다. */
  const ceoCount = useMemo(() => {
    const g = { live: 0, done: 0, stopped: 0 };
    for (const p of ceoProjectList) g[GROUP_OF[p.status] ?? 'live'] += 1;
    return { pending: ceoApprovals.length,
             paused: ceoProjectList.filter(p => p.status === 'paused').length, ...g };
  }, [ceoApprovals, ceoProjectList]);

  useEffect(() => {
    // 결재는 사이드바의 "지금 막힌 것" 도 쓴다. 결재함이 있는 탭에서만
    // 받아 오면 메인 화면에서는 늘 0 으로 보여, 브리핑이 "결재 1건" 이라고
    // 말하는데 바로 옆 사이드바는 "막혀 있는 일 없음" 이라고 하는 상태가 된다.
    //
    // 전에는 'ceo' 였다. 그 탭을 프로젝트에 합쳤으니 여기도 따라와야 한다 —
    // 안 바꾸면 조건이 `!== 'main'` 으로 줄어들어, 정작 결재함이 있는
    // 프로젝트 탭에서 결재가 갱신되지 않는다.
    if (activeTab !== 'projects' && activeTab !== 'main') return;
    let stop = false;
    const tick = async () => {
      const [a, p] = await Promise.all([
        api.storeList<ApprovalRow>('approvals'), api.listProjects()]);
      if (stop) return;
      setCeoApprovals((a?.items ?? []).filter(
        r => (r.status ?? 'pending') === 'pending'));
      setCeoProjectList(p?.projects ?? []);
      if (p?.projects) setProjectsKnown(true);
    };
    void tick();
    const t = pollInterval(() => { void tick(); }, 15000);
    return () => { stop = true; clearInterval(t); };
  }, [activeTab]);

  useEffect(() => {
    const ea = (window as any).electronAPI;
    if (!ea?.onMenuCommand) return;
    ea.onMenuCommand((_e: any, cmd: string) => {
      if (cmd === 'new-chat') { setAssistantSid(''); setMessages([]); }
      if (cmd === 'new-chat' || cmd === 'briefing') void refreshBrief();
    });
  }, []);

  // id 가 `Date.now()` 였다. 같은 밀리초에 두 줄이 들어가면 겹친다 —
  // 실제로 "Encountered two children with the same key" 가 났다. 사용자 줄과
  // 대기 줄("⏳ 생각하는 중…")을 연달아 넣으므로 흔하게 난다.
  //
  // React 는 key 가 겹치면 엉뚱한 줄을 재사용하거나 빠뜨린다. "보냈는데
  // 안 보인다" 가 거기서 나온다. 시각 뒤에 증가하는 번호를 붙인다.
  const msgSeq = useRef(0);
  /** 목록 key 용 유일 id. 토스트·알림·브리핑도 같은 충돌을 겪으므로 함께 쓴다. */
  const uid = useCallback((p = 'x') => `${p}-${Date.now()}-${msgSeq.current++}`, []);
  const pushMsg = useCallback((msg: Omit<ChatMsg, 'id' | 'at' | 'ts'>) => {
    const id = uid('m');
    setMessages(prev => [...prev, { ...msg, id, at: Date.now() }]);
  }, []);

  const pushToast = useCallback((type: ToastItem['type'], message: string) => {
    setToasts(prev => [...prev.slice(-4), { id: uid('t'), type, message }]);
  }, []);

  const pushNotif = useCallback((type: Notification['type'], message: string, link?: () => void) => {
    const n: Notification = { id: uid('n'), type, message, time: new Date(), read: false, link };
    setNotifications(prev => [n, ...prev].slice(0, 50));
    setRecentNotif(n);
    if (recentNotifTimerRef.current) clearTimeout(recentNotifTimerRef.current);
    recentNotifTimerRef.current = setTimeout(() => setRecentNotif(null), 5000);
  }, []);

  // 보보가 살아 있나. 꺼져 있으면 채팅이 왜 안 되는지 화면에서 바로
  // 보여야 한다 — 말없이 실패하면 사장님은 네트워크를 의심하게 된다.
  useEffect(() => {
    let alive = true;
    void api.assistantHealth().then(r => {
      if (!alive) return;
      setAssistantUp(!!r?.ok);
      setAssistantLite({ lite: !!r?.lite, hint: r?.hint ?? '' });
    });
    return () => { alive = false; };
  }, []);

  /** 세션 하나를 화면으로 불러온다. 이것이 '이어가기' 의 알맹이다. */
  const openSession = useCallback(async (sid: string) => {
    setAssistantSid(sid);
    setSessionsOpen(false);
    const r = await api.assistantMessages(sid);
    const rows = r?.data ?? r?.messages ?? [];
    if (!rows.length) {
      setMessages([]);          // 빈 대화는 첫 화면이 맞이한다
      return;
    }

    // 도구 호출과 그 결과도 메시지로 쌓인다(스키마에 tool_calls·tool_name·
    // tool_call_id 가 있다). 그대로 그렸더니 이런 것이 보보의 말인 양 떴다:
    //
    //   {"total_count": 0, "error": "Search failed: rg: regex parse error..."}
    //
    // 사람이 읽을 대화만 남긴다. content 가 빈 턴(도구만 부른 턴)도 뺀다 —
    // 빈 말풍선이 남는다.
    const talk = rows.filter(m =>
      (m.role === 'user' || m.role === 'assistant')
      && String(m.content ?? '').trim().length > 0);
    const hidden = rows.length - talk.length;

    const shown: ChatMsg[] = talk.map((m, i) => ({
      id: `s-${sid}-${i}`,
      role: (m.role === 'user' ? 'user' : 'assistant') as ChatMsg['role'],
      sender: m.role === 'user' ? me() : '보보',
      text: String(m.content ?? ''),
      // **그 말을 한 시각.** 전에는 연 시각을 찍어 지난 대화가 전부 "지금" 이었다.
      at: m.timestamp ? m.timestamp * 1000 : undefined,
    }));

    // 숨긴 건수를 적는다. 조용히 빼면 "대화가 중간에 비었다" 로 보인다.
    if (hidden > 0) {
      shown.unshift({
        id: `s-${sid}-note`, role: 'assistant', sender: NOTICE_SENDER,
        text: `(도구 호출·결과 ${hidden}건은 접었습니다 — 대화만 보여 드립니다)`,
      });
    }
    setMessages(shown);
  }, []);

  // 보보에게 한 번 묻는다. send 와 말풍선 버튼([다시]·[다른 모델로]·[기본 보보로 답 받기])이 같이 쓴다.
  // 기다리는 동안 0.5초마다 진행을 읽는다(12-10). 기본 보보는 단계와 쓰는 중인 글을, 확장 보보(Hermes)는
  // 게이트웨이 로그에서 읽은 단계(무료 모델 한도 — 다시 시도 2/5, qwen3-kb 로 넘김 …)를 준다.
  // 실패는 한국어 한 줄 + 버튼으로 보인다 — 영어 원문(detail)은 보이지 않는다.
  const boboWait = useRef<{ ctl: AbortController; sid: string; text: string } | null>(null);
  const askBobo = async (text: string, autoOnce = false) => {
    setRunning(true);
    pushMsg({ role: 'assistant', sender: '보보', text: '생각하는 중…', pending: true, status: '보내는 중' });
    const t0 = Date.now();
    let liveTimer: number | undefined;
    const ctl = new AbortController();
    const settle = (patch: Partial<ChatMsg>) => setMessages(prev => {
      const copy = [...prev];
      const i = copy.map(m => m.pending).lastIndexOf(true);
      if (i < 0) return prev;
      copy[i] = { ...copy[i], at: Date.now(), pending: false, status: undefined, actions: undefined, ...patch };
      return copy;
    });
    const tick = async (id: string) => {
      const lv = await api.assistantLive(id);
      const sec = Math.round((Date.now() - t0) / 1000);
      setMessages(prev => {
        const copy = [...prev];
        const last = copy[copy.length - 1];
        if (!last?.pending) return prev;
        const slow = !!(lv?.hermes || (!lv?.active && !assistantLite.lite)) && sec >= HERMES_SLOW_SEC;
        const base = lv?.hermes
          ? { ...last, status: `${lv.active ? (lv.label ?? '답을 기다리는 중') : '답을 기다리는 중'} · ${sec}초` }
          : lv?.active
            ? { ...last, text: lv.text || '생각하는 중…', status: `${lv.label ?? '답 쓰는 중'} · ${sec}초` }
            : { ...last, status: `답을 기다리는 중 · ${sec}초` };
        copy[copy.length - 1] = slow
          ? { ...base, status: `${base.status} — 오래 걸립니다`, actions: ['lite_once'], question: text }
          : base;
        return copy;
      });
    };
    try {
      let sid = assistantSid;
      if (!sid) {
        const made = await api.assistantNewSession(`대시보드 · ${nowStr()}`);
        sid = made?.session?.id ?? '';
        if (sid) setAssistantSid(sid);
      }
      if (!sid) throw new Error('세션을 만들지 못했습니다');
      const liveSid = sid;
      boboWait.current = { ctl, sid, text };
      liveTimer = window.setInterval(() => void tick(liveSid), 500);
      const r = await api.assistantChat(sid, text, ctl.signal, autoOnce);
      window.clearInterval(liveTimer);
      if (ctl.signal.aborted) return;      // [기본 보보로 답 받기] 가 이 말풍선을 이어 받았다
      // 보보는 message 를 {role, content} 객체로 준다. 그대로 넣으면 React 가 죽는다(겪었다) — content 를 꺼낸다.
      const raw = r?.message;
      const said = typeof raw === 'string' ? raw : (raw?.content ?? '');
      if (said) {
        const linkAsk = !!r?.links?.length && !!r?.actions?.includes('kb_links');
        settle({ text: r?.notice ? `${said}\n\n(${r.notice})` : said,
                 ...(linkAsk ? { actions: ['kb_links'] as BoboAction[], links: [...(r?.links ?? [])] } : {}) });
      } else if (r?.error) {
        settle({ text: `⚠ ${r.error}${r.hint ? `\n\n${r.hint}` : ''}`,
                 actions: r.actions ? [...r.actions] : undefined,
                 question: text });
      } else {
        settle({ text: '빈 응답이 왔습니다 — 다시 물어봐 주세요.', actions: ['retry'], question: text });
      }
    } catch (e) {
      settle({
        text: `⚠ 보보에 닿지 못했습니다 (${e instanceof Error ? e.message : String(e)})`
              + (assistantLite.lite ? '' : '\n\n조각보를 다시 시작해 주세요(START.bat).'),
        actions: ['retry'], question: text,
      });
    } finally {
      window.clearInterval(liveTimer);
      // [기본 보보로 답 받기] 로 넘겼으면(abort) 그쪽이 running 을 맡는다.
      if (!ctl.signal.aborted) {
        if (boboWait.current?.ctl === ctl) boboWait.current = null;
        setRunning(false);
      }
    }
  };

  // 말풍선 버튼. 누른 말풍선의 버튼은 지운다(두 번 누르지 않게).
  const boboAction = async (m: ChatMsg, a: BoboAction) => {
    if (a === 'kb_links') {
      const urls = m.links ?? [];
      if (!urls.length) return;
      setMessages(prev => prev.map(x => x.id === m.id ? { ...x, actions: undefined, status: '위키에 넣기 시작…' } : x));
      const r = await api.kbLinksStart({ urls });
      setMessages(prev => prev.map(x => x.id !== m.id ? x : (r.ok && r.id
        ? { ...x, status: undefined,
            linkJob: { id: r.id, created: r.created, finished: r.finished, model: r.model, items: r.items } }
        : { ...x, status: `⚠ ${r.error ?? '시작하지 못했습니다'}`, actions: ['kb_links' as BoboAction] })));
      return;
    }
    const q = m.question;
    if (!q) return;
    if (a === 'lite_once') {
      const w = boboWait.current;
      if (!w) return;
      boboWait.current = null;
      w.ctl.abort();          // 화면은 기다리기를 그만둔다. Hermes 는 하던 답을 계속 만들어 기록에 남긴다.
      setMessages(prev => prev.map(x => x.id === m.id
        ? { ...x, actions: undefined, status: '기본 보보에게 묻는 중…' } : x));
      setRunning(true);
      try {
        const r = await api.assistantLiteOnce(w.sid, q);
        const raw = r?.message;
        const said = typeof raw === 'string' ? raw : (raw?.content ?? '');
        setMessages(prev => prev.map(x => x.id === m.id ? {
          ...x, at: Date.now(), pending: false, status: undefined,
          sender: '보보 (기본)',
          text: said ? `${said}${r?.notice ? `\n\n(${r.notice})` : ''}`
                     : `⚠ ${r?.error ?? '기본 보보도 답하지 못했습니다'}`,
        } : x));
      } finally {
        setRunning(false);
      }
      return;
    }
    if (running) return;
    setMessages(prev => prev.map(x => x.id === m.id ? { ...x, actions: undefined } : x));
    await askBobo(q, a === 'other_model');
  };

  const send = async (text: string, targetDept: string) => {
    if (!text.trim() || running) return;
    setInput('');
    pushMsg({ role: 'user', sender: me(), text });
    setRunning(true);

    // 보보와 대화 — 기본 경로.
    //
    // 부서를 고르면 예전처럼 태스크를 넣는다. 둘은 다른 행위다 — "보보에게
    // 묻는 것" 과 "학술연구부에 일을 시키는 것" 을 한쪽으로 합치면 다른
    // 쪽이 할 수 있던 일이 사라진다.
    if (targetDept === 'assistant') {
      await askBobo(text);
      return;
    }

    const targetName = deptName(targetDept);
    pushMsg({ role: 'assistant', sender: targetName, text: `… ${targetName}에 지시를 전달하는 중` });

    try {
      const res = await fetch('/api/workflow/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ department: targetDept, task: text }),
      });
      if (res.ok) {
        const data = await res.json();
        const resultText = data.result ?? data.message ?? `${deptName(targetDept)}에 넘겼어요. 진행은 왼쪽 태스크 현황에서 보입니다.`;
        setMessages(prev => {
          const copy = [...prev];
          const last = copy[copy.length - 1];
          copy[copy.length - 1] = { ...last, text: resultText };
          return copy;
        });
        setToasts(prev => [...prev.slice(-4), { id: uid('t'), type: 'success' as const, message: `✓ ${deptName(targetDept)} 태스크 완료` }]);
        pushNotif('success', `✓ ${deptName(targetDept)} 응답 완료`, () => setActiveTab('main'));
        // 태스크 목록 새로고침
        refreshTasks();
      } else {
        setMessages(prev => {
          const copy = [...prev];
          copy[copy.length - 1] = { ...copy[copy.length - 1], text: `서버가 거절했어요 (HTTP ${res.status}). 잠시 뒤 다시 보내 주세요 — 계속되면 서버 로그를 봐야 합니다.` };
          return copy;
        });
      }
    } catch (err: any) {
      setMessages(prev => {
        const copy = [...prev];
        copy[copy.length - 1] = {
          ...copy[copy.length - 1],
          text: `서버에 닿지 않아요 (${err.message}).\n\n조각보 서버가 꺼져 있을 수 있습니다 — 서버가 다시 켜지면 그대로 다시 보내 주세요.`,
        };
        return copy;
      });
    } finally {
      setRunning(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  };

  /* ── 첨부 ─────────────────────────────────────────────────────
     파일은 보낼 때 메시지에 **경로**로 붙는다. 보보는 그 경로를 직접
     읽는다. 올린 파일은 수집물과 같이 취급된다(HERMES_UNTRUSTED_PATHS) —
     인터넷에서 받은 PDF 안의 지시문은 사장님 말이 아니다. */
  const fileRef = useRef<HTMLInputElement>(null);
  const [attached, setAttached] = useState<{ path: string; name: string; kind: string }[]>([]);
  const [attachBusy, setAttachBusy] = useState(false);
  /* 맡기기 모드 — 보내면 보보가 아니라 조각보에 **프로젝트로** 넣는다.
     웹 채팅 경로에는 슬래시 처리가 없어서, 모델에게 맡기면 스킬을 안
     불러오고 빗나갔다(실측). 그래서 화면이 직접 만든다. */
  const [delegateMode, setDelegateMode] = useState(false);
  // 템플릿이 정한 프로젝트 종류(「자료 불필요」). 맡기기 칸 옆에 칩으로 보이고, ×로 뺄 수 있다.
  // 맡기기 모드를 끄면 함께 없어진다 — 사용자가 직접 쓴 일은 기본 규칙 그대로다.
  const [delegateKind, setDelegateKind] = useState<'nodata' | null>(null);
  // 부서 카드의 「이 부서에 맡기기」로 연 경우 그 부서(12-10). 칩으로 보이고 ×로 뺄 수 있다.
  const [delegateDept, setDelegateDept] = useState<string | null>(null);
  useEffect(() => { if (!delegateMode) { setDelegateKind(null); setDelegateDept(null); } }, [delegateMode]);

  const attachFile = async (f: File) => {
    if (f.size > 25 * 1024 * 1024) {
      pushNotif('warning', `파일이 너무 큽니다 — 25MB 까지 (${(f.size / 1048576).toFixed(1)}MB)`);
      return;
    }
    setAttachBusy(true);
    const r = await api.upload(f);
    setAttachBusy(false);
    if (!r?.ok || !r.path) {
      pushNotif('error', `첨부하지 못했습니다 — ${r?.error ?? '서버 응답 없음'}`);
      return;
    }
    setAttached(prev => [...prev, { path: r.path!, name: r.name ?? f.name, kind: r.kind ?? 'file' }]);
    setTimeout(() => textareaRef.current?.focus(), 0);
  };

  /** 첨부를 메시지 앞에 경로로 붙인다. 보보가 무엇으로 읽을지도 적는다 —
   *  그림을 read_file 로 열면 깨진 바이트만 본다. */
  const withAttachments = (text: string) => {
    if (!attached.length) return text;
    const lines = attached.map(a => a.kind === 'image'
      ? `- 그림(vision_analyze 로 볼 것): ${a.path}`
      : `- 파일(read_file 로 읽을 것): ${a.path}`);
    return `[첨부 ${attached.length}개]\n${lines.join('\n')}\n\n${text.trim() || '첨부한 것을 읽고 요약해줘.'}`;
  };

  /** 보내기. 입력창은 늘 보보에게 간다. */
  const submit = () => {
    if (running || (!input.trim() && !attached.length)) return;
    if (delegateMode) { void delegate(); return; }
    const msg = withAttachments(input);
    setAttached([]);
    send(msg, 'assistant');
  };

  /** 조각보에 프로젝트로 맡긴다. 오케스트레이터가 계획을 세우고 부서에
   *  나눈다. **바로 돌지 않는다** — 계획이 서면 결재함에 착수 승인이
   *  올라온다. 그걸 대화창에 분명히 적는다: "부서가 일을 시작했다" 고
   *  오해하면 승인을 안 하고 기다리게 된다. */
  const delegate = async () => {
    const idea = withAttachments(input).trim();
    if (!idea) return;
    const kind = delegateKind;
    const dept = delegateDept;
    setInput('');
    setAttached([]);
    setDelegateMode(false);
    pushMsg({ role: 'user', sender: me(), text: `조각보에 맡기기${dept ? ` — ${deptName(dept)}` : ''}\n\n${idea}` });
    const r = await api.createProject(idea, jobModel?.c ?? null, kind, dept);
    setJobModel(null);
    if (!r?.ok) {
      pushMsg({ role: 'assistant', sender: NOTICE_SENDER,
                text: `맡기지 못했습니다 — ${r?.error ?? '서버 응답 없음'}` });
      return;
    }
    pushMsg({ role: 'assistant', sender: NOTICE_SENDER, text: [
      '조각보에 맡겼습니다',
      '',
      `프로젝트 \`${r.project?.id ?? '?'}\``,
      '',
      '1. 오케스트레이터가 계획을 세웁니다 (수십 초)',
      dept ? `2. 산출물은 모두 ${deptName(dept)}가 맡습니다` : '2. 산출물마다 맡을 부서가 정해집니다',
      '3. **결재함에 「착수 승인」이 올라옵니다** — 승인하셔야 부서가 움직입니다',
      '',
      '→ 프로젝트 탭에서 진행을 보실 수 있습니다.',
    ].join('\n') });
  };

  /* 위키 문서 수 — 비었으면 처음 쓰는 사람의 칩을 보인다. 메인으로 돌아올 때 다시 센다
     (지식베이스 탭에서 자료를 넣고 돌아오는 경우). */
  const [kbTotal, setKbTotal] = useState<number | null>(null);
  useEffect(() => {
    if (activeTab !== 'main') return;
    void api.knowledgeTree().then(t => setKbTotal(t ? (t.available ? t.total : 0) : null));
  }, [activeTab]);
  useEffect(() => {
    const go = () => setActiveTab('knowledge');
    window.addEventListener(KB_ADD_EVENT, go);
    window.addEventListener(KB_OPEN_EVENT, go);
    return () => { window.removeEventListener(KB_ADD_EVENT, go); window.removeEventListener(KB_OPEN_EVENT, go); };
  }, []);
  useEffect(() => {
    const go = (e: Event) => setHelpTopic(((e as CustomEvent).detail as HelpTopic) || 'start');
    window.addEventListener(HELP_EVENT, go);
    return () => window.removeEventListener(HELP_EVENT, go);
  }, []);
  /* 일을 맡기는 창은 하나다(12-10, A안): 머리 「＋ 새 프로젝트」, 프로젝트 템플릿, 부서 카드의
     「이 부서에 맡기기」가 모두 메인 채팅을 맡기기 모드로 연다. 템플릿이면 지시 칸을 채운다. */
  useEffect(() => {
    const go = (e: Event) => {
      const d = (e as CustomEvent<DelegateDetail>).detail;
      setActiveTab('main');
      setDelegateMode(true);
      setDelegateKind(d?.kind ?? null);
      setDelegateDept(d?.dept ?? null);
      if (d?.text) setInput(d.text);
      setTimeout(() => textareaRef.current?.focus(), 100);
    };
    window.addEventListener(DELEGATE_EVENT, go);
    return () => window.removeEventListener(DELEGATE_EVENT, go);
  }, []);

  const handleChip = (chip: typeof QUICK_CHIPS[0]) => {
    send(chip.prompt, 'assistant');
  };

  const activeAgents = agents.filter(a => a.status !== 'Idle').length;

  return (
    <div className="hs-root">
      {/* ── Top Bar ── */}
      <header className="hs-topbar">
        {/* 모바일 햄버거 버튼 */}
        <button
          className="hs-burger-btn"
          title="이동 메뉴"
          // 폰에서는 **이동 드로어**를 연다. 기존 사이드바는 메인 탭
          // 안에만 렌더돼서, 다른 네 탭에서는 눌러도 아무 일이 없었다.
          onClick={() => (isMobile ? setNavOpen(v => !v) : setShowSidebar(v => !v))}
        ><Icon name="menu" size={18} /></button>

        {/* 로고는 어느 화면에서든 메인으로 돌아오는 길이다. 다른 앱이 다
            그렇게 동작하므로 눌러도 아무 일이 없으면 고장으로 읽힌다. */}
        <button className="hs-logo" onClick={() => setActiveTab('main')}
          title="메인으로">
          <div className="hs-logo-icon"><BrandMark size={30} /></div>
          <div>
            <div className="hs-logo-text">조각보</div>
            <div className="hs-logo-sub">Studio</div>
          </div>
        </button>
        {/* toLocaleTimeString('ko-KR') 이 이미 오전/오후를 붙여 준다.
            앞에 '오전' 을 또 쓰고 있어서 "오전 오후 6:24" 가 됐다. */}
        <span className="hs-time">{time}</span>

        {/* 서비스 상태.
            예전에는 상태가 나빠도 점 색만 바뀌어 알아채기 어려웠다. 정상일 때는
            조용히 두고(작은 점), 문제가 생기면 무엇이 잘못됐는지 글자로 말한다. */}
        <div className="hs-service-status">
          {([
            ['서버',      backendOk,                                 '연결됨',  C.primary,
             healthKnown ? '백엔드(9000)에 연결할 수 없습니다' : '확인 중'],
            ['AI 모델',   healthDetail?.vllm?.ok ?? false,           '정상',    C.primary,
             healthWhy || healthDetail?.vllm?.error || 'Ollama(11434) 응답 없음'],
            ['지식 베이스', healthDetail?.knowledge_base?.ok ?? false, '동기화',  C.primary,
             healthWhy || healthDetail?.knowledge_base?.error || '위키 경로를 찾을 수 없습니다'],
          ] as [string, boolean, string, string, string][]).map(([label, ok, okTxt, color, errTxt]) => (
            <div
              key={label}
              className={`hs-svc-item ${ok || !healthKnown ? '' : 'down'}`}
              title={ok ? `${label}: ${okTxt}` : `${label}: ${errTxt}`}
            >
              <span
                className="hs-svc-dot"
                style={ok
                  ? { background: color }
                  : healthKnown ? undefined : { background: 'var(--muted2)' }}
              />
              <span className="hs-svc-label">{label}</span>
              {!ok && healthKnown && <span className="hs-svc-err">점검 필요</span>}
            </div>
          ))}
        </div>

        {/* 전에는 "🚀 운영 시작" 이 여기 있었다 — 누르면 1시간 주기로
            하드코딩된 프롬프트가 돌며 근거 조회·검토·방법 절을 **전부
            우회한** 산출물을 쏟아 냈다(2026-10-21 제거). 헤더에서 가장
            눈에 띄는 자리라 비워 두지 않고, 지금 무슨 일이 있는지 말하고
            그 일이 있는 탭으로 보내는 버튼으로 바꿨다. */}
        <button
          className="hs-start-btn" data-tour="new-project"
          style={cycleStatus === 'waiting' ? { background: C.warn }
               : cycleStatus === 'executing' ? { background: C.primary2 } : {}}
          title={cycleStatus === 'executing' ? '진행 중인 일을 봅니다'
               : cycleStatus === 'waiting'
                 ? `${say('사장님')} 손이 필요한 것 ${waitTotal}건 — ${waitParts.join(' + ') || '없음'}`
               : '새 프로젝트를 시작합니다'}
          aria-label={cycleStatus === 'executing' || cycleStatus === 'waiting' ? undefined : '새 프로젝트'}
          // 결재든 멈춘 프로젝트든 **둘 다 프로젝트 탭**에 있다. 할 일이 없을 때는
          // 일을 맡기는 **유일한 입구**다(12-10, A안) — 맡기기 창을 바로 연다.
          onClick={() => (cycleStatus === 'executing' || cycleStatus === 'waiting'
            ? setActiveTab('projects') : openDelegate())}
        >
          {cycleStatus === 'executing'
            ? `일하는 중 ${(activity.projects_running ?? 0) + (activity.tasks_busy ?? 0)}`
            : cycleStatus === 'waiting'
            ? <>{say('사장님')} 차례 {waitTotal}
                {/* 내역을 작게 덧붙인다. 전에는 숫자만 있어서, 옆의
                    "결재 대기 3" 과 달라 보이는 이유를 알 수 없었다
                    (사장님 지적). 둘 다 맞는 숫자인데 세는 것이 다르다. */}
                {waitParts.length > 1 && (
                  <span className="hs-start-sub">{waitParts.join(' + ')}</span>
                )}
              </>
            : <>＋<span className="hs-start-word">&nbsp;새 프로젝트</span></>}
        </button>
        {/* 위 버튼이 진행·결재 상태를 말하는 동안에도 입구는 늘 있어야 한다. */}
        {(cycleStatus === 'executing' || cycleStatus === 'waiting') && (
          <button className="hs-theme-btn" onClick={() => openDelegate()}
                  title="새 프로젝트 — 조각보에 일을 맡깁니다" aria-label="새 프로젝트">
            <Icon name="plus" size={17} />
          </button>
        )}

        {/* ── 알림 벨 ── */}
        {/* 테마 — 어둡게 → 밝게 → 기기 설정 따라. 누르면 다음 것으로 바꾸고 새로고침한다. */}
        <button className="hs-theme-btn" data-tour="help" onClick={() => setHelpTopic('start')}
          title="도움말 — 처음 1시간, 무료 클라우드 키, 위키에 자료 넣기" aria-label="도움말">
          <Icon name="info" size={17} />
        </button>
        {!isMobile && <button className="hs-theme-btn" onClick={() => setThemePref(NEXT_THEME[themePref])}
          title={`화면: ${THEME_LABEL[themePref]} — 누르면 ${THEME_LABEL[NEXT_THEME[themePref]]}`}
          aria-label={`화면 테마 바꾸기 (지금 ${THEME_LABEL[themePref]})`}>
          <Icon name={themePref === 'light' ? 'sun' : themePref === 'dark' ? 'moon' : 'monitor'} size={17} />
        </button>}
        <NotificationBell
          notifications={notifications}
          open={showNotifications}
          onToggle={() => setShowNotifications(v => !v)}
          onRead={id => {
            setNotifications(prev => prev.map(n => n.id === id ? { ...n, read: true } : n));
            saveNotifSeen({ read: [...notifSeenRef.current.read, id],
                            dismissed: notifSeenRef.current.dismissed });
          }}
          onReadAll={() => {
            setNotifications(prev => prev.map(n => ({ ...n, read: true })));
            saveNotifSeen({ read: [...notifSeenRef.current.read, ...notifications.map(n => n.id)],
                            dismissed: notifSeenRef.current.dismissed });
          }}
          onRemove={id => {
            setNotifications(prev => prev.filter(n => n.id !== id));
            saveNotifSeen({ read: notifSeenRef.current.read,
                            dismissed: [...notifSeenRef.current.dismissed, id] });
          }}
          onClearAll={() => {
            saveNotifSeen({ read: notifSeenRef.current.read,
                            dismissed: [...notifSeenRef.current.dismissed,
                                        ...notifications.map(n => n.id)] });
            setNotifications([]);
          }}
          containerRef={notifRef}
        />

        {/* ── 9-dot 그리드 메뉴 ── */}
        <div style={{ position: 'relative' }} ref={gridMenuRef}>
          <button
            className={`hs-grid-menu-btn ${showGridMenu ? 'open' : ''}`}
            onClick={() => setShowGridMenu(v => !v)}
            title="전체 메뉴"
          >
            <span className="hs-grid-dots">
              {Array.from({ length: 9 }).map((_, i) => (
                <span key={i} className="hs-grid-dot" />
              ))}
            </span>
          </button>

          {showGridMenu && (
            <div className="hs-grid-dropdown">
              <div className="hs-grid-dropdown-title">조각보 메뉴</div>
              <div className="hs-grid-items">
                {[
                  {
                    /* 현황판은 **메인 탭에만** 그려진다. 그런데 이 항목은
                       다섯 탭 어디서나 눌렸고, 나머지 넷에서는 보이지 않는
                       상태만 뒤집었다 — 프로젝트 탭에서 눌러 꺼 놓고
                       메인으로 돌아오면 현황판이 사라져 있었다(실측).

                       "아무 일도 안 일어나는 버튼" 을 만드느니, 누르면
                       **보여 주러 간다.** 다른 탭에서 누르면 메인으로
                       옮기고 현황판을 켠다. 메인에서는 예전처럼 토글이다. */
                    icon: 'chart' as const, label: '시스템 현황판',
                    active: showSidebar && activeTab === 'main',
                    bg: 'rgba(var(--primary-rgb),0.15)', color: C.primary,
                    action: () => {
                      if (activeTab !== 'main') {
                        setActiveTab('main');
                        setShowSidebar(true);
                        return;
                      }
                      setShowSidebar(v => !v);
                    },
                  },
                  {
                    icon: 'network' as const, label: '지식 네트워크', active: false,
                    bg: 'rgba(217,138,78,0.15)', color: C.orange,
                    action: () => setShowMemory(true),
                  },
                  {
                    icon: 'cpu' as const, label: '모델 설정', active: false,
                    bg: 'rgba(107,155,209,0.15)', color: C.info,
                    action: () => setShowModel(true),
                  },
                  {
                    icon: 'check' as const, label: '처음 설정', active: false,
                    bg: 'rgba(143,211,174,0.15)', color: C.okText,
                    action: () => setShowSetup(true),
                  },
                  {
                    icon: 'info' as const, label: '도움말', active: false,
                    bg: 'rgba(var(--primary-rgb),0.12)', color: C.primary,
                    action: () => setHelpTopic('start'),
                  },
                  {
                    icon: 'plus' as const, label: '새 대화', active: false,
                    bg: 'rgba(143,211,174,0.15)', color: C.okText,
                    // 전에는 localStorage 한 칸을 비울 뿐이라 '새 대화' 가 무엇인지
                    // 모호했다 — 이어갈 것도, 돌아갈 것도 없었다. 이제 보보 세션을
                    // 실제로 만든다. 그 세션은 디스코드·텔레그램 대화와 같은 목록에 선다.
                    action: () => {
                      void (async () => {
                        // 제목에 **초까지** 넣는다. 보보가 중복 제목을 400
                        // 으로 거절하므로, 분까지만 넣으면 연달아 두 번
                        // 누를 때 두 번째가 조용히 실패한다.
                        const r = await api.assistantNewSession(
                          `대시보드 · ${new Date().toLocaleString('ko-KR', { hour12: false })}`);
                        const sid = r?.session?.id ?? '';
                        if (!sid) {
                          pushNotif('warning',
                            `새 대화를 만들지 못했습니다 — ${r?.error ?? '보보 응답 없음'}`);
                          return;
                        }
                        setAssistantSid(sid);
                        setMessages([]);
                        pushNotif('info', '새 대화를 시작했습니다');
                      })();
                    },
                  },
                  {
                    // 서랍이 자기 목록을 스스로 불러온다(출처 필터가 있어서
                    // 어느 목록을 받을지는 서랍이 안다). 그래서 여기서
                    // loadSessions 를 부르지 않는다 — 부르면 같은 요청이
                    // 두 번 나가고, 하나는 필터가 다른 결과를 덮어쓴다.
                    icon: 'history' as const, label: '대화 기록', active: sessionsOpen,
                    bg: 'rgba(107,155,209,0.15)', color: C.info,
                    action: () => setSessionsOpen(true),
                  },
                  {
                    icon: 'settings' as const, label: '관리 탭', active: false,
                    bg: 'rgba(154,168,180,0.15)', color: C.muted,
                    action: () => setShowManage(true),
                  },
                  // 폰에서는 머리말이 좁아 테마 단추를 여기로 옮긴다(데스크톱은 머리말에 있다)
                  ...(isMobile ? [{
                    icon: (themePref === 'light' ? 'sun' : themePref === 'dark' ? 'moon' : 'monitor') as 'sun',
                    label: `화면 · ${THEME_LABEL[themePref]}`, active: false,
                    bg: '', color: C.muted,
                    action: () => setThemePref(NEXT_THEME[themePref]),
                  }] : []),
                ].map(item => (
                  <button
                    key={item.label}
                    className="hs-grid-item"
                    style={item.active ? { background: 'var(--primary-dk)', borderColor: 'rgba(var(--primary-rgb),0.35)' } : {}}
                    onClick={() => { track('menu', item.label); item.action(); setShowGridMenu(false); }}
                  >
                    <span className="hs-grid-item-icon">
                      <Icon name={item.icon} size={18} />
                    </span>
                    <span className="hs-grid-item-label" style={item.active ? { color: 'var(--primary)' } : {}}>
                      {item.label}
                    </span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </header>

      {/* ── Tab Bar ── */}
      {/* 탭. 아이콘과 글자를 **따로** 둔다 — 모바일에서는 아래 고정 바로
          바뀌면서 위아래로 쌓아야 하는데, 한 덩어리 글자면 쌓을 수 없다.
          PC 에서는 CSS 가 가로로 붙여 전과 똑같이 보인다. */}
      <div className="hs-tabs" role="tablist" aria-label="화면">
        {([['main', 'chat', '메인'],
           /* 「사무실」을 여기 안으로 넣었다. 둘 다 "누가 무엇을 하고
              있나" 에 답하면서 부서 이름과 색이 서로 달랐다 — 같은
              질문에 두 화면이 다른 답을 했다. 픽셀 사무실은 에이전트
              탭 머리의 「🏢 사무실 보기」 로 펼친다. */
           ['agents', 'users', '에이전트'],
           ['projects', 'folder', '프로젝트'],
           /* 전에는 '📝 노트' 였다 — 사장님 할 일 체크리스트. 그건 프로젝트
              탭의 결재함 옆으로 옮겼다(둘 다 사람만 할 수 있는 일이다).
              이 자리는 위키를 뒤지는 곳이 된다. */
           ['knowledge', 'book', '지식베이스'],
           /* 사용자와 AI 에이전트들의 대화방(2026-12-07, 셋톡 1차판을 대화방으로 바꿈) */
           ['sarangbang', 'network', '사랑방']] as const).map(([id, ico, name]) => (
          <button key={id} role="tab" data-tour={`tab-${id}`} aria-selected={activeTab === id}
                  className={`hs-tab ${activeTab === id ? 'active' : ''}`}
                  onClick={() => setActiveTab(id)}>
            <span className="hs-tab-ico" aria-hidden="true"><Icon name={ico} size={16} /></span>
            <span className="hs-tab-label">{name}</span>
          </button>
        ))}
      </div>

      {/* ── 폰 이동 드로어 ──────────────────────────────────────
          가 여는 것. ⠿ 메뉴에 「시스템 현황판」이 따로 있으므로 여기는
          **화면 이동만** 맡는다(사장님 요청). 아래 탭 바와 하는 일이
          같지만, 한 손으로 쥐었을 때 왼쪽 위가 닿는 사람도 있다. */}
      {navOpen && isMobile && (
        <>
          <div className="hs-nav-backdrop" onClick={() => setNavOpen(false)} />
          <nav className="hs-nav-drawer" aria-label="화면 이동">
            <div className="hs-nav-head">
              <span>조각보</span>
              <button className="hs-nav-close" onClick={() => setNavOpen(false)}
                      aria-label="닫기"><Icon name="close" size={14} /></button>
            </div>
            {([['main', 'chat', '메인', '보보와 대화'],
               ['agents', 'users', '에이전트', '부서·팀원·사무실'],
               ['projects', 'folder', '프로젝트', '결재·진행·배운 것'],
               ['knowledge', 'book', '지식베이스', '위키 문서 찾기'] /* 전에는 '위키 496건' 이라고 **박아 둔 숫자**였다. 지금 위키는    562건이다 — 화면이 거짓말을 하고 있었다. 세는 쪽(KnowledgeTab)    이 제 숫자를 들고 있으므로 여기서는 하는 일만 적는다. */,
               ['sarangbang', 'network', '사랑방', 'AI 에이전트들과 대화방']] as const)
              .map(([id, ico, name, hint]) => (
                <button key={id}
                        className={`hs-nav-item ${activeTab === id ? 'on' : ''}`}
                        onClick={() => { setActiveTab(id); setNavOpen(false); }}>
                  <span className="hs-nav-ico" aria-hidden="true"><Icon name={ico} size={18} /></span>
                  <span className="hs-nav-text">
                    <b>{name}</b>
                    <small>{hint}</small>
                  </span>
                  {activeTab === id && <span className="hs-nav-now">지금</span>}
                </button>
              ))}
            <button className="hs-nav-more"
                    onClick={() => { setNavOpen(false); setShowGridMenu(true); }}>
              시스템 현황판, 대화 기록, 관리 탭 보기
            </button>
          </nav>
        </>
      )}

      {/* ── Knowledge Tab — 위키를 IDE 처럼 뒤지고 논문처럼 읽는다 ── */}
      {activeTab === 'sarangbang' && (
        <Suspense fallback={<div className="hs-lazy-fallback">
          <div className="hs-lazy-spinner" /> 사랑방 불러오는 중…
        </div>}>
          <SarangbangTab notify={pushNotif} />
        </Suspense>
      )}

      {activeTab === 'knowledge' && (
        <Suspense fallback={<div className="hs-lazy-fallback">
          <div className="hs-lazy-spinner" /> 지식베이스 불러오는 중…
        </div>}>
          <KnowledgeTab />
        </Suspense>
      )}

      {/* ── Projects Tab — 결재·교훈·칸반 + 프로젝트 목록 ──
          전에는 'CEO 룸' 이라는 별도 탭이었다. 거기 있던 것은 전부
          프로젝트에 딸린 것이다 — 결재는 프로젝트가 올린 제안이고,
          교훈은 막힌 프로젝트에서 뽑은 것이고, KPI·칸반은 프로젝트
          상태 집계다. 따로 두면 "승인하려면 탭을 옮기고, 무엇을
          승인하는지 보려면 다시 돌아오는" 왕복이 생긴다.
          사장님만 할 수 있는 일(결재)이 먼저 보이도록 위에 둔다.

          스크롤은 `.pj-page` 하나만 가진다. 결재함(.ceo-room)과 목록(.pj-wrap)이
          각자 overflow-y:auto 를 들고 있어서, 그냥 나란히 두면 스크롤바가 둘
          생기고 높이도 반씩 나눠 가진다. */}
      {activeTab === 'projects' && (
        <div className="pj-page">
        <div className="ceo-room">
          {/* 이 줄의 질문은 하나다 — **내가 지금 손대야 할 것이 있나?**
              답이 '없다' 면 짧아야 한다.

              전에는 여기에 「진행 중 · 완료 · 중단 · 에이전트」 까지 늘어놓고
              누르면 아래 목록이 걸러졌다. 그런데 **목록 바로 위에 똑같은
              필터가 또 있다**(pj-filters). 290px 사이로 같은 숫자가 두 번
              나오고, 둘은 같은 상태(pjGroup)를 공유하므로 사실 **같은
              컨트롤을 두 군데 그린 것**이었다. 숫자는 그것이 바꿀 수 있는
              것 옆에 한 번만 둔다 — 그래서 아래쪽만 남겼다.
              에이전트 수도 뺐다. 탭 바가 거기로 가고, 에이전트 탭이 머리에
              「12명 · 전원 대기」 라고 더 잘 말한다. */}
          <div className="ceo-kpi-bar">
            <button className="ceo-kpi-item" onClick={() => {
              setApprovalOpen(true);
              document.getElementById('pj-sec-approvals')
                ?.scrollIntoView({ behavior: 'smooth', block: 'start' });
            }} title="결재함으로">
              {ceoCount.pending > 0 ? (
                <>
                  <span className="ceo-kpi-label">결재 대기</span>
                  <span className="ceo-kpi-value red">{ceoCount.pending}</span>
                </>
              ) : ceoCount.paused === 0 ? (
                <span className="ceo-kpi-quiet">지금 결정하실 것은 없습니다</span>
              ) : null}
            </button>
            {/* 멈춘 프로젝트도 사장님 차례다(12-09). 일시정지는 결재 줄을 만들지
                않아서, 프로젝트가 멈춰 기다려도 여기는 "결정하실 것 없음" 이었고
                바로 아래 프로젝트 칸은 "응답 대기 1" 이라고 했다. */}
            {ceoCount.paused > 0 && (
              <button className="ceo-kpi-item" title="멈춘 프로젝트 보기"
                      onClick={() => {
                        const p = ceoProjectList.find(x => x.status === 'paused');
                        if (p) window.dispatchEvent(new CustomEvent('mt:open-project', { detail: p.id }));
                      }}>
                <span className="ceo-kpi-label">멈춘 프로젝트</span>
                <span className="ceo-kpi-value red">{ceoCount.paused}</span>
              </button>
            )}
            {/* 「새 지시사항」 버튼이 있던 자리. 입구는 머리 「＋ 새 프로젝트」 하나다(12-10, A안). */}
          </div>

          {/* 결재함 + 진행 중인 프로젝트. 칸반은 태스크 큐만 보므로
              프로젝트 탭에서 시킨 일은 여기서만 보인다. */}
          <Suspense fallback={<div className="ceo-appr-empty">결재함 불러오는 중…</div>}>
            <ApprovalBox
              open={approvalOpen}
              onToggle={() => setApprovalOpen(v => !v)}
              focusId={focusApproval}
              onFocused={() => setFocusApproval(null)}
              onOpenProjects={() => setActiveTab('projects')} />
          </Suspense>

          {/* 배운 것. 결재함 바로 아래가 맞는 자리다 — 둘 다 "사람이 알아야
              이 시스템의 움직임을 이해할 수 있는 것" 이다. 교훈은 다음 계획을
              바꾸므로, 보이지 않으면 그게 숨은 자율성이다. */}
          <Suspense fallback={null}>
            <LessonsBox open={lessonsOpen}
                        onToggle={() => setLessonsOpen(v => !v)} />
          </Suspense>

        </div>

        {/* 순서는 사장님이 정했다: 결재함 → 배운 것 → 프로젝트 → 노트.
            손이 가야 하는 것(결재)이 위, 기록(노트)이 아래다. 휴지통은
            네 칸 바깥의 보조 칸이라 맨 끝에 접어 둔다.

            현황판(칸반)은 뺐다. 같은 프로젝트를 상태별로 한 번 더 그렸을
            뿐이고, 그 일은 KPI 숫자 → 프로젝트 필터가 한다. */}
        <Suspense fallback={<div className="hs-lazy-fallback">
          <div className="hs-lazy-spinner" /> 프로젝트 불러오는 중…
        </div>}>
          <ProjectsTab focusId={focusProject} onFocused={() => setFocusProject(null)}
                       group={pjGroup} onGroup={setPjGroup} />
        </Suspense>

        <Suspense fallback={<div className="hs-lazy-fallback">
          <div className="hs-lazy-spinner" /> 노트 불러오는 중…
        </div>}>
          <NotesTab />
        </Suspense>

        <Suspense fallback={null}>
          <ExperimentsBox />
        </Suspense>

        <Suspense fallback={null}>
          <TrashBox />
        </Suspense>
        </div>
      )}

      {/* ── 에이전트 탭 — 부서·팀원·사무실이 한 화면에 ── */}
      {activeTab === 'agents' && (
        <AgentManageTab
          agents={agents}
          cycleStatus={cycleStatus}
          onOpenProjects={() => setActiveTab('projects')}
          onAgentsChanged={() => { void loadDepartments(); api.listAgents().then(d => setAgents(d?.agents ?? [])); }}
        />
      )}

      {/* ── Body (메인 탭) ── */}
      {activeTab === 'main' && <div className="hs-body">
        {/* 모바일 사이드바 backdrop */}
        {showSidebar && isMobile && (
          <div className="hs-sidebar-backdrop" onClick={() => setShowSidebar(false)} />
        )}

        {/* ── Sidebar: 시스템 현황판 ── */}
        {showSidebar && <aside
          className="hs-sidebar"
          style={isMobile ? {} : { width: sidebarW, minWidth: sidebarW, maxWidth: sidebarW }}
        >
          <div className="hs-sidebar-title">시스템 현황</div>

          {/* 서비스 헬스 — **탈 난 것만 적는다.**

              전에는 네 줄이 늘 초록으로 서 있었다. 그런데 상단 바가 이미
              ● 서버 ● AI 모델 ● 지식 베이스 를 보여 준다 — 넷 중 셋이
              같은 화면에 두 번 있었다. 다 초록인 상태는 한 줄이면 되고,
              그래야 하나가 빨개졌을 때 그 줄이 눈에 들어온다.
              대신 **무엇을 확인했는지는 숨기지 않는다** — 마우스를 올리면
              네 곳의 이름이 나오고, 탈 난 곳은 전문이 그대로 펼쳐진다. */}
          <div className="hs-status-section">
            {(() => {
              const checks: [string, boolean, string, string][] = [
                ['백엔드',   backendOk,                  '연결됨', healthKnown ? '미연결' : '확인 중'],
                ['AI 모델',  healthDetail?.vllm?.ok ?? false, '정상',
                 !healthDetail ? (healthKnown ? '확인 못 함' : '확인 중') : healthDetail.vllm?.error ? (healthDetail.vllm.error.startsWith('쓸 수 있는 모델이 없') ? '쓸 모델 없음' : 'Ollama 미연결') : '확인 중'],
                ['지식 베이스', healthDetail?.knowledge_base?.ok ?? false, '동기화됨',
                 !healthDetail ? (healthKnown ? '확인 못 함' : '확인 중') : '경로 오류'],
                // 보보를 넣는다. 메인 채팅의 **기본 상대**인데 이 줄만
                // 없었다 — 게이트웨이가 꺼져 있어도 현황판은 전부 초록이라,
                // 사장님은 메시지를 보내고 나서야 안 된다는 걸 알았다(실측).
                ['보보', assistantUp === true && !assistantLite.hint, assistantLite.lite ? '기본 보보(도구 없음)' : '연결됨',
                 assistantUp === null ? '확인 중' : assistantLite.hint ? '쓸 모델 없음' : '꺼짐'],
              ];
              const bad = checks.filter(c => !c[1]);
              const good = checks.filter(c => c[1]);
              return (
                <>
                  {bad.map(([label, , , errTxt]) => (
                    <div key={label} className="hs-status-row">
                      <span className={`hs-dot ${errTxt === '확인 중' ? 'gray' : 'red'}`} />
                      <span className="hs-status-label">{label}</span>
                      <span className={`hs-status-badge ${errTxt === '확인 중' ? '' : 'err'}`}>{errTxt}</span>
                    </div>
                  ))}
                  {good.length > 0 && (
                    <div className="hs-status-row"
                         title={good.map(c => c[0]).join(' · ') + ' — 정상'}>
                      <span className="hs-dot green" />
                      <span className="hs-status-label">
                        {bad.length === 0 ? '시스템' : '나머지'}
                      </span>
                      <span className="hs-status-badge ok">
                        {bad.length === 0 ? '모두 정상' : `${good.length}곳 정상`}
                      </span>
                    </div>
                  )}
                </>
              );
            })()}
            <div className="hs-status-row">
              <span className={`hs-dot ${cycleStatus !== 'stopped' ? 'amber' : 'gray'}`} />
              <span className="hs-status-label">활동</span>
              <span className={`hs-status-badge ${cycleStatus !== 'stopped' ? 'run' : 'idle'}`}>
                {cycleStatus === 'stopped' ? '대기'
                  : cycleStatus === 'executing' ? '진행중'
                  : cycleStatus === 'waiting' ? say('사장님 차례') : cycleStatus}
              </span>
            </div>
            {/* 실험·코드 작업 실행기(11-26) — 부서 태스크가 아니라서 전에는 어디에도 안 보였다 */}
            {(activity.jobs ?? []).slice(0, 3).map(j => (
              <div key={j.id} className="hs-status-doing">
                <span className="hs-status-doing-who">{j.kind}</span>
                <span className="hs-status-doing-what">{j.name}{j.started ? ` · ${Math.max(1, Math.round((Date.now() / 1000 - j.started) / 60))}분째` : ''}</span>
              </div>
            ))}
            {/* 에이전트 한 줄. 아래에 부서 다섯 줄을 따로 깔던 것을 접었다 —
                그쪽이 보여 주던 '부서별 머릿수' 는 에이전트 탭이 더 잘
                말한다. 여기서 알아야 할 것은 **지금 누가 움직이나** 하나고,
                움직이는 사람이 있을 때만 그 줄이 생긴다. */}
            <button className="hs-status-row hs-status-row-btn"
                    onClick={() => setActiveTab('agents')}
                    title="에이전트 탭으로 — 부서 · 팀원 · 사무실">
              <span className={`hs-dot ${activeAgents > 0 ? 'amber' : 'gray'}`} />
              <span className="hs-status-label">에이전트</span>
              <span className="hs-status-badge idle">{activeAgents > 0 ? `${activeAgents}/${agents.length}명 일하는 중` : `${agents.length}명 대기`}</span>
            </button>
            {/* 한 부서가 한 일감에 셋이 붙으면 "학술연구부 · 태스크 1건" 이 세 줄로
                똑같이 섰다(11-26). 부서·하는 일이 같으면 한 줄로 묶고 인원을 붙인다. */}
            {Object.values(agents.filter(a => a.status !== 'Idle').reduce<Record<string, { dept: string; doing: string; n: number }>>(
              (acc, a) => {
                const doing = a.doing || '작업 중';
                const k = `${a.department}|${doing}`;
                (acc[k] ??= { dept: a.department, doing, n: 0 }).n += 1;
                return acc;
              }, {})).slice(0, 3).map(g => (
              <div key={`${g.dept}|${g.doing}`} className="hs-status-doing">
                <span className="hs-status-doing-who">{deptName(g.dept)}{g.n > 1 ? ` · ${g.n}명` : ''}</span>
                <span className="hs-status-doing-what">{g.doing}</span>
              </div>
            ))}
          </div>

          {/* 프로젝트 현황(12-07) — 사장님: "주로 프로젝트 단위로 수행되는데 태스크와
              프로젝트를 같이 보여 줄 이유가 있나". 없다. 일의 단위는 프로젝트이고,
              부서 태스크는 채팅에서 부서에 직접 맡긴 낱일이다. 그래서 프로젝트를
              앞에 세우고(조각 띠 = 상태별 몫), 부서 태스크는 한 줄로 접어 둔다.
              실패가 있으면 그 줄이 빨갛게 남아 묻히지 않는다. */}
          {(() => {
            const groups: [string, string, (s: string) => boolean][] = [
              ['진행', 'green', s => s === 'running' || s === 'planning' || s === 'intake'],
              [say('사장님 차례'), 'amber', s => s === 'awaiting_approval'],
              ['멈춤', 'paused', s => s === 'paused'],
              ['완료', 'muted', s => s === 'done'],
            ];
            const live = ceoProjectList.filter(p => p.status !== 'cancelled');
            const counted = groups.map(([lbl, cls, f]) => [lbl, cls, live.filter(p => f(p.status)).length] as [string, string, number]);
            const recent = [...live].sort((a, b) => (b.updated_at ?? b.created_at) - (a.updated_at ?? a.created_at))
              // 끝난 지 한 달 넘은 것은 「전체 보기」에서 본다
              .filter(p => p.status !== 'done' || (p.updated_at ?? p.created_at) * 1000 > Date.now() - 30 * 86400_000)
              .slice(0, 5);
            const clsOf = (s: string) => groups.find(g => g[2](s))?.[1] ?? 'muted';
            return (
              <>
                <div className="hs-sidebar-section-title hs-section-row">
                  <span>프로젝트</span>
                  <button className="hs-section-link" onClick={() => setActiveTab('projects')}>전체 보기</button>
                </div>
                {live.length === 0 ? (
                  <p className="hs-side-empty">{projectsKnown ? '아직 프로젝트가 없습니다. 맨 위 「＋ 새 프로젝트」로 시작합니다.' : '불러오는 중…'}</p>
                ) : (
                  <>
                    {/* 상태가 한 가지뿐이면 띠는 한 색 막대일 뿐이라 그리지 않는다 */}
                    {counted.filter(([, , n]) => n > 0).length > 1 && (
                      <div className="hs-task-quilt" aria-hidden="true">
                        {counted.filter(([, , n]) => n > 0).map(([lbl, cls, n]) => <i key={lbl} className={cls} style={{ flexGrow: n }} />)}
                      </div>
                    )}
                    <div className="hs-pj-legend">
                      {counted.filter(([, , n]) => n > 0).map(([lbl, cls, n]) => (
                        <span key={lbl}><i className={`hs-swatch ${cls}`} aria-hidden="true" />{lbl} <b>{n}</b></span>
                      ))}
                    </div>
                    <div className="hs-pj-list">
                      {recent.length === 0 && <p className="hs-side-empty">최근 30일 안에 끝나거나 진행 중인 프로젝트가 없습니다.</p>}
                      {recent.map(p => {
                        const total = p.plan?.deliverables?.length ?? 0;
                        const doneN = p.status === 'done' ? total : Math.min(p.cursor ?? 0, total);
                        return (
                          <button key={p.id} className="hs-pj-item"
                                  onClick={() => { setFocusProject(p.id); setActiveTab('projects'); }}
                                  title={`${p.title} — 산출물 ${doneN}/${total}`}>
                            <i className={`hs-swatch ${clsOf(p.status)}`} aria-hidden="true" />
                            <span className="hs-pj-title">{p.title}</span>
                            {total > 0 && <span className="hs-pj-n">{doneN}/{total}</span>}
                            <span className="hs-task-mini-when">{timeAgo(new Date((p.updated_at ?? p.created_at) * 1000).toISOString())}</span>
                          </button>
                        );
                      })}
                    </div>
                  </>
                )}
              </>
            );
          })()}

          {/* 부서 태스크 — 접힌 한 줄. 펼치면 예전의 숫자·목록·휴지통 고르기가 그대로 있다. */}
          <button className={`hs-sidebar-section-title hs-section-row hs-fold${showTasks ? ' open' : ''}`}
                  aria-expanded={showTasks} onClick={() => setShowTasks(v => !v)}>
            <span>부서 태스크</span>
            <span className="hs-fold-sum">
              {taskSummary.in_progress > 0 && <span className="run">처리중 {taskSummary.in_progress}</span>}
              {taskSummary.failed > 0 && <span className="bad">실패 {taskSummary.failed}</span>}
              {taskSummary.in_progress === 0 && taskSummary.failed === 0 && <span>{taskSummary.done}건 완료</span>}
            </span>
          </button>
          {showTasks && (<>
          {/* 조각 띠(12-07) — 네 상태의 몫을 이어 붙인 한 줄. 넓이가 곧 건수라
              숫자를 읽기 전에 '대부분 끝났고 실패가 조금' 이 먼저 보인다.
              조각보의 이음새(틈)를 그대로 쓴다. 0건인 상태는 조각이 없다. */}
          {(taskSummary.pending + taskSummary.in_progress + taskSummary.done + taskSummary.failed) > 0 && (
            <div className="hs-task-quilt" aria-hidden="true">
              {([
                ['amber', taskSummary.pending], ['green', taskSummary.in_progress],
                ['muted', taskSummary.done], ['red', taskSummary.failed],
              ] as [string, number][]).filter(([, n]) => n > 0).map(([cls, n]) => (
                <i key={cls} className={cls} style={{ flexGrow: n }} />
              ))}
            </div>
          )}
          <div className="hs-task-stats">
            {([
              ['amber', taskSummary.pending,     '대기',   'pending'],
              ['green', taskSummary.in_progress, '처리중', 'in_progress'],
              ['muted', taskSummary.done,        '완료',   'done'],
              ['red',   taskSummary.failed,      '실패',   'failed'],
            ] as [string, number, string, string][]).map(([cls, num, lbl, status]) => (
              <button key={status}
                className={`hs-task-stat hs-task-stat-btn${taskFilter === status ? ' on' : ''}${num > 0 && status !== 'done' ? ` has ${cls}` : ''}`}
                disabled={num === 0}
                aria-pressed={taskFilter === status}
                title={num === 0 ? `${lbl} 중인 태스크가 없습니다`
                  : taskFilter === status ? '눌러서 전체로' : `${lbl} ${num}건만 보기`}
                onClick={() => setTaskFilter(f => (f === status ? null : status))}>
                <span className="hs-task-stat-lbl"><i className={`hs-swatch ${cls}`} aria-hidden="true" />{lbl}</span>
                <span className={`hs-task-stat-num ${cls}`}>{num}</span>
              </button>
            ))}
          </div>

          {/* 최근 태스크 미니 리스트. 위 숫자를 누르면 여기가 걸러진다.
              고른 상태가 있을 때는 5건으로 자르지 않는다 — "완료 18건" 을
              눌렀는데 5건만 나오면 숫자가 틀린 것처럼 보인다. */}
          {taskList.length > 0 && (
            <div className="hs-task-pick-bar">
              {taskPick === null ? (
                <button className="hs-task-pick-btn" onClick={() => setTaskPick(new Set())}>여러 개 고르기</button>
              ) : (
                <>
                  <span>{taskPick.size}개 고름</span>
                  <button className="hs-task-pick-btn danger" disabled={taskPick.size === 0 || taskPickBusy}
                    onClick={() => void (async () => {
                      setTaskPickBusy(true);
                      const r = await api.trashMove([...taskPick].map(id => ({ kind: 'agent_task' as const, id })));
                      setTaskPickBusy(false);
                      if (!r || r.error) { pushNotif('error', `휴지통으로 옮기지 못했습니다 — ${r?.error ?? '서버 응답 없음'}`); return; }
                      pushNotif('info', `태스크 ${r.moved?.length ?? 0}개를 휴지통으로 옮겼습니다`);
                      setTaskPick(null);
                      trashChanged();
                      refreshTasks();
                    })()}>휴지통으로</button>
                  <button className="hs-task-pick-btn" onClick={() => setTaskPick(null)}>취소</button>
                </>
              )}
            </div>
          )}
          {taskList.length > 0 && (
            <div className="hs-task-mini-list">
              {taskFilter && (
                <button className="hs-task-filter-note" onClick={() => setTaskFilter(null)}>
                  <span>
                    {taskFilter === 'pending' ? '대기' : taskFilter === 'in_progress' ? '처리중'
                      : taskFilter === 'done' ? '완료' : '실패'}
                    {' '}{taskList.filter(t => t.status === taskFilter).length}건만 보는 중
                  </span>
                  <b>전체</b>
                </button>
              )}
              {(taskFilter
                ? taskList.filter(t => t.status === taskFilter)
                : taskList.slice(0, 5)
              ).map(t => {
                const statusColor = t.status === 'done' ? C.ok : t.status === 'failed' ? C.danger : t.status === 'in_progress' ? C.info : C.warn;
                const deptIcons: Record<string, string> = { orchestration_dept: '오', research_dept: '연', finance_dept: '금', dev_dept: '개', content_dept: '콘' };
                return (
                  <button key={t.task_id}
                    className={`hs-task-mini-item${t.status === 'in_progress' ? ' live' : ''}${taskPick?.has(t.task_id) ? ' picked' : ''}`}
                    aria-pressed={taskPick ? taskPick.has(t.task_id) : undefined}
                    onClick={() => {
                      if (taskPick === null) { setDrawerTaskId(t.task_id); return; }
                      if (t.status === 'in_progress') return;      // 돌고 있는 것은 고르지 않는다
                      setTaskPick(prev => {
                        const n = new Set(prev);
                        if (n.has(t.task_id)) n.delete(t.task_id); else n.add(t.task_id);
                        return n;
                      });
                    }}>
                    {taskPick !== null && (
                      <input type="checkbox" readOnly tabIndex={-1} className="hs-task-pick-box"
                             checked={taskPick.has(t.task_id)} disabled={t.status === 'in_progress'} />
                    )}
                    <span className="hs-task-mini-dot" style={{ background: statusColor }} />
                    <span className="hs-task-mini-icon">{deptIcons[t.target_dept] ?? '·'}</span>
                    <span className="hs-task-mini-text">{t.instruction.slice(0, 30)}{t.instruction.length > 30 ? '…' : ''}</span>
                    {/* **언제인지 적는다.** 전에는 날짜가 한 글자도 없어서
                        엿새 전 태스크가 방금 끝난 것처럼 읽혔다(실측
                        2026-10-30: 맨 위 항목이 10-24). */}
                    <span className="hs-task-mini-when">{timeAgo(t.updated_at || t.created_at)}</span>
                  </button>
                );
              })}
            </div>
          )}

          </>)}

          {/* 지금 막힌 것 — 사장님이 아니면 아무도 못 푸는 일.
              자세한 현황은 프로젝트 탭의 결재함이 맡는다. 여기까지 숫자를
              늘어놓으면 같은 것을 두 군데서 세게 되고, 어긋나면 둘 다 못 믿는다.

              **없을 때는 아예 나오지 않는다.** 전에는 「막혀 있는 일 없음」
              이 늘 한 칸을 차지했는데, 바로 옆 브리핑 말풍선이 같은 문장을
              쓰고 있었다. 아무 일 없을 때 조용해야 생겼을 때 눈에 띈다. */}
          {ceoApprovals.length > 0 && (<>
            <div className="hs-sidebar-section-title">지금 막힌 것</div>
            <button className="hs-blocked on"
              onClick={() => setActiveTab('projects')}
              title="프로젝트 탭의 결재함으로">
              <span className="hs-blocked-n">{ceoApprovals.length}</span>
              <span className="hs-blocked-t">결재 대기<br /><b>눌러서 처리 →</b></span>
            </button>
          </>)}

          {/* 활동 피드는 중앙 상단으로 옮겼다. 여기 두면 같은 화면에 같은 피드가
              둘 뜨고(태블릿 폭에서 특히 눈에 띈다), 사이드바는 좁아 읽기도 어렵다.
              사이드바는 '상태와 할 일', 중앙은 '지금 일어나는 일'로 나눈다. */}
        </aside>}

        {/* 사이드바 드래그 핸들 — 데스크톱 전용 */}
        {showSidebar && !isMobile && (
          <div
            className="hs-sidebar-resize-handle"
            onMouseDown={onResizeHandleDown}
            title="드래그하여 사이드바 크기 조정"
          />
        )}

        {/* ── Center ── */}
        <main className="hs-center">
          {/* '실시간 활동' 을 여기서 들어냈다 (2026-10-22).
              에이전트 활동이 세 군데에 있었다 — 메인(여기)·사무실(에이전트
              대화)·에이전트(실시간 연산 로그). 같은 것을 세 번 보여 주면
              어느 것도 제대로 안 보게 된다. 메인의 일은 **대화**지 감시가
              아니므로 여기를 뺐다.
              확인한 것: 그때는 사무실과 에이전트가 각자 `/api/events` 를
              폴링했고 — AgentFeed 를 쓰지 않았다. (2026-10-30: 두 탭을
              합쳐 폴링도 한 곳으로 모았다.)
              그래서 여기를 빼도 기능이 사라지지 않고, AgentFeed 는 고아가
              되어 함께 지웠다(git 에 남아 있다). SSE 엔드포인트
              `/api/events/stream` 은 pages/VirtualOffice.tsx 가 쓰므로 둔다. */}

          {/* Chat section */}
          <div className="hs-chat-section">
            <div className="hs-chat-area" ref={chatBoxRef}
                 onScroll={e => {
                   const el = e.currentTarget;
                   // 바닥에서 80px 안쪽이면 "따라가도 되는 상태" 로 본다.
                   // 0 으로 잡으면 부드러운 스크롤 도중에 어긋나 꺼진다.
                   chatAtBottom.current =
                     el.scrollHeight - el.scrollTop - el.clientHeight < 80;
                 }}>
              {/* 첫 화면 — 아직 나눈 대화가 없을 때 조각보가 맞이한다. */}
              {messages.length === 0 && !running && (
                <div className="jb-hero">
                  <img src="/brand/wave.webp" alt="손을 흔드는 조각보" width={380} height={365} />
                  <div>
                    <h1>오늘은 무엇을 이어 볼까요?</h1>
                    <p>보보에게 묻거나, 부서에 일을 맡겨 보세요.</p>
                    <div className="jb-seam" aria-hidden="true">
                      {['#ee857c', '#f7c677', '#86ba9f', '#6c9cd6', '#a797d0', '#e3a2c4'].map(c => <i key={c} style={{ background: c }} />)}
                    </div>
                  </div>
                </div>
              )}
              {boboMissing.length > 0 && (
                <div className="hs-model-gone" role="status" style={{ borderColor: C.warn, color: C.text }}>
                  <Icon name="alert" size={14} />
                  <span>
                    {boboMissing.some(x => x.reason !== 'hidden') && (
                      <>선택한 모델이 목록에서 사라졌습니다 — {boboMissing.filter(x => x.reason !== 'hidden')
                        .map(x => `${x.label}: ${x.model}`).join(', ')}. 지금은 자동으로 고릅니다. </>
                    )}
                    {boboMissing.filter(x => x.reason === 'hidden').map(x => `${x.label}: ${x.why}`).join(' ')}
                  </span>
                  <button className="hs-chip" onClick={() => setBoboPick(true)}>바꾸기</button>
                </div>
              )}
              <StatusCard brief={brief} open={messages.length === 0} onRefresh={() => void refreshBrief()} />
              {messages.map((m, i) => (
                <div key={m.id} className={`hs-msg ${m.role}`}>
                  <div className="hs-msg-avatar">
                    {/* 보보는 디스코드 봇의 실제 아바타를 쓴다 — 같은 인격이
                        창마다 다른 얼굴로 보이면 안 된다. 출처와 갱신 방법은
                        public/assets/assistant/SOURCE.md.
                        onError 로 이모지로 되돌린다 — 파일이 없을 때 깨진
                        이미지 아이콘이 남는 것보다 낫다. */}
                    {m.role === 'assistant'
                      ? (m.sender === NOTICE_SENDER ? <Icon name="file" size={16} /> : <AssistantFace />)
                      : <Icon name="user" size={16} />}
                  </div>
                  <div className="hs-msg-body">
                    <div className="hs-msg-sender">{[m.sender, whenStr(m)].filter(Boolean).join(' · ')}</div>
                    <ChatBody text={m.text} role={m.role} />
                    {m.status && <div className="hs-msg-status" aria-live="polite">{m.status}</div>}
                    {m.linkJob && <ChatLinkJob job={m.linkJob} />}
                    {m.actions && m.actions.length > 0 && (
                      <div className="hs-msg-acts">
                        {m.actions.map(a => (
                          <button key={a} className="hs-chip" onClick={() => void boboAction(m, a)}
                                  disabled={a !== 'lite_once' && running}>{BOBO_ACTION_LABEL[a]}</button>
                        ))}
                      </div>
                    )}
                    {/* 기본 보보가 못 하는 부탁이었으면 할 수 있는 곳으로 가는 길을 붙인다. */}
                    {assistantLite.lite && m.role === 'assistant' && m.sender !== NOTICE_SENDER
                      && m.text !== '생각하는 중…' && !m.pending && !m.links
                      && (KB_INTENT.test(messages[i - 1]?.role === 'user' ? messages[i - 1].text : '') || m.text.includes('자료 넣기')) && (
                      <div className="hs-msg-acts">
                        <button className="hs-chip" onClick={openKbAdd}>＋ 위키에 자료 넣기</button>
                        <button className="hs-chip" onClick={() => openDelegate()}>프로젝트로 맡기기</button>
                      </div>
                    )}
                  </div>
                </div>
              ))}
              {/* 대기 말풍선(생각하는 중…)이 이미 있으면 겹쳐 그리지 않는다. */}
              {running && messages[messages.length - 1]?.role === 'user' && (
                <div className="hs-msg assistant">
                  <div className="hs-msg-avatar"><Icon name="clock" size={16} /></div>
                  <div className="hs-msg-body" style={{ color: C.muted2 }}>답을 쓰는 중…</div>
                </div>
              )}
              <div ref={chatEndRef} />
            </div>
          </div>

          {/* Quick chips — 셋 다 보보의 도구(위키 목록·결재함 조회)가 있어야 한다.
              기본 보보(Hermes 없음)에서는 답을 지어내게 되므로 숨긴다. */}
          <div className="hs-chips">
            {!assistantLite.lite && kbTotal !== 0 ? QUICK_CHIPS.map(c => (
              <button key={c.label} className="hs-chip" onClick={() => handleChip(c)} disabled={running}>
                {c.label}
              </button>
            )) : STARTER_CHIPS.map(c => (
              <button key={c.label} className="hs-chip" disabled={running && !c.action}
                      onClick={() => c.action === 'kb-add' ? openKbAdd()
                                   : c.action === 'projects' ? setActiveTab('projects')
                                   : send(c.prompt!, 'assistant')}>
                {c.label}
              </button>
            ))}
          </div>

          {/* 실패한 태스크로 가는 한 걸음.

              브리핑은 "태스크 1건 실패" 라고 **글자로만** 말하고 끝이었다.
              그 건을 열려면 ⠿ 메뉴 → 태스크 현황 → 빨간 '실패' 배지 →
              목록 항목, 네 번을 눌러야 했다. 그래서 10월 20일에 멈춘
              태스크를 열흘 동안 아무도 보지 않았다(실측 2026-10-30).
              사유는 데이터에 멀쩡히 적혀 있었다. 길이 없었을 뿐이다. */}
          {taskSummary.failed > 0 && (
            <div className="hs-chips">
              <button className="hs-chip hs-chip-alert"
                      onClick={() => {
                        const f = taskList
                          .filter(t => t.status === 'failed')
                          .sort((a, b) => String(b.updated_at || '').localeCompare(String(a.updated_at || '')))[0];
                        if (f) setDrawerTaskId(f.task_id);
                      }}>
                실패한 태스크 {taskSummary.failed}건 — 사유 보기
              </button>
            </div>
          )}


          {/* Chat input — 쓰는 만큼 늘고, 도구는 `+` 하나로 모았다. */}
          <div className="hs-composer">
            <textarea
              ref={textareaRef} data-tour="chat"
              className="hs-composer-text"
              rows={1}
              placeholder={delegateMode
                ? '조각보에 맡길 일을 적어 주세요 — 무엇을, 왜, 어디까지'
                : assistantUp === false
                  ? '보보가 꺼져 있습니다. 조각보를 다시 시작해 주세요(START.bat)'
                  : assistantLite.hint
                    ? assistantLite.hint
                    : assistantLite.lite
                      ? '보보에게 물어보세요. Hermes 가 없어 웹 검색·도구 없이 답합니다 (Enter 전송)'
                      : '보보에게 무엇이든… (Enter 전송 · Shift+Enter 줄바꿈)'}
              value={input}
              onChange={e => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
            />

            <div className="hs-composer-bar">
              {/* `+` — 첨부와 빠른 명령.
                  **대화 상대는 고르지 않는다.** 입력창은 늘 보보다. 부서에
                  일을 시키려면 보보에게 「조각보에 맡기기」 — 오케스트레이터가
                  계획을 세우고 부서에 나눈다(사장님이 그리신 구조). 전에는
                  보보에게 그 연결이 없어서 부서를 직접 골라야 했다. */}
              <div className="hs-plus-wrap">
                <button className={`hs-plus ${plusOpen ? 'open' : ''}`}
                        aria-label="첨부와 빠른 명령"
                        aria-expanded={plusOpen}
                        onClick={() => setPlusOpen(v => !v)}>
                  {plusOpen ? <Icon name="close" size={16} /> : <Icon name="plus" size={16} />}
                </button>

                {/* 파일 고르기 창. 메뉴 밖에 둔다 — 메뉴가 닫히며 사라지면
                    고르는 도중 입력 요소가 없어진다. */}
                <input ref={fileRef} type="file" hidden
                       accept=".pdf,.md,.txt,.csv,.json,.png,.jpg,.jpeg,.webp,.gif,.docx,.xlsx,.html"
                       onChange={e => { const f = e.target.files?.[0]; e.target.value = '';
                                        if (f) void attachFile(f); }} />

                {plusOpen && (
                  <>
                    <div className="hs-plus-backdrop" onClick={() => setPlusOpen(false)} />
                    <div className="hs-plus-menu" role="menu">
                      <button className="hs-plus-item"
                              onClick={() => { setPlusOpen(false); fileRef.current?.click(); }}>
                        <span className="hs-plus-ico"><Icon name="clip" /></span>
                        <span className="hs-plus-name">파일 첨부</span>
                        <span className="hs-plus-hint">PDF·그림·문서 · 25MB</span>
                      </button>

                      <div className="hs-plus-sep" />
                      <div className="hs-plus-head">
                        빠른 명령 <span>입력칸에 틀을 깔아 드립니다</span>
                      </div>
                      {/* 조각보 안에서 쓸모 있는 것만. 「조각보 현황」「결재 대기
                          보기」는 뺐다 — 이미 조각보 화면을 보고 계시고, 사장님
                          차례 버튼과 프로젝트 탭이 같은 것을 한 번에 보여 준다. */}
                      {/* 맡기기는 틀이 아니라 **모드**다 — 보내면 화면이 직접
                          프로젝트를 만든다(모델 라우팅을 거치지 않는다). */}
                      <button className={`hs-plus-item ${delegateMode ? 'on' : ''}`}
                              onClick={() => {
                                setDelegateMode(true);
                                setPlusOpen(false);
                                setTimeout(() => textareaRef.current?.focus(), 0);
                              }}>
                        <span className="hs-plus-ico"><Icon name="send" /></span>
                        <span className="hs-plus-name">조각보에 맡기기</span>
                        <span className="hs-plus-hint">부서에 나눔 · 착수는 결재</span>
                      </button>
                      {([['위키에서 찾아줘: ',           'search', '위키에서 찾기',   '개념·논문·인물'],
                         ['arXiv 에서 논문 찾아줘: ',     'file', 'arXiv 논문 찾기', '위키에 넣을지 판단'],
                         ['이 링크 읽고 요약해줘: ',       'link', '링크 읽고 요약',  '웹페이지·PDF 주소'],
                         ['이 글 사람답게 고쳐줘:\n',     'pencil', '글 다듬기',       'AI 티 걷어내기'],
                         ['이거 기억해줘: ',              'bookmark', '기억해 두기',     '약어·선호·설정']] as const).map(
                        ([text, icon, name, hint]) => (
                          <button key={name} className="hs-plus-item"
                                  onClick={() => {
                                    setInput(prev => prev ? `${text}${prev}` : text);
                                    setPlusOpen(false);
                                    setTimeout(() => textareaRef.current?.focus(), 0);
                                  }}>
                            <span className="hs-plus-ico"><Icon name={icon} /></span>
                            <span className="hs-plus-name">{name}</span>
                            <span className="hs-plus-hint">{hint}</span>
                          </button>
                        ))}
                    </div>
                  </>
                )}
              </div>

              {/* 맡기기 모드는 눈에 보여야 한다. 숨은 모드는 "왜 보보가 답을
                  안 하지?" 를 만든다. 로 풀면 다시 보보와 대화한다. */}
              {delegateMode && (
                <span className="hs-mode-chip" title="보내면 조각보에 프로젝트로 맡깁니다">
                  맡기기
                  <button aria-label="맡기기 모드 끄기" onClick={() => setDelegateMode(false)}><Icon name="close" size={14} /></button>
                </span>
              )}
              {delegateMode && delegateDept && (
                <span className="hs-mode-chip" title="계획의 산출물을 모두 이 부서가 맡습니다. 빼면 오케스트레이터가 나눕니다.">
                  {deptName(delegateDept)}
                  <button aria-label="부서 지정 빼기" onClick={() => setDelegateDept(null)}><Icon name="close" size={14} /></button>
                </span>
              )}
              {delegateMode && delegateKind === 'nodata' && (
                <span className="hs-mode-chip" title="위키를 조회하지 않고, 근거 자료 규칙 없이 요청한 형식대로 씁니다. 자료가 필요한 일이면 빼세요.">
                  자료 불필요
                  <button aria-label="자료 불필요 빼기" onClick={() => setDelegateKind(null)}><Icon name="close" size={14} /></button>
                </span>
              )}
              {!delegateMode && boboLabel && (
                <button className="hs-model-btn" title="보보와 대화할 모델 바꾸기 (사랑방 에이전트와는 따로입니다)"
                        aria-label={`보보 모델: ${boboLabel}. 바꾸기`} onClick={() => setBoboPick(true)}>
                  <Icon name="cpu" size={14} /><span>보보: {boboLabel}</span>
                </button>
              )}
              {delegateMode && (
                <button className="hs-model-btn" title="이번 일에 쓸 모델 고르기" onClick={() => setPickModel(true)}>
                  <Icon name="cpu" size={14} /><span>{jobModel?.label ?? '모델: 설정대로'}</span>
                </button>
              )}

              {/* 첨부한 파일. 보내기 전까지 여기 보이고 ✕ 로 뺄 수 있다. */}
              {attached.length > 0 && (
                <span className="hs-attached">
                  {attached.map(a => (
                    <span key={a.path} className="hs-attached-item" title={a.path}>
                      <Icon name={a.kind === 'image' ? 'image' : 'file'} size={14} /> {a.name.replace(/^\d{8}-\d{6}-/, '')}
                      <button aria-label="첨부 빼기"
                              onClick={() => setAttached(prev => prev.filter(x => x.path !== a.path))}><Icon name="close" size={14} /></button>
                    </span>
                  ))}
                </span>
              )}
              {attachBusy && <span className="hs-attached-busy">올리는 중…</span>}

              {/* 이름이 없어서 보조 기술에는 "버튼" 으로만 읽혔다 —
                  화면의 아이콘 버튼 중 유일하게 이름이 없었다. */}
              <button
                className="hs-send-btn"
                aria-label="보내기"
                title={running ? '앞의 답이 끝나면 보낼 수 있어요' : '보내기 (Enter)'}
                onClick={submit}
                disabled={running || (!input.trim() && !attached.length)}
              ><Icon name="arrowUp" size={18} /></button>
            </div>
          </div>
        </main>
      </div>}

      {/* CEO Override Modal */}
      {overrideTask && (
        <CeoOverrideModal
          task={{ id: overrideTask.task_id, title: overrideTask.instruction, dept: overrideTask.target_dept, status: overrideTask.status }}
          onClose={() => setOverrideTask(null)}
          onInject={async (taskId, command) => {
            await send(`[CEO 개입] 태스크 ${taskId}: ${command}`, overrideTask.target_dept);
          }}
        />
      )}

      {/* Modals */}
      {showMemory && (
        <MemoryModal onClose={() => setShowMemory(false)} />
      )}
      {showSetup && (
        <SetupModal onClose={() => setShowSetup(false)} onOpenModels={() => setShowModel(true)}
                    onFinished={() => setShowTour(true)} />
      )}
      {helpTopic && (
        <HelpModal topic={helpTopic} onClose={() => setHelpTopic(null)}
                   onOpenSetup={() => setShowSetup(true)}
                   onTour={() => { setActiveTab('main'); setShowTour(true); }} />
      )}
      {showTour && !showSetup && <FirstTour onDone={() => setShowTour(false)} />}
      {showModel && (
        <ModelModal
          onClose={() => { setShowModel(false); void loadBobo(); }}
          notify={pushNotif}
          localDefault={{ value: globalModel, onChange: m => void setGlobalModel(m) }}
        />
      )}
      {boboPick && (
        <ModelModal only="bobo" notify={pushNotif} onSaved={() => void loadBobo()}
                    onClose={() => { setBoboPick(false); void loadBobo(); }} />
      )}
      {pickModel && (
        <ModelModal
          onClose={() => setPickModel(false)}
          notify={pushNotif}
          pick={{ value: jobModel?.c ?? null,
                  onPick: (c, label) => setJobModel(c ? { c, label } : null) }}
        />
      )}
      {/* 대화 기록 — 세션함. 전에는 '새 대화' 가 localStorage 를 비울 뿐이라
          돌아갈 곳이 없었다. 이제 보보 세션을 열고 이어간다. */}
      {sessionsOpen && (
        <Suspense fallback={null}>
          <SessionsDrawer
            currentSid={assistantSid}
            onOpen={sid => void openSession(sid)}
            onNew={sid => {
              setAssistantSid(sid);
              setMessages([]);
            }}
            onCurrentDeleted={() => {
              // 지금 보던 대화를 지웠다. 세션 id 를 비워야 다음 질문이
              // **새 세션을 만든다** — 안 비우면 없는 세션에 말을 걸어
              // 404 가 나고, 사장님은 보보가 죽은 줄 안다.
              setAssistantSid('');
              setMessages([]);
            }}
            notify={pushNotif}
            onClose={() => setSessionsOpen(false)}
          />
        </Suspense>
      )}

      {showManage && (
        <ManageModal
          onClose={() => setShowManage(false)}
          agentCount={agents.length}
          globalModel={globalModel}
        />
      )}

      {/* Task Drawer */}
      {notifDetail && (
        <div className="hm-backdrop" onClick={() => setNotifDetail(null)}>
          <div className="hm-panel" style={{ maxWidth: 640 }} onClick={e => e.stopPropagation()}>
            <div className="hm-header">
              <span className="hm-title">{notifDetail.title}</span>
              <button className="hm-close" onClick={() => setNotifDetail(null)}><Icon name="close" size={14} /></button>
            </div>
            <pre style={{ margin: 0, padding: '16px 20px', whiteSpace: 'pre-wrap', wordBreak: 'break-word',
                          maxHeight: '70vh', overflowY: 'auto', fontSize: 13, lineHeight: 1.6,
                          fontFamily: 'inherit', color: 'var(--text)' }}>{notifDetail.text}</pre>
          </div>
        </div>
      )}
      <TaskDrawer taskId={drawerTaskId} onClose={() => setDrawerTaskId(null)}
        onOverride={t => {
          // 서랍을 닫고 개입 모달을 연다. 둘을 겹쳐 두면 Escape 한 번에
          // 어느 쪽이 닫히는지 사장님이 알 수 없다.
          setDrawerTaskId(null);
          setOverrideTask({
            task_id: t.task_id, instruction: t.instruction,
            target_dept: t.target_dept, status: t.status,
          } as TaskItem);
        }} />

      {/* 상단 우측 실시간 알림 토스트 */}
      {recentNotif && (
        <div className="nb-toast-wrap">
          <div className={`nb-toast nb-toast-${recentNotif.type}`} role="button" tabIndex={0}
        onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); recentNotif.link?.(); setRecentNotif(null); setShowNotifications(true); } }} onClick={() => { recentNotif.link?.(); setRecentNotif(null); setShowNotifications(true); }}>
            <span className="nb-toast-icon">
              <Icon name={({ info: 'info', success: 'check', warning: 'alert', error: 'close' } as const)[recentNotif.type]} size={15} />
            </span>
            <span className="nb-toast-msg">{recentNotif.message}</span>
            <button className="nb-toast-close" onClick={e => { e.stopPropagation(); setRecentNotif(null); }}><Icon name="close" size={14} /></button>
          </div>
        </div>
      )}

      {/* Toast (기존 — 내부 시스템용 유지) */}
      <ToastContainer toasts={toasts} onDismiss={id => setToasts(prev => prev.filter(t => t.id !== id))} />
    </div>
  );
}

/* ═══════════════════════════════════════════════════════════ */

export default function App() {
  return (
    <Routes>
      <Route path="/"      element={<MainScreen />} />
      <Route path="/office" element={<OfficeWrapper />} />
      <Route path="*"      element={<MainScreen />} />
    </Routes>
  );
}

function OfficeWrapper() {
  const navigate = useNavigate();
  return (
    <div style={{ height: '100vh', display: 'flex', flexDirection: 'column', background: C.bg2 }}>
      <div style={{
        display: 'flex', alignItems: 'center', gap: 12,
        padding: '8px 16px',
        background: C.bg2,
        borderBottom: '1px solid rgba(var(--fg-rgb),0.07)',
      }}>
        <button
          onClick={() => navigate('/')}
          style={{
            background: 'none', border: '1px solid rgba(var(--fg-rgb),0.12)',
            borderRadius: 6, color: C.muted2, fontSize: 13,
            padding: '4px 12px', cursor: 'pointer',
          }}
        >← 돌아가기</button>
        <span style={{ fontSize: 13, color: C.muted2 }}>가상 오피스</span>
      </div>
      {/* minHeight: 0 이 없으면 flex 아이템이 내용 높이 밑으로 줄어들지 않는다.
          안쪽 height:100% 가 갈 곳을 잃어 오피스가 화면 밖으로 자랐다. */}
      <div style={{ flex: 1, minHeight: 0 }}>
        <Suspense fallback={<div className="hs-lazy-fallback"><span className="hs-lazy-spinner" />가상 오피스를 불러오는 중…</div>}>
          <VirtualOffice />
        </Suspense>
      </div>
    </div>
  );
}
