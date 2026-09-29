import React, { useState, useEffect, useRef } from 'react';
import useStore from '../store/useStore';

const API_BASE = import.meta.env.VITE_API_URL || '/api';

// ── Inline API helpers ──────────────────────────────────────────────────────
const factoryAPI = {
  start: (config) =>
    fetch(`${API_BASE}/production/factory/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${localStorage.getItem('econofisica_token')}` },
      body: JSON.stringify(config),
    }).then(r => { if (!r.ok) return r.json().then(d => { throw d; }); return r.json(); }),
  status: (taskId) =>
    fetch(`${API_BASE}/production/factory/status/${taskId}`, {
      headers: { Authorization: `Bearer ${localStorage.getItem('econofisica_token')}` },
    }).then(r => { if (!r.ok) return r.json().then(d => { throw d; }); return r.json(); }),
  deploy: (taskId, name, startShadow) =>
    fetch(`${API_BASE}/production/factory/deploy`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${localStorage.getItem('econofisica_token')}` },
      body: JSON.stringify({ task_id: taskId, portfolio_name: name, start_shadow: startShadow }),
    }).then(r => { if (!r.ok) return r.json().then(d => { throw d; }); return r.json(); }),
};

// ── Constants ───────────────────────────────────────────────────────────────
const AVAILABLE_SYMBOLS = ['BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'BNBUSDT', 'XRPUSDT', 'DOGEUSDT', 'ADAUSDT', 'AVAXUSDT', 'DOTUSDT', 'LINKUSDT', 'PAXGUSDT', 'SPXUSDT'];
const METHODS = [
  { value: 'risk_parity', label: 'Risk Parity' },
  { value: 'min_variance', label: 'Min Variance' },
];

const STAGES = [
  { key: 'discovery', label: 'Discovery', icon: '\u{1F50D}', desc: 'Finding elite genomes' },
  { key: 'twin_removal', label: 'Twin Removal', icon: '\u{1F9EC}', desc: 'Filtering correlated duplicates' },
  { key: 'validation', label: 'Validation', icon: '\u{1F9EA}', desc: 'Stress testing (WFM + MC + SPP)' },
  { key: 'optimization', label: 'Optimization', icon: '\u{2696}\u{FE0F}', desc: 'Portfolio weight calculation' },
  { key: 'safety_check', label: 'Safety Check', icon: '\u{1F6E1}\u{FE0F}', desc: 'Final correlation & risk metrics' },
];

// ── Styles ──────────────────────────────────────────────────────────────────
const S = {
  page: { maxWidth: 1400, margin: '0 auto' },
  header: { marginBottom: 28 },
  title: { fontSize: 24, fontWeight: 800, color: '#e2e8f0' },
  subtitle: { fontSize: 13, color: '#718096', marginTop: 4 },

  // Config panel
  configPanel: {
    background: '#13161f', border: '1px solid #1e2433', borderRadius: 14,
    padding: '24px', marginBottom: 24,
  },
  configGrid: { display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 16, marginBottom: 16 },
  configRow: { display: 'grid', gridTemplateColumns: '1fr 1fr 1fr 1fr 1fr 1fr', gap: 12, marginBottom: 16 },
  label: { display: 'block', fontSize: 10, color: '#718096', marginBottom: 5, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.04em' },
  input: {
    width: '100%', padding: '9px 12px', borderRadius: 8, background: '#0a0a0f',
    border: '1px solid #2a2a4a', color: '#e0e0e0', fontSize: 13, outline: 'none', boxSizing: 'border-box',
  },
  select: {
    width: '100%', padding: '9px 12px', borderRadius: 8, background: '#0a0a0f',
    border: '1px solid #2a2a4a', color: '#e0e0e0', fontSize: 13, outline: 'none', boxSizing: 'border-box',
  },
  chip: (selected) => ({
    display: 'inline-flex', alignItems: 'center', padding: '6px 14px', borderRadius: 20,
    fontSize: 12, fontWeight: 600, cursor: 'pointer', userSelect: 'none', transition: 'all 0.15s',
    border: selected ? '1px solid #00d4aa' : '1px solid #2a2a4a',
    background: selected ? 'rgba(0,212,170,0.12)' : 'transparent',
    color: selected ? '#00d4aa' : '#718096',
  }),
  btnStart: {
    padding: '14px 40px', borderRadius: 10, fontSize: 15, fontWeight: 800, cursor: 'pointer',
    border: 'none', background: 'linear-gradient(135deg, #00d4aa, #00b894)', color: '#0a0a0f',
    boxShadow: '0 4px 20px rgba(0,212,170,0.3)', transition: 'all 0.2s',
  },
  btnStartDisabled: { opacity: 0.5, cursor: 'not-allowed' },
  btnDeploy: {
    padding: '14px 40px', borderRadius: 10, fontSize: 15, fontWeight: 800, cursor: 'pointer',
    border: 'none', background: 'linear-gradient(135deg, #3b82f6, #2563eb)', color: '#fff',
    boxShadow: '0 4px 20px rgba(59,130,246,0.3)', transition: 'all 0.2s',
  },

  // Pipeline stepper
  pipelinePanel: {
    background: '#13161f', border: '1px solid #1e2433', borderRadius: 14,
    padding: '24px', marginBottom: 24,
  },
  stepper: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', position: 'relative' },
  stepItem: (state) => ({
    display: 'flex', flexDirection: 'column', alignItems: 'center', flex: 1, position: 'relative', zIndex: 1,
  }),
  stepCircle: (state) => ({
    width: 52, height: 52, borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center',
    fontSize: 22, marginBottom: 8, transition: 'all 0.3s',
    background: state === 'active' ? 'rgba(0,212,170,0.2)' : state === 'done' ? 'rgba(0,212,170,0.1)' : '#0a0a0f',
    border: state === 'active' ? '2px solid #00d4aa' : state === 'done' ? '2px solid #00d4aa60' : '2px solid #2a2a4a',
    boxShadow: state === 'active' ? '0 0 20px rgba(0,212,170,0.3)' : 'none',
    animation: state === 'active' ? 'pulseShadow 1.5s infinite' : 'none',
  }),
  stepLabel: (state) => ({
    fontSize: 11, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.04em',
    color: state === 'active' ? '#00d4aa' : state === 'done' ? '#00d4aa80' : '#4a5568',
  }),
  stepDesc: { fontSize: 10, color: '#4a5568', marginTop: 2, textAlign: 'center' },
  stepConnector: (done) => ({
    flex: 1, height: 2, background: done ? '#00d4aa60' : '#2a2a4a', margin: '0 -8px',
    position: 'relative', top: -30, zIndex: 0,
  }),
  progressBar: { height: 6, borderRadius: 3, background: '#1a1a2e', overflow: 'hidden', marginTop: 16 },
  progressFill: (pct) => ({
    height: '100%', width: `${pct}%`, borderRadius: 3,
    background: 'linear-gradient(90deg, #00d4aa, #3b82f6)',
    transition: 'width 0.5s ease',
  }),

  // Log
  logPanel: {
    background: '#0a0a0f', borderRadius: 8, border: '1px solid #2a2a4a',
    padding: '12px 16px', marginTop: 16, maxHeight: 140, overflowY: 'auto',
    fontFamily: 'monospace', fontSize: 11, color: '#718096', lineHeight: 1.6,
  },

  // Genome cards grid
  genomesPanel: {
    background: '#13161f', border: '1px solid #1e2433', borderRadius: 14,
    padding: '24px', marginBottom: 24,
  },
  genomesGrid: { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: 14 },
  genomeCard: (eliminated) => ({
    background: eliminated ? 'rgba(255,71,87,0.05)' : '#0a0a0f',
    border: eliminated ? '1px solid #ff475740' : '1px solid #2a2a4a',
    borderRadius: 12, padding: '16px', position: 'relative', transition: 'all 0.3s',
    opacity: eliminated ? 0.6 : 1,
  }),
  genomeCardSurvivor: {
    background: 'rgba(0,212,170,0.04)', border: '1px solid #00d4aa40',
    borderRadius: 12, padding: '16px', position: 'relative', transition: 'all 0.3s',
  },
  eliminatedOverlay: {
    position: 'absolute', top: 8, right: 8, background: '#ff4757', color: '#fff',
    borderRadius: '50%', width: 22, height: 22, display: 'flex', alignItems: 'center',
    justifyContent: 'center', fontSize: 12, fontWeight: 800,
  },
  survivorBadge: {
    position: 'absolute', top: 8, right: 8, background: '#00d4aa', color: '#0a0a0f',
    borderRadius: '50%', width: 22, height: 22, display: 'flex', alignItems: 'center',
    justifyContent: 'center', fontSize: 13, fontWeight: 800,
  },
  cardSymbol: { fontSize: 14, fontWeight: 700, color: '#e0e0e0', marginBottom: 6 },
  cardId: { fontSize: 10, color: '#4a5568', fontFamily: 'monospace', marginBottom: 10 },
  cardStats: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 },
  cardStat: { fontSize: 10, color: '#718096' },
  cardStatVal: { fontSize: 13, fontWeight: 700 },
  eliminationReason: {
    marginTop: 10, padding: '6px 10px', borderRadius: 6,
    background: 'rgba(255,71,87,0.1)', fontSize: 10, color: '#ff4757', lineHeight: 1.4,
  },

  // Results panel
  resultsPanel: {
    background: '#13161f', border: '1px solid #1e2433', borderRadius: 14,
    padding: '24px', marginBottom: 24,
  },
  panelTitle: { fontSize: 16, fontWeight: 700, color: '#e2e8f0', marginBottom: 18 },
  weightsGrid: { display: 'flex', flexWrap: 'wrap', gap: 10, marginBottom: 20 },
  weightCard: {
    background: '#0a0a0f', borderRadius: 10, padding: '12px 18px', border: '1px solid #2a2a4a',
    minWidth: 100, textAlign: 'center',
  },
  metricsGrid: { display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 14, marginBottom: 20 },
  metricCard: {
    background: '#0a0a0f', borderRadius: 10, padding: '16px', border: '1px solid #2a2a4a',
    textAlign: 'center',
  },
  metricLabel: { fontSize: 10, color: '#718096', textTransform: 'uppercase', fontWeight: 700, marginBottom: 4 },
  metricValue: (color) => ({ fontSize: 22, fontWeight: 800, color }),

  // Correlation matrix
  corrTable: { width: '100%', borderCollapse: 'collapse', marginBottom: 20 },
  corrTh: { fontSize: 10, fontWeight: 700, color: '#718096', padding: '8px', textAlign: 'center' },
  corrTd: (val) => {
    const abs = Math.abs(val || 0);
    const r = Math.round(255 * abs);
    const g = Math.round(255 * (1 - abs));
    return {
      padding: '8px', textAlign: 'center', fontSize: 11, fontWeight: 600,
      color: abs > 0.7 ? '#fff' : '#e0e0e0',
      background: `rgba(${val > 0 ? r + ',80,80' : '80,80,' + r}, ${abs * 0.4})`,
    };
  },

  // Warning
  warning: {
    background: 'rgba(245,158,11,0.1)', border: '1px solid #f59e0b40', borderRadius: 10,
    padding: '16px 20px', marginBottom: 20, display: 'flex', alignItems: 'center', gap: 12,
  },
  warningIcon: { fontSize: 24 },
  warningText: { fontSize: 13, color: '#f59e0b', fontWeight: 600 },

  // Error
  errorPanel: {
    background: 'rgba(255,71,87,0.08)', border: '1px solid #ff475740', borderRadius: 10,
    padding: '16px 20px', marginBottom: 20, color: '#ff4757', fontSize: 13, fontWeight: 600,
  },
};

// ── Helper: stage index from status ─────────────────────────────────────────
function getStageIndex(status) {
  if (!status) return -1;
  const stage = status.current_stage || status.stage || '';
  const idx = STAGES.findIndex(s => s.key === stage);
  if (status.status === 'done') return STAGES.length;
  return idx >= 0 ? idx : -1;
}

function getProgressPct(status) {
  if (!status) return 0;
  if (status.status === 'done') return 100;
  if (status.status === 'error') return 0;
  const progress = status.progress;
  if (typeof progress === 'number') return Math.round(progress * 100);
  const idx = getStageIndex(status);
  if (idx < 0) return 0;
  return Math.round(((idx + 0.5) / STAGES.length) * 100);
}

// ── Main Component ──────────────────────────────────────────────────────────
export default function AlphaFactory() {
  const addToast = useStore((s) => s.addToast);
  const factoryTaskId = useStore((s) => s.factoryTaskId);
  const status = useStore((s) => s.factoryStatus);
  const logs = useStore((s) => s.factoryLogs);
  const startFactoryPolling = useStore((s) => s.startFactoryPolling);

  // Config state
  const [selectedSymbols, setSelectedSymbols] = useState(['BTCUSDT', 'ETHUSDT', 'SOLUSDT']);
  const [topN, setTopN] = useState(5);
  const [days, setDays] = useState(360);
  const [method, setMethod] = useState('risk_parity');
  const [minSharpe, setMinSharpe] = useState(2.0);
  const [minTrades, setMinTrades] = useState(30);
  const [corrThreshold, setCorrThreshold] = useState(0.90);
  const [capital, setCapital] = useState(1000);

  // Local-only UI state
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [deployName, setDeployName] = useState('');
  const [deploying, setDeploying] = useState(false);

  const logEndRef = useRef(null);

  // Polling is resumed globally in App.js — no need to restart here

  // Auto-scroll logs
  useEffect(() => {
    if (logEndRef.current) logEndRef.current.scrollIntoView({ behavior: 'smooth' });
  }, [logs]);

  const toggleSymbol = (s) => {
    setSelectedSymbols(prev => prev.includes(s) ? prev.filter(x => x !== s) : [...prev, s]);
  };

  const handleStart = async () => {
    if (selectedSymbols.length < 2) {
      setError('Selecione pelo menos 2 ativos.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const config = {
        symbols: selectedSymbols,
        top_n: topN,
        days,
        method,
        min_sharpe: minSharpe,
        min_trades: minTrades,
        correlation_threshold: corrThreshold,
        capital,
      };
      const res = await factoryAPI.start(config);
      const tid = res.task_id;
      startFactoryPolling(tid);
      addToast('Esteira Alpha Factory iniciada!', 'success');
    } catch (e) {
      const detail = e?.detail || e?.message || 'Erro ao iniciar esteira';
      setError(typeof detail === 'string' ? detail : JSON.stringify(detail));
    } finally {
      setLoading(false);
    }
  };

  const handleDeploy = async () => {
    if (!factoryTaskId) return;
    setDeploying(true);
    try {
      const name = deployName || `AlphaFactory-${new Date().toISOString().slice(0, 10)}`;
      const res = await factoryAPI.deploy(factoryTaskId, name, true);
      addToast(`Portfolio "${name}" deployed para Shadow Mode!`, 'success');
      localStorage.removeItem('factory_task_id');
    } catch (e) {
      const detail = e?.detail || e?.message || 'Erro no deploy';
      addToast(typeof detail === 'string' ? detail : JSON.stringify(detail), 'error');
    } finally {
      setDeploying(false);
    }
  };

  const isRunning = status && !['done', 'error'].includes(status.status) && status.status;
  const isDone = status?.status === 'done';
  const isError = status?.status === 'error';
  const stageIdx = getStageIndex(status);
  const progressPct = getProgressPct(status);

  // Parse genomes from status
  const allGenomes = status?.genomes || status?.candidates || [];
  const survivors = allGenomes.filter(g => !g.eliminated);
  const eliminated = allGenomes.filter(g => g.eliminated);

  // Results data
  const results = status?.results || status?.portfolio || {};
  const weights = results.weights || {};
  const correlationMatrix = results.correlation_matrix || null;
  const expectedSharpe = results.expected_sharpe ?? results.sharpe ?? null;
  const maxDrawdown = results.max_drawdown ?? null;
  const diversificationRatio = results.diversification_ratio ?? null;
  const diversityWarning = status?.error?.includes?.('Diversidade Insuficiente') || status?.warning?.includes?.('Diversidade');

  return (
    <div style={S.page}>
      <style>{`
        @keyframes pulseShadow {
          0% { box-shadow: 0 0 10px rgba(0,212,170,0.2); }
          50% { box-shadow: 0 0 25px rgba(0,212,170,0.4); }
          100% { box-shadow: 0 0 10px rgba(0,212,170,0.2); }
        }
      `}</style>

      {/* Header */}
      <div style={S.header}>
        <div style={S.title}>Alpha Factory</div>
        <div style={S.subtitle}>Esteira automatizada: Discovery &rarr; Twin Removal &rarr; Validation &rarr; Optimization &rarr; Safety Check</div>
      </div>

      {/* ── Configuration Panel ─────────────────────────────────────────────── */}
      <div style={S.configPanel}>
        <div style={{ fontSize: 14, fontWeight: 700, color: '#e2e8f0', marginBottom: 16 }}>Configuracao</div>

        {/* Symbol chips */}
        <div style={{ marginBottom: 16 }}>
          <label style={S.label}>Ativos ({selectedSymbols.length} selecionados)</label>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            {AVAILABLE_SYMBOLS.map(s => (
              <span key={s} style={S.chip(selectedSymbols.includes(s))} onClick={() => toggleSymbol(s)}>
                {s.replace('USDT', '')}
              </span>
            ))}
          </div>
        </div>

        {/* Parameters row */}
        <div style={S.configRow}>
          <div>
            <label style={S.label}>Top N</label>
            <input style={S.input} type="number" value={topN} onChange={e => setTopN(Number(e.target.value))} />
          </div>
          <div>
            <label style={S.label}>Dias</label>
            <input style={S.input} type="number" value={days} onChange={e => setDays(Number(e.target.value))} />
          </div>
          <div>
            <label style={S.label}>Metodo</label>
            <select style={S.select} value={method} onChange={e => setMethod(e.target.value)}>
              {METHODS.map(m => <option key={m.value} value={m.value}>{m.label}</option>)}
            </select>
          </div>
          <div>
            <label style={S.label}>Min Sharpe</label>
            <input style={S.input} type="number" step="0.1" value={minSharpe} onChange={e => setMinSharpe(Number(e.target.value))} />
          </div>
          <div>
            <label style={S.label}>Min Trades</label>
            <input style={S.input} type="number" value={minTrades} onChange={e => setMinTrades(Number(e.target.value))} />
          </div>
          <div>
            <label style={S.label}>Corr. Threshold</label>
            <input style={S.input} type="number" step="0.01" value={corrThreshold} onChange={e => setCorrThreshold(Number(e.target.value))} />
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'flex-end', gap: 16 }}>
          <div style={{ width: 180 }}>
            <label style={S.label}>Capital (USDT)</label>
            <input style={S.input} type="number" value={capital} onChange={e => setCapital(Number(e.target.value))} />
          </div>
          <button
            style={{ ...S.btnStart, ...(loading || isRunning ? S.btnStartDisabled : {}) }}
            onClick={handleStart}
            disabled={loading || isRunning}
          >
            {loading ? 'Iniciando...' : isRunning ? 'Em Execucao...' : 'Iniciar Esteira'}
          </button>
        </div>

        {error && !isRunning && (
          <div style={S.errorPanel}>{error}</div>
        )}
      </div>

      {/* ── Pipeline Progress ───────────────────────────────────────────────── */}
      {(isRunning || isDone) && (
        <div style={S.pipelinePanel}>
          <div style={{ fontSize: 14, fontWeight: 700, color: '#e2e8f0', marginBottom: 20 }}>Pipeline Progress</div>

          {/* Stepper */}
          <div style={S.stepper}>
            {STAGES.map((stage, i) => {
              const state = isDone || i < stageIdx ? 'done' : i === stageIdx ? 'active' : 'pending';
              return (
                <React.Fragment key={stage.key}>
                  {i > 0 && <div style={S.stepConnector(i <= stageIdx || isDone)} />}
                  <div style={S.stepItem(state)}>
                    <div style={S.stepCircle(state)}>
                      {state === 'done' ? '\u2713' : stage.icon}
                    </div>
                    <div style={S.stepLabel(state)}>{stage.label}</div>
                    <div style={S.stepDesc}>{stage.desc}</div>
                  </div>
                </React.Fragment>
              );
            })}
          </div>

          {/* Progress bar */}
          <div style={S.progressBar}>
            <div style={S.progressFill(progressPct)} />
          </div>
          <div style={{ textAlign: 'right', fontSize: 11, color: '#718096', marginTop: 4 }}>{progressPct}%</div>

          {/* Log entries */}
          {logs.length > 0 && (
            <div style={S.logPanel}>
              {logs.map((log, i) => (
                <div key={i}>{log}</div>
              ))}
              <div ref={logEndRef} />
            </div>
          )}
        </div>
      )}

      {/* ── Genome Cards Grid ───────────────────────────────────────────────── */}
      {allGenomes.length > 0 && (
        <div style={S.genomesPanel}>
          <div style={S.panelTitle}>
            Genome Candidates ({survivors.length} survivors / {eliminated.length} eliminated)
          </div>
          <div style={S.genomesGrid}>
            {/* Show survivors first, then eliminated */}
            {[...survivors, ...eliminated].map((g, i) => {
              const isElim = !!g.eliminated;
              const gid = g.genome_id || g.id || `genome-${i}`;
              return (
                <div key={gid} style={isElim ? S.genomeCard(true) : S.genomeCardSurvivor}>
                  {isElim ? (
                    <div style={S.eliminatedOverlay}>&times;</div>
                  ) : (
                    <div style={S.survivorBadge}>{'\u2713'}</div>
                  )}
                  <div style={S.cardSymbol}>{g.symbol || '—'}</div>
                  <div style={S.cardId}>{String(gid).slice(0, 8)}</div>
                  <div style={S.cardStats}>
                    <div>
                      <div style={S.cardStat}>Fitness</div>
                      <div style={{ ...S.cardStatVal, color: '#a78bfa' }}>{(g.fitness ?? 0).toFixed(3)}</div>
                    </div>
                    <div>
                      <div style={S.cardStat}>Sharpe</div>
                      <div style={{ ...S.cardStatVal, color: '#00d4aa' }}>{(g.sharpe ?? 0).toFixed(2)}</div>
                    </div>
                    <div>
                      <div style={S.cardStat}>Trades</div>
                      <div style={{ ...S.cardStatVal, color: '#e0e0e0' }}>{g.n_trades ?? 0}</div>
                    </div>
                    <div>
                      <div style={S.cardStat}>Stage</div>
                      <div style={{ ...S.cardStatVal, color: isElim ? '#ff4757' : '#00d4aa', fontSize: 10 }}>
                        {g.eliminated_at || g.stage || (isElim ? 'Removed' : 'Passed')}
                      </div>
                    </div>
                  </div>
                  {isElim && g.elimination_reason && (
                    <div style={S.eliminationReason}>{g.elimination_reason}</div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* ── Diversity Warning ───────────────────────────────────────────────── */}
      {diversityWarning && (
        <div style={S.warning}>
          <span style={S.warningIcon}>{'\u26A0\uFE0F'}</span>
          <div style={S.warningText}>
            Diversidade Insuficiente: O pipeline nao encontrou genomas suficientemente diferentes para compor um portfolio diversificado. Tente aumentar o numero de ativos ou relaxar o threshold de correlacao.
          </div>
        </div>
      )}

      {/* ── Results Panel ───────────────────────────────────────────────────── */}
      {isDone && results && Object.keys(weights).length > 0 && (
        <div style={S.resultsPanel}>
          <div style={S.panelTitle}>Portfolio Results</div>

          {/* Metrics */}
          <div style={S.metricsGrid}>
            <div style={S.metricCard}>
              <div style={S.metricLabel}>Expected Sharpe</div>
              <div style={S.metricValue('#00d4aa')}>{expectedSharpe != null ? expectedSharpe.toFixed(2) : '—'}</div>
            </div>
            <div style={S.metricCard}>
              <div style={S.metricLabel}>Max Drawdown</div>
              <div style={S.metricValue('#ff4757')}>{maxDrawdown != null ? `${maxDrawdown.toFixed(1)}%` : '—'}</div>
            </div>
            <div style={S.metricCard}>
              <div style={S.metricLabel}>Diversification Ratio</div>
              <div style={S.metricValue('#3b82f6')}>{diversificationRatio != null ? diversificationRatio.toFixed(2) : '—'}</div>
            </div>
          </div>

          {/* Weights */}
          <div style={{ marginBottom: 20 }}>
            <div style={{ fontSize: 12, fontWeight: 700, color: '#718096', marginBottom: 10, textTransform: 'uppercase' }}>Portfolio Weights</div>
            <div style={S.weightsGrid}>
              {Object.entries(weights).sort((a, b) => b[1] - a[1]).map(([sym, w]) => (
                <div key={sym} style={S.weightCard}>
                  <div style={{ fontSize: 11, color: '#718096', marginBottom: 2 }}>{sym.replace('USDT', '')}</div>
                  <div style={{ fontSize: 18, fontWeight: 800, color: '#a78bfa' }}>{(w * 100).toFixed(1)}%</div>
                </div>
              ))}
            </div>
          </div>

          {/* Correlation matrix */}
          {correlationMatrix && (
            <div style={{ marginBottom: 20 }}>
              <div style={{ fontSize: 12, fontWeight: 700, color: '#718096', marginBottom: 10, textTransform: 'uppercase' }}>Correlation Matrix</div>
              <div style={{ overflowX: 'auto' }}>
                <table style={S.corrTable}>
                  <thead>
                    <tr>
                      <th style={S.corrTh}></th>
                      {(correlationMatrix.labels || Object.keys(correlationMatrix.matrix || correlationMatrix)).map(l => (
                        <th key={l} style={S.corrTh}>{l.replace('USDT', '')}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {(correlationMatrix.labels || Object.keys(correlationMatrix.matrix || correlationMatrix)).map((rowLabel, ri) => {
                      const matrixData = correlationMatrix.matrix || correlationMatrix;
                      const row = Array.isArray(matrixData) ? matrixData[ri] : matrixData[rowLabel];
                      return (
                        <tr key={rowLabel}>
                          <td style={{ ...S.corrTh, textAlign: 'right' }}>{rowLabel.replace('USDT', '')}</td>
                          {(Array.isArray(row) ? row : Object.values(row || {})).map((val, ci) => (
                            <td key={ci} style={S.corrTd(val)}>{(val ?? 0).toFixed(2)}</td>
                          ))}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Deploy */}
          <div style={{ display: 'flex', alignItems: 'flex-end', gap: 16, marginTop: 20, padding: '16px 0', borderTop: '1px solid #1e2433' }}>
            <div style={{ flex: 1 }}>
              <label style={S.label}>Nome do Portfolio</label>
              <input
                style={S.input}
                placeholder={`AlphaFactory-${new Date().toISOString().slice(0, 10)}`}
                value={deployName}
                onChange={e => setDeployName(e.target.value)}
              />
            </div>
            <button
              style={{ ...S.btnDeploy, opacity: deploying ? 0.5 : 1 }}
              onClick={handleDeploy}
              disabled={deploying}
            >
              {deploying ? 'Deployando...' : 'Deploy para Shadow Mode'}
            </button>
          </div>
        </div>
      )}

      {/* Error result */}
      {isError && !diversityWarning && (
        <div style={S.errorPanel}>
          Erro na esteira: {status?.error || status?.detail || 'Erro desconhecido'}
        </div>
      )}
    </div>
  );
}
