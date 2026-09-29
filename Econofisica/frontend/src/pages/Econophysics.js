import React, { useState, useEffect, useCallback } from 'react';
import { getSymbols, econophysicsAPI } from '../services/api';
import { AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, PieChart, Pie, Cell } from 'recharts';
import useStore from '../store/useStore';

// ── Styles ──────────────────────────────────────────────────────────────────

const S = {
  container: { padding: '24px' },
  header: { marginBottom: 24 },
  title: { fontSize: 22, fontWeight: 800, color: '#e2e8f0' },
  subtitle: { fontSize: 13, color: '#718096', marginTop: 4 },
  tabs: { display: 'flex', gap: 4, marginBottom: 24, background: '#13161f', borderRadius: 12, padding: 4, border: '1px solid #1e2433' },
  tab: (active) => ({
    flex: 1, padding: '12px 16px', borderRadius: 8, fontSize: 13, fontWeight: 700,
    cursor: 'pointer', border: 'none', textAlign: 'center', transition: 'all 0.15s',
    background: active ? 'rgba(124,106,247,0.15)' : 'transparent',
    color: active ? '#a78bfa' : '#718096',
  }),
  panel: { background: '#13161f', border: '1px solid #1e2433', borderRadius: 16, padding: '24px', marginBottom: 24 },
  label: { display: 'block', fontSize: 11, color: '#718096', marginBottom: 6, fontWeight: 700, textTransform: 'uppercase' },
  select: { width: '100%', padding: '10px 12px', borderRadius: 8, background: '#0f1117', border: '1px solid #2d3748', color: '#e2e8f0', fontSize: 13, cursor: 'pointer', marginBottom: 16 },
  btn: (disabled) => ({
    padding: '12px 24px', borderRadius: 10, fontSize: 14, fontWeight: 800, cursor: disabled ? 'not-allowed' : 'pointer',
    border: 'none', background: disabled ? '#2d3748' : '#7c6af7', color: '#fff', opacity: disabled ? 0.6 : 1,
  }),
  btnSm: { padding: '8px 16px', borderRadius: 8, fontSize: 12, fontWeight: 700, cursor: 'pointer', border: '1px solid #2d3748', background: 'transparent', color: '#94a3b8' },
  gridStats: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 16, marginBottom: 24 },
  statCard: { background: '#0f1117', border: '1px solid #1e2433', borderRadius: 12, padding: '16px' },
  statLabel: { fontSize: 10, color: '#718096', fontWeight: 700, textTransform: 'uppercase' },
  statValue: { fontSize: 20, fontWeight: 800, color: '#e2e8f0', marginTop: 4 },
  badge: (color) => ({
    display: 'inline-block', padding: '4px 10px', borderRadius: 20, fontSize: 11, fontWeight: 700,
    background: `${color}20`, color, border: `1px solid ${color}40`,
  }),
  chipContainer: { display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 16 },
  chip: (selected) => ({
    padding: '6px 12px', borderRadius: 20, fontSize: 11, fontWeight: 700, cursor: 'pointer',
    border: selected ? '1px solid #7c6af7' : '1px solid #2d3748',
    background: selected ? 'rgba(124,106,247,0.15)' : 'transparent',
    color: selected ? '#a78bfa' : '#718096',
  }),
  heatmapCell: (val) => {
    const intensity = Math.abs(val);
    const r = val > 0 ? 124 : 245;
    const g = val > 0 ? 106 : 101;
    const b = val > 0 ? 247 : 101;
    return {
      width: 48, height: 48, display: 'flex', alignItems: 'center', justifyContent: 'center',
      fontSize: 10, fontWeight: 700, color: '#e2e8f0', borderRadius: 4,
      background: `rgba(${r},${g},${b},${Math.max(0.1, intensity * 0.8)})`,
    };
  },
  row: { display: 'flex', alignItems: 'center', gap: 12, marginBottom: 12 },
  spinner: { display: 'inline-block', width: 16, height: 16, border: '2px solid #2d3748', borderTopColor: '#7c6af7', borderRadius: '50%', animation: 'spin 0.8s linear infinite' },
  table: { width: '100%', borderCollapse: 'collapse', fontSize: 13 },
  th: { textAlign: 'left', padding: '10px 12px', color: '#718096', fontWeight: 700, fontSize: 11, textTransform: 'uppercase', borderBottom: '1px solid #1e2433' },
  td: { padding: '10px 12px', color: '#e2e8f0', borderBottom: '1px solid #1e2433' },
  noData: { textAlign: 'center', color: '#718096', padding: 40, fontSize: 14 },
  tutorial: {
    background: 'linear-gradient(135deg, rgba(124,106,247,0.06), rgba(72,187,120,0.04))',
    border: '1px solid #1e2433', borderRadius: 16, padding: '24px', marginBottom: 24,
  },
  tutTitle: { fontSize: 14, fontWeight: 800, color: '#a78bfa', marginBottom: 12 },
  tutText: { fontSize: 12, color: '#94a3b8', lineHeight: 1.7, marginBottom: 8 },
  tutStep: {
    display: 'flex', gap: 10, marginBottom: 8, alignItems: 'flex-start',
  },
  tutNum: {
    width: 20, height: 20, borderRadius: '50%', background: 'rgba(124,106,247,0.2)',
    color: '#a78bfa', fontSize: 11, fontWeight: 800, display: 'flex',
    alignItems: 'center', justifyContent: 'center', flexShrink: 0, marginTop: 1,
  },
  tutHighlight: {
    display: 'inline', padding: '1px 6px', borderRadius: 4,
    background: 'rgba(124,106,247,0.15)', color: '#a78bfa', fontSize: 11, fontWeight: 700,
  },
  tutInterpret: {
    marginTop: 12, padding: '12px 16px', borderRadius: 8,
    background: 'rgba(0,0,0,0.2)', border: '1px solid #1e2433',
  },
  tutInterpretTitle: { fontSize: 11, fontWeight: 800, color: '#718096', marginBottom: 6, textTransform: 'uppercase' },
  tutInterpretRow: { display: 'flex', gap: 8, marginBottom: 4, fontSize: 12, color: '#94a3b8' },
};

