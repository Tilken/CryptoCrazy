import React, { useState, useEffect, useCallback } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { getRobot, getRobotTrades, getRobotLogs, getKlines, getKlinesFromCentral, startRobot, stopRobot, pauseRobot } from '../services/api';
import PriceChart from '../components/Charts/PriceChart';
import EquityCurve from '../components/Charts/EquityCurve';
import useStore from '../store/useStore';

const S = {
  header: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 },
  backBtn: { color: '#a78bfa', cursor: 'pointer', fontSize: 13, marginBottom: 8 },
  name: { fontSize: 22, fontWeight: 700, color: '#e2e8f0' },
  sub: { fontSize: 13, color: '#718096', marginTop: 4 },
  grid2: { display: 'grid', gridTemplateColumns: '2fr 1fr', gap: 20, marginBottom: 20 },
  grid4: { display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 14, marginBottom: 20 },
  card: { background: '#13161f', border: '1px solid #1e2433', borderRadius: 12, padding: '16px 18px' },
  metricLabel: { fontSize: 11, color: '#718096', marginBottom: 6, fontWeight: 600, textTransform: 'uppercase' },
  metricValue: { fontSize: 22, fontWeight: 700, color: '#e2e8f0' },
  sectionTitle: { fontSize: 14, fontWeight: 600, color: '#94a3b8', marginBottom: 12 },
  badge: (status) => ({
    display: 'inline-block', padding: '3px 10px', borderRadius: 20, fontSize: 11, fontWeight: 600,
    background: status === 'active' ? 'rgba(72,187,120,0.15)'
      : status === 'paused' ? 'rgba(236,201,75,0.15)' : 'rgba(113,128,150,0.15)',
    color: status === 'active' ? '#48bb78' : status === 'paused' ? '#ecc94b' : '#718096',
  }),
  btn: { padding: '8px 16px', borderRadius: 8, fontSize: 12, fontWeight: 600, cursor: 'pointer', border: 'none' },
  btnPrimary: { background: '#7c6af7', color: '#fff' },
  btnSecondary: { background: '#1e2433', color: '#94a3b8' },
  btnDanger: { background: 'rgba(245,101,101,0.15)', color: '#f56565' },
  btnWarn: { background: 'rgba(236,201,75,0.15)', color: '#ecc94b' },
  btnSuccess: { background: 'rgba(72,187,120,0.15)', color: '#48bb78' },
  actions: { display: 'flex', gap: 8, alignItems: 'center' },
  table: { width: '100%', borderCollapse: 'collapse' },
  th: { textAlign: 'left', fontSize: 11, fontWeight: 600, color: '#718096', padding: '8px 10px', borderBottom: '1px solid #1e2433', textTransform: 'uppercase' },
  td: { padding: '10px 10px', fontSize: 12, color: '#cbd5e0', borderBottom: '1px solid #1a1d27' },
  pnl: (val) => ({ color: val >= 0 ? '#48bb78' : '#f56565', fontWeight: 600 }),
  logEntry: { fontSize: 12, padding: '6px 0', borderBottom: '1px solid #1a1d27', display: 'flex', gap: 12 },
  logTime: { color: '#718096', flexShrink: 0 },
  tabBar: { display: 'flex', gap: 4, marginBottom: 14, background: '#0f1117', borderRadius: 8, padding: 4 },
  tab: (active) => ({
    padding: '7px 16px', borderRadius: 6, fontSize: 13, cursor: 'pointer', border: 'none',
    background: active ? '#1e2433' : 'transparent',
    color: active ? '#e2e8f0' : '#718096', fontWeight: active ? 600 : 400,
  }),
};

function MetricCard({ label, value, color }) {
  return (
    <div style={S.card}>
      <div style={S.metricLabel}>{label}</div>
      <div style={{ ...S.metricValue, color: color || '#e2e8f0' }}>{value}</div>
    </div>
  );
}

