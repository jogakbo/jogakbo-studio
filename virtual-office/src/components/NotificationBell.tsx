import { useRef, useEffect } from 'react';
import { deptLabels } from '../api';
import Icon from './Icon';
import { C } from '../theme';

/** 알림 문구에 섞여 오는 부서 id 를 한글 이름으로 바꾼다.
 *
 *  알림만 `finance_dept 보고` · `research_dept 보고` 처럼 **내부 이름**을
 *  그대로 보여 주고 있었다(실측). 화면의 다른 곳은 전부 한글이다
 *  — 금융투자부·학술연구부. 알림이 유일하게 속을 드러내는 자리였다.
 *
 *  문구를 다시 만들지 않고 치환만 한다. 알림은 서버·에이전트·화면 여러
 *  곳에서 만들어져서, 모양을 하나로 맞추려면 그 전부를 건드려야 한다. */
function humanize(text: string): string {
  let out = text;
  for (const [id, label] of Object.entries(deptLabels)) {
    out = out.split(id).join(label);
  }
  return out;
}

export interface Notification {
  id: string;
  type: 'info' | 'success' | 'warning' | 'error';
  message: string;
  time: Date;
  read: boolean;
  link?: () => void;
}

interface Props {
  notifications: Notification[];
  open: boolean;
  onToggle: () => void;
  onRead: (id: string) => void;
  onReadAll: () => void;
  onRemove: (id: string) => void;
  onClearAll: () => void;
  containerRef: React.RefObject<HTMLDivElement>;
}

const TYPE_META: Record<string, { icon: string; color: string; bg: string }> = {
  info:    { icon: 'ℹ',  color: C.info, bg: 'rgba(107,155,209,0.15)'  },
  success: { icon: '✓',  color: C.primary, bg: 'rgba(var(--primary-rgb),0.15)'  },
  warning: { icon: '⚠',  color: C.warn, bg: 'rgba(217,162,60,0.15)'  },
  error:   { icon: '✕',  color: C.danger, bg: 'rgba(229,83,75,0.15)'   },
};

function fmtTime(d: Date): string {
  const now = Date.now();
  const diff = now - d.getTime();
  if (diff < 60000) return '방금 전';
  if (diff < 3600000) return `${Math.floor(diff / 60000)}분 전`;
  const hm = d.toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false });
  // 오늘이 아니면 날짜를 붙인다(12-09). 시:분만 있으면 6주 전 보고가
  // 오늘 밤 일처럼 읽혔다.
  if (new Date().toDateString() === d.toDateString()) return hm;
  return `${d.getMonth() + 1}/${d.getDate()} ${hm}`;
}

export default function NotificationBell({
  notifications, open, onToggle, onRead, onReadAll, onRemove, onClearAll, containerRef
}: Props) {
  const unread = notifications.filter(n => !n.read).length;

  return (
    <div className="nb-root" ref={containerRef}>
      {/* 벨 버튼 */}
      <button className={`nb-bell ${open ? 'open' : ''}`} onClick={onToggle} title="알림">
        <span className="nb-bell-icon"><Icon name="bell" size={17} /></span>
        {unread > 0 && (
          <span className="nb-badge">{unread > 99 ? '99+' : unread}</span>
        )}
      </button>

      {/* 드롭다운 */}
      {open && (
        <div className="nb-dropdown">
          <div className="nb-dropdown-header">
            <span className="nb-dropdown-title">알림</span>
            <div className="nb-dropdown-actions">
              {unread > 0 && (
                <button className="nb-action-btn" onClick={onReadAll}>모두 읽음</button>
              )}
              {notifications.length > 0 && (
                <button className="nb-action-btn" onClick={onClearAll}>전체 삭제</button>
              )}
            </div>
          </div>

          <div className="nb-list">
            {notifications.length === 0 && (
              <div className="nb-empty">
                <span style={{ opacity: 0.3 }}><Icon name="bell" size={28} /></span>
                <span>새 알림이 없습니다</span>
              </div>
            )}
            {notifications.map(n => {
              const meta = TYPE_META[n.type] ?? TYPE_META.info;
              return (
                <div
                  key={n.id}
                  className={`nb-item ${n.read ? 'read' : ''}`}
                  onClick={() => { onRead(n.id); n.link?.(); }}
                >
                  <div className="nb-item-icon" style={{ background: meta.bg, color: meta.color }}>
                    {meta.icon}
                  </div>
                  <div className="nb-item-body">
                    <div className="nb-item-msg">{humanize(n.message)}</div>
                    <div className="nb-item-time">{fmtTime(n.time)}</div>
                  </div>
                  <button className="nb-item-dismiss" onClick={e => { e.stopPropagation(); onRemove(n.id); }}>
                    ✕
                  </button>
                  {!n.read && <span className="nb-unread-dot" />}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
