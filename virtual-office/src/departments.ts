/* 부서 목록 — 사용자가 직접 꾸린다(12-09).
 *
 * 정본은 서버의 departments/<id>/department_manifest.json 이고, 화면은
 * GET /api/departments 를 읽는다. 전에는 이름(deptLabels)·순서(DEPT_ORDER)·
 * 설명(DEPT_META)·계획 편집기의 부서 목록(DEPTS)이 화면에 박혀 있어 새 부서를
 * 만들 길이 없었다.
 *
 * 읽은 목록은 `deptLabels`·부서 색 표를 **제자리에서** 고친다. 그 표를 쓰던
 * 화면(대화·피드·알림·프로젝트)은 고치지 않아도 새 부서 이름과 색을 읽는다.
 * 다시 그리기는 useDepartments() 를 부르는 쪽(App)이 맡는다. */
import { useSyncExternalStore } from 'react';
import { deptLabels } from './api';
import { registerDeptColors } from './deptTheme';

export interface DeptInfo {
  id: string;
  name: string;
  /** 하는 일 — 계획 단계가 이걸 보고 산출물을 배정한다 */
  work: string;
  /** 색 번호(deptTheme 팔레트 자리) */
  color: number;
  tier: 'cloud' | 'local';
  order: number;
  /** 기계 검사 강도(checks.py). loose = 대본·코드처럼 문장마다 출처를 요구하지 않음 */
  checks?: 'strict' | 'loose';
  /** 유료 API 비용 상한(원). 없거나 null 이면 무제한 — dept_budget.py */
  cost_cap?: CostCap | null;
  /** 오케스트레이션부 — 없앨 수 없다 */
  system: boolean;
  builtin: boolean;
  agents: number;
}

export interface CostCap { daily?: number; monthly?: number }
export interface DeptSpend {
  spent: Record<'daily' | 'monthly', { won: number; unknown: number }>;
  /** 상한을 넘은 까닭. 안 넘었으면 빈 글 */
  over: string;
}

export const SYSTEM_DEPT = 'orchestration_dept';

/* 서버에 닿기 전의 기본값 — 옛 다섯 부서. 첫 화면이 비지 않게. */
const BOOT: DeptInfo[] = [
  ['orchestration_dept', '의도 파악, 계획, 부서 조율, 최종 검토', 2, 'local'],
  ['research_dept', '조사, 자료 정리, 시장·기술 분석', 0, 'cloud'],
  ['dev_dept', '코드, 스크립트, 기술 설계', 3, 'cloud'],
  ['finance_dept', '비용, 수익 추정, 예산', 1, 'cloud'],
  ['content_dept', '글, 기획서, 카피, 문서', 4, 'cloud'],
].map(([id, work, color, tier], i) => ({
  id: id as string, name: deptLabels[id as string] ?? (id as string), work: work as string,
  color: color as number, tier: tier as 'cloud' | 'local', order: i * 10,
  system: id === SYSTEM_DEPT, builtin: true, agents: 0,
}));

let list: DeptInfo[] = BOOT;
/** 오케스트레이션부를 뺀 부서 수 한도. 정본은 서버(departments.py MAX_DEPTS) —
 *  GET /api/departments 의 max 로 받는다. */
let maxDepts = 5;
export function deptLimit(): number { return maxDepts; }
let loaded = false;
const subs = new Set<() => void>();

function apply(rows: DeptInfo[]) {
  list = rows;
  loaded = true;
  // 표를 제자리에서 비우고 다시 채운다 — 없어진 부서는 이름표에서 빠져
  // deptName() 이 "없어진 부서: …" 로 보인다.
  for (const k of Object.keys(deptLabels)) delete deptLabels[k];
  for (const d of rows) deptLabels[d.id] = d.name;
  registerDeptColors(rows);
  subs.forEach(f => f());
}

export function getDepartments(): DeptInfo[] { return list; }
export function departmentsLoaded(): boolean { return loaded; }

export async function loadDepartments(): Promise<DeptInfo[]> {
  try {
    const r = await fetch('/api/departments');
    if (!r.ok) return list;
    const d = await r.json();
    if (typeof d?.max === 'number' && d.max > 0) maxDepts = d.max;
    if (Array.isArray(d?.departments)) {
      const next = d.departments as DeptInfo[];
      // 같으면 다시 그리지 않는다 — 목록 폴링마다 화면 전체가 흔들리지 않게.
      if (!loaded || JSON.stringify(next) !== JSON.stringify(list)) apply(next);
    }
  } catch { /* 서버가 꺼져 있으면 마지막 목록을 그대로 쓴다 */ }
  return list;
}

export function useDepartments(): DeptInfo[] {
  return useSyncExternalStore(
    f => { subs.add(f); return () => { subs.delete(f); }; },
    () => list,
  );
}

/** 부서 이름. 목록에 없는 부서 id 는 옛 기록이 가리키는 **없어진 부서**다.
 *  부서가 아닌 발신자(experiment·codetask 등)는 그대로 돌려준다. */
export function deptName(id: string | undefined | null): string {
  if (!id) return '';
  const n = deptLabels[id];
  if (n) return n;
  return /_dept$/.test(id) && loaded ? `없어진 부서: ${id}` : id;
}

type Res = { ok: boolean; error?: string; department?: DeptInfo };

async function call(method: string, path: string, body?: unknown): Promise<Res> {
  try {
    const r = await fetch(`/api/departments${path}`, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok || d.error) return { ok: false, error: d.error ?? `서버 응답 ${r.status}` };
    await loadDepartments();
    return { ok: true, department: d.department };
  } catch {
    return { ok: false, error: '서버에 닿지 않습니다' };
  }
}

export const deptApi = {
  create: (b: { name: string; work: string; color: number; checks?: 'strict' | 'loose' }) => call('POST', '', b),
  update: (id: string, b: Partial<Pick<DeptInfo, 'name' | 'work' | 'color' | 'tier' | 'order' | 'checks' | 'cost_cap'>>) =>
    call('PATCH', `/${encodeURIComponent(id)}`, b),
  spend: async (id: string): Promise<DeptSpend | null> => {
    try {
      const r = await fetch(`/api/departments/${encodeURIComponent(id)}/spend`);
      return r.ok ? await r.json() : null;
    } catch { return null; }
  },
  remove: (id: string) => call('DELETE', `/${encodeURIComponent(id)}`),
  /** 에이전트를 다른 부서로. 총괄·일하는 중인 부서 팀원은 서버가 거절한다. */
  moveAgent: async (agentId: string, dept: string): Promise<Res> => {
    try {
      const r = await fetch(`/api/agents/${encodeURIComponent(agentId)}/move`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ department: dept }),
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok || d.error) return { ok: false, error: d.error ?? `서버 응답 ${r.status}` };
      await loadDepartments();
      return { ok: true };
    } catch {
      return { ok: false, error: '서버에 닿지 않습니다' };
    }
  },
};