export default function RobotDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [robot, setRobot] = useState(null);
  const [trades, setTrades] = useState([]);
  const [logs, setLogs] = useState([]);
  const [candles, setCandles] = useState([]);
  const [realtimeStats, setRealtimeStats] = useState(null);
  const [recentSignal, setRecentSignal] = useState(null);
  const [tab, setTab] = useState('chart');
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);

  const storeRobots = useStore((s) => s.robots);
  const recentEvents = useStore((s) => s.recentEvents);
  const addToast = useStore((s) => s.addToast);

  const load = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    setLoadError(null);
    try {
      const r = await getRobot(id);
      setRobot(r);
      if (r.realtime_stats) setRealtimeStats(r.realtime_stats);

      const [t, l] = await Promise.all([getRobotTrades(id).catch(() => []), getRobotLogs(id).catch(() => [])]);
      setTrades(Array.isArray(t) ? t : []);
      setLogs(Array.isArray(l) ? l : []);

      if (r.symbol && r.timeframe) {
        const centralTimeframes = ['5m', '15m', '30m', '1h', '2h', '4h', '1d'];
        const tryCentral = () => centralTimeframes.includes(r.timeframe)
          ? getKlinesFromCentral(r.symbol, r.timeframe, 300)
          : Promise.reject();
        const klines = await getKlines(r.symbol, r.timeframe, 300)
          .catch(tryCentral)
          .catch(() => ({ candles: [] }));
        setCandles(klines?.candles ?? []);
      } else {
        setCandles([]);
      }
    } catch (e) {
      console.error(e);
      setRobot(null);
      const status = e.response?.status;
      const detail = e.response?.data?.detail;
      const msg = typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map((x) => x.msg || JSON.stringify(x)).join(', ') : e.message || 'Erro ao carregar';
      setLoadError(status === 404 ? 'Robô não encontrado.' : msg);
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [id, load]);

  // Sincroniza realtimeStats com o store quando o robô atualiza
  useEffect(() => {
    const found = storeRobots.find((r) => r.id === id);
    if (found?.realtime_stats) setRealtimeStats(found.realtime_stats);
  }, [storeRobots, id]);

  // Para sinal recente, filtre recentEvents por robot_id e event === 'signal'
  useEffect(() => {
    const evt = recentEvents.find((e) => e.robot_id === id && e.event === 'signal');
    if (evt?.data) setRecentSignal(evt.data);
  }, [recentEvents, id]);

  // Para novos trades em tempo real, filtre recentEvents por event === 'trade'
  useEffect(() => {
    const evt = recentEvents.find((e) => e.robot_id === id && e.event === 'trade');
    if (evt?.data) setTrades((prev) => [evt.data, ...prev].slice(0, 100));
  }, [recentEvents, id]);

  const action = async (fn) => {
    try {
      await fn();
      await load();
    } catch (e) {
      const detail = e.response?.data?.detail;
      const msg = typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map((x) => x.msg || JSON.stringify(x)).join(', ') : e.message || 'Erro';
      addToast(msg, 'error');
    }
  };

  if (loading) return <div style={{ color: '#718096', textAlign: 'center', marginTop: 60 }}>Carregando...</div>;
  if (!robot) return (
    <div style={{ textAlign: 'center', marginTop: 60 }}>
      <div style={{ color: '#f56565', marginBottom: 12 }}>{loadError || 'Robô não encontrado'}</div>
      <button type="button" style={{ color: '#a78bfa', cursor: 'pointer', textDecoration: 'underline', background: 'none', border: 'none' }} onClick={() => navigate('/robots')}>
        ← Voltar para Robôs
      </button>
    </div>
  );

  const stats = realtimeStats || robot.realtime_stats;
  const initCap = Number(robot.capital_initial) || 1000;
  const currCap = Number(stats?.capital_current ?? robot.capital_current ?? robot.capital_initial) || initCap;
  const pnl = stats?.total_pnl ?? (currCap - initCap);
  const capital = currCap;
  const winRate = stats?.win_rate ?? '—';
  const totalTrades = stats?.total_trades ?? (Array.isArray(trades) ? trades.length : 0);

  // Equity curve a partir dos trades
  const equityCurve = (() => {
    let cap = robot.capital_initial ?? 1000;
    const created = robot.created_at ? new Date(robot.created_at).getTime() : Date.now();
    const points = [{ timestamp: created, equity: cap }];
    const sorted = [...trades].reverse();
    for (const t of sorted) {
      if (t.pnl !== undefined && t.exit_time) {
        cap += t.pnl;
        points.push({ timestamp: new Date(t.exit_time).getTime(), equity: cap });
      }
    }
    return points;
  })();

  return (
    <div>
      {/* Cabeçalho */}
      <div style={S.header}>
        <div>
          <div style={S.backBtn} onClick={() => navigate('/robots')}>← Voltar</div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <div style={S.name}>{robot.name}</div>
            <span style={S.badge(robot.status)}>{robot.status}</span>
          </div>
          <div style={S.sub}>{robot.symbol} · {robot.timeframe} · {robot.strategy} · {robot.mode}</div>
        </div>
        <div style={S.actions}>
          {robot.status !== 'active' && (
            <button style={{ ...S.btn, ...S.btnSuccess }} onClick={() => action(() => startRobot(id))}>▶ Iniciar</button>
          )}
          {robot.status === 'active' && (
            <>
              <button style={{ ...S.btn, ...S.btnWarn }} onClick={() => action(() => pauseRobot(id))}>⏸ Pausar</button>
              <button style={{ ...S.btn, ...S.btnDanger }} onClick={() => action(() => stopRobot(id))}>⏹ Parar</button>
            </>
          )}
        </div>
      </div>

      {/* Métricas */}
      <div style={S.grid4}>
        <MetricCard label="Capital Atual" value={`$${capital.toFixed(2)}`} />
        <MetricCard label="P&L Total" value={`${pnl >= 0 ? '+' : ''}$${pnl.toFixed(2)}`} color={pnl >= 0 ? '#48bb78' : '#f56565'} />
        <MetricCard label="Win Rate" value={winRate !== '—' ? `${winRate}%` : '—'} />
        <MetricCard label="Total Trades" value={totalTrades} />
      </div>

      {/* Sinal recente com P(win) breakdown */}
      {recentSignal && (
        <div style={{ ...S.card, marginBottom: 20 }}>
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: 14 }}>
            <span style={{ fontSize: 28, marginTop: 2, flexShrink: 0 }}>
              {recentSignal.action === 'buy' ? '🟢' : recentSignal.action === 'sell' ? '🔴' : '⚪'}
            </span>
            <div style={{ flex: 1 }}>
              <div style={{ fontSize: 14, fontWeight: 700, color: '#e2e8f0', textTransform: 'uppercase', marginBottom: 2 }}>
                Último Sinal: {recentSignal.action} @ ${recentSignal.price?.toFixed(4)}
              </div>
              <div style={{ fontSize: 11, color: '#718096', marginBottom: recentSignal.p_win != null ? 12 : 0 }}>
                {recentSignal.reason}
              </div>

              {recentSignal.p_win != null && (
                <>
                  {/* P(win) bar */}
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
                    <span style={{ fontSize: 12, color: '#94a3b8', fontWeight: 600, flexShrink: 0 }}>P(win):</span>
                    <span style={{
                      fontSize: 18, fontWeight: 700,
                      color: recentSignal.p_win >= 0.6 ? '#48bb78' : recentSignal.p_win >= 0.5 ? '#ecc94b' : '#f56565',
                      flexShrink: 0, minWidth: 54,
                    }}>
                      {(recentSignal.p_win * 100).toFixed(1)}%
                    </span>
                    <div style={{ flex: 1, height: 8, background: '#1e2433', borderRadius: 4, overflow: 'hidden' }}>
                      <div style={{
                        width: `${(recentSignal.p_win * 100).toFixed(0)}%`,
                        height: '100%',
                        background: recentSignal.p_win >= 0.6 ? '#48bb78' : recentSignal.p_win >= 0.5 ? '#ecc94b' : '#f56565',
                        borderRadius: 4,
                        transition: 'width 0.3s ease',
                      }} />
                    </div>
                  </div>

                  {/* Feature contributions */}
                  {recentSignal.feature_contributions && Object.keys(recentSignal.feature_contributions).length > 0 && (
                    <div style={{ background: '#0f1117', borderRadius: 8, padding: '12px 14px' }}>
                      <div style={{ fontSize: 10, color: '#718096', fontWeight: 600, textTransform: 'uppercase', marginBottom: 10 }}>
                        Contribuições por Feature
                      </div>
                      {Object.entries(recentSignal.feature_contributions).map(([key, val]) => {
                        const isPos = val >= 0;
                        const barWidth = Math.min(Math.abs(val) * 60, 100);
                        const LABELS = {
                          hurst: 'Hurst (regime)',
                          entropy: 'Entropia',
                          kalman: 'Kalman desvio',
                          dfa: 'DFA (α)',
                          vol_regime: 'Vol. Regime',
                          regime_stability: 'Estab. Regime',
                          levy_risk: 'Lévy Risk',
                        };
                        return (
                          <div key={key} style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 7 }}>
                            <span style={{ fontSize: 11, color: '#718096', width: 110, flexShrink: 0 }}>
                              {LABELS[key] || key}
                            </span>
                            <div style={{ flex: 1, height: 4, background: '#1e2433', borderRadius: 2, overflow: 'hidden', display: 'flex', justifyContent: isPos ? 'flex-start' : 'flex-end' }}>
                              <div style={{
                                width: `${barWidth}%`,
                                height: '100%',
                                background: isPos ? '#48bb78' : '#f56565',
                                borderRadius: 2,
                              }} />
                            </div>
                            <span style={{
                              fontSize: 11, width: 48, textAlign: 'right', fontWeight: 700, flexShrink: 0,
                              color: isPos ? '#48bb78' : '#f56565',
                            }}>
                              {isPos ? '+' : ''}{(val * 100).toFixed(1)}%
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  )}

                  {/* Regime info */}
                  {recentSignal.regime && (
                    <div style={{ fontSize: 11, color: '#718096', marginTop: 10 }}>
                      Regime:{' '}
                      <span style={{ color: '#a78bfa', fontWeight: 600 }}>
                        {recentSignal.regime}
                      </span>
                      {recentSignal.regime_confidence != null && (
                        <>
                          {' '}· Confiança:{' '}
                          <span style={{ color: '#e2e8f0', fontWeight: 600 }}>
                            {(recentSignal.regime_confidence * 100).toFixed(0)}%
                          </span>
                        </>
                      )}
                    </div>
                  )}
                </>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Tabs */}
      <div style={S.tabBar}>
        {[['chart', '📈 Gráfico'], ['equity', '💰 Equity'], ['trades', '📋 Trades'], ['logs', '📄 Logs']].map(([v, l]) => (
          <button key={v} style={S.tab(tab === v)} onClick={() => setTab(v)}>{l}</button>
        ))}
      </div>

      {/* Conteúdo */}
      {tab === 'chart' && (
        <div style={{ position: 'relative' }}>
          {candles.length === 0 && (
            <div style={{ position: 'absolute', top: 16, left: '50%', transform: 'translateX(-50%)', background: 'rgba(30,36,51,0.95)', padding: '12px 20px', borderRadius: 8, color: '#94a3b8', fontSize: 13, zIndex: 5 }}>
              Sem dados de candles. Verifique o backend e o símbolo/timeframe do robô.
            </div>
          )}
          <PriceChart candles={candles} trades={trades} height={450} />
        </div>
      )}

      {tab === 'equity' && (
        <EquityCurve data={equityCurve} height={350} initialCapital={robot.capital_initial} />
      )}

      {tab === 'trades' && (
        <div style={{ background: '#13161f', borderRadius: 12, border: '1px solid #1e2433', overflow: 'hidden' }}>
          {trades.length === 0 ? (
            <div style={{ padding: 40, textAlign: 'center', color: '#718096' }}>Nenhum trade registrado</div>
          ) : (
            <table style={S.table}>
              <thead>
                <tr>
                  {['Direção', 'Entrada', 'Saída', 'Qtd', 'P&L', 'P&L %', 'Motivo', 'Status'].map((h) => (
                    <th key={h} style={S.th}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {trades.map((t, i) => (
                  <tr key={t.id || i}>
                    <td style={S.td}><span style={{ color: t.direction === 'long' ? '#48bb78' : '#f56565', fontWeight: 600 }}>{t.direction?.toUpperCase()}</span></td>
                    <td style={S.td}>${t.entry_price?.toFixed(4)}</td>
                    <td style={S.td}>{t.exit_price ? `$${t.exit_price?.toFixed(4)}` : '—'}</td>
                    <td style={S.td}>{t.quantity?.toFixed(6)}</td>
                    <td style={S.td}><span style={S.pnl(t.pnl)}>{t.pnl !== undefined ? `${t.pnl >= 0 ? '+' : ''}$${t.pnl?.toFixed(4)}` : '—'}</span></td>
                    <td style={S.td}><span style={S.pnl(t.pnl_pct)}>{t.pnl_pct !== undefined ? `${t.pnl_pct >= 0 ? '+' : ''}${t.pnl_pct?.toFixed(2)}%` : '—'}</span></td>
                    <td style={S.td}>{t.exit_reason || '—'}</td>
                    <td style={S.td}>{t.status || 'closed'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {tab === 'logs' && (
        <div style={{ ...S.card, maxHeight: 400, overflowY: 'auto' }}>
          {logs.length === 0 ? (
            <div style={{ color: '#718096', textAlign: 'center', padding: 20 }}>Sem logs</div>
          ) : (
            logs.map((l, i) => (
              <div key={i} style={S.logEntry}>
                <span style={S.logTime}>{new Date(l.timestamp).toLocaleTimeString()}</span>
                <span style={{ color: l.level === 'error' ? '#f56565' : l.level === 'warning' ? '#ecc94b' : '#94a3b8' }}>
                  [{l.level?.toUpperCase()}]
                </span>
                <span style={{ color: '#cbd5e0' }}>{l.message}</span>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
