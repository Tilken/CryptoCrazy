import React, { useEffect } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import useStore from '../../store/useStore';
import HealthIndicator from './HealthIndicator';

const PIPELINE = [
  {
    section: 'PESQUISA', step: 1,
    items: [
      { to: '/assets', icon: '💎', label: 'Ativos' },
      { to: '/econophysics', icon: '🔬', label: 'Econofísica' },
    ],
  },
  {
    section: 'CONSTRUÇÃO', step: 2,
    items: [
      { to: '/evolution', icon: '🧬', label: 'Evolution' },
      { to: '/backtest', icon: '🧪', label: 'Backtest' },
      { to: '/library', icon: '📚', label: 'Estratégias' },
    ],
  },
  {
    section: 'PRODUÇÃO', step: 3,
    items: [
      { to: '/alpha-factory', icon: '🏭', label: 'Alpha Factory' },
      { to: '/portfolio', icon: '🏛️', label: 'Portfólio' },
      { to: '/robots', icon: '🤖', label: 'Robôs' },
    ],
  },
];

const S = {
  sidebar: {
    width: 220, minWidth: 220, background: '#13161f',
    borderRight: '1px solid #1e2433', display: 'flex', flexDirection: 'column',
  },
  logo: {
    padding: '20px 16px', borderBottom: '1px solid #1e2433',
    display: 'flex', alignItems: 'center', gap: 10,
  },
  logoIcon: { fontSize: 28 },
  logoText: { fontSize: 15, fontWeight: 700, color: '#7c6af7', lineHeight: 1.2 },
  logoSub: { fontSize: 10, color: '#718096' },
  nav: { padding: '8px 8px', flex: 1, overflowY: 'auto' },
  // Dashboard link (standalone)
  dashLink: {
    display: 'flex', alignItems: 'center', gap: 10,
    padding: '10px 12px', borderRadius: 8, textDecoration: 'none',
    color: '#94a3b8', fontSize: 14, marginBottom: 4, transition: 'all 0.15s',
  },
  dashLinkActive: { background: 'rgba(124,106,247,0.15)', color: '#a78bfa' },
  // Section header
  sectionHeader: (isActiveSection) => ({
    display: 'flex', alignItems: 'center', justifyContent: 'space-between',
    padding: '6px 12px', marginTop: 12, marginBottom: 2,
    opacity: isActiveSection ? 1 : 0.6,
  }),
  sectionLabel: {
    fontSize: 10, fontWeight: 800, letterSpacing: '0.08em',
    color: '#4a5568', textTransform: 'uppercase',
  },
  sectionLine: (isActiveSection) => ({
    flex: 1, height: 1, marginLeft: 8, marginRight: 4,
    background: isActiveSection ? '#7c6af740' : '#1e2433',
  }),
  stepChevron: (isActiveSection) => ({
    fontSize: 10, color: isActiveSection ? '#a78bfa' : '#4a5568',
    transition: 'color 0.15s',
  }),
  // Section items wrapper with left pipeline line
  sectionItems: {
    marginLeft: 20, paddingLeft: 12,
    borderLeft: '2px solid #1e2433',
  },
  // Nav link inside section
  navLink: {
    display: 'flex', alignItems: 'center', gap: 10,
    padding: '8px 10px', borderRadius: 8, textDecoration: 'none',
    color: '#94a3b8', fontSize: 13, marginBottom: 1, transition: 'all 0.15s',
  },
  navLinkActive: { background: 'rgba(124,106,247,0.15)', color: '#a78bfa' },
  icon: { fontSize: 16, width: 22, textAlign: 'center' },
  activeDot: {
    width: 7, height: 7, borderRadius: '50%',
    background: '#48bb78', boxShadow: '0 0 8px #48bb78',
    animation: 'pulse 1.5s infinite',
  },
  evoProg: {
    height: 3, borderRadius: 2, background: '#1e2433',
    marginTop: 2, marginLeft: 32, marginRight: 10, overflow: 'hidden',
  },
  evoProgBar: (pct) => ({
    width: `${pct}%`, height: '100%', borderRadius: 2,
    background: 'linear-gradient(90deg, #7c6af7, #48bb78)',
    transition: 'width 0.5s ease',
  }),
  // Footer
  footer: { padding: '12px 16px', borderTop: '1px solid #1e2433' },
  settingsLink: {
    display: 'flex', alignItems: 'center', gap: 10,
    padding: '8px 10px', borderRadius: 8, textDecoration: 'none',
    color: '#4a5568', fontSize: 12, marginBottom: 8, transition: 'all 0.15s',
  },
  settingsActive: { background: 'rgba(124,106,247,0.1)', color: '#94a3b8' },
  wsStatus: { display: 'flex', alignItems: 'center', gap: 8, fontSize: 11, color: '#4a5568' },
  dot: (connected) => ({
    width: 7, height: 7, borderRadius: '50%',
    background: connected ? '#48bb78' : '#f56565',
  }),
};

