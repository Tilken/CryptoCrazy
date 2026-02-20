import React, { useEffect } from 'react';
import { NavLink } from 'react-router-dom';
import useStore from '../../store/useStore';

const NAV_ITEMS = [
  { to: '/dashboard', icon: '📊', label: 'Dashboard' },
  { to: '/robots', icon: '🤖', label: 'Robôs' },
  { to: '/evolution', icon: '🧬', label: 'Evolution' },
  { to: '/backtest', icon: '🧪', label: 'Backtest' },
  { to: '/settings', icon: '⚙️', label: 'Configurações' },
];

const S = {
  sidebar: {
    width: 220,
    minWidth: 220,
    background: '#13161f',
    borderRight: '1px solid #1e2433',
    display: 'flex',
    flexDirection: 'column',
    padding: '0',
  },
  logo: {
    padding: '20px 16px',
    borderBottom: '1px solid #1e2433',
    display: 'flex',
    alignItems: 'center',
    gap: 10,
  },
  logoIcon: { fontSize: 28 },
  logoText: {
    fontSize: 15,
    fontWeight: 700,
    color: '#7c6af7',
    lineHeight: 1.2,
  },
  logoSub: { fontSize: 10, color: '#718096', fontWeight: 400 },
  nav: { padding: '12px 8px', flex: 1 },
  navLink: {
    display: 'flex',
    alignItems: 'center',
    gap: 10,
    padding: '10px 12px',
    borderRadius: 8,
    textDecoration: 'none',
    color: '#94a3b8',
    fontSize: 14,
    fontWeight: 500,
    marginBottom: 2,
    transition: 'all 0.15s',
  },
  navLinkActive: {
    background: 'rgba(124,106,247,0.15)',
    color: '#a78bfa',
  },
  icon: { fontSize: 18, width: 24, textAlign: 'center' },
  footer: {
    padding: '12px 16px',
    borderTop: '1px solid #1e2433',
  },
  wsStatus: {
    display: 'flex',
    alignItems: 'center',
    gap: 8,
    fontSize: 12,
    color: '#718096',
  },
  dot: (connected) => ({
    width: 8,
    height: 8,
    borderRadius: '50%',
    background: connected ? '#48bb78' : '#f56565',
    flexShrink: 0,
  }),
};

export default function Sidebar() {
  const wsConnected = useStore((s) => s.wsConnected);
  const evoStatus = useStore((s) => s.evoStatus);

  const evoRunning = evoStatus?.status === 'running';
  const evoPct = evoStatus
    ? Math.round((evoStatus.generation / Math.max(evoStatus.total_generations, 1)) * 100)
    : 0;

  // Título do browser reflete progresso da evolução
  useEffect(() => {
    if (evoRunning) {
      document.title = `🧬 ${evoPct}% Gen ${evoStatus.generation}/${evoStatus.total_generations} — Econofísica`;
    } else if (evoStatus?.status === 'done') {
      document.title = `✅ Evolução concluída — Econofísica`;
    } else {
      document.title = 'Econofísica Trading System';
    }
  }, [evoRunning, evoPct, evoStatus]);

  return (
    <aside style={S.sidebar}>
      <div style={S.logo}>
        <span style={S.logoIcon}>🌊</span>
        <div>
          <div style={S.logoText}>Econofísica</div>
          <div style={S.logoSub}>Trading System v2</div>
        </div>
      </div>

      <nav style={S.nav}>
        {NAV_ITEMS.map(({ to, icon, label }) => (
          <NavLink
            key={to}
            to={to}
            style={({ isActive }) => ({
              ...S.navLink,
              ...(isActive ? S.navLinkActive : {}),
            })}
          >
            <span style={S.icon}>{icon}</span>
            <span style={{ flex: 1 }}>{label}</span>
            {/* Badge de evolução rodando ao lado do item Evolution */}
            {to === '/evolution' && evoRunning && (
              <span style={{
                fontSize: 10,
                fontWeight: 700,
                color: '#48bb78',
                background: 'rgba(72,187,120,0.15)',
                border: '1px solid rgba(72,187,120,0.3)',
                borderRadius: 10,
                padding: '2px 6px',
                flexShrink: 0,
              }}>
                {evoPct}%
              </span>
            )}
            {to === '/evolution' && evoStatus?.status === 'done' && (
              <span style={{
                fontSize: 10,
                fontWeight: 700,
                color: '#a78bfa',
                background: 'rgba(124,106,247,0.15)',
                borderRadius: 10,
                padding: '2px 6px',
                flexShrink: 0,
              }}>
                ✓ Pronto
              </span>
            )}
          </NavLink>
        ))}
      </nav>

      <div style={S.footer}>
        {/* Status da evolução no rodapé quando rodando */}
        {evoRunning && (
          <div style={{ marginBottom: 8, padding: '6px 8px', background: 'rgba(72,187,120,0.08)', borderRadius: 6, border: '1px solid rgba(72,187,120,0.2)' }}>
            <div style={{ fontSize: 10, color: '#48bb78', fontWeight: 600, marginBottom: 3 }}>
              🧬 Evoluindo... {evoPct}%
            </div>
            <div style={{ height: 3, background: '#1e2433', borderRadius: 2, overflow: 'hidden' }}>
              <div style={{ width: `${evoPct}%`, height: '100%', background: '#7c6af7', borderRadius: 2, transition: 'width 0.5s ease' }} />
            </div>
            <div style={{ fontSize: 10, color: '#64748b', marginTop: 2 }}>
              Gen {evoStatus.generation}/{evoStatus.total_generations}
            </div>
          </div>
        )}
        <div style={S.wsStatus}>
          <div style={S.dot(wsConnected)} />
          {wsConnected ? 'Conectado' : 'Desconectado'}
        </div>
      </div>
    </aside>
  );
}
