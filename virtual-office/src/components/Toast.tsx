import { useEffect, useState } from 'react';
import Icon from './Icon';
import { C } from '../theme';

export interface ToastItem {
  id: string;
  type: 'success' | 'error' | 'info' | 'warning';
  message: string;
}

const TYPE_META = {
  success: { icon: '✓', color: C.ok, bg: 'rgba(93,179,126,0.12)', border: 'rgba(93,179,126,0.3)' },
  error:   { icon: '✕', color: C.danger, bg: 'rgba(229,83,75,0.12)',  border: 'rgba(229,83,75,0.3)' },
  warning: { icon: '⚠', color: C.warn, bg: 'rgba(217,162,60,0.12)', border: 'rgba(217,162,60,0.3)' },
  info:    { icon: 'ℹ️', color: C.info, bg: 'rgba(107,155,209,0.12)', border: 'rgba(107,155,209,0.3)' },
};

function ToastCard({ toast, onDismiss }: { toast: ToastItem; onDismiss: () => void }) {
  const [visible, setVisible] = useState(false);
  const m = TYPE_META[toast.type];

  useEffect(() => {
    const t1 = setTimeout(() => setVisible(true), 10);
    const t2 = setTimeout(() => { setVisible(false); setTimeout(onDismiss, 300); }, 4500);
    return () => { clearTimeout(t1); clearTimeout(t2); };
  }, [onDismiss]);

  return (
    <div
      className="toast-card"
      style={{
        background: m.bg,
        borderColor: m.border,
        opacity: visible ? 1 : 0,
        transform: visible ? 'translateX(0)' : 'translateX(100%)',
      }}
      onClick={onDismiss}
    >
      <span className="toast-icon" style={{ color: m.color }}><Icon name={({ success: 'check', error: 'close', warning: 'alert', info: 'info' } as const)[toast.type]} size={15} /></span>
      <span className="toast-msg" style={{ color: m.color }}>{toast.message}</span>
    </div>
  );
}

export default function ToastContainer({ toasts, onDismiss }: {
  toasts: ToastItem[];
  onDismiss: (id: string) => void;
}) {
  if (toasts.length === 0) return null;
  return (
    <div className="toast-container">
      {toasts.map(t => (
        <ToastCard key={t.id} toast={t} onDismiss={() => onDismiss(t.id)} />
      ))}
    </div>
  );
}
