/* 사랑방 — 사용자와 AI 에이전트들이 메신저처럼 한 방에서 이야기한다 (2026-12-07).
 *
 * 셋톡 1차판(판 단위 결정 검토 폼)을 사장님 요청으로 대화방으로 바꿨다.
 *  - 기본 에이전트 둘(가람·나래)이 있는 방이 열린다. 사용자는 화면을 보고 끼어든다.
 *  - 사용자가 말하면: 모두 서로 안 보고 첫 답 → 한 명씩 이어 말하기(할 말 없으면 패스, 모두 패스하거나
 *    세 바퀴면 끝) → 마무리. 답하는 중에도 끼어들기·초대가 되고, 쓰는 중인 글이 흐른다.
 *    @이름 으로 부르거나 그 에이전트의 말에 답장하면 그 에이전트만 답한다.
 *  - 메신저처럼(2차, 12-07 "카톡과 차이를 못 찾을 정도"): 얼굴을 누르면 프로필 카드(모델 바로 바꾸기),
 *    답장·복사, 날짜 줄, 같은 분 안의 말은 시각을 한 번만, @자동완성, 아래에 새 메시지 알림,
 *    방 목록의 안 읽은 수, 응답하지 않은 에이전트는 '다시 시도'·'모델 바꾸기'.
 *  - 모델 고르기는 지금 쓸 수 있는 것만 누를 수 있다(서버 sarangbang.models: 라우터의 가용 여부 +
 *    사랑방이 최근 겪은 한도·연결 실패). 고르면 짧게 한 번 불러 보고 된 뒤에 바꾼다.
 * 서버: bridge/sarangbang.py. 색은 CSS 변수만(styles/sarangbang.css).
 */
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { api, sb, type ModelChoice, type SbFile, type SbAgent, type SbMessage, type SbModelGroup, type SbPersona, type SbRoom,
         type SbRoomRow, type SbStatRow, type SbSummaryRow } from '../api';
import Icon from './Icon';
import { CHARACTERS, faceIndex } from './AgentFace';
import '../styles/sarangbang.css';
import { av } from '../assetUrl';

export const NAME = '사랑방';      // 서버 sarangbang.NAME 과 같이 바꾼다

interface Props { notify: (kind: 'info' | 'error', text: string) => void }
type Apply = (r: (SbRoom & { error?: string }) | null) => boolean;

const hhmm = (iso: string) => iso.slice(11, 16);
const ago = (iso: string) => Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
const WEEK = ['일', '월', '화', '수', '목', '금', '토'];
const dayLine = (iso: string) => {
  const d = new Date(iso.slice(0, 10) + 'T00:00:00');
  return `${d.getFullYear()}년 ${d.getMonth() + 1}월 ${d.getDate()}일 ${WEEK[d.getDay()]}요일`;
};
const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
const listTime = (iso: string) => (!iso ? '' : iso.slice(0, 10) === today() ? hhmm(iso)
  : `${Number(iso.slice(5, 7))}.${Number(iso.slice(8, 10))}`);
/** 이름 뒤 조사: 받침이 있으면 앞, 없으면 뒤 (가람이, 나래가) */
const josa = (name: string, withB: string, without: string) => {
  const c = name.charCodeAt(name.length - 1);
  return name + (c >= 0xac00 && c <= 0xd7a3 && (c - 0xac00) % 28 !== 0 ? withB : without);
};
const where = (a: Pick<SbAgent, 'provider'>) => (a.provider === 'ollama' ? '로컬' : '클라우드');

/* 안 읽은 수 — 방마다 마지막으로 본 메시지 수를 이 브라우저에 둔다 */
const SEEN_KEY = 'sb-seen';
const readSeen = (): Record<string, number> => { try { return JSON.parse(localStorage.getItem(SEEN_KEY) || '{}'); } catch { return {}; } };
const writeSeen = (s: Record<string, number>) => { try { localStorage.setItem(SEEN_KEY, JSON.stringify(s)); } catch { /* 저장 안 돼도 된다 */ } };