export default function Sidebar() {
  const wsConnected = useStore((s) => s.wsConnected);
  const evoStatus = useStore((s) => s.evoStatus);
  const isBacktesting = useStore((s) => s.isBacktesting);
  const isArchitecting = useStore((s) => s.isArchitecting);
  const location = useLocation();

  const factoryStatus = useStore((s) => s.factoryStatus);
  const factoryRunning = factoryStatus && !['done', 'error'].includes(factoryStatus.status) && !!factoryStatus.status;
  const portfolioStatus = useStore((s) => s.portfolioStatus);
  const portfolioRunning = portfolioStatus && !['done', 'error'].includes(portfolioStatus.status) && !!portfolioStatus.status;
  const robots = useStore((s) => s.robots);
  const activeRobots = robots?.filter(r => r.status === 'active')?.length || 0;

  const evoRunning = evoStatus?.status === 'running';
  const evoPct = evoStatus ? Math.round((evoStatus.generation / Math.max(evoStatus.total_generations, 1)) * 100) : 0;

  // Factory progress (5 stages)
  const factoryPct = factoryRunning && factoryStatus?.progress_pct ? factoryStatus.progress_pct : 0;

  useEffect(() => {
    if (evoRunning) document.title = `🧬 ${evoPct}% - Econofísica`;
    else if (factoryRunning) document.title = `🏭 ${factoryPct}% - Econofísica`;
    else document.title = 'Econofísica Trading System';
  }, [evoRunning, evoPct, factoryRunning, factoryPct]);

  // Determine which section the current route belongs to
  const currentPath = location.pathname;
  const activeSection = PIPELINE.find(g =>
    g.items.some(i => currentPath.startsWith(i.to))
  )?.step || 0;

  return (
    <aside style={S.sidebar}>
      <style>{`
        @keyframes pulse {
          0% { transform: scale(0.9); opacity: 0.7; }
          50% { transform: scale(1.1); opacity: 1; }
          100% { transform: scale(0.9); opacity: 0.7; }
        }
        .sidebar-link:hover { background: rgba(124,106,247,0.08) !important; }
      `}</style>

      <div style={S.logo}>
        <span style={S.logoIcon}>🌊</span>
        <div>
          <div style={S.logoText}>Econofísica</div>
          <div style={S.logoSub}>Trading System v2</div>
        </div>
      </div>

      <nav style={S.nav}>
        {/* Dashboard — standalone */}
        <NavLink
          to="/dashboard"
          className="sidebar-link"
          style={({ isActive }) => ({ ...S.dashLink, ...(isActive ? S.dashLinkActive : {}) })}
        >
          <span style={{ ...S.icon, fontSize: 18 }}>📊</span>
          <span style={{ flex: 1 }}>Dashboard</span>
        </NavLink>

        {/* Pipeline sections */}
        {PIPELINE.map(({ section, step, items }) => {
          const isActive = activeSection === step;
          return (
            <div key={section}>
              <div style={S.sectionHeader(isActive)}>
                <span style={S.sectionLabel}>{section}</span>
                <div style={S.sectionLine(isActive)} />
                <span style={S.stepChevron(isActive)}>&#9662;</span>
              </div>
              <div style={{
                ...S.sectionItems,
                borderLeftColor: isActive ? '#7c6af740' : '#1e2433',
              }}>
                {items.map(({ to, icon, label }) => (
                  <div key={to}>
                    <NavLink
                      to={to}
                      className="sidebar-link"
                      style={({ isActive: linkActive }) => ({
                        ...S.navLink,
                        ...(linkActive ? S.navLinkActive : {}),
                      })}
                    >
                      <span style={S.icon}>{icon}</span>
                      <span style={{ flex: 1 }}>{label}</span>
                      {to === '/evolution' && (evoRunning || portfolioRunning) && <div style={S.activeDot} />}
                      {to === '/backtest' && isBacktesting && <div style={S.activeDot} />}
                      {to === '/portfolio' && isArchitecting && <div style={S.activeDot} />}
                      {to === '/alpha-factory' && factoryRunning && <div style={S.activeDot} />}
                      {to === '/robots' && activeRobots > 0 && (
                        <span style={{ fontSize: 10, color: '#48bb78', fontWeight: 700, minWidth: 16, textAlign: 'center' }}>{activeRobots}</span>
                      )}
                    </NavLink>
                    {/* Inline progress bar for evolution */}
                    {to === '/evolution' && evoRunning && (
                      <div style={S.evoProg}>
                        <div style={S.evoProgBar(evoPct)} />
                      </div>
                    )}
                    {/* Inline progress bar for alpha factory */}
                    {to === '/alpha-factory' && factoryRunning && factoryPct > 0 && (
                      <div style={S.evoProg}>
                        <div style={S.evoProgBar(factoryPct)} />
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          );
        })}
      </nav>

      <div style={S.footer}>
        <NavLink
          to="/settings"
          className="sidebar-link"
          style={({ isActive }) => ({ ...S.settingsLink, ...(isActive ? S.settingsActive : {}) })}
        >
          <span style={{ fontSize: 14 }}>⚙️</span>
          <span>Configurações</span>
        </NavLink>
        <HealthIndicator />
      </div>
    </aside>
  );
}
