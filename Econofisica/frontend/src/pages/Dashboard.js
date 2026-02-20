import React, { useEffect, useState, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { getRobots } from '../services/api';
import useStore from '../store/useStore';
import EquityCurve from '../components/Charts/EquityCurve';

const S = {
  grid: { display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 16, marginBottom: 24 },
  card: {
    background: '#13161f', border: '1px solid #1e2433',
    borderRadius: 12, padding: '18px 20px',
  },
  cardLabel: { fontSize: 12, color: '#718096', marginBottom: 8, fontWeight: 500 },
  cardValue: { fontSize: 26, fontWeight: 700, color: '#e2e8f0' },
  cardSub: { fontSize: 12, color: '#718096', marginTop: 4 },
  section: { marginBottom: 24 },
  sectionTitle: { fontSize: 15, fontWeight: 600, color: '#cbd5e0', marginBottom: 12 },
  table: { width: '100%', borderCollapse: 'collapse' },
  th: {
    textAlign: 'left', fontSize: 11, fontWeight: 600, color: '#718096',
    padding: '8px 12px', borderBottom: '1px solid #1e2433', textTransform: 'uppercase',
  },
  td: {
    padding: '12px 12px', fontSize: 13, color: '#cbd5e0',
    borderBottom: '1px solid #1a1d27',
  },
  badge: (status) => ({
    display: 'inline-block', padding: '3px 10px', borderRadius: 20, fontSize: 11, fontWeight: 600,
    background: status === 'active' ? 'rgba(72,187,120,0.15)'
      : status === 'paused' ? 'rgba(236,201,75,0.15)' : 'rgba(113,128,150,0.15)',
    color: status === 'active' ? '#48bb78'
      : status === 'paused' ? '#ecc94b' : '#718096',
  }),
  pnl: (val) => ({ color: val >= 0 ? '#48bb78' : '#f56565', fontWeight: 600 }),
  link: { color: '#a78bfa', cursor: 'pointer', textDecoration: 'underline' },
  empty: {
    textAlign: 'center', padding: '40px', color: '#718096', fontSize: 14,
    background: '#13161f', borderRadius: 12, border: '1px solid #1e2433',
  },
};

function MetricCard({ label, value, sub, color }) {
  return (
    <div style={S.card}>
      <div style={S.cardLabel}>{label}</div>
      <div style={{ ...S.cardValue, color: color || '#e2e8f0' }}>{value}</div>
      {sub && <div style={S.cardSub}>{sub}</div>}
    </div>
  );
}

export default function Dashboard() {
  const [robots, setRobots] = useState([]);
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();
  const setStoreRobots = useStore((s) => s.setRobots);
  const storeRobots = useStore((s) => s.robots);

  const load = useCallback(async () => {
    try {
      const data = await getRobots();
      setRobots(data);
      setStoreRobots(data);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  }, [setStoreRobots]);

  useEffect(() => {
    load();
    const interval = setInterval(load, 10000);
    return () => clearInterval(interval);
  }, [load]);

  // Usa dados do store (com updates em tempo real) quando disponíveis
  const displayRobots = storeRobots.length > 0 ? storeRobots : robots;

  const activeRobots = displayRobots.filter((r) => r.status === 'active');
  const totalPnL = displayRobots.reduce((acc, r) => {
    const stats = r.realtime_stats;
    return acc + (stats?.total_pnl ?? (r.capital_current - r.capital_initial));
  }, 0);
  const totalCapital = displayRobots.reduce((acc, r) => {
    const stats = r.realtime_stats;
    return acc + (stats?.capital_current ?? r.capital_current);
  }, 0);
  const openTrades = displayRobots.filter((r) => r.realtime_stats?.has_open_position).length;

  if (loading && !displayRobots.length) {
    return <div style={{ color: '#718096', textAlign: 'center', marginTop: 60 }}>Carregando...</div>;
  }

  return (
    <div>
      {/* Métricas globais */}
      <div style={S.grid}>
        <MetricCard label="Capital Total" value={`$${totalCapital.toLocaleString('pt-BR', { minimumFractionDigits: 2 })}`} />
        <MetricCard
          label="P&L Consolidado"
          value={`${totalPnL >= 0 ? '+' : ''}$${totalPnL.toFixed(2)}`}
          color={totalPnL >= 0 ? '#48bb78' : '#f56565'}
        />
        <MetricCard label="Robôs Ativos" value={activeRobots.length} sub={`de ${displayRobots.length} total`} />
        <MetricCard label="Posições Abertas" value={openTrades} sub="em tempo real" />
      </div>

      {/* Tabela de robôs */}
      <div style={S.section}>
        <div style={S.sectionTitle}>Robôs</div>
        {displayRobots.length === 0 ? (
          <div style={S.empty}>
            Nenhum robô criado ainda.{' '}
            <span style={S.link} onClick={() => navigate('/robots')}>Criar primeiro robô</span>
          </div>
        ) : (
          <div style={{ background: '#13161f', borderRadius: 12, border: '1px solid #1e2433', overflow: 'hidden' }}>
            <table style={S.table}>
              <thead>
                <tr>
                  {['Nome', 'Símbolo', 'Estratégia', 'Status', 'Capital', 'P&L', 'Win Rate', ''].map((h) => (
                    <th key={h} style={S.th}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {displayRobots.map((robot) => {
                  const stats = robot.realtime_stats;
                  const pnl = stats?.total_pnl ?? (robot.capital_current - robot.capital_initial);
                  const capital = stats?.capital_current ?? robot.capital_current;
                  const winRate = stats?.win_rate ?? '—';

                  return (
                    <tr key={robot.id} style={{ cursor: 'pointer' }} onClick={() => navigate(`/robots/${robot.id}`)}>
                      <td style={S.td}>{robot.name}</td>
                      <td style={{ ...S.td, fontWeight: 600 }}>{robot.symbol}</td>
                      <td style={S.td}>{robot.timeframe} · {robot.strategy}</td>
                      <td style={S.td}><span style={S.badge(robot.status)}>{robot.status}</span></td>
                      <td style={S.td}>${capital.toFixed(2)}</td>
                      <td style={S.td}><span style={S.pnl(pnl)}>{pnl >= 0 ? '+' : ''}${pnl.toFixed(2)}</span></td>
                      <td style={S.td}>{winRate !== '—' ? `${winRate}%` : '—'}</td>
                      <td style={S.td}>
                        <span style={S.link}>Ver →</span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Equity curves dos robôs ativos */}
      {activeRobots.length > 0 && (
        <div style={S.section}>
          <div style={S.sectionTitle}>Posições Abertas</div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 12 }}>
            {activeRobots
              .filter((r) => r.realtime_stats?.has_open_position)
              .map((robot) => {
                const pos = robot.realtime_stats?.open_position;
                const currentCapital = robot.realtime_stats?.capital_current ?? robot.capital_current;
                return (
                  <div key={robot.id} style={{ ...S.card, cursor: 'pointer' }} onClick={() => navigate(`/robots/${robot.id}`)}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 8 }}>
                      <span style={{ fontWeight: 600, color: '#e2e8f0' }}>{robot.name}</span>
                      <span style={{ ...S.badge(pos?.direction === 'long' ? 'active' : 'paused') }}>
                        {pos?.direction?.toUpperCase()}
                      </span>
                    </div>
                    <div style={{ fontSize: 12, color: '#718096' }}>
                      {robot.symbol} · Entrada @ ${pos?.entry_price?.toFixed(4)}
                    </div>
                    <div style={{ marginTop: 8, fontSize: 13, color: '#a78bfa', fontWeight: 600 }}>
                      Capital: ${currentCapital?.toFixed(2)}
                    </div>
                  </div>
                );
              })}
          </div>
        </div>
      )}
    </div>
  );
}