/** 메시지 안의 **굵게** 와 줄바꿈만 그린다. 그 밖의 마크다운은 글자 그대로. */
// 첨부: 서버 /api/upload 와 같은 한도·형식
const MAX_FILES = 6;
const MAX_BYTES = 25 * 1024 * 1024;
const ACCEPT = 'image/png,image/jpeg,image/webp,image/gif,.pdf,.md,.txt,.csv,.json,.docx,.xlsx,.html';
type Pending = { key: string; label: string; size: number; kind: 'image' | 'file'; preview?: string; name?: string };
const kb = (n: number) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)}MB` : `${Math.max(1, Math.round(n / 1024))}KB`);

function Inline({ text }: { text: string }) {
  const parts = text.split(/(\*\*[^*\n]+\*\*)/g);
  return <>{parts.map((p, i) => p.startsWith('**') && p.endsWith('**') && p.length > 4
    ? <b key={i}>{p.slice(2, -2)}</b> : <span key={i}>{p}</span>)}</>;
}

function Avatar({ a, size = 34 }: { a: (Pick<SbAgent, 'name' | 'color'> & { avatar?: number | null }) | undefined; size?: number }) {
  // 사무실과 같은 전통 캐릭터 얼굴. 바탕은 에이전트 색(테마 변수)
  return <span className={`sb-av face c${(a?.color ?? 0) % 6}`} style={{ width: size, height: size }} aria-hidden="true">
    <img src={av(`/assets/avatars/face_${faceIndex(a?.name ?? '?', a?.avatar)}.png`)} alt="" draggable={false} />
  </span>;
}

export default function SarangbangTab({ notify }: Props) {
  const [rooms, setRooms] = useState<SbRoomRow[]>([]);
  const [lib, setLib] = useState<SbAgent[]>([]);
  const [personas, setPersonas] = useState<Record<string, SbPersona>>({});
  const [maxMembers, setMaxMembers] = useState(4);
  const [noModel, setNoModel] = useState('');   // 쓸 수 있는 모델이 하나도 없을 때의 안내(처음 설치)
  const [openId, setOpenId] = useState<string | null>(null);
  const [room, setRoom] = useState<SbRoom | null>(null);
  const [panel, setPanel] = useState(false);
  const [kick, setKick] = useState(0);     // 말을 보낸 뒤 빠른 다시 읽기를 바로 시작하게
  const [seen, setSeen] = useState<Record<string, number>>(readSeen);

  const loadMeta = useCallback(async () => {
    const m = await sb.meta();
    if (m && 'agents' in m) { setLib(m.agents); setPersonas(m.personas); setMaxMembers(m.max_members); setNoModel(m.no_model || ''); }
  }, []);
  const loadRooms = useCallback(async () => {
    const r = await sb.rooms();
    if (r?.rooms) {
      setRooms(r.rooms);
      // 처음 보는 방은 지금까지를 읽은 것으로 친다(처음 열자마자 숫자가 쌓여 보이지 않게)
      setSeen(s => {
        const n = { ...s }; let changed = false;
        for (const x of r.rooms) if (!(x.id in n)) { n[x.id] = x.count; changed = true; }
        if (changed) writeSeen(n);
        return changed ? n : s;
      });
    }
  }, []);
  useEffect(() => { void loadMeta(); void loadRooms(); }, [loadMeta, loadRooms]);
  // 다른 방에서 대화가 이어지면 목록의 안 읽은 수가 늘도록 가끔 다시 읽는다
  useEffect(() => { const t = window.setInterval(() => void loadRooms(), 10000); return () => window.clearInterval(t); }, [loadRooms]);

  // 방을 열면 읽고, 답하는 중이면 자주 다시 읽는다.
  const busyRef = useRef(false);
  useEffect(() => {
    if (!openId) { setRoom(null); return; }
    let stop = false; let timer: number | undefined;
    const tick = async () => {
      const r = await sb.room(openId);
      if (stop) return;
      if (r && 'id' in r) {
        setRoom(r);
        if (busyRef.current && !r.busy) void loadRooms();
        busyRef.current = r.busy;
      }
      // 답하는 중에는 글자가 흐르는 게 보이도록 자주 읽는다(서버는 메모리에서 준다)
      timer = window.setTimeout(tick, r && 'busy' in r && r.busy ? 450 : 8000);
    };
    void tick();
    return () => { stop = true; if (timer) window.clearTimeout(timer); };
  }, [openId, loadRooms, kick]);

  // 열어 둔 방은 읽은 것으로
  useEffect(() => {
    if (!room) return;
    setSeen(s => {
      if (s[room.id] === room.messages.length) return s;
      const n = { ...s, [room.id]: room.messages.length };
      writeSeen(n);
      return n;
    });
  }, [room?.id, room?.messages.length]);         // eslint-disable-line react-hooks/exhaustive-deps

  const apply: Apply = r => {
    if (!r) { notify('error', '서버에 닿지 않았습니다'); return false; }
    if (r.error) { notify('error', r.error); return false; }
    setRoom(r); busyRef.current = r.busy;
    if (r.busy) setKick(k => k + 1);
    return true;
  };

  const newRoom = async () => {
    // 아직 한마디도 없는 방이 있으면 그 방을 연다. 누를 때마다 빈 「새 대화」가 쌓였다.
    const blank = rooms.find(x => x.count === 0 && !x.busy);
    if (blank) { setOpenId(blank.id); setPanel(false); return; }
    const r = await sb.newRoom();
    if (r && !r.error) { setOpenId(r.id); setRoom(r); void loadRooms(); }
    else notify('error', r?.error ?? '방을 만들지 못했습니다');
  };

  return (
    <div className={`sb-root ${openId ? 'open' : ''}`}>
      <aside className="sb-side">
        <div className="sb-side-head">
          <b>{NAME}</b>
          <button className="sb-btn primary sm" onClick={() => void newRoom()}>
            <Icon name="plus" size={14} /> 새 대화
          </button>
        </div>
        {noModel && <div className="sb-nomodel" role="status">{noModel}</div>}
        <div className="sb-rooms">
          {rooms.length === 0 && <p className="sb-empty">아직 대화가 없습니다. 새 대화를 열어 보세요.</p>}
          {rooms.map(r => {
            const unread = r.id === openId ? 0 : Math.max(0, r.count - (seen[r.id] ?? r.count));
            return (
              <button key={r.id} className={`sb-room ${r.id === openId ? 'on' : ''}`} onClick={() => { setOpenId(r.id); setPanel(false); }}>
                <span className="sb-room-top">
                  <span className="sb-room-title">{r.title}</span>
                  <span className="sb-room-time">{listTime(r.updated)}</span>
                </span>
                <span className="sb-room-bottom">
                  <span className={`sb-room-last ${r.busy ? 'busy' : ''}`}>{r.busy ? '대화가 이어지는 중…' : (r.last || '아직 말이 없습니다')}</span>
                  {unread > 0 && <span className="sb-badge" aria-label={`안 읽은 메시지 ${unread}개`}>{unread > 99 ? '99+' : unread}</span>}
                </span>
              </button>
            );
          })}
        </div>
      </aside>

      <section className="sb-main">
        {!room && (
          <div className="sb-welcome">
            <img className="sb-banner" src="/brand/sarangbang-banner.webp" width={1800} height={700}
                 alt="한옥 사랑방에서 찻상을 두고 웃으며 이야기하는 보보와 친구들" />
            <p><b>{NAME}</b>은 AI 에이전트 여럿과 한 방에서 이야기하는 곳입니다.</p>
            <p>내가 말하면 에이전트들이 먼저 각자 답하고, 그다음 한 명씩 서로의 말에 반론이나 보탤 것을 말합니다.
               할 말이 없어질 때까지(최대 세 바퀴) 이어지고, 끝에 한 명이 결론을 마무리합니다.
               도중에 말을 보내거나 에이전트를 초대해도 됩니다. <code>@이름</code>으로 부르거나 그 에이전트의 말에 답장하면 그 에이전트만 답합니다.</p>
            <table className="sb-vs">
              <caption>{NAME}과 프로젝트는 하는 일이 다릅니다</caption>
              <thead><tr><th /><th>{NAME}</th><th>프로젝트</th></tr></thead>
              <tbody>
                <tr><th>무엇을</th><td>생각을 나누고 의견을 듣는다</td><td>일을 맡겨 결과물을 받는다</td></tr>
                <tr><th>누가</th><td>내가 고른 에이전트 2~{maxMembers}명이 말로</td><td>부서들이 초안, 검사, 검토, 근거 대조를 거쳐</td></tr>
                <tr><th>끝에</th><td>결론, 남은 이견, 내가 정할 것</td><td>검토를 통과한 문서·코드 산출물과 결재</td></tr>
                <tr><th>바깥 일</th><td>하지 않는다(검색·파일 쓰기 없음)</td><td>결재를 거쳐 한다</td></tr>
              </tbody>
            </table>
            <p className="sb-vs-tip">이야기하다 할 일이 정해지면 대화의 <b>정리</b>에서 <b>프로젝트로 맡기기</b>를 누르세요.</p>
            <button className="sb-btn primary" onClick={() => void newRoom()}>새 대화 열기</button>
          </div>
        )}
        {room && (
          <Chat room={room} lib={lib} personas={personas} maxMembers={maxMembers}
                onBack={() => { setOpenId(null); setPanel(false); }}
                onSettings={() => setPanel(p => !p)} apply={apply} notify={notify} reloadLib={loadMeta} />
        )}
        {room && panel && (
          <Settings room={room} lib={lib} personas={personas} maxMembers={maxMembers} notify={notify}
                    onClose={() => setPanel(false)} apply={apply}
                    reloadLib={loadMeta}
                    onDeleted={() => { setPanel(false); setOpenId(null); void loadRooms(); }} />
        )}
      </section>
    </div>
  );
}

/* ── 대화창 ─────────────────────────────────────────────────────────── */
function Chat({ room, lib, personas, maxMembers, onBack, onSettings, apply, notify, reloadLib }: {
  room: SbRoom; lib: SbAgent[]; personas: Record<string, SbPersona>; maxMembers: number;
  onBack: () => void; onSettings: () => void; apply: Apply; notify: Props['notify']; reloadLib: () => Promise<void>;
}) {
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [reply, setReply] = useState<SbMessage | null>(null);
  const [card, setCard] = useState<{ id: string; model?: boolean } | null>(null);
  const [compare, setCompare] = useState(false);       // 참가자 비교 표
  const [mention, setMention] = useState(0);            // @자동완성에서 고른 줄
  const [fresh, setFresh] = useState(0);                // 아래에 쌓인 새 메시지 수(위로 올려 읽는 중일 때)
  const [files, setFiles] = useState<Pending[]>([]);    // 보내기 전 첨부
  const [drag, setDrag] = useState(false);
  const [view, setView] = useState<SbFile | null>(null); // 크게 보는 사진
  const fileRef = useRef<HTMLInputElement>(null);
  const [, force] = useState(0);
  const listRef = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const taRef = useRef<HTMLTextAreaElement>(null);
  const byId = useMemo(() => Object.fromEntries([...lib, ...room.member_agents].map(a => [a.id, a])), [lib, room.member_agents]);

  // 맨 아래에 있었으면 새 말이 올 때 따라 내려간다. 위로 올려 읽는 중이면 두고 '새 메시지'를 센다.
  const onScroll = () => {
    const el = listRef.current;
    if (!el) return;
    stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    if (stick.current) setFresh(0);
  };
  const toBottom = () => {
    const el = listRef.current;
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
    stick.current = true; setFresh(0);
  };
  const prevLen = useRef(room.messages.length);
  useLayoutEffect(() => {
    const el = listRef.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
    const added = room.messages.length - prevLen.current;
    if (added > 0 && !stick.current) setFresh(f => f + added);
    prevLen.current = room.messages.length;
  }, [room.messages.length, Object.keys(room.typing).length,
      Object.values(room.drafts ?? {}).reduce((n, s) => n + s.length, 0)]);
  useEffect(() => {
    stick.current = true; setFresh(0); setReply(null); setCard(null); prevLen.current = room.messages.length;
    const el = listRef.current; if (el) el.scrollTop = el.scrollHeight;
  }, [room.id]);                                       // eslint-disable-line react-hooks/exhaustive-deps
  const follow = useCallback(() => {
    const el = listRef.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, []);

  // 새로 도착한 말은 화면에 이미 흘러나온 글자 다음부터 타자 치듯 풀어 보인다.
  // 모델은 생각을 마친 뒤 1~2초에 글을 쏟아내서, 읽는 간격(0.45초)으로는 흐름이 거의 안 보인다(12-07 실측).
  // 방을 열 때 이미 있던 말은 그대로 둔다.
  const starts = useRef<{ room: string; at: Record<string, number> }>({ room: '', at: {} });
  const lastDraft = useRef<Record<string, string>>({});
  if (starts.current.room !== room.id) {
    starts.current = { room: room.id, at: Object.fromEntries(room.messages.map(m => [m.id, m.text.length])) };
    lastDraft.current = {};
  }
  const still = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  for (const m of room.messages) {
    if (m.id in starts.current.at) continue;
    const d = m.kind === 'agent' ? lastDraft.current[m.agent] ?? '' : '';
    starts.current.at[m.id] = m.kind !== 'agent' || still ? m.text.length : (m.text.startsWith(d) ? d.length : 0);
    if (m.kind === 'agent') delete lastDraft.current[m.agent];
  }
  for (const [aid, d] of Object.entries(room.drafts ?? {})) lastDraft.current[aid] = d;

  // 입력 중 표시의 초를 1초마다 갱신
  useEffect(() => {
    if (!room.busy) return;
    const t = window.setInterval(() => force(x => x + 1), 1000);
    return () => window.clearInterval(t);
  }, [room.busy]);

  // 입력창 높이를 내용에 맞춘다(최대 5줄쯤)
  useLayoutEffect(() => {
    const ta = taRef.current;
    if (ta) { ta.style.height = 'auto'; ta.style.height = Math.min(ta.scrollHeight, 132) + 'px'; }
  }, [text]);

  // @자동완성: 커서 앞이 '@글자' 이면 그 글자로 시작하는 참가자를 띄운다
  const at = /(^|\s)@([^\s@]*)$/.exec(text);
  const cands = at ? room.member_agents.filter(a => a.name.startsWith(at[2])) : [];
  useEffect(() => setMention(0), [at?.[2]]);           // eslint-disable-line react-hooks/exhaustive-deps
  const putMention = (name: string) => {
    setText(t => t.replace(/(^|\s)@([^\s@]*)$/, `$1@${name} `));
    taRef.current?.focus();
  };

  // 첨부: 고르기·붙여넣기·끌어 놓기 모두 여기로. 올리는 즉시 서버에 두고 이름만 들고 있다.
  const addFiles = async (list: FileList | File[]) => {
    const arr = Array.from(list);
    if (!arr.length) return;
    if (files.length + arr.length > MAX_FILES) { notify('error', `한 번에 ${MAX_FILES}개까지 보낼 수 있습니다`); return; }
    for (const f of arr) {
      if (f.size > MAX_BYTES) { notify('error', `${f.name}: 25MB 를 넘습니다`); continue; }
      const key = `${f.name}-${f.size}-${Date.now()}`;
      const isImg = f.type.startsWith('image/');
      const label = f.name && f.name !== 'image.png' ? f.name : `사진 ${hhmm(new Date().toISOString())}.png`;
      setFiles(x => [...x, { key, label, size: f.size, kind: isImg ? 'image' : 'file',
                              preview: isImg ? URL.createObjectURL(f) : undefined }]);
      const r = await api.upload(f);
      if (!r || r.error || !r.name) {
        notify('error', `${label}: ${r?.error ?? '올리지 못했습니다'}`);
        setFiles(x => x.filter(y => y.key !== key));
      } else {
        setFiles(x => x.map(y => (y.key === key ? { ...y, name: r.name } : y)));
      }
    }
  };
  const dropFile = (key: string) => setFiles(x => {
    const y = x.find(z => z.key === key);
    if (y?.preview) URL.revokeObjectURL(y.preview);
    return x.filter(z => z.key !== key);
  });
  const uploading = files.some(f => !f.name);

  const send = async () => {
    const t = text.trim();
    if ((!t && !files.length) || sending || uploading) return;   // 답하는 중에도 끼어들 수 있다 — 다음 차례부터 반영
    setSending(true);
    stick.current = true;
    const ok = apply(await sb.say(room.id, t, reply?.id ?? '', files.map(f => ({ name: f.name!, label: f.label }))));
    setSending(false);
    if (ok) {
      setText(''); setReply(null);
      files.forEach(f => f.preview && URL.revokeObjectURL(f.preview));
      setFiles([]);
    }
  };
  const call = (name: string) => {
    setText(t => (t.includes(`@${name}`) ? t : `@${name} ${t}`));
    taRef.current?.focus();
  };
  const startReply = (m: SbMessage) => { setReply(m); taRef.current?.focus(); };
  const copy = async (m: SbMessage) => {
    try { await navigator.clipboard.writeText(m.text); notify('info', '복사했습니다'); }
    catch { notify('error', '복사하지 못했습니다'); }
  };
  const retry = async (aid: string) => { stick.current = true; apply(await sb.retry(room.id, aid)); };
  const setMembers = async (ids: string[]) => apply(await sb.members(room.id, ids));

  const cardAgent = card ? byId[card.id] : undefined;
  const stages = ['first', 'follow', 'close'] as const;

  return (
    <div className={`sb-chat ${drag ? 'drag' : ''}`}
         onDragOver={e => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); setDrag(true); } }}
         onDragLeave={e => { if (e.currentTarget === e.target) setDrag(false); }}
         onDrop={e => { if (e.dataTransfer.files.length) { e.preventDefault(); setDrag(false); void addFiles(e.dataTransfer.files); } }}>
      {drag && <div className="sb-dropzone" aria-hidden="true"><Icon name="clip" size={22} /> 여기에 놓으면 첨부합니다</div>}
      <header className="sb-head">
        <button className="sb-icon sb-back" onClick={onBack} aria-label="대화 목록"><Icon name="arrowRight" size={18} style={{ transform: 'rotate(180deg)' }} /></button>
        <div className="sb-head-faces" aria-hidden="true">
          {room.member_agents.slice(0, 4).map(a => <Avatar key={a.id} a={a} size={22} />)}
        </div>
        <div className="sb-head-main">
          <div className="sb-head-title">{room.title}</div>
          <div className="sb-head-sub">
            <span>
              {room.member_agents.map((a, i) => (
                <span key={a.id}>{i > 0 && ', '}<button className="sb-link" onClick={() => setCard({ id: a.id })}>{a.name}</button></span>
              ))}, 나 ({room.member_agents.length + 1}명)
            </span>
            <span className={`sb-privacy ${room.privacy}`}
                  title={room.privacy === 'local' ? '모든 에이전트가 이 PC 의 로컬 모델입니다'
                         : `이 방의 대화는 클라우드 모델로 전송됩니다(${room.cloud.join(', ')}). 개인적인 내용은 넣지 마세요.`}>
              {room.privacy === 'local' ? 'PC 안에서만' : '클라우드로 전송'}
            </span>
          </div>
        </div>
        <button className="sb-btn sm" disabled={room.busy || !room.messages.some(m => m.kind === 'agent')}
                title="합의, 쟁점, 확인할 사실, 내가 정할 것으로 묶습니다"
                onClick={async () => apply(await sb.summary(room.id))}>정리</button>
        <button className="sb-btn sm" disabled={!room.messages.some(m => m.kind === 'agent')}
                title="참가자(모델)마다 답한 수, 걸린 시간, 계산 확인, 패스를 한 표로 봅니다"
                onClick={() => setCompare(true)}>비교</button>
        <button className="sb-icon" onClick={onSettings} aria-label="방 설정과 초대" title="방 설정과 초대"><Icon name="users" size={18} /></button>
      </header>

      <div className="sb-msgs" ref={listRef} onScroll={onScroll}>
        {room.messages.length === 0 && (
          <div className="sb-sys">{room.member_agents.map(a => a.name).join(', ')}님이 기다리고 있습니다. 하고 싶은 이야기를 꺼내 보세요.</div>
        )}
        {room.messages.map((m, i) => {
          const prev = room.messages[i - 1];
          const next = room.messages[i + 1];
          const newDay = !prev || prev.at.slice(0, 10) !== m.at.slice(0, 10);
          const same = (a?: SbMessage, b?: SbMessage) => !!a && !!b && a.kind === b.kind && a.agent === b.agent
            && a.at.slice(0, 16) === b.at.slice(0, 16) && (a.kind === 'agent' || a.kind === 'user');
          return (
            <div key={m.id} className="sb-item">
              {newDay && <div className="sb-day"><span>{dayLine(m.at)}</span></div>}
              <Msg m={m} agent={byId[m.agent]}
                   cont={!newDay && same(prev, m) && m.phase !== 'close'}
                   showTime={!same(m, next) || next?.phase === 'close'}
                   start={starts.current.at[m.id] ?? m.text.length} onTick={follow}
                   onReply={startReply} onCopy={copy} onFace={id => setCard({ id })}
                   onRetry={room.busy ? undefined : retry} onModel={id => setCard({ id, model: true })} onView={setView}
                   title={room.title} notify={notify}
                   inRoom={!!(m.about && room.members.includes(m.about))} />
            </div>
          );
        })}
        {Object.entries(room.typing).map(([id, since]) => {
          const draft = room.drafts?.[id];
          return (
            <div key={id} className="sb-row agent">
              {id === 'clerk' || id === 'reader' ? <span className="sb-av clerk" aria-hidden="true"><Icon name={id === 'reader' ? 'image' : 'file'} size={15} /></span>
                              : <button className="sb-face" onClick={() => setCard({ id })} aria-label={`${byId[id]?.name} 프로필`}><Avatar a={byId[id]} /></button>}
              <div className="sb-col">
                <div className="sb-name">{id === 'clerk' ? '정리' : id === 'reader' ? '사진 읽기' : byId[id]?.name}
                  {room.stage === 'close' && id !== 'clerk' && <span className="sb-tag">마무리</span>}</div>
                {draft
                  ? <div className="sb-bubble live"><Inline text={draft} /><span className="sb-caret" aria-hidden="true" /></div>
                  : <div className="sb-bubble typing"><span /><span /><span /></div>}
                <div className="sb-meta">{id === 'clerk' ? '대화를 정리하는 중' : id === 'reader' ? '이 PC 의 로컬 모델이 사진을 글로 옮기는 중' : draft ? '쓰는 중' : '생각하는 중'} {ago(since)}초</div>
              </div>
            </div>
          );
        })}
      </div>

      {fresh > 0 && (
        <button className="sb-fresh" onClick={toBottom}>
          <Icon name="chevronDown" size={14} /> 새 메시지 {fresh}개
        </button>
      )}

      {room.busy && room.stage && room.stage !== 'called' && room.stage !== 'read' && (
        <div className="sb-progress" role="status">
          {stages.map(s => (
            <span key={s} className={room.stage === s ? 'on' : (stages.indexOf(room.stage as typeof s) > stages.indexOf(s) ? 'done' : '')}>
              {s === 'first' ? '각자 첫 답' : s === 'follow' ? `이어 말하기${room.stage === 'follow' && room.round ? ` ${room.round}/${room.max_rounds}바퀴` : ''}` : '마무리'}
            </span>
          ))}
          <small>모두 할 말이 없으면 일찍 끝납니다. 지금 말을 보내면 다음 차례부터 반영합니다. 길어지면 멈추기로 바로 끊을 수 있습니다.</small>
        </div>
      )}

      <footer className="sb-compose">
        {reply && (
          <div className="sb-replying">
            <Icon name="arrowUp" size={13} style={{ transform: 'rotate(-90deg)' }} />
            <span><b>{reply.kind === 'user' ? '내 말' : reply.name}</b>에게 답장
              {reply.kind === 'agent' && <small> ({josa(reply.name ?? '', '이', '가')} 답합니다)</small>}
              <em>{reply.text.slice(0, 80)}</em></span>
            <button className="sb-icon" onClick={() => setReply(null)} aria-label="답장 취소"><Icon name="close" size={14} /></button>
          </div>
        )}
        {cands.length > 0 && (
          <ul className="sb-mentions" role="listbox" aria-label="부를 에이전트">
            {cands.map((a, i) => (
              <li key={a.id} role="option" aria-selected={i === mention}>
                <button className={i === mention ? 'on' : ''} onMouseDown={e => { e.preventDefault(); putMention(a.name); }}>
                  <Avatar a={a} size={22} /> <b>{a.name}</b> <small>{personas[a.persona]?.label}, {a.model}</small>
                </button>
              </li>
            ))}
          </ul>
        )}
        {files.length > 0 && (
          <ul className="sb-pending" aria-label="보낼 첨부">
            {files.map(f => (
              <li key={f.key} className={f.name ? '' : 'up'}>
                {f.preview ? <img src={f.preview} alt="" /> : <Icon name="file" size={16} />}
                <span><b>{f.label}</b><small>{f.name ? kb(f.size) : '올리는 중'}</small></span>
                <button className="sb-icon" onClick={() => dropFile(f.key)} aria-label={`${f.label} 빼기`}><Icon name="close" size={12} /></button>
              </li>
            ))}
            {room.privacy !== 'local' && files.some(f => f.kind === 'file') && (
              <li className="sb-pending-note">파일 본문이 이 방의 클라우드 모델로 전송됩니다. 사진은 이 PC 에서 글로 옮긴 설명만 갑니다.</li>
            )}
          </ul>
        )}
        <div className="sb-calls">
          {room.member_agents.map(a => (
            <button key={a.id} className="sb-chip" onClick={() => call(a.name)} title={`${a.name}만 부르기`}>@{a.name}</button>
          ))}
        </div>
        <div className="sb-input">
          <input ref={fileRef} type="file" multiple hidden accept={ACCEPT}
                 onChange={e => { if (e.target.files) void addFiles(e.target.files); e.target.value = ''; }} />
          <button className="sb-icon sb-clip" onClick={() => fileRef.current?.click()} aria-label="사진, 파일 보내기"
                  title="사진, 파일 보내기 (붙여넣기, 끌어 놓기도 됩니다)"><Icon name="clip" size={18} /></button>
          <textarea ref={taRef} rows={1} value={text}
                    onPaste={e => {
                      const fs = Array.from(e.clipboardData.files);
                      if (fs.length) { e.preventDefault(); void addFiles(fs); }
                    }}
                    placeholder={room.busy ? '끼어들기: 다음 차례부터 반영합니다. @이름으로 부르면 그 사람이 먼저 답합니다' : '메시지 입력 (Enter 보내기, Shift+Enter 줄바꿈)'}
                    onChange={e => setText(e.target.value)}
                    onKeyDown={e => {
                      if (e.nativeEvent.isComposing) return;
                      if (cands.length > 0) {
                        if (e.key === 'ArrowDown') { e.preventDefault(); setMention(i => (i + 1) % cands.length); return; }
                        if (e.key === 'ArrowUp') { e.preventDefault(); setMention(i => (i - 1 + cands.length) % cands.length); return; }
                        if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); putMention(cands[mention]?.name ?? cands[0].name); return; }
                      }
                      if (e.key === 'Escape' && reply) { setReply(null); return; }
                      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void send(); }
                    }} />
          {room.busy && (
            <button className="sb-btn danger sb-stop" onClick={async () => { apply(await sb.cancel(room.id)); }}
                    title="쓰는 중인 답을 바로 끊고 다음 차례로 넘어가지 않습니다. 이미 쓴 글까지만 남습니다"
                    aria-label="대화 멈추기"><span className="sb-stop-sq" aria-hidden="true" />멈추기</button>
          )}
          <button className="sb-btn primary" disabled={(!text.trim() && !files.length) || sending || uploading} onClick={() => void send()} aria-label="보내기">
            <Icon name="send" size={16} />
          </button>
        </div>
      </footer>

      {view && (
        <div className="sb-modal-back sb-lightbox" onClick={() => setView(null)} role="dialog" aria-label={view.label}>
          <figure onClick={e => e.stopPropagation()}>
            <img src={sb.fileUrl(view.name)} alt={view.label} />
            <figcaption>
              <b>{view.label}</b>
              {view.caption && <span>에이전트가 받은 설명: {view.caption}</span>}
              <a className="sb-btn sm" href={sb.fileUrl(view.name)} download={view.label}>내려받기</a>
              <button className="sb-btn sm" onClick={() => setView(null)}>닫기</button>
            </figcaption>
          </figure>
        </div>
      )}
      {compare && <Compare room={room} busy={room.busy} onClose={() => setCompare(false)} />}
      {cardAgent && (
        <ProfileCard agent={cardAgent} personas={personas} inRoom={room.members.includes(cardAgent.id)}
                     canInvite={room.members.length < maxMembers} canKick={room.members.length > 1}
                     openModel={!!card?.model} notify={notify}
                     onClose={() => setCard(null)}
                     onCall={() => { call(cardAgent.name); setCard(null); }}
                     onEdit={() => { setCard(null); onSettings(); }}
                     onKick={async () => { await setMembers(room.members.filter(x => x !== cardAgent.id)); setCard(null); }}
                     onInvite={async () => { await setMembers([...room.members, cardAgent.id]); setCard(null); }}
                     onModel={async c => {
                       const r = await sb.editAgent(cardAgent.id, { provider: c.provider, model: c.model });
                       if (!r || r.error) { notify('error', r?.error ?? '모델을 바꾸지 못했습니다'); return false; }
                       await reloadLib();
                       apply(await sb.room(room.id));
                       notify('info', `${cardAgent.name}의 모델을 ${c.model}(으)로 바꿨습니다`);
                       return true;
                     }} />
      )}
    </div>
  );
}

/** 글을 start 글자부터 끝까지 풀어 보인다. 한 번 다 보이면 그대로. */
function Typed({ text, start, onTick }: { text: string; start: number; onTick?: () => void }) {
  const [n, setN] = useState(Math.min(start, text.length));
  useEffect(() => {
    if (n >= text.length) return;
    const t = window.setTimeout(() => {
      setN(x => Math.min(text.length, x + Math.max(2, Math.ceil((text.length - x) / 60))));
      onTick?.();
    }, 30);
    return () => window.clearTimeout(t);
  }, [n, text, onTick]);
  return <>{<Inline text={text.slice(0, n)} />}{n < text.length && <span className="sb-caret" aria-hidden="true" />}</>;
}

function Quote({ q }: { q: NonNullable<SbMessage['reply']> }) {
  return <div className="sb-quote"><b>{q.name === '나' ? '내 말' : q.name}</b><span>{q.text}</span></div>;
}

function Acts({ m, onReply, onCopy }: { m: SbMessage; onReply: (m: SbMessage) => void; onCopy: (m: SbMessage) => void }) {
  return (
    <div className="sb-acts">
      <button onClick={() => onReply(m)} title="답장" aria-label="답장"><Icon name="arrowUp" size={13} style={{ transform: 'rotate(-90deg)' }} /></button>
      <button onClick={() => void onCopy(m)} title="복사" aria-label="복사"><Icon name="file" size={13} /></button>
    </div>
  );
}

function Files({ files, onView, onLoad }: { files: SbFile[]; onView: (f: SbFile) => void; onLoad?: () => void }) {
  const imgs = files.filter(f => f.kind === 'image');
  const docs = files.filter(f => f.kind === 'file');
  return (
    <div className="sb-files">
      {imgs.length > 0 && (
        <div className={`sb-imgs n${Math.min(imgs.length, 3)}`}>
          {imgs.map(f => (
            <button key={f.name} onClick={() => onView(f)} aria-label={`${f.label} 크게 보기`}
                    title={f.caption ? `에이전트가 받은 설명: ${f.caption}` : f.label}>
              <img src={sb.fileUrl(f.name)} alt={f.label} onLoad={onLoad} />
            </button>
          ))}
        </div>
      )}
      {docs.map(f => (
        <a key={f.name} className="sb-doc" href={sb.fileUrl(f.name)} target="_blank" rel="noreferrer" download={f.label}>
          <Icon name="file" size={18} /><span><b>{f.label}</b><small>{kb(f.size)}</small></span>
        </a>
      ))}
    </div>
  );
}

function Msg({ m, agent, cont, showTime, start, onTick, onReply, onCopy, onFace, onRetry, onModel, onView, inRoom, title, notify }: {
  title: string; notify: Props['notify'];
  m: SbMessage; agent?: SbAgent; cont: boolean; showTime: boolean; start: number; onTick?: () => void;
  onReply: (m: SbMessage) => void; onCopy: (m: SbMessage) => void; onFace: (id: string) => void;
  onRetry?: (id: string) => void; onModel: (id: string) => void; onView: (f: SbFile) => void; inRoom: boolean;
}) {
  if (m.kind === 'system') {
    return (
      <div className={`sb-sys ${m.level === 'error' ? 'err' : ''}`} title={m.detail}>
        {m.text}
        {m.level === 'error' && m.about && inRoom && (
          <span className="sb-sys-acts">
            <button className="sb-btn sm" disabled={!onRetry} onClick={() => onRetry?.(m.about!)}
                    title={onRetry ? '내 마지막 말에 다시 답하게 합니다' : '지금 오가는 답이 끝나면 누를 수 있습니다'}>다시 시도</button>
            <button className="sb-btn sm" onClick={() => onModel(m.about!)}>모델 바꾸기</button>
          </span>
        )}
      </div>
    );
  }
  if (m.kind === 'user') {
    return (
      <div className={`sb-row me ${cont ? 'cont' : ''}`}>
        <div className="sb-col">
          <div className="sb-line">
            {showTime && <span className="sb-meta">{hhmm(m.at)}</span>}
            <Acts m={m} onReply={onReply} onCopy={onCopy} />
            <div className="sb-me-stack">
              {m.files?.length ? <Files files={m.files} onView={onView} onLoad={onTick} /> : null}
              {(m.text || m.reply) && <div className="sb-bubble me">{m.reply && <Quote q={m.reply} />}<Inline text={m.text} /></div>}
            </div>
          </div>
        </div>
      </div>
    );
  }
  if (m.kind === 'summary') return <Summary m={m} title={title} notify={notify} />;
  const label = m.phase === 'close' ? '마무리' : m.phase === 'joined' ? '새로 들어옴' : m.phase === 'stopped' ? '멈춤' : '';
  return (
    <div className={`sb-row agent ${cont ? 'cont' : ''}`}>
      {cont ? <span className="sb-av-gap" />
            : <button className="sb-face" onClick={() => onFace(m.agent)} aria-label={`${m.name} 프로필`}>
                <Avatar a={agent ?? { name: m.name ?? '?', color: 0 }} />
              </button>}
      <div className="sb-col">
        {!cont && <div className="sb-name"><button className="sb-link" onClick={() => onFace(m.agent)}>{m.name}</button>
          {label && <span className="sb-tag">{label}</span>}</div>}
        <div className="sb-line">
          <div className="sb-bubble">
            {start >= m.text.length ? <Inline text={m.text} /> : <Typed text={m.text} start={start} onTick={onTick} />}
          </div>
          {/* 메신저처럼 시각만. 어떤 모델이 몇 초 걸렸는지는 올리면 보인다(12-07) */}
          {showTime && <span className="sb-meta" title={m.model ? `${m.model.split('/').pop()}${m.sec != null ? `, ${m.sec}초` : ''}` : undefined}>
            {hhmm(m.at)}</span>}
          <Acts m={m} onReply={onReply} onCopy={onCopy} />
        </div>
        {m.foreign && <div className="sb-meta"><span className="sb-warn">다른 문자 섞임({m.foreign})</span></div>}
        {m.math?.map((x, i) => (
          <div key={i} className="sb-meta" title="기계가 식을 다시 계산했습니다. 식으로 적지 않은 계산은 보지 못합니다.">
            <span className="sb-warn">계산 확인: {x.expr} = {x.said} → 다시 계산하면 {x.right}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

/** 정리를 프로젝트로 맡길 글. 합의와 내가 정할 것을 할 일로, 쟁점·확인할 사실은 조건으로 넘긴다. */
function delegateText(title: string, it: NonNullable<SbMessage['items']>): string {
  const line = (r: SbSummaryRow) => `- ${r.text}`;
  const block = (head: string, rows: string[]) => (rows.length ? `\n${head}\n${rows.join('\n')}` : '');
  return [
    `${title} (사랑방 대화에서 정한 일)`,
    block('합의한 것:', it.agree.map(line)),
    block('내가 정할 것(진행 전에 결재로 묻기):', it.decide.map(d => `- ${d}`)),
    block('남은 쟁점(산출물에서 비교해 보일 것):', it.disputes.map(line)),
    block('확인할 사실(근거로 확인할 것):', it.check.map(line)),
  ].filter(Boolean).join('\n');
}

function Summary({ m, title, notify }: { m: SbMessage; title: string; notify: Props['notify'] }) {
  const [sent, setSent] = useState('');
  const [busy, setBusy] = useState(false);
  if (!m.ok || !m.items) {
    return <div className="sb-summary"><div className="sb-summary-h">정리</div><p className="sb-muted">정리를 읽지 못했습니다. 원문:</p><pre>{m.text}</pre></div>;
  }
  const it = m.items;
  const row = (r: SbSummaryRow, i: number) => (
    <li key={i}>
      {typeof r.by === 'string' && r.by && <b>{r.by}</b>}
      {Array.isArray(r.by) && r.by.length > 0 && <b>{r.by.join(', ')}</b>}
      {(r.by && (typeof r.by === 'string' || r.by.length > 0)) ? ': ' : ''}{r.text}
      {r.verified === false && <span className="sb-flag"><Icon name="alert" size={12} /> {r.note}</span>}
    </li>
  );
  const sec = (title: string, rows: SbSummaryRow[]) => rows.length > 0 && (
    <><div className="sb-summary-k">{title}</div><ul>{rows.map(row)}</ul></>
  );
  return (
    <div className="sb-summary">
      <div className="sb-summary-h" title={`${m.model?.split('/').pop() ?? ''}${m.sec != null ? `, ${m.sec}초` : ''}`}>대화 정리</div>
      {sec('합의', it.agree)}
      {sec('쟁점', it.disputes)}
      {sec('확인할 사실', it.check)}
      {it.decide.length > 0 && <><div className="sb-summary-k">내가 정할 것</div><ul>{it.decide.map((d, i) => <li key={i}>{d}</li>)}</ul></>}
      {!it.agree.length && !it.disputes.length && !it.check.length && !it.decide.length && <p className="sb-muted">정리할 내용이 없었습니다.</p>}
      {(it.agree.length > 0 || it.decide.length > 0) && (
        <div className="sb-summary-act">
          {sent
            ? <span className="sb-muted">프로젝트 <code>{sent}</code>로 맡겼습니다. 계획이 서면 결재함에 착수 승인이 올라옵니다(프로젝트 탭에서 진행을 봅니다).</span>
            : <>
                <button className="sb-btn sm primary" disabled={busy}
                        title="이 정리를 조각보 프로젝트로 넘깁니다. 부서가 계획을 세우고, 착수는 결재 뒤에 합니다"
                        onClick={async () => {
                          if (!window.confirm('이 정리를 프로젝트로 맡길까요? 계획을 세우는 데 모델을 한 번 부르고, 실제 작업은 결재함에서 착수를 승인한 뒤에 시작합니다.')) return;
                          setBusy(true);
                          const r = await api.createProject(delegateText(title, it));
                          setBusy(false);
                          if (r?.ok) setSent(r.project?.id ?? '?');
                          else notify('error', `맡기지 못했습니다: ${r?.error ?? '서버 응답 없음'}`);
                        }}>프로젝트로 맡기기</button>
                <small className="sb-muted">이야기로 정한 일을 부서에 맡겨 결과물로 받습니다</small>
              </>}
        </div>
      )}
    </div>
  );
}

/* ── 프로필 카드 — 얼굴이나 이름을 누르면 ───────────────────────────── */
/** 참가자 비교 표(모델 놀이터). 같은 질문에 각 모델이 어땠는지 기계가 센 값만 보인다. */
function Compare({ room, busy, onClose }: { room: SbRoom; busy: boolean; onClose: () => void }) {
  const [rows, setRows] = useState<SbStatRow[] | null>(null);
  const [qs, setQs] = useState(0);
  const [err, setErr] = useState('');
  const n = room.messages.length;
  useEffect(() => {                                   // 대화가 이어지면 다시 센다
    let live = true;
    sb.stats(room.id).then(d => {
      if (!live) return;
      if (!d || d.error) setErr(d?.error || '읽지 못했습니다'); else { setRows(d.rows); setQs(d.questions); }
    }).catch(e => live && setErr(String(e)));
    return () => { live = false; };
  }, [room.id, n, busy]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  }, [onClose]);
  const dash = (v: number | null | undefined, unit = '') => (v == null ? '—' : `${v}${unit}`);
  return (
    <div className="sb-modal-back" onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="sb-card sb-cmp" role="dialog" aria-label="참가자 비교">
        <button className="sb-icon sb-card-x" onClick={onClose} aria-label="닫기"><Icon name="close" size={16} /></button>
        <div className="sb-card-name">참가자 비교</div>
        <div className="sb-card-sub">이 방의 질문 {qs}개에 대한 답을 참가자(모델)마다 셌습니다.</div>
        {err && <p className="sb-warn">{err}</p>}
        {!rows && !err && <p className="sb-muted">세는 중…</p>}
        {rows && (
          <div className="sb-cmp-wrap">
            <table className="sb-vs sb-cmp-t">
              <thead><tr>
                <th>참가자</th><th title="식으로 적힌 계산을 기계가 다시 계산한 수와 틀린 수">계산</th><th title="멈춘 답은 빼고 셉니다">답</th><th title="첫 답(서로의 답을 보기 전)까지 걸린 평균 시간">첫 답</th>
                <th>평균 길이</th>
                <th title="한국어 답에 한자·일본 문자 등이 섞인 답의 수">다른 문자</th><th>패스</th><th title="응답하지 않은 횟수">오류</th>
              </tr></thead>
              <tbody>
                {rows.map(r => (
                  <tr key={r.agent + r.model}>
                    <th>
                      <div className="sb-cmp-name">{r.name}</div>
                      <div className="sb-cmp-model" title={r.served.length ? `실제로 답한 곳: ${r.served.join(', ')}` : undefined}>
                        {r.model} <span className={`sb-privacy ${r.local ? 'local' : 'cloud'}`}>{r.local ? '로컬' : '클라우드'}</span>
                        {r.served.length > 0 && <span className="sb-cmp-served"> · {r.served.join(', ')}</span>}
                      </div>
                    </th>
                    <td>{r.eqs === 0 ? '—' : <>식 {r.eqs}{r.wrong > 0 ? <span className="sb-warn"> · 틀림 {r.wrong}</span> : <span className="sb-cmp-ok"> · 틀림 0</span>}</>}</td>
                    <td>{r.said}{r.stopped > 0 && <span className="sb-muted"> (+멈춤 {r.stopped})</span>}</td>
                    <td>{dash(r.first_sec, '초')}</td>
                    <td>{dash(r.avg_chars, '자')}</td>
                    <td>{r.foreign > 0 ? <span className="sb-warn">{r.foreign}</span> : 0}</td>
                    <td>{r.passes}</td>
                    <td>{r.errors > 0 ? <span className="sb-warn">{r.errors}</span> : 0}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="sb-vs-tip">기계가 셀 수 있는 것만 셉니다. 답이 좋은지는 대화를 읽고 판단하세요.
          계산은 식으로 적힌 것('a × b = c', 'c(a × b)')만 다시 계산하고, 말로 풀어 쓴 계산과 단위 환산은 보지 않습니다. 같은 모델을 비교하려면 같은 질문을 던지세요.</p>
      </div>
    </div>
  );
}

function ProfileCard({ agent, personas, inRoom, canInvite, canKick, openModel, notify, onClose, onCall, onEdit, onKick, onInvite, onModel }: {
  agent: SbAgent; personas: Record<string, SbPersona>; inRoom: boolean; canInvite: boolean; canKick: boolean;
  openModel: boolean; notify: Props['notify']; onClose: () => void; onCall: () => void; onEdit: () => void;
  onKick: () => Promise<void>; onInvite: () => Promise<void>; onModel: (c: ModelChoice) => Promise<boolean>;
}) {
  const [picking, setPicking] = useState(openModel);
  const p = personas[agent.persona];
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  }, [onClose]);
  return (
    <div className="sb-modal-back" onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="sb-card" role="dialog" aria-modal="true" aria-label={`${agent.name} 프로필`}>
        <button className="sb-icon sb-card-x" onClick={onClose} aria-label="닫기"><Icon name="close" size={16} /></button>
        <div className="sb-card-top">
          <Avatar a={agent} size={64} />
          <div>
            <div className="sb-card-name">{agent.name}{agent.default && <small> 기본</small>}</div>
            <div className="sb-card-sub">{p?.label ?? agent.persona}{p?.hint ? `, ${p.hint}` : ''}</div>
          </div>
        </div>
        <div className="sb-card-model">
          <span className={`sb-where ${agent.provider === 'ollama' ? 'local' : 'cloud'}`}>{where(agent)}</span>
          <span className="sb-card-mid">{agent.model}</span>
          <button className="sb-btn sm" onClick={() => setPicking(x => !x)} aria-expanded={picking}>
            {picking ? '닫기' : '모델 바꾸기'}
          </button>
        </div>
        {picking && (
          <ModelPicker value={{ provider: agent.provider, model: agent.model }} notify={notify}
                       onPick={async c => { if (await onModel(c)) setPicking(false); }} />
        )}
        <div className="sb-card-acts">
          {inRoom && <button className="sb-btn" onClick={onCall}>@{agent.name} 부르기</button>}
          <button className="sb-btn" onClick={onEdit}>성격 편집</button>
          {inRoom
            ? <button className="sb-btn" disabled={!canKick} onClick={() => void onKick()}>내보내기</button>
            : <button className="sb-btn primary" disabled={!canInvite} onClick={() => void onInvite()}>초대</button>}
        </div>
      </div>
    </div>
  );
}

/* ── 모델 고르기 — 지금 쓸 수 있는 것만 누를 수 있다 ───────────────── */
function ModelPicker({ value, onPick, notify }: {
  value: ModelChoice; onPick: (c: ModelChoice) => void | Promise<void>; notify: Props['notify'];
}) {
  const [groups, setGroups] = useState<SbModelGroup[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [q, setQ] = useState('');
  const [checking, setChecking] = useState<string | null>(null);
  const [bad, setBad] = useState<Record<string, string>>({});     // 방금 확인해서 안 된 모델

  const load = useCallback(async (fresh = false) => {
    const r = await sb.models(fresh);
    if (r?.groups) { setGroups(r.groups); setFailed(false); } else setFailed(true);
  }, []);
  useEffect(() => { void load(); }, [load]);

  const choose = async (g: SbModelGroup, id: string) => {
    const key = `${g.id}/${id}`;
    setChecking(key);
    const r = await sb.check({ provider: g.id, model: id });
    setChecking(null);
    if (!r || !r.ok) {
      const why = r?.why || r?.error || '응답하지 않았습니다';
      setBad(b => ({ ...b, [key]: why }));
      notify('error', `${id}: ${why}`);
      return;
    }
    await onPick({ provider: g.id, model: id });
  };

  const s = q.trim().toLowerCase();
  return (
    <div className="sb-picker">
      <p className="sb-muted sb-picker-where">이 에이전트에만 적용됩니다. 보보 대화와 부서의 모델은 따로입니다.</p>
      <div className="sb-inline">
        <input className="sb-field" value={q} onChange={e => setQ(e.target.value)} placeholder="모델 찾기" aria-label="모델 찾기" />
        <button className="sb-icon" onClick={() => { setBad({}); void load(true); }} aria-label="다시 확인" title="목록을 새로 읽습니다">
          <Icon name="refresh" size={15} />
        </button>
      </div>
      {!groups && !failed && <p className="sb-note">쓸 수 있는 모델을 읽는 중…</p>}
      {failed && <p className="sb-note">목록을 읽지 못했습니다. 서버를 확인해 주세요.</p>}
      {groups?.filter(g => g.ready).map(g => {
        const rows = g.models.filter(m => !s || `${m.label} ${m.id}`.toLowerCase().includes(s));
        if (s && rows.length === 0) return null;
        return (
          <div key={g.id} className="sb-pgroup">
            <div className="sb-pgroup-h">
              <b>{g.label}</b>
              <small>{g.leaves_pc ? 'PC 밖으로 전송' : 'PC 안에서만'}{g.cost === 'plan' ? ', 구독 사용량' : g.cost === 'paid' ? ', 쓴 만큼 과금' : ', 무료'}</small>
            </div>
            {!g.ready && <p className="sb-note">{g.why || '지금 쓸 수 없습니다'}</p>}
            {g.ready && rows.length === 0 && <p className="sb-note">쓸 수 있는 모델이 없습니다.</p>}
            {g.ready && (
              <ul className="sb-plist">
                {rows.map(m => {
                  const key = `${g.id}/${m.id}`;
                  const why = bad[key] || m.why;
                  const cur = value.provider === g.id && value.model === m.id;
                  return (
                    <li key={m.id}>
                      <button disabled={!!why || cur || checking !== null} onClick={() => void choose(g, m.id)}
                              className={`${cur ? 'cur' : ''} ${why ? 'off' : ''}`} title={why || undefined}>
                        <span className={`sb-dot ${why ? 'bad' : 'ok'}`} aria-hidden="true" />
                        <span className="sb-plabel">{m.label}</span>
                        <small>{cur ? `사용 중${why ? `, ${why}` : ''}` : checking === key ? '확인 중…' : why || ''}</small>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
            {g.hidden > 0 && !s && <p className="sb-note">키가 없어 쓸 수 없는 모델 {g.hidden}개는 숨겼습니다.</p>}
          </div>
        );
      })}
      {groups && groups.some(g => !g.ready) && (
        <p className="sb-note">지금 못 쓰는 곳: {groups.filter(g => !g.ready).map(g => `${g.label}(${g.why || '준비 안 됨'})`).join(', ')}</p>
      )}
      <p className="sb-note">고르면 짧게 한 번 불러 보고, 답이 와야 바꿉니다. 한도가 찼거나 서버가 꺼진 모델은 누를 수 없습니다.</p>
    </div>
  );
}

/* ── 방 설정 ─────────────────────────────────────────────────────────── */
function Settings({ room, lib, personas, maxMembers, notify, onClose, apply, reloadLib, onDeleted }: {
  room: SbRoom; lib: SbAgent[]; personas: Record<string, SbPersona>; maxMembers: number;
  notify: Props['notify']; onClose: () => void; apply: Apply;
  reloadLib: () => Promise<void>; onDeleted: () => void;
}) {
  const [edit, setEdit] = useState<SbAgent | 'new' | null>(null);
  const [title, setTitle] = useState(room.title);
  useEffect(() => setTitle(room.title), [room.id, room.title]);
  const inRoom = new Set(room.members);
  const outside = lib.filter(a => !inRoom.has(a.id));
  const setMembers = async (ids: string[]) => apply(await sb.members(room.id, ids));

  if (edit) {
    return (
      <div className="sb-panel">
        <AgentEditor agent={edit === 'new' ? null : edit} personas={personas} notify={notify}
                     onCancel={() => setEdit(null)}
                     onSaved={async (a, created) => {
                       await reloadLib();
                       if (created && room.members.length < maxMembers) await setMembers([...room.members, a.id]);
                       else apply(await sb.room(room.id));
                       setEdit(null);
                     }} />
      </div>
    );
  }
  return (
    <div className="sb-panel">
      <div className="sb-panel-head">
        <b>방 설정</b>
        <button className="sb-icon" onClick={onClose} aria-label="닫기"><Icon name="close" size={16} /></button>
      </div>
      <div className="sb-panel-body">
        <label className="sb-label">방 이름</label>
        <div className="sb-inline">
          <input className="sb-field" value={title} maxLength={40} onChange={e => setTitle(e.target.value)} />
          <button className="sb-btn sm" disabled={title.trim() === room.title || !title.trim()}
                  onClick={async () => apply(await sb.rename(room.id, title))}>바꾸기</button>
        </div>

        <label className="sb-label">참가자 {room.member_agents.length}/{maxMembers}</label>
        <ul className="sb-people">
          {room.member_agents.map(a => (
            <li key={a.id}>
              <Avatar a={a} size={30} />
              <span className="sb-person">
                <b>{a.name}</b>
                <small>{personas[a.persona]?.label ?? a.persona}, {where(a)} {a.model}</small>
              </span>
              <button className="sb-btn sm" onClick={() => setEdit(a)}>편집</button>
              <button className="sb-btn sm" disabled={room.members.length <= 1}
                      onClick={() => void setMembers(room.members.filter(x => x !== a.id))}>내보내기</button>
            </li>
          ))}
        </ul>
        <p className="sb-note">
          {room.privacy === 'local'
            ? '모든 참가자가 로컬 모델이라 대화가 이 PC 밖으로 나가지 않습니다.'
            : `${room.cloud.join(', ')}의 모델이 클라우드라 이 방의 대화가 PC 밖으로 전송됩니다.`}
          {room.busy && ' 대화 중에 초대한 에이전트는 다음 차례에 앞의 대화를 읽고 말합니다.'}
        </p>

        <label className="sb-label">초대하기</label>
        {outside.length === 0 && <p className="sb-note">초대할 수 있는 에이전트가 없습니다. 새로 만들어 보세요.</p>}
        <ul className="sb-people">
          {outside.map(a => (
            <li key={a.id}>
              <Avatar a={a} size={30} />
              <span className="sb-person">
                <b>{a.name}</b>
                <small>{personas[a.persona]?.label ?? a.persona}, {where(a)} {a.model}</small>
              </span>
              <button className="sb-btn sm" onClick={() => setEdit(a)}>편집</button>
              <button className="sb-btn sm primary" disabled={room.members.length >= maxMembers}
                      title={room.members.length >= maxMembers ? `한 방에는 ${maxMembers}명까지입니다` : undefined}
                      onClick={() => void setMembers([...room.members, a.id])}>초대</button>
            </li>
          ))}
        </ul>
        <button className="sb-btn" onClick={() => setEdit('new')}><Icon name="plus" size={14} /> 새 에이전트 만들기</button>

        <label className="sb-label">기록</label>
        <div className="sb-inline">
          <button className="sb-btn" disabled={!room.messages.some(m => m.kind === 'agent') || room.wiki?.status === 'pending'}
                  onClick={async () => {
                    const r = await sb.wiki(room.id);
                    if (r && !r.error) { notify('info', '위키 저장 결재를 올렸습니다'); apply(await sb.room(room.id)); }
                    else notify('error', r?.error ?? '결재를 올리지 못했습니다');
                  }}>
            {room.wiki?.status === 'pending' ? '위키 결재 대기 중' : room.wiki?.status === 'saved' ? '위키에 다시 보내기' : '위키로 보내기'}
          </button>
          <button className="sb-btn danger" disabled={room.busy}
                  title={room.busy ? '대화가 끝난 뒤에 지울 수 있습니다' : undefined}
                  onClick={async () => {
                    if (!window.confirm('이 대화방을 지울까요? 되돌릴 수 없습니다.')) return;
                    const r = await sb.delRoom(room.id);
                    if (r && !r.error) onDeleted(); else notify('error', r?.error ?? '지우지 못했습니다');
                  }}>방 지우기</button>
        </div>
        {room.wiki?.status === 'saved' && room.wiki.path && <p className="sb-note">저장됨: {room.wiki.path}</p>}
      </div>
    </div>
  );
}

function AgentEditor({ agent, personas, notify, onCancel, onSaved }: {
  agent: SbAgent | null; personas: Record<string, SbPersona>; notify: Props['notify'];
  onCancel: () => void; onSaved: (a: SbAgent, created: boolean) => Promise<void>;
}) {
  const [name, setName] = useState(agent?.name ?? '');
  const [persona, setPersona] = useState(agent?.persona ?? 'kind');
  const [prompt, setPrompt] = useState(agent?.prompt ?? personas.kind?.prompt ?? '');
  const [model, setModel] = useState<ModelChoice>({ provider: agent?.provider ?? 'router', model: agent?.model ?? 'gpt-oss-120b' });
  const [pick, setPick] = useState(false);
  const [saving, setSaving] = useState(false);
  const [avatar, setAvatar] = useState<number>(agent?.avatar ?? faceIndex(agent?.name || name || '새'));

  const choose = (k: string) => {
    // 프롬프트를 손대지 않았으면 새 페르소나의 기본 문구로 바꾼다
    const untouched = Object.values(personas).some(p => p.prompt === prompt) || !prompt.trim();
    setPersona(k);
    if (untouched) setPrompt(personas[k]?.prompt ?? '');
  };
  const save = async () => {
    setSaving(true);
    const body = { name, persona, prompt, provider: model.provider, model: model.model, avatar };
    const r = agent ? await sb.editAgent(agent.id, body) : await sb.newAgent(body);
    setSaving(false);
    if (!r || r.error) { notify('error', r?.error ?? '저장하지 못했습니다'); return; }
    await onSaved(r, !agent);
  };

  return (
    <>
      <div className="sb-panel-head">
        <button className="sb-icon" onClick={onCancel} aria-label="뒤로"><Icon name="arrowRight" size={16} style={{ transform: 'rotate(180deg)' }} /></button>
        <b>{agent ? `${agent.name} 편집` : '새 에이전트'}</b>
        <span />
      </div>
      <div className="sb-panel-body">
        <label className="sb-label">이름</label>
        <input className="sb-field" value={name} maxLength={12} placeholder="예: 다온" onChange={e => setName(e.target.value)} />

        <label className="sb-label">캐릭터</label>
        <div className="pem-chars" role="radiogroup" aria-label="캐릭터">
          {CHARACTERS.filter(c => !c.reserved).map(c => (
            <button key={c.id} type="button" role="radio" aria-checked={avatar === c.id}
              className={`pem-char ${avatar === c.id ? 'on' : ''}`} title={`${c.name} — ${c.desc}`}
              onClick={() => setAvatar(c.id)}>
              <img src={av(`/assets/avatars/face_${c.id}.png`)} alt="" draggable={false} />
              <span>{c.name}</span>
            </button>
          ))}
        </div>

        <label className="sb-label">페르소나</label>
        <div className="sb-personas">
          {Object.entries(personas).map(([k, p]) => (
            <button key={k} className={`sb-persona ${persona === k ? 'on' : ''}`} onClick={() => choose(k)}>
              <b>{p.label}</b><small>{p.hint}</small>
            </button>
          ))}
        </div>
        <label className="sb-label">성격 설명 <small>— 이 에이전트에게 주는 지시. 고쳐 써도 됩니다.</small></label>
        <textarea className="sb-field" rows={5} value={prompt} maxLength={1200} onChange={e => setPrompt(e.target.value)} />

        <label className="sb-label">모델</label>
        <div className="sb-inline">
          <span className="sb-model">{where(model)} {model.model}</span>
          <button className="sb-btn sm" onClick={() => setPick(p => !p)} aria-expanded={pick}>{pick ? '닫기' : '바꾸기'}</button>
        </div>
        {pick && <ModelPicker value={model} notify={notify} onPick={c => { setModel(c); setPick(false); }} />}
        <p className="sb-note">기본은 무료 클라우드 모델입니다. 로컬(Ollama)을 고르면 그 에이전트의 말은 이 PC 에서 만들어지고, GPU 를 씁니다.</p>

        <div className="sb-inline end">
          {agent && !agent.default && (
            <button className="sb-btn danger" onClick={async () => {
              if (!window.confirm(`${agent.name} 에이전트를 지울까요?`)) return;
              const r = await sb.delAgent(agent.id);
              if (r && !r.error) await onSaved(agent, false); else notify('error', r?.error ?? '지우지 못했습니다');
            }}>지우기</button>
          )}
          <button className="sb-btn" onClick={onCancel}>취소</button>
          <button className="sb-btn primary" disabled={saving || !name.trim()} onClick={() => void save()}>
            {saving ? '저장 중…' : agent ? '저장' : '만들고 초대'}
          </button>
        </div>
      </div>
    </>
  );
}
