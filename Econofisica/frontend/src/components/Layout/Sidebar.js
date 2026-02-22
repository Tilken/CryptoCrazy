import React, { useEffect } from 'react';
import { NavLink } from 'react-router-dom';
import useStore from '../../store/useStore';

const NAV_ITEMS = [
  { to: '/dashboard', icon: '📊', label: 'Dashboard' },
  { to: '/robots', icon: '🤖', label: 'Robôs' },
  { to: '/evolution', icon: '🧬', label: 'Evolution' },
  { to: '/backtest', icon: '🧪', label: 'Backtest' },
  { to: '/library', icon: '📚', label: 'Estratégias' },
  { to: '/portfolio', icon: '🏛️', label: 'Portfólio' },
  { to: '/assets', icon: '💎', label: 'Ativos' },
  { to: '/settings', icon: '⚙️', label: 'Configurações' },
];

const S = {
  sidebar: { width: 220, minWidth: 220, background: '#13161f', borderRight: '1px solid #1e2433', display: 'flex', flexDirection: 'column' },
  logo: { padding: '20px 16px', borderBottom: '1px solid #1e2433', display: 'flex', alignItems: 'center', gap: 10 },
  logoIcon: { fontSize: 28 },
  logoText: { fontSize: 15, fontWeight: 700, color: '#7c6af7', lineHeight: 1.2 },
  logoSub: { fontSize: 10, color: '#718096' },
  nav: { padding: '12px 8px', flex: 1 },
  navLink: { display: 'flex', alignItems: 'center', gap: 10, padding: '10px 12px', borderRadius: 8, textDecoration: 'none', color: '#94a3b8', fontSize: 14, marginBottom: 2, transition: 'all 0.15s' },
  navLinkActive: { background: 'rgba(124,106,247,0.15)', color: '#a78bfa' },
  icon: { fontSize: 18, width: 24, textAlign: 'center' },
  activeDot: { width: 8, height: 8, borderRadius: '50%', background: '#48bb78', boxShadow: '0 0 8px #48bb78', animation: 'pulse 1.5s infinite' },
  footer: { padding: '12px 16px', borderTop: '1px solid #1e2433' },
  wsStatus: { display: 'flex', alignItems: 'center', gap: 8, fontSize: 12, color: '#718096' },
  dot: (connected) => ({ width: 8, height: 8, borderRadius: '50%', background: connected ? '#48bb78' : '#f56565' }),
};

export default function Sidebar() {
  const wsConnected = useStore((s) => s.wsConnected);
  const evoStatus = useStore((s) => s.evoStatus);
  const isBacktesting = useStore((s) => s.isBacktesting);
  const isArchitecting = useStore((s) => s.isArchitecting);
  const activeDownloads = useStore((s) => s.activeDownloads);

  const evoRunning = evoStatus?.status === 'running';
  const evoPct = evoStatus ? Math.round((evoStatus.generation / Math.max(evoStatus.total_generations, 1)) * 100) : 0;

  useEffect(() => {
    if (evoRunning) document.title = `🧬 ${evoPct}% - Econofísica`;
    else document.title = 'Econofísica Trading System';
  }, [evoRunning, evoPct]);

  return (
    <aside style={S.sidebar}>
      <style>{`
        @keyframes pulse {
          0% { transform: scale(0.9); opacity: 0.7; }
          50% { transform: scale(1.1); opacity: 1; }
          100% { transform: scale(0.9); opacity: 0.7; }
        }
      `}</style>
      <div style={S.logo}>
        <span style={S.logoIcon}>🌊</span>
        <div>
          <div style={S.logoText}>Econofísica</div>
          <div style={S.logoSub}>Trading System v2</div>
        </div>
      </div>

      <nav style={S.nav}>
        {NAV_ITEMS.map(({ to, icon, label }) => (
          <NavLink key={to} to={to} style={({ isActive }) => ({ ...S.navLink, ...(isActive ? S.navLinkActive : {}) })}>
            <span style={S.icon}>{icon}</span>
            <span style={{ flex: 1 }}>{label}</span>
            {to === '/evolution' && evoRunning && <div style={S.activeDot} />}
            {to === '/backtest' && isBacktesting && <div style={S.activeDot} />}
            {to === '/portfolio' && isArchitecting && <div style={S.activeDot} />}
          </NavLink>
        ))}
      </nav>

      <div style={S.footer}>
        <div style={S.wsStatus}>
          <div style={S.dot(wsConnected)} />
          {wsConnected ? 'Conectado' : 'Desconectado'}
        </div>
      </div>
    </aside>
  );
}
