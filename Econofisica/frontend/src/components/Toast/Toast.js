import React, { useEffect } from 'react';
import useStore from '../../store/useStore';

const COLORS = {
  success: { bg: 'rgba(72, 187, 120, 0.15)', border: '#48bb78', text: '#48bb78', icon: '\u2713' },
  error:   { bg: 'rgba(245, 101, 101, 0.15)', border: '#f56565', text: '#f56565', icon: '\u2717' },
  warning: { bg: 'rgba(236, 201, 75, 0.15)', border: '#ecc94b', text: '#ecc94b', icon: '\u26A0' },
  info:    { bg: 'rgba(124, 106, 247, 0.15)', border: '#7c6af7', text: '#7c6af7', icon: '\u2139' },
};

function ToastItem({ toast }) {
  const removeToast = useStore(s => s.removeToast);
  const c = COLORS[toast.type] || COLORS.info;

  useEffect(() => {
    const timer = setTimeout(() => removeToast(toast.id), toast.duration || 5000);
    return () => clearTimeout(timer);
  }, [toast.id, toast.duration, removeToast]);

  return (
    <div style={{
      display: 'flex', alignItems: 'center', gap: 10,
      padding: '12px 16px', borderRadius: 10,
      background: c.bg, border: `1px solid ${c.border}`,
      color: c.text, fontSize: 13, fontWeight: 600,
      minWidth: 280, maxWidth: 420,
      boxShadow: '0 4px 20px rgba(0,0,0,0.4)',
      animation: 'toast-slide-in 0.3s ease-out',
      cursor: 'pointer',
    }} onClick={() => removeToast(toast.id)}>
      <span style={{ fontSize: 16 }}>{c.icon}</span>
      <span style={{ flex: 1 }}>{toast.message}</span>
      <span style={{ opacity: 0.5, fontSize: 16, marginLeft: 8 }}>&times;</span>
    </div>
  );
}

export default function ToastContainer() {
  const toasts = useStore(s => s.toasts);

  if (!toasts.length) return null;

  return (
    <>
      <style>{`
        @keyframes toast-slide-in {
          from { transform: translateX(100%); opacity: 0; }
          to { transform: translateX(0); opacity: 1; }
        }
      `}</style>
      <div style={{
        position: 'fixed', top: 16, right: 16,
        display: 'flex', flexDirection: 'column', gap: 8,
        zIndex: 10000, pointerEvents: 'auto',
      }}>
        {toasts.map(t => <ToastItem key={t.id} toast={t} />)}
      </div>
    </>
  );
}
