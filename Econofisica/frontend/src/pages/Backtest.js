import React, { useState, useEffect } from 'react';
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, ReferenceLine } from 'recharts';
import { runBacktest, getSymbols } from '../services/api';
import EquityCurve from '../components/Charts/EquityCurve';

const STRATEGIES = [
  { value: 'kalman_fair', label: 'Preço Justo (Kalman)' },
  { value: 'regime_filter', label: 'Filtro de Regime (Hurst + Entropia)' },
  { value: 'combined', label: 'Combinado (Regime + Kalman)' },
];

const TIMEFRAMES = ['5m', '15m', '30m', '1h', '4h', '1d'];

const S = {
  layout: { display: 'grid', gridTemplateColumns: '320px 1fr', gap: 24, alignItems: 'start' },
  panel: { background: '#13161f', border: '1px solid #1e2433', borderRadius: 12, padding: '20px' },
  panelTitle: { fontSize: 15, fontWeight: 700, color: '#e2e8f0', marginBottom: 18 },
  formGroup: { marginBottom: 14 },
  label: { display: 'block', fontSize: 11, color: '#94a3b8', marginBottom: 5, fontWeight: 600, textTransform: 'uppercase' },
  input: {
    width: '100%', padding: '9px 12px', borderRadius: 8,
    background: '#0f1117', border: '1px solid #2d3748',
    color: '#e2e8f0', fontSize: 13, outline: 'none', boxSizing: 'border-box',
  },
  select: {
    width: '100%', padding: '9px 12px', borderRadius: 8,
    background: '#0f1117', border: '1px solid #2d3748',
    color: '#e2e8f0', fontSize: 13, outline: 'none', boxSizing: 'border-box',
  },
  formRow: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 },
  btn: {
    width: '100%', padding: '11px', borderRadius: 8, fontSize: 14, fontWeight: 700,
    cursor: 'pointer', border: 'none', background: '#7c6af7', color: '#fff', marginTop: 8,
  },
  metricsGrid: { display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 12, marginBottom: 16 },
  metricCard: { background: '#0f1117', borderRadius: 10, padding: '14px', border: '1px solid #1e2433' },
  metricLabel: { fontSize: 11, color: '#718096', marginBottom: 4, fontWeight: 600, textTransform: 'uppercase' },
  metricValue: { fontSize: 20, fontWeight: 700, color: '#e2e8f0' },
  tabBar: { display: 'flex', gap: 4, marginBottom: 14, background: '#0f1117', borderRadius: 8, padding: 4 },
  tab: (active) => ({
    padding: '7px 16px', borderRadius: 6, fontSize: 13, cursor: 'pointer', border: 'none',
    background: active ? '#1e2433' : 'transparent',
    color: active ? '#e2e8f0' : '#718096', fontWeight: active ? 600 : 400,
  }),
};

const DEFAULT = {
  symbol: 'BTCUSDT', timeframe: '1h', strategy: 'kalman_fair',
  capital: 1000, position_size: 100, position_size_type: 'fixed',
  stop_loss_pct: 2, take_profit_pct: 4, limit: 500,
};

function MetricCard({ label, value, color }) {
  return (
    <div style={S.metricCard}>
      <div style={S.metricLabel}>{label}</div>
      <div style={{ ...S.metricValue, color: color || '#e2e8f0' }}>{value}</div>
    </div>
  );
}

