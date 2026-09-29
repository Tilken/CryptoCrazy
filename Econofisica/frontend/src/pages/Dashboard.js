import React, { useEffect, useState, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { getRobots, getSymbols, econophysicsAPI } from '../services/api';
import useStore from '../store/useStore';
import EquityCurve from '../components/Charts/EquityCurve';
import RiskBanner from '../components/Dashboard/RiskBanner';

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

// Ising fragility color: green (stable) -> yellow -> red (fragile)
function fragilityColor(val) {
  if (val < 0.3) return '#48bb78';
  if (val < 0.5) return '#ecc94b';
  if (val < 0.7) return '#ed8936';
  return '#f56565';
}

function FragilityBar({ symbol, fragility, regime }) {
  const pct = Math.min(fragility * 100, 100);
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 8 }}>
      <span style={{ width: 70, fontSize: 12, fontWeight: 700, color: '#e2e8f0' }}>{symbol.replace('USDT', '')}</span>
      <div style={{ flex: 1, height: 8, background: '#1a1d27', borderRadius: 4, overflow: 'hidden' }}>
        <div style={{ width: `${pct}%`, height: '100%', background: fragilityColor(fragility), borderRadius: 4, transition: 'width 0.5s' }} />
      </div>
      <span style={{ width: 40, fontSize: 11, fontWeight: 600, color: fragilityColor(fragility), textAlign: 'right' }}>{(fragility * 100).toFixed(0)}%</span>
      <span style={{
        fontSize: 9, padding: '2px 6px', borderRadius: 8, fontWeight: 600,
        background: regime === 'critical' ? 'rgba(245,101,101,0.15)' : regime === 'herding' ? 'rgba(237,137,54,0.15)' : 'rgba(72,187,120,0.15)',
        color: regime === 'critical' ? '#f56565' : regime === 'herding' ? '#ed8936' : '#48bb78',
      }}>{regime}</span>
    </div>
  );
}

export default function Dashboard() {
  const robots = useStore((s) => s.robots);
  const setStoreRobots = useStore((s) => s.setRobots);
  const [loading, setLoading] = useState(true);
  const [fragilities, setFragilities] = useState({});
  const navigate = useNavigate();

  const load = useCallback(async () => {
    try {
      const data = await getRobots();
      setStoreRobots(data);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  }, [setStoreRobots]);

  // Load Ising fragilities for pinned symbols
  const loadFragilities = useCallback(async () => {
    try {
      const syms = await getSymbols();
      const results = {};
      for (const sym of (syms || []).slice(0, 6)) {
        try {
          const res = await econophysicsAPI.isingCompute(sym, 60);
          const r = res.result || res;
          results[sym] = {
            fragility: r.fragility_index || 0,
            regime: r.regime || 'normal',
          };
        } catch { /* skip */ }
      }
      setFragilities(results);
    } catch { /* silent */ }
  }, []);

  useEffect(() => {
    load();
    loadFragilities();
    const interval = setInterval(load, 10000);
    const fragilityInterval = setInterval(loadFragilities, 60000); // update every 1 min
    return () => { clearInterval(interval); clearInterval(fragilityInterval); };
  }, [load, loadFragilities]);

  // UI2 fix: backend returns 'running' for active robots
  const ACTIVE_STATUSES = ['active', 'running'];
  const activeRobots = robots.filter((r) => ACTIVE_STATUSES.includes(r.status));
  const totalPnL = robots.reduce((acc, r) => {
    const stats = r.realtime_stats;
    return acc + (stats?.total_pnl ?? (r.capital_current - r.capital_initial));
  }, 0);
  const totalCapital = robots.reduce((acc, r) => {
    const stats = r.realtime_stats;
    return acc + (stats?.capital_current ?? r.capital_current);
  }, 0);
  const openTrades = robots.filter((r) => r.realtime_stats?.has_open_position).length;

  if (loading && !robots.length) {
    return <div style={{ color: '#718096', textAlign: 'center', marginTop: 60 }}>Carregando...</div>;
  }

  return (
    <div>
      {/* UX-03: aggregated risk banner — shows only when there's something to worry about */}
      <RiskBanner robots={robots} fragilities={fragilities} />

      {/* Métricas globais */}
      <div style={S.grid}>
        <MetricCard label="Capital Total" value={`$${totalCapital.toLocaleString('pt-BR', { minimumFractionDigits: 2 })}`} />
        <MetricCard
          label="P&L Consolidado"
          value={`${totalPnL >= 0 ? '+' : ''}$${totalPnL.toFixed(2)}`}
          color={totalPnL >= 0 ? '#48bb78' : '#f56565'}
        />
        <MetricCard label="Robôs Ativos" value={activeRobots.length} sub={`de ${robots.length} total`} />
        <MetricCard label="Posições Abertas" value={openTrades} sub="em tempo real" />
      </div>

      {/* Ising Fragility Monitor */}
      {Object.keys(fragilities).length > 0 && (
        <div style={{ ...S.section, display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
          <div style={{ ...S.card, padding: '16px 20px' }}>
            <div style={{ fontSize: 12, fontWeight: 700, color: '#718096', marginBottom: 12, textTransform: 'uppercase' }}>
              Fragilidade Ising (Tempo Real)
            </div>
            {Object.entries(fragilities).map(([sym, data]) => (
              <FragilityBar key={sym} symbol={sym} fragility={data.fragility} regime={data.regime} />
            ))}
          </div>
          <div style={{ ...S.card, padding: '16px 20px', display: 'flex', flexDirection: 'column', justifyContent: 'center' }}>
            <div style={{ fontSize: 12, fontWeight: 700, color: '#718096', marginBottom: 8, textTransform: 'uppercase' }}>
              Regime Dominante
            </div>
            {(() => {
              const vals = Object.values(fragilities);
              const avgFrag = vals.length ? vals.reduce((a, v) => a + v.fragility, 0) / vals.length : 0;
              const critCount = vals.filter(v => v.regime === 'critical').length;
              const dominantRegime = critCount >= 2 ? 'critical' : avgFrag > 0.5 ? 'herding' : 'normal';
              return (
                <>
                  <div style={{ fontSize: 36, fontWeight: 800, color: fragilityColor(avgFrag) }}>
                    {(avgFrag * 100).toFixed(0)}%
                  </div>
                  <div style={{ fontSize: 12, color: '#718096', marginTop: 4 }}>
                    {dominantRegime === 'critical' ? 'REGIME CRITICO — Proteja posicoes' :
                     dominantRegime === 'herding' ? 'Efeito manada detectado — Cautela' :
                     'Mercado estavel — Operacao normal'}
                  </div>
                </>
              );
            })()}
          </div>
        </div>
      )}

      {/* Tabela de robôs */}
      <div style={S.section}>
        <div style={S.sectionTitle}>Robôs</div>
        {robots.length === 0 ? (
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
                {robots.map((robot) => {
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