const TABS = [
  { key: 'lppls', label: 'LPPLS Bubble' },
  { key: 'te', label: 'Transfer Entropy' },
  { key: 'ising', label: 'Ising / Fragility' },
];

const REGIME_COLORS = {
  bubble: '#f6ad55',
  'negative bubble': '#63b3ed',
  normal: '#48bb78',
  unknown: '#718096',
  ordered: '#f6ad55',
  critical: '#fc8181',
  disordered: '#48bb78',
};

// ── LPPLS Tab ───────────────────────────────────────────────────────────────

function LPPLSTab({ symbols }) {
  const [symbol, setSymbol] = useState('BTCUSDT');
  const [taskId, setTaskId] = useState(null);
  const [status, setStatus] = useState(null);
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const addToast = useStore(s => s.addToast);

  const startAnalysis = async () => {
    setLoading(true);
    setResult(null);
    setStatus(null);
    try {
      const res = await econophysicsAPI.lpplsStart(symbol, 120);
      setTaskId(res.task_id);
      addToast(`LPPLS analysis started for ${symbol}`, 'info');
    } catch (e) {
      addToast(`Failed: ${e.response?.data?.detail || e.message}`, 'error');
      setLoading(false);
    }
  };

  // Poll status
  useEffect(() => {
    if (!taskId) return;
    const interval = setInterval(async () => {
      try {
        const st = await econophysicsAPI.lpplsStatus(taskId);
        setStatus(st);
        if (st.status === 'done') {
          clearInterval(interval);
          const res = await econophysicsAPI.lpplsResult(symbol);
          setResult(res);
          setLoading(false);
        } else if (st.status === 'error') {
          clearInterval(interval);
          addToast(`LPPLS error: ${st.error || 'Unknown'}`, 'error');
          setLoading(false);
        }
      } catch {
        clearInterval(interval);
        setLoading(false);
      }
    }, 2000);
    return () => clearInterval(interval);
  }, [taskId, symbol, addToast]);

  const chartData = result?.points?.map((p, i) => ({
    idx: i,
    positive: p.positive_conf,
    negative: p.negative_conf,
    tc_days: p.tc_days,
  })) || [];

  return (
    <div>
      <div style={S.panel}>
        <div style={S.row}>
          <div style={{ flex: 1 }}>
            <label style={S.label}>Symbol</label>
            <select style={{ ...S.select, marginBottom: 0 }} value={symbol} onChange={e => setSymbol(e.target.value)}>
              {symbols.map(s => <option key={s} value={s}>{s}</option>)}
            </select>
          </div>
          <div style={{ paddingTop: 20 }}>
            <button style={S.btn(loading)} onClick={startAnalysis} disabled={loading}>
              {loading ? <><span style={S.spinner} /> Analyzing...</> : 'Analyze Bubble'}
            </button>
          </div>
        </div>

        {status && status.status === 'running' && (
          <div style={{ marginTop: 12, color: '#718096', fontSize: 12 }}>
            <span style={S.spinner} /> {status.progress || 'Fitting LPPLS model...'} ({Math.round((status.pct || 0) * 100)}%)
          </div>
        )}
      </div>

      {result && (
        <>
          <div style={S.gridStats}>
            <div style={S.statCard}>
              <div style={S.statLabel}>Regime</div>
              <div style={S.statValue}>
                <span style={S.badge(REGIME_COLORS[result.current_regime] || '#718096')}>
                  {result.current_regime?.toUpperCase() || 'N/A'}
                </span>
              </div>
            </div>
            <div style={S.statCard}>
              <div style={S.statLabel}>Max Confidence</div>
              <div style={S.statValue}>{(result.max_confidence * 100).toFixed(1)}%</div>
            </div>
            <div style={S.statCard}>
              <div style={S.statLabel}>Bubble Points</div>
              <div style={S.statValue}>{result.points?.length || 0}</div>
            </div>
            <div style={S.statCard}>
              <div style={S.statLabel}>Symbol</div>
              <div style={S.statValue}>{result.symbol}</div>
            </div>
          </div>

          {chartData.length > 0 && (
            <div style={S.panel}>
              <div style={{ ...S.label, marginBottom: 16 }}>Bubble Confidence Timeline</div>
              <ResponsiveContainer width="100%" height={300}>
                <AreaChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e2433" />
                  <XAxis dataKey="idx" stroke="#4a5568" tick={{ fontSize: 11 }} />
                  <YAxis domain={[0, 1]} stroke="#4a5568" tick={{ fontSize: 11 }} />
                  <Tooltip
                    contentStyle={{ background: '#1a1d2e', border: '1px solid #2d3748', borderRadius: 8 }}
                    formatter={(v, name) => [`${(v * 100).toFixed(1)}%`, name === 'positive' ? 'Bubble +' : 'Bubble -']}
                  />
                  <Area type="monotone" dataKey="positive" stroke="#f6ad55" fill="#f6ad5530" strokeWidth={2} name="positive" />
                  <Area type="monotone" dataKey="negative" stroke="#63b3ed" fill="#63b3ed30" strokeWidth={2} name="negative" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </>
      )}

      {!result && !loading && (
        <div style={S.tutorial}>
          <div style={S.tutTitle}>LPPLS Bubble Detection — Sornette Model</div>
          <div style={S.tutText}>
            Detecta bolhas e crashes iminentes usando o modelo LPPLS (Log-Periodic Power Law Singularity) de Didier Sornette.
            O algoritmo busca oscilacoes log-periodicas que precedem pontos criticos no preco.
          </div>
          <div style={S.tutStep}><span style={S.tutNum}>1</span><span style={S.tutText}>Selecione um ativo acima (precisa de dados em cache — baixe via <span style={S.tutHighlight}>Ativos</span>)</span></div>
          <div style={S.tutStep}><span style={S.tutNum}>2</span><span style={S.tutText}>Clique <span style={S.tutHighlight}>Analyze Bubble</span> — a analise roda em background (1-5 min, CPU intensivo)</span></div>
          <div style={S.tutStep}><span style={S.tutNum}>3</span><span style={S.tutText}>Resultado: timeline de confianca de bolha positiva (alta) e negativa (queda)</span></div>
          <div style={S.tutInterpret}>
            <div style={S.tutInterpretTitle}>Como interpretar</div>
            <div style={S.tutInterpretRow}><span style={S.badge('#f6ad55')}>BUBBLE</span> <span>Confianca &gt; 50% — padroes log-periodicos detectados, possivel estouro</span></div>
            <div style={S.tutInterpretRow}><span style={S.badge('#63b3ed')}>NEG BUBBLE</span> <span>Queda acelerada com padrao LPPLS — possivel fundo proximo</span></div>
            <div style={S.tutInterpretRow}><span style={S.badge('#48bb78')}>NORMAL</span> <span>Sem padrao LPPLS significativo — mercado em regime regular</span></div>
          </div>
        </div>
      )}
    </div>
  );
}

// ── Transfer Entropy Tab ────────────────────────────────────────────────────

function TETab({ symbols }) {
  const [selectedSymbols, setSelectedSymbols] = useState(['BTCUSDT', 'ETHUSDT']);
  const [taskId, setTaskId] = useState(null);
  const [status, setStatus] = useState(null);
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const addToast = useStore(s => s.addToast);

  const toggleSymbol = (s) => {
    setSelectedSymbols(prev => prev.includes(s) ? prev.filter(x => x !== s) : [...prev, s]);
  };

  const startComputation = async () => {
    if (selectedSymbols.length < 2) return addToast('Select at least 2 symbols', 'error');
    setLoading(true);
    setResult(null);
    setStatus(null);
    try {
      const res = await econophysicsAPI.teStart(selectedSymbols);
      setTaskId(res.task_id);
      addToast('Transfer Entropy computation started', 'info');
    } catch (e) {
      addToast(`Failed: ${e.response?.data?.detail || e.message}`, 'error');
      setLoading(false);
    }
  };

  // Poll status
  useEffect(() => {
    if (!taskId) return;
    const interval = setInterval(async () => {
      try {
        const st = await econophysicsAPI.teStatus(taskId);
        setStatus(st);
        if (st.status === 'done') {
          clearInterval(interval);
          const res = await econophysicsAPI.teResult(taskId);
          setResult(res.result || res);
          setLoading(false);
        } else if (st.status === 'error') {
          clearInterval(interval);
          addToast(`TE error: ${st.error || 'Unknown'}`, 'error');
          setLoading(false);
        }
      } catch {
        clearInterval(interval);
        setLoading(false);
      }
    }, 2000);
    return () => clearInterval(interval);
  }, [taskId, addToast]);

  const matrixSymbols = result?.symbols || [];
  const matrix = result?.matrix || {};

  // UI3 fix: safe normalization with min/max range (no division by zero)
  const allTEValues = [];
  matrixSymbols.forEach(s => matrixSymbols.forEach(t => {
    if (s !== t) { const v = matrix[s]?.[t] || 0; if (v > 0) allTEValues.push(v); }
  }));
  const maxTE = allTEValues.length > 0 ? Math.max(...allTEValues) : 1;
  const minTE = allTEValues.length > 0 ? Math.min(...allTEValues) : 0;
  const teRange = maxTE - minTE || 1;

  return (
    <div>
      <div style={S.panel}>
        <label style={S.label}>Select Symbols (min 2)</label>
        <div style={S.chipContainer}>
          {symbols.map(s => (
            <span key={s} style={S.chip(selectedSymbols.includes(s))} onClick={() => toggleSymbol(s)}>
              {s.replace('USDT', '')}
            </span>
          ))}
        </div>
        <div style={S.row}>
          <button style={S.btn(loading || selectedSymbols.length < 2)} onClick={startComputation} disabled={loading || selectedSymbols.length < 2}>
            {loading ? <><span style={S.spinner} /> Computing...</> : 'Compute Transfer Entropy'}
          </button>
          <span style={{ fontSize: 12, color: '#718096' }}>{selectedSymbols.length} selected</span>
        </div>

        {status && status.status === 'running' && (
          <div style={{ marginTop: 12, color: '#718096', fontSize: 12 }}>
            <span style={S.spinner} /> Computing TE matrix...
          </div>
        )}
      </div>

      {result && (
        <>
          <div style={S.gridStats}>
            <div style={S.statCard}>
              <div style={S.statLabel}>Dominant Influencer</div>
              <div style={{ ...S.statValue, color: '#7c6af7' }}>{result.dominant_influencer || 'N/A'}</div>
            </div>
            <div style={S.statCard}>
              <div style={S.statLabel}>Most Influenced</div>
              <div style={{ ...S.statValue, color: '#f6ad55' }}>{result.most_influenced || 'N/A'}</div>
            </div>
            <div style={S.statCard}>
              <div style={S.statLabel}>Significant Pairs</div>
              <div style={S.statValue}>{result.pairs?.filter(p => p.significant)?.length || 0}</div>
            </div>
          </div>

          {/* Directed Heatmap */}
          {matrixSymbols.length > 0 && (
            <div style={S.panel}>
              <div style={{ ...S.label, marginBottom: 16 }}>
                TE Matrix (row &rarr; col = information flow)
              </div>
              <div style={{ overflowX: 'auto' }}>
                <div style={{ display: 'grid', gridTemplateColumns: `80px repeat(${matrixSymbols.length}, 48px)`, gap: 2, alignItems: 'center' }}>
                  {/* Header */}
                  <div />
                  {matrixSymbols.map(s => (
                    <div key={`h-${s}`} style={{ fontSize: 9, fontWeight: 700, color: '#718096', textAlign: 'center', transform: 'rotate(-45deg)', whiteSpace: 'nowrap' }}>
                      {s.replace('USDT', '')}
                    </div>
                  ))}
                  {/* Rows */}
                  {matrixSymbols.map(src => (
                    <React.Fragment key={`r-${src}`}>
                      <div style={{ fontSize: 10, fontWeight: 700, color: '#94a3b8', textAlign: 'right', paddingRight: 8 }}>
                        {src.replace('USDT', '')}
                      </div>
                      {matrixSymbols.map(tgt => {
                        const val = src === tgt ? 0 : (matrix[src]?.[tgt] || 0);
                        const norm = (val - minTE) / teRange;
                        return (
                          <div key={`${src}-${tgt}`} style={S.heatmapCell(src === tgt ? 0 : norm)} title={`TE(${src}->${tgt}) = ${val.toFixed(4)}`}>
                            {src === tgt ? '-' : val.toFixed(3)}
                          </div>
                        );
                      })}
                    </React.Fragment>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* Significant Pairs Table */}
          {result.pairs?.length > 0 && (
            <div style={S.panel}>
              <div style={{ ...S.label, marginBottom: 16 }}>Information Flows (significant pairs highlighted)</div>
              <table style={S.table}>
                <thead>
                  <tr>
                    <th style={S.th}>Source</th>
                    <th style={S.th}>Target</th>
                    <th style={S.th}>TE (bits)</th>
                    <th style={S.th}>p-value</th>
                    <th style={S.th}>Significant</th>
                  </tr>
                </thead>
                <tbody>
                  {result.pairs.map((p, i) => (
                    <tr key={i} style={{ opacity: p.significant ? 1 : 0.5 }}>
                      <td style={S.td}>{p.source}</td>
                      <td style={S.td}>{p.target}</td>
                      <td style={{ ...S.td, color: '#7c6af7', fontWeight: 700 }}>{p.te_value?.toFixed(4)}</td>
                      <td style={S.td}>{p.p_value?.toFixed(4)}</td>
                      <td style={S.td}>{p.significant ? 'Yes' : 'No'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}

      {!result && !loading && (
        <div style={S.tutorial}>
          <div style={S.tutTitle}>Transfer Entropy — Causalidade Direcional</div>
          <div style={S.tutText}>
            Mede o fluxo de informacao entre ativos. Diferente da correlacao (simetrica),
            a Transfer Entropy e assimetrica: TE(BTC→ETH) ≠ TE(ETH→BTC).
            Identifica quem lidera e quem segue no mercado.
          </div>
          <div style={S.tutStep}><span style={S.tutNum}>1</span><span style={S.tutText}>Selecione 2+ ativos acima (todos precisam de dados em cache)</span></div>
          <div style={S.tutStep}><span style={S.tutNum}>2</span><span style={S.tutText}>Clique <span style={S.tutHighlight}>Compute Transfer Entropy</span> — calcula a matriz NxN completa (30s-2min)</span></div>
          <div style={S.tutStep}><span style={S.tutNum}>3</span><span style={S.tutText}>Resultado: heatmap direcional + tabela de pares significativos (p &lt; 0.05)</span></div>
          <div style={S.tutInterpret}>
            <div style={S.tutInterpretTitle}>Como interpretar</div>
            <div style={S.tutInterpretRow}><span style={S.tutHighlight}>Dominant Influencer</span> <span>Ativo com maior TE de saida — lidera movimentos</span></div>
            <div style={S.tutInterpretRow}><span style={S.tutHighlight}>Most Influenced</span> <span>Ativo com maior TE de entrada — reage aos outros</span></div>
            <div style={S.tutInterpretRow}><span style={S.tutHighlight}>Heatmap</span> <span>Leia linha→coluna: intensidade = quanto a linha influencia a coluna</span></div>
            <div style={{ ...S.tutInterpretRow, marginTop: 4, color: '#718096', fontSize: 11 }}>
              Uso pratico: na aba Portfolio, o metodo "TE-Weighted" usa estes dados para dar mais peso aos lideres.
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ── Ising / Fragility Tab ───────────────────────────────────────────────────

const GAUGE_COLORS = ['#48bb78', '#48bb78', '#f6ad55', '#f6ad55', '#fc8181', '#fc8181'];

function IsingTab({ symbols }) {
  const [symbol, setSymbol] = useState('BTCUSDT');
  const [result, setResult] = useState(null);
  const [couplingResult, setCouplingResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [couplingLoading, setCouplingLoading] = useState(false);
  const [selectedSymbols, setSelectedSymbols] = useState(['BTCUSDT', 'ETHUSDT']);
  const [showGuide, setShowGuide] = useState(true);
  const addToast = useStore(s => s.addToast);

  const computeFragility = async () => {
    setLoading(true);
    setResult(null);
    try {
      const res = await econophysicsAPI.isingCompute(symbol);
      setResult(res.result || res);
    } catch (e) {
      addToast(`Ising error: ${e.response?.data?.detail || e.message}`, 'error');
    }
    setLoading(false);
  };

  const computeCoupling = async () => {
    if (selectedSymbols.length < 2) return addToast('Select at least 2 symbols', 'error');
    setCouplingLoading(true);
    setCouplingResult(null);
    try {
      const res = await econophysicsAPI.isingCoupling(selectedSymbols);
      // Backend returns {symbols, coupling_matrix, fragility}
      setCouplingResult({ symbols: res.symbols, matrix: res.coupling_matrix, fragility: res.fragility });
    } catch (e) {
      addToast(`Coupling error: ${e.response?.data?.detail || e.message}`, 'error');
    }
    setCouplingLoading(false);
  };

  const toggleSymbol = (s) => {
    setSelectedSymbols(prev => prev.includes(s) ? prev.filter(x => x !== s) : [...prev, s]);
  };

  // Gauge data for fragility
  const fragility = result?.fragility_index || 0;
  const gaugeData = [
    { name: 'value', value: fragility },
    { name: 'rest', value: 1 - fragility },
  ];

  return (
    <div>
      {/* Tutorial */}
      {showGuide && (
        <div style={S.tutorial}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div style={S.tutTitle}>Modelo de Ising — Fragilidade de Mercado</div>
            <button onClick={() => setShowGuide(false)} style={{ background: 'none', border: 'none', color: '#4a5568', cursor: 'pointer', fontSize: 16 }}>&#x2715;</button>
          </div>
          <div style={S.tutText}>
            Modela o mercado como um sistema de spins (+1 compra / -1 venda) da fisica estatistica.
            Mede herding (manada), fragilidade e acoplamento entre ativos.
          </div>
          <div style={S.tutStep}><span style={S.tutNum}>1</span><span style={S.tutText}><b>Fragility</b>: selecione um ativo e compute — resultado instantaneo (&lt;1s)</span></div>
          <div style={S.tutStep}><span style={S.tutNum}>2</span><span style={S.tutText}><b>Coupling Matrix</b>: selecione 2+ ativos para ver como se influenciam (J_ij)</span></div>
          <div style={S.tutInterpret}>
            <div style={S.tutInterpretTitle}>Como interpretar</div>
            <div style={S.tutInterpretRow}><span style={S.badge('#fc8181')}>CRITICAL</span> <span>Alta suscetibilidade + baixa magnetizacao — mercado fragil, proximo de transicao de fase</span></div>
            <div style={S.tutInterpretRow}><span style={S.badge('#f6ad55')}>ORDERED</span> <span>Alta magnetizacao — manada forte, todos comprando ou vendendo junto</span></div>
            <div style={S.tutInterpretRow}><span style={S.badge('#48bb78')}>DISORDERED</span> <span>Baixa suscetibilidade — mercado saudavel, decisoes independentes</span></div>
            <div style={{ ...S.tutInterpretRow, marginTop: 4, color: '#718096', fontSize: 11 }}>
              Na evolucao, w_ising_chi penaliza mercados com alta suscetibilidade (frageis) — reduz posicoes automaticamente.
            </div>
          </div>
        </div>
      )}

      {/* Single Asset Fragility */}
      <div style={S.panel}>
        <div style={{ ...S.label, marginBottom: 16, fontSize: 13 }}>Single Asset Fragility</div>
        <div style={S.row}>
          <div style={{ flex: 1 }}>
            <label style={S.label}>Symbol</label>
            <select style={{ ...S.select, marginBottom: 0 }} value={symbol} onChange={e => setSymbol(e.target.value)}>
              {symbols.map(s => <option key={s} value={s}>{s}</option>)}
            </select>
          </div>
          <div style={{ paddingTop: 20 }}>
            <button style={S.btn(loading)} onClick={computeFragility} disabled={loading}>
              {loading ? <><span style={S.spinner} /> Computing...</> : 'Compute Fragility'}
            </button>
          </div>
        </div>
      </div>

      {result && (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: '280px 1fr', gap: 24, marginBottom: 24 }}>
            {/* Gauge */}
            <div style={{ ...S.panel, display: 'flex', flexDirection: 'column', alignItems: 'center', marginBottom: 0 }}>
              <div style={{ ...S.label, marginBottom: 8 }}>Fragility Index</div>
              <div style={{ width: 200, height: 120, position: 'relative' }}>
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={gaugeData}
                      cx="50%" cy="100%"
                      startAngle={180} endAngle={0}
                      innerRadius={60} outerRadius={85}
                      dataKey="value"
                      stroke="none"
                    >
                      <Cell fill={fragility < 0.3 ? '#48bb78' : fragility < 0.6 ? '#f6ad55' : '#fc8181'} />
                      <Cell fill="#1e2433" />
                    </Pie>
                  </PieChart>
                </ResponsiveContainer>
                <div style={{ position: 'absolute', bottom: 0, left: '50%', transform: 'translateX(-50%)', textAlign: 'center' }}>
                  <div style={{ fontSize: 28, fontWeight: 800, color: '#e2e8f0' }}>{(fragility * 100).toFixed(0)}%</div>
                </div>
              </div>
              <span style={S.badge(REGIME_COLORS[result.regime] || '#718096')}>
                {result.regime?.toUpperCase() || 'N/A'}
              </span>
            </div>

            {/* Observables Table */}
            <div style={{ ...S.panel, marginBottom: 0 }}>
              <div style={{ ...S.label, marginBottom: 16 }}>Ising Observables</div>
              <table style={S.table}>
                <tbody>
                  <tr>
                    <td style={S.td}>Magnetization (m)</td>
                    <td style={{ ...S.td, fontWeight: 700 }}>{result.magnetization?.toFixed(4) || 'N/A'}</td>
                    <td style={{ ...S.td, color: '#718096', fontSize: 11 }}>Order parameter. |m| near 1 = herding</td>
                  </tr>
                  <tr>
                    <td style={S.td}>Susceptibility (chi)</td>
                    <td style={{ ...S.td, fontWeight: 700, color: result.susceptibility > 0.5 ? '#fc8181' : '#48bb78' }}>{result.susceptibility?.toFixed(4) || 'N/A'}</td>
                    <td style={{ ...S.td, color: '#718096', fontSize: 11 }}>Response to perturbation. High = fragile</td>
                  </tr>
                  <tr>
                    <td style={S.td}>Effective Temperature</td>
                    <td style={{ ...S.td, fontWeight: 700 }}>{result.effective_temperature?.toFixed(4) || 'N/A'}</td>
                    <td style={{ ...S.td, color: '#718096', fontSize: 11 }}>Noise level from volatility</td>
                  </tr>
                  <tr>
                    <td style={S.td}>Coupling Strength (J)</td>
                    <td style={{ ...S.td, fontWeight: 700 }}>{result.coupling_strength?.toFixed(4) || 'N/A'}</td>
                    <td style={{ ...S.td, color: '#718096', fontSize: 11 }}>Interaction strength from autocorrelation</td>
                  </tr>
                  <tr>
                    <td style={S.td}>Fragility Index</td>
                    <td style={{ ...S.td, fontWeight: 700, color: fragility > 0.6 ? '#fc8181' : fragility > 0.3 ? '#f6ad55' : '#48bb78' }}>
                      {(fragility * 100).toFixed(1)}%
                    </td>
                    <td style={{ ...S.td, color: '#718096', fontSize: 11 }}>Composite: 35% chi + 25% |m| + 20% (1-T) + 20% J</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      {/* Multi-Asset Coupling */}
      <div style={S.panel}>
        <div style={{ ...S.label, marginBottom: 16, fontSize: 13 }}>Multi-Asset Coupling Matrix</div>
        <label style={S.label}>Select Symbols</label>
        <div style={S.chipContainer}>
          {symbols.map(s => (
            <span key={s} style={S.chip(selectedSymbols.includes(s))} onClick={() => toggleSymbol(s)}>
              {s.replace('USDT', '')}
            </span>
          ))}
        </div>
        <button style={S.btn(couplingLoading || selectedSymbols.length < 2)} onClick={computeCoupling} disabled={couplingLoading || selectedSymbols.length < 2}>
          {couplingLoading ? <><span style={S.spinner} /> Computing...</> : 'Compute Coupling'}
        </button>
      </div>

      {couplingResult && couplingResult.symbols && (
        <div style={S.panel}>
          <div style={{ ...S.label, marginBottom: 16 }}>Pairwise Coupling J_ij (Sessak-Monasson)</div>
          <div style={{ overflowX: 'auto' }}>
            <div style={{ display: 'grid', gridTemplateColumns: `80px repeat(${couplingResult.symbols.length}, 48px)`, gap: 2, alignItems: 'center' }}>
              <div />
              {couplingResult.symbols.map(s => (
                <div key={`h-${s}`} style={{ fontSize: 9, fontWeight: 700, color: '#718096', textAlign: 'center', transform: 'rotate(-45deg)', whiteSpace: 'nowrap' }}>
                  {s.replace('USDT', '')}
                </div>
              ))}
              {couplingResult.symbols.map((si) => (
                <React.Fragment key={`r-${si}`}>
                  <div style={{ fontSize: 10, fontWeight: 700, color: '#94a3b8', textAlign: 'right', paddingRight: 8 }}>
                    {si.replace('USDT', '')}
                  </div>
                  {couplingResult.symbols.map((sj) => {
                    const val = couplingResult.matrix?.[si]?.[sj] ?? 0;
                    return (
                      <div key={`${si}-${sj}`} style={S.heatmapCell(val)} title={`J(${si},${sj}) = ${val.toFixed(4)}`}>
                        {val.toFixed(2)}
                      </div>
                    );
                  })}
                </React.Fragment>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ── Main Component ──────────────────────────────────────────────────────────

export default function Econophysics() {
  const [activeTab, setActiveTab] = useState('lppls');
  const [symbols, setSymbols] = useState([]);

  useEffect(() => {
    getSymbols().then(s => setSymbols(s || [])).catch(() => setSymbols(['BTCUSDT', 'ETHUSDT', 'SOLUSDT']));
  }, []);

  return (
    <div style={S.container}>
      <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>

      <div style={S.header}>
        <div style={S.title}>Econophysics Lab</div>
        <div style={S.subtitle}>LPPLS Bubble Detection, Transfer Entropy Causality, Ising Susceptibility</div>
      </div>

      <div style={S.tabs}>
        {TABS.map(t => (
          <button key={t.key} style={S.tab(activeTab === t.key)} onClick={() => setActiveTab(t.key)}>
            {t.label}
          </button>
        ))}
      </div>

      {activeTab === 'lppls' && <LPPLSTab symbols={symbols} />}
      {activeTab === 'te' && <TETab symbols={symbols} />}
      {activeTab === 'ising' && <IsingTab symbols={symbols} />}
    </div>
  );
}