export default function Backtest() {
  const [form, setForm] = useState(DEFAULT);
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [symbols, setSymbols] = useState([]);
  const [tab, setTab] = useState('equity');

  useEffect(() => {
    getSymbols().then(setSymbols).catch(() => setSymbols(['BTCUSDT', 'ETHUSDT', 'SOLUSDT']));
  }, []);

  const set = (field, value) => setForm((f) => ({ ...f, [field]: value }));

  const submit = async () => {
    setLoading(true);
    setError(null);
    setResult(null);
    try {
      const res = await runBacktest({
        ...form,
        capital: Number(form.capital),
        position_size: Number(form.position_size),
        stop_loss_pct: Number(form.stop_loss_pct),
        take_profit_pct: Number(form.take_profit_pct),
        limit: Number(form.limit),
      });
      setResult(res);
    } catch (e) {
      setError(e.response?.data?.detail || e.message);
    } finally {
      setLoading(false);
    }
  };

  const cal = result?.calibration;

  return (
    <div style={S.layout}>
      {/* Painel de configuração */}
      <div style={S.panel}>
        <div style={S.panelTitle}>🧪 Configurar Backtest</div>

        <div style={S.formGroup}>
          <label style={S.label}>Símbolo</label>
          <select style={S.select} value={form.symbol} onChange={(e) => set('symbol', e.target.value)}>
            {symbols.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>

        <div style={S.formRow}>
          <div style={S.formGroup}>
            <label style={S.label}>Timeframe</label>
            <select style={S.select} value={form.timeframe} onChange={(e) => set('timeframe', e.target.value)}>
              {TIMEFRAMES.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          </div>
          <div style={S.formGroup}>
            <label style={S.label}>Candles</label>
            <input style={S.input} type="number" min={100} max={1000} value={form.limit} onChange={(e) => set('limit', e.target.value)} />
          </div>
        </div>

        <div style={S.formGroup}>
          <label style={S.label}>Estratégia</label>
          <select style={S.select} value={form.strategy} onChange={(e) => set('strategy', e.target.value)}>
            {STRATEGIES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
        </div>

        <div style={S.formRow}>
          <div style={S.formGroup}>
            <label style={S.label}>Capital Inicial</label>
            <input style={S.input} type="number" value={form.capital} onChange={(e) => set('capital', e.target.value)} />
          </div>
          <div style={S.formGroup}>
            <label style={S.label}>Tamanho Posição</label>
            <input style={S.input} type="number" value={form.position_size} onChange={(e) => set('position_size', e.target.value)} />
          </div>
        </div>

        <div style={S.formRow}>
          <div style={S.formGroup}>
            <label style={S.label}>Stop Loss (%)</label>
            <input style={S.input} type="number" step="0.1" value={form.stop_loss_pct} onChange={(e) => set('stop_loss_pct', e.target.value)} />
          </div>
          <div style={S.formGroup}>
            <label style={S.label}>Take Profit (%)</label>
            <input style={S.input} type="number" step="0.1" value={form.take_profit_pct} onChange={(e) => set('take_profit_pct', e.target.value)} />
          </div>
        </div>

        <button style={S.btn} onClick={submit} disabled={loading}>
          {loading ? '⏳ Executando...' : '▶ Executar Backtest'}
        </button>

        {error && <div style={{ marginTop: 12, color: '#f56565', fontSize: 12 }}>❌ {error}</div>}
      </div>

      {/* Resultados */}
      <div>
        {!result && !loading && (
          <div style={{ ...S.panel, textAlign: 'center', padding: 60, color: '#718096' }}>
            <div style={{ fontSize: 48, marginBottom: 16 }}>🧪</div>
            <div>Configure os parâmetros e execute o backtest para ver os resultados</div>
          </div>
        )}

        {loading && (
          <div style={{ ...S.panel, textAlign: 'center', padding: 60, color: '#a78bfa' }}>
            <div style={{ fontSize: 32, marginBottom: 12 }}>⏳</div>
            <div>Executando backtest...</div>
          </div>
        )}

        {result && (
          <>
            {/* Header resultado */}
            <div style={{ marginBottom: 16 }}>
              <div style={{ fontSize: 16, fontWeight: 700, color: '#e2e8f0' }}>
                {result.symbol} · {result.timeframe} · {result.strategy}
              </div>
              <div style={{ fontSize: 12, color: '#718096', marginTop: 4 }}>
                {result.candles_used} candles analisados
              </div>
            </div>

            {/* Métricas */}
            <div style={S.metricsGrid}>
              <MetricCard label="P&L Total" value={`${result.total_pnl >= 0 ? '+' : ''}$${result.total_pnl?.toFixed(2)}`} color={result.total_pnl >= 0 ? '#48bb78' : '#f56565'} />
              <MetricCard label="P&L %" value={`${result.total_pnl_pct >= 0 ? '+' : ''}${result.total_pnl_pct?.toFixed(2)}%`} color={result.total_pnl_pct >= 0 ? '#48bb78' : '#f56565'} />
              <MetricCard label="Sharpe Ratio" value={result.sharpe_ratio?.toFixed(3)} color={result.sharpe_ratio >= 1 ? '#48bb78' : result.sharpe_ratio >= 0 ? '#ecc94b' : '#f56565'} />
              <MetricCard label="Max Drawdown" value={`${result.max_drawdown_pct?.toFixed(2)}%`} color={result.max_drawdown_pct > 20 ? '#f56565' : result.max_drawdown_pct > 10 ? '#ecc94b' : '#48bb78'} />
              <MetricCard label="Total Trades" value={result.total_trades} />
              <MetricCard label="Win Rate" value={`${result.win_rate?.toFixed(1)}%`} color={result.win_rate >= 50 ? '#48bb78' : '#f56565'} />
              <MetricCard label="Capital Final" value={`$${result.capital_final?.toFixed(2)}`} />
              <MetricCard label="Média/Trade" value={`${result.avg_pnl_per_trade >= 0 ? '+' : ''}$${result.avg_pnl_per_trade?.toFixed(4)}`} color={result.avg_pnl_per_trade >= 0 ? '#48bb78' : '#f56565'} />
              {cal && <MetricCard label="Brier Score↓" value={cal.brier_score?.toFixed(4)} color={cal.brier_score < 0.2 ? '#48bb78' : '#ecc94b'} />}
              {cal && <MetricCard label="Skill Score↑" value={cal.skill_score?.toFixed(4)} color={cal.skill_score > 0 ? '#48bb78' : '#f56565'} />}
            </div>

            {/* Tabs */}
            <div style={S.tabBar}>
              {[
                ['equity', '📈 Equity Curve'],
                ['trades', '📋 Trades'],
                ['calibration', '📊 Calibração'],
              ].map(([v, l]) => (
                <button key={v} style={S.tab(tab === v)} onClick={() => setTab(v)}>{l}</button>
              ))}
            </div>

            {tab === 'equity' && (
              <EquityCurve data={result.equity_curve} height={320} initialCapital={result.capital_initial} />
            )}

            {tab === 'trades' && (
              <div style={{ background: '#13161f', borderRadius: 12, border: '1px solid #1e2433', overflow: 'hidden' }}>
                <div style={{ maxHeight: 400, overflowY: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                    <thead>
                      <tr>
                        {['Dir.', 'Entrada', 'Saída', 'P&L', 'P&L %', 'Motivo'].map((h) => (
                          <th key={h} style={{ textAlign: 'left', fontSize: 10, fontWeight: 600, color: '#718096', padding: '8px 12px', borderBottom: '1px solid #1e2433', textTransform: 'uppercase' }}>{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {result.trades.map((t, i) => (
                        <tr key={i}>
                          <td style={{ padding: '8px 12px', fontSize: 12, color: t.direction === 'long' ? '#48bb78' : '#f56565', fontWeight: 600, borderBottom: '1px solid #1a1d27' }}>{t.direction?.toUpperCase()}</td>
                          <td style={{ padding: '8px 12px', fontSize: 12, color: '#cbd5e0', borderBottom: '1px solid #1a1d27' }}>${t.entry_price?.toFixed(4)}</td>
                          <td style={{ padding: '8px 12px', fontSize: 12, color: '#cbd5e0', borderBottom: '1px solid #1a1d27' }}>${t.exit_price?.toFixed(4)}</td>
                          <td style={{ padding: '8px 12px', fontSize: 12, color: t.pnl >= 0 ? '#48bb78' : '#f56565', fontWeight: 600, borderBottom: '1px solid #1a1d27' }}>{t.pnl >= 0 ? '+' : ''}${t.pnl?.toFixed(4)}</td>
                          <td style={{ padding: '8px 12px', fontSize: 12, color: t.pnl_pct >= 0 ? '#48bb78' : '#f56565', borderBottom: '1px solid #1a1d27' }}>{t.pnl_pct >= 0 ? '+' : ''}{t.pnl_pct?.toFixed(2)}%</td>
                          <td style={{ padding: '8px 12px', fontSize: 12, color: '#718096', borderBottom: '1px solid #1a1d27' }}>{t.exit_reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {tab === 'calibration' && (
              <div style={{ ...S.panel, marginTop: 0 }}>
                <div style={S.panelTitle}>📊 Reliability Diagram — Calibração Probabilística</div>

                {cal ? (
                  <>
                    <div style={{ display: 'flex', gap: 16, marginBottom: 20, flexWrap: 'wrap' }}>
                      {[
                        { label: 'Brier Score ↓', value: cal.brier_score?.toFixed(4), color: cal.brier_score < 0.2 ? '#48bb78' : '#ecc94b', desc: '0.25 = aleatório' },
                        { label: 'ECE ↓', value: cal.ece?.toFixed(4), color: cal.ece < 0.05 ? '#48bb78' : '#ecc94b', desc: 'Erro de calibração esperado' },
                        { label: 'Skill Score ↑', value: cal.skill_score?.toFixed(4), color: cal.skill_score > 0 ? '#48bb78' : '#f56565', desc: '> 0 = melhor que random' },
                        { label: 'Trades c/ Score', value: cal.n_trades, color: '#e2e8f0', desc: 'Trades com P(win) registrado' },
                      ].map(({ label, value, color, desc }) => (
                        <div key={label} style={{ background: '#0f1117', borderRadius: 8, padding: '10px 16px', flex: '1 1 120px' }}>
                          <div style={{ fontSize: 10, color: '#718096', fontWeight: 600, textTransform: 'uppercase', marginBottom: 4 }}>{label}</div>
                          <div style={{ fontSize: 18, fontWeight: 700, color }}>{value ?? '—'}</div>
                          <div style={{ fontSize: 10, color: '#4a5568', marginTop: 2 }}>{desc}</div>
                        </div>
                      ))}
                    </div>

                    {cal.bins?.length > 0 ? (
                      <>
                        <div style={{ fontSize: 12, color: '#718096', marginBottom: 12, lineHeight: 1.5 }}>
                          A linha <span style={{ color: '#7c6af7', fontWeight: 600 }}>roxa</span> mostra o win rate real por faixa de P(win) predito.{' '}
                          A linha <span style={{ color: '#4a5568', fontWeight: 600 }}>tracejada</span> é calibração perfeita.{' '}
                          Quanto mais sobrepostas, melhor a calibração.
                        </div>
                        <ResponsiveContainer width="100%" height={300}>
                          <LineChart data={cal.bins} margin={{ top: 10, right: 30, left: 0, bottom: 30 }}>
                            <CartesianGrid stroke="#1e2433" strokeDasharray="4 4" />
                            <XAxis
                              dataKey="p_mean"
                              type="number"
                              domain={[0, 1]}
                              tickFormatter={(v) => `${(v * 100).toFixed(0)}%`}
                              stroke="#4a5568"
                              tick={{ fontSize: 10, fill: '#718096' }}
                              label={{ value: 'P(win) Predito', position: 'insideBottom', offset: -18, fill: '#718096', fontSize: 11 }}
                            />
                            <YAxis
                              type="number"
                              domain={[0, 1]}
                              tickFormatter={(v) => `${(v * 100).toFixed(0)}%`}
                              stroke="#4a5568"
                              tick={{ fontSize: 10, fill: '#718096' }}
                              label={{ value: 'Win Rate Real', angle: -90, position: 'insideLeft', fill: '#718096', fontSize: 11, dy: 55 }}
                            />
                            <Tooltip
                              contentStyle={{ background: '#1a1d27', border: '1px solid #2d3748', borderRadius: 8, fontSize: 12 }}
                              formatter={(v, name) => [`${(v * 100).toFixed(1)}%`, name]}
                              labelFormatter={(v) => `P predito: ${(Number(v) * 100).toFixed(0)}%`}
                            />
                            <ReferenceLine
                              segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]}
                              stroke="#4a5568"
                              strokeDasharray="6 3"
                              strokeWidth={1.5}
                            />
                            <Line
                              type="linear"
                              dataKey="win_rate"
                              stroke="#7c6af7"
                              strokeWidth={2.5}
                              dot={{ r: 5, fill: '#7c6af7', stroke: '#1a1d27', strokeWidth: 2 }}
                              name="Win Rate Real"
                            />
                          </LineChart>
                        </ResponsiveContainer>
                      </>
                    ) : (
                      <div style={{ textAlign: 'center', color: '#718096', padding: 40, background: '#0f1117', borderRadius: 8 }}>
                        <div style={{ fontSize: 32, marginBottom: 12 }}>📊</div>
                        <div>Bins de calibração vazios.</div>
                        <div style={{ fontSize: 12, marginTop: 4 }}>Poucas trades ou P(win) concentrado em uma única faixa. Execute com mais candles para distribuir melhor os scores.</div>
                      </div>
                    )}
                  </>
                ) : (
                  <div style={{ textAlign: 'center', color: '#718096', padding: 40, background: '#0f1117', borderRadius: 8 }}>
                    <div style={{ fontSize: 32, marginBottom: 12 }}>📊</div>
                    <div style={{ fontWeight: 600, marginBottom: 6 }}>Calibração não disponível</div>
                    <div style={{ fontSize: 12 }}>Nenhum trade foi executado neste backtest.</div>
                    <div style={{ fontSize: 12, marginTop: 4 }}>Execute o backtest com mais candles para gerar trades.</div>
                  </div>
                )}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
