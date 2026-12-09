import { useEffect, useRef, useState } from 'react';
import { pollInterval } from '../poll';
import { SYSTEM_DEPT, deptName, useDepartments, type DeptInfo } from '../departments';

interface AgentSummary { agent_id: string; department?: string; status?: string; character_name?: string; }
interface TaskSummary  { pending: number; in_progress: number; done: number; failed: number; }
interface RecentTask   { task_id: string; target_dept: string; instruction: string; status: string; result?: string; }

interface Props {
  agents:       AgentSummary[];
  taskSummary:  TaskSummary;
  selectedDept: string;
  onSelectDept: (d: string) => void;
  cycleStatus:  string;
}

/* 부서 지도 — 가운데 오케스트레이션부, 나머지 부서는 둘레에 고르게. 부서는
 * 사용자가 만든다(12-09) — 전에는 옛 다섯 부서 자리를 손으로 적어 두었다.
 * 둘레는 가로로 긴 타원이다(지도 상자가 가로로 길다). 첫 부서가 왼쪽 위. */
interface MapDept { id: string; icon: string; label: string; }

function layout(depts: DeptInfo[]): { list: MapDept[]; pos: Record<string, { x: number; y: number }> } {
  const list: MapDept[] = depts.map(d => ({ id: d.id, icon: [...d.name][0] ?? '?', label: d.name }));
  const pos: Record<string, { x: number; y: number }> = { [SYSTEM_DEPT]: { x: 0.5, y: 0.5 } };
  const ring = list.filter(d => d.id !== SYSTEM_DEPT);
  ring.forEach((d, i) => {
    const a = Math.PI * (1.25 + (2 * i) / Math.max(1, ring.length));
    pos[d.id] = { x: 0.5 + 0.34 * Math.cos(a), y: 0.5 + 0.3 * Math.sin(a) };
  });
  return { list, pos };
}

export default function OpsMap({ agents, taskSummary, selectedDept, onSelectDept, cycleStatus }: Props) {
  const [recentTasks, setRecentTasks] = useState<RecentTask[]>([]);
  const [tick, setTick] = useState(0);
  const svgRef = useRef<SVGSVGElement>(null);

  // Fetch recent tasks
  useEffect(() => {
    const load = () =>
      fetch('/api/events').then(r => r.json()).then(d => {
        const evts: RecentTask[] = (d.events ?? []).slice(-6).reverse().map((e: any) => ({
          task_id:     e.event_id ?? '',
          target_dept: e.sender   ?? '',
          instruction: e.payload  ?? '',
          status:      'done',
        }));
        setRecentTasks(evts);
      }).catch(() => {});
    load();
    const t = pollInterval(load, 6000);
    return () => clearInterval(t);
  }, []);

  // Pulse animation tick
  useEffect(() => {
    const t = pollInterval(() => setTick(n => n + 1), 1200);
    return () => clearInterval(t);
  }, []);

  const deptAgents = (id: string) => agents.filter(a => a.department === id);
  const deptActive = (id: string) => deptAgents(id).filter(a => a.status !== 'Idle').length;
  const isRunning  = cycleStatus !== 'stopped';

  const { list: DEPTS, pos: POS } = layout(useDepartments());
  const pos = (id: string) => POS[id] ?? { x: 0.5, y: 0.5 };

  return (
    <div className="ops-map">
      {/* SVG connection lines */}
      <svg ref={svgRef} className="ops-map-svg" viewBox="0 0 100 100" preserveAspectRatio="none">
        {DEPTS.filter(d => d.id !== SYSTEM_DEPT).map(d => {
          const from = pos(SYSTEM_DEPT);
          const to   = pos(d.id);
          const active = deptActive(d.id) > 0 || isRunning;
          return (
            <line
              key={d.id}
              x1={from.x * 100} y1={from.y * 100}
              x2={to.x   * 100} y2={to.y   * 100}
              className={`ops-line ${active ? 'active' : ''}`}
              strokeDasharray={active ? `${2 + (tick % 3)}` : '2 4'}
            />
          );
        })}
      </svg>

      {/* Department nodes */}
      {DEPTS.map(d => {
        const cnt     = deptAgents(d.id).length;
        const active  = deptActive(d.id);
        const sel     = selectedDept === d.id;
        const isOrch  = d.id === SYSTEM_DEPT;
        const pulse   = active > 0 || (isOrch && isRunning);

        return (
          <button
            key={d.id}
            className={`ops-node ${sel ? 'selected' : ''} ${pulse ? 'pulsing' : ''} ${isOrch ? 'orch' : ''}`}
            style={{ left: `${pos(d.id).x * 100}%`, top: `${pos(d.id).y * 100}%` }}
            onClick={() => onSelectDept(d.id)}
            title={`${d.label}에 지시 — 에이전트 ${cnt}명`}
          >
            <span className="ops-node-icon">{d.icon}</span>
            <span className="ops-node-label">{d.label}</span>
            {cnt > 0 && (
              <span className={`ops-node-count ${active > 0 ? 'active' : ''}`}>
                {active > 0 ? `▶ ${active}명` : `${cnt}명`}
              </span>
            )}
            {pulse && <span className="ops-node-ring" />}
          </button>
        );
      })}

      {/* Task pipeline strip */}
      <div className="ops-pipeline">
        <div className="ops-pipe-item amber">
          <span className="ops-pipe-num">{taskSummary.pending}</span>
          <span className="ops-pipe-lbl">대기</span>
        </div>
        <div className="ops-pipe-arrow">→</div>
        <div className="ops-pipe-item green">
          <span className="ops-pipe-num">{taskSummary.in_progress}</span>
          <span className="ops-pipe-lbl">처리중</span>
        </div>
        <div className="ops-pipe-arrow">→</div>
        <div className="ops-pipe-item muted">
          <span className="ops-pipe-num">{taskSummary.done}</span>
          <span className="ops-pipe-lbl">완료</span>
        </div>
        {taskSummary.failed > 0 && <>
          <div className="ops-pipe-arrow">·</div>
          <div className="ops-pipe-item red">
            <span className="ops-pipe-num">{taskSummary.failed}</span>
            <span className="ops-pipe-lbl">실패</span>
          </div>
        </>}

        {/* Recent events */}
        <div className="ops-pipe-divider" />
        {recentTasks.slice(0, 2).map((t, i) => (
          <div key={i} className="ops-recent-task" title={t.instruction}>
            <span className="ops-recent-dept">{deptName(t.target_dept)}</span>
            <span className="ops-recent-text">{t.instruction.slice(0, 40)}{t.instruction.length > 40 ? '…' : ''}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
