/** 정기 작업 — 관리 창의 탭(C7, 12-17). 보기와 켜고 끄기만.
 *
 *  판정(정상/실패/멈춤)은 이 화면이 만들지 않는다. 서버가 secretary 의
 *  cron_report.health() 줄을 그대로 옮겨 준다 — 디스코드 보고와 같은 단일 출처.
 *  그 줄이 없는 작업은 「감시 밖」 으로 둔다(마지막 실행 코드로 판정을 지어내지 않는다).
 *
 *  켜고 끌 수 있는 작업은 서버(schedules.py)가 정한다. 감시견·GPU 팬은 보이기만 한다.
 *  게이트웨이 크론(보보 안의 작업)은 아래에 읽기 전용으로만 보인다.
 */
import { useCallback, useEffect, useState } from 'react';
import { api, type ScheduleList, type ScheduleVerdict } from '../api';
import { C } from '../theme';

const TONE: Record<ScheduleVerdict, string> = {
  '정상': C.ok, '실패': C.danger, '멈춤': C.danger, '주의': C.warn,
  '꺼짐': C.muted, '감시 밖': C.muted2, '모름': C.muted2,
};

function when(iso: string): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const p = (n: number) => `${n}`.padStart(2, '0');
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

function Verdict({ v, title }: { v: ScheduleVerdict; title?: string }) {
  return (
    <span title={title} style={{ color: TONE[v] ?? C.muted, fontWeight: 600, whiteSpace: 'nowrap' }}>
      {v}
    </span>
  );
}

export default function SchedulesBox() {
  const [data, setData] = useState<ScheduleList | null>(null);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState('');

  const load = useCallback(async () => {
    const r = await api.schedules();
    if (!r) { setErr('서버에 닿지 않습니다'); return; }
    if (r.error) { setErr(r.error); return; }
    setErr('');
    setData(r);
  }, []);

  useEffect(() => { load(); }, [load]);

  const flip = async (name: string, enabled: boolean) => {
    setBusy(name);
    const r = await api.scheduleToggle(name, enabled);
    setBusy('');
    if (!r?.ok) setErr(`${name}: ${r?.error ?? '바꾸지 못했습니다'}`);
    await load();
  };

  const cell = { padding: '7px 8px', borderBottom: `1px solid ${C.line}`, fontSize: 13, textAlign: 'left' as const };
  const head = { ...cell, color: C.muted, fontWeight: 600, fontSize: 12 };

  return (
    <div className="mem-content">
      <p style={{ color: C.muted, fontSize: 13, margin: '4px 0 12px' }}>
        판정은 매일 아침 보고와 같은 기준(cron_report)입니다. 여기서는 켜고 끄기만 합니다.
      </p>
      {err && <div style={{ color: C.dangerText, fontSize: 13, marginBottom: 8 }}>{err}</div>}
      {data?.errors.map(e => <div key={e} style={{ color: C.warn, fontSize: 13, marginBottom: 6 }}>{e}</div>)}
      {!data && !err && <div style={{ color: C.muted, fontSize: 13 }}>읽는 중…</div>}

      {data && (
        <table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead>
            <tr>
              <th style={head}>작업</th>
              <th style={head}>다음 실행</th>
              <th style={head}>마지막 결과</th>
              <th style={head}>켜짐</th>
            </tr>
          </thead>
          <tbody>
            {data.tasks.map(t => (
              <tr key={t.name}>
                <td style={{ ...cell, color: t.enabled ? C.text : C.muted }}>{t.name}</td>
                <td style={{ ...cell, color: C.text2 }}>{t.enabled ? when(t.next) : '—'}</td>
                <td style={cell}>
                  <Verdict v={t.verdict} title={t.health || (t.last ? `마지막 실행 ${when(t.last)}` : undefined)} />
                </td>
                <td style={cell}>
                  {t.toggle ? (
                    <button className="pj-btn" disabled={busy === t.name}
                            aria-pressed={t.enabled}
                            onClick={() => flip(t.name, !t.enabled)}>
                      {busy === t.name ? '바꾸는 중…' : t.enabled ? '끄기' : '켜기'}
                    </button>
                  ) : (
                    <span style={{ color: C.muted2, fontSize: 12 }} title="감시견·GPU 팬 작업은 여기서 끄지 않습니다">
                      {t.enabled ? '켜짐 · 고정' : '꺼짐 · 고정'}
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {data && data.other.length > 0 && (
        <>
          <h4 style={{ color: C.text2, fontSize: 13, margin: '18px 0 6px' }}>보보 안의 작업·심장박동 (읽기만)</h4>
          <ul style={{ listStyle: 'none', padding: 0, margin: 0 }}>
            {data.other.map(o => (
              <li key={o.name} style={{ ...cell, display: 'flex', justifyContent: 'space-between', gap: 12 }}>
                <span style={{ color: C.text }}>{o.name}</span>
                <Verdict v={o.verdict} title={o.line} />
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
