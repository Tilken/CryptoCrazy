import React, { useState, useEffect } from 'react';
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from 'recharts';
import { getSymbols, evolutionAPI, dataCentralAPI, checkBackend } from '../services/api';
import useStore from '../store/useStore';

const TIMEFRAMES = ['5m', '15m', '30m', '1h', '2h', '4h', '1d'];
const SYMBOLS_DEFAULT = ['BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'BNBUSDT', 'XRPUSDT', 'ADAUSDT', 'DOGEUSDT', 'AVAXUSDT', 'DOTUSDT', 'LINKUSDT'];
const PORTFOLIO_METHODS = [
  { value: 'risk_parity', label: 'Risk Parity' },
  { value: 'min_variance', label: 'Min Variance (Markowitz)' },
  { value: 'inverse_variance', label: 'Inverse Variance' },
  { value: 'equal', label: 'Equal Weight (1/N)' },
];

const S = {
  layout: { display: 'grid', gridTemplateColumns: '360px 1fr', gap: 24, alignItems: 'start' },
  panel: { background: '#13161f', border: '1px solid #1e2433', borderRadius: 12, padding: '20px' },
  panelTitle: { fontSize: 15, fontWeight: 700, color: '#e2e8f0', marginBottom: 18 },
  formGroup: { marginBottom: 14 },
  label: { display: 'block', fontSize: 11, color: '#94a3b8', marginBottom: 5, fontWeight: 600, textTransform: 'uppercase' },
  input: { width: '100%', padding: '9px 12px', borderRadius: 8, background: '#0f1117', border: '1px solid #2d3748', color: '#e2e8f0', fontSize: 13, outline: 'none', boxSizing: 'border-box' },
  select: { width: '100%', padding: '9px 12px', borderRadius: 8, background: '#0f1117', border: '1px solid #2d3748', color: '#e2e8f0', fontSize: 13, outline: 'none', boxSizing: 'border-box' },
  formRow: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 },
  btn: { width: '100%', padding: '11px', borderRadius: 8, fontSize: 14, fontWeight: 700, cursor: 'pointer', border: 'none', background: '#7c6af7', color: '#fff', marginTop: 8 },
  btnCancel: { width: '100%', padding: '11px', borderRadius: 8, fontSize: 14, fontWeight: 700, cursor: 'pointer', border: 'none', background: 'rgba(245,101,101,0.15)', color: '#f56565', marginTop: 8 },
  btnDeploy: { padding: '6px 14px', borderRadius: 7, fontSize: 12, fontWeight: 700, cursor: 'pointer', border: 'none', background: '#7c6af7', color: '#fff' },
  progress: { height: 6, borderRadius: 3, background: '#1e2433', overflow: 'hidden', marginTop: 8 },
  table: { width: '100%', borderCollapse: 'collapse' },
  th: { textAlign: 'left', fontSize: 10, fontWeight: 600, color: '#718096', padding: '8px 12px', borderBottom: '1px solid #1e2433', textTransform: 'uppercase' },
  td: { padding: '10px 12px', fontSize: 12, color: '#cbd5e0', borderBottom: '1px solid #1a1d27' },
  modeBtn: (active) => ({
    padding: '8px 20px', borderRadius: 8, fontSize: 13, fontWeight: 700, cursor: 'pointer',
    border: active ? '1px solid #7c6af7' : '1px solid #2d3748',
    background: active ? 'rgba(124,106,247,0.15)' : 'transparent',
    color: active ? '#a78bfa' : '#718096',
  }),
  chip: (selected) => ({
    display: 'inline-flex', alignItems: 'center', gap: 6, padding: '6px 12px', borderRadius: 20,
    fontSize: 12, fontWeight: 600, cursor: 'pointer', userSelect: 'none',
    border: selected ? '1px solid #7c6af7' : '1px solid #2d3748',
    background: selected ? 'rgba(124,106,247,0.12)' : 'transparent',
    color: selected ? '#a78bfa' : '#718096',
  }),
};

function DeployModal({ genome, taskId, onClose, onDeployed }) {
  const [name, setName] = useState(`Evolved-${(genome?.genome_id || '').slice(0, 8)}`);
  const [mode, setMode] = useState('paper');
  const [capital, setCapital] = useState(1000);
  const [loading, setLoading] = useState(false);

  const deploy = async () => {
    setLoading(true);
    try {
      const res = await evolutionAPI.deploy(taskId, genome.genome_id, { name, mode, capital: Number(capital) });
      onDeployed(res);
      onClose();
    } catch (e) {
      alert('Erro ao deployar: ' + (e.response?.data?.detail || e.message));
    } finally { setLoading(false); }
  };

  return (
    <div style={{ position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.75)', zIndex: 1000, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div style={{ background: '#13161f', border: '1px solid #2d3748', borderRadius: 16, padding: 32, minWidth: 380 }}>
        <div style={{ fontSize: 16, fontWeight: 700, color: '#e2e8f0', marginBottom: 8 }}>Deploy Genoma como Robo</div>
        <div style={{ fontSize: 12, color: '#718096', marginBottom: 20 }}>
          Fitness: <span style={{ color: '#a78bfa', fontWeight: 700 }}>{genome?.fitness?.toFixed(4)}</span>
          {' | '}Sharpe: <span style={{ color: genome?.sharpe >= 1 ? '#48bb78' : '#ecc94b', fontWeight: 700 }}>{genome?.sharpe?.toFixed(3)}</span>
          {' | '}Trades: <span style={{ color: '#e2e8f0', fontWeight: 700 }}>{genome?.n_trades}</span>
        </div>
        <div style={S.formGroup}>
          <label style={S.label}>Nome do Robo</label>
          <input style={S.input} value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <div style={S.formRow}>
          <div style={S.formGroup}>
            <label style={S.label}>Modo</label>
            <select style={S.select} value={mode} onChange={(e) => setMode(e.target.value)}>
              <option value="paper">Paper Trading</option>
              <option value="real">Real (cuidado!)</option>
            </select>
          </div>
          <div style={S.formGroup}>
            <label style={S.label}>Capital (USDT)</label>
            <input style={S.input} type="number" value={capital} onChange={(e) => setCapital(e.target.value)} />
          </div>
        </div>
        <div style={{ display: 'flex', gap: 10, marginTop: 8 }}>
          <button style={{ ...S.btn, marginTop: 0 }} onClick={deploy} disabled={loading}>
            {loading ? 'Criando...' : 'Criar Robo'}
          </button>
          <button style={{ flex: 1, padding: '11px', borderRadius: 8, fontSize: 13, fontWeight: 600, cursor: 'pointer', border: '1px solid #2d3748', background: 'transparent', color: '#718096' }} onClick={onClose}>
            Cancelar
          </button>
        </div>
      </div>
    </div>
  );
}

function FitnessBadge({ value }) {
  const color = value >= 0.3 ? '#48bb78' : value >= 0 ? '#ecc94b' : '#f56565';
  return <span style={{ color, fontWeight: 600 }}>{value?.toFixed(4) ?? '---'}</span>;
}

function CorrelationMatrix({ matrix }) {
  if (!matrix) return null;
  const symbols = Object.keys(matrix);
  const getColor = (val) => {
    if (val >= 0.7) return '#f56565';
    if (val >= 0.4) return '#ecc94b';
    if (val >= 0.0) return '#48bb78';
    return '#63b3ed';
  };
  return (
    <div style={{ overflowX: 'auto' }}>
      <table style={S.table}>
        <thead>
          <tr>
            <th style={S.th}></th>
            {symbols.map(s => <th key={s} style={{ ...S.th, textAlign: 'center' }}>{s.replace('USDT', '')}</th>)}
          </tr>
        </thead>
        <tbody>
          {symbols.map(s1 => (
            <tr key={s1}>
              <td style={{ ...S.td, fontWeight: 700, color: '#a78bfa' }}>{s1.replace('USDT', '')}</td>
              {symbols.map(s2 => {
                const val = matrix[s1]?.[s2] ?? 0;
                return (
                  <td key={s2} style={{ ...S.td, textAlign: 'center', background: `${getColor(val)}10`, color: getColor(val), fontWeight: 600 }}>
                    {val.toFixed(2)}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PortfolioWeights({ weights }) {
  if (!weights) return null;
  const total = Object.values(weights).reduce((a, b) => a + b, 0);
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
      {Object.entries(weights).sort((a, b) => b[1] - a[1]).map(([symbol, w]) => (
        <div key={symbol} style={{ background: '#0f1117', borderRadius: 8, padding: '10px 14px', border: '1px solid #1e2433', minWidth: 100 }}>
          <div style={{ fontSize: 11, color: '#718096', fontWeight: 600 }}>{symbol.replace('USDT', '')}</div>
          <div style={{ fontSize: 20, fontWeight: 700, color: '#a78bfa' }}>{(w * 100).toFixed(1)}%</div>
          <div style={{ marginTop: 4, height: 4, borderRadius: 2, background: '#1e2433', overflow: 'hidden' }}>
            <div style={{ height: '100%', width: `${(w / Math.max(total, 0.01)) * 100}%`, background: '#7c6af7', borderRadius: 2 }} />
          </div>
        </div>
      ))}
    </div>
  );
}

export default function Evolution() {
  // Global state
  const evoTaskId = useStore((s) => s.evoTaskId);
  const evoStatus = useStore((s) => s.evoStatus);
  const evoFitnessHistory = useStore((s) => s.evoFitnessHistory);
  const startEvoPolling = useStore((s) => s.startEvoPolling);
  const stopEvoPolling = useStore((s) => s.stopEvoPolling);
  const portfolioTaskId = useStore((s) => s.portfolioTaskId);
  const portfolioStatus = useStore((s) => s.portfolioStatus);
  const startPortfolioPolling = useStore((s) => s.startPortfolioPolling);
  const stopPortfolioPolling = useStore((s) => s.stopPortfolioPolling);

  // Local state
  const [symbols, setSymbols] = useState(SYMBOLS_DEFAULT);
  const [mode, setMode] = useState('single'); // single | portfolio
  const [selectedSymbols, setSelectedSymbols] = useState(['BTCUSDT', 'ETHUSDT', 'SOLUSDT']);
  const [form, setForm] = useState({
    symbol: 'BTCUSDT', timeframe: '1h',
    population_size: 20, generations: 30,
    capital: 1000, position_size: 100, days: 30,
    max_workers: 1,
    wf_windows: 1, wf_aggregation: 'mean',
    portfolio_method: 'risk_parity',
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [deployTarget, setDeployTarget] = useState(null);
  const [centralStatus, setCentralStatus] = useState(null);
  const [downloadLoading, setDownloadLoading] = useState(false);
  const [downloadResult, setDownloadResult] = useState(null);
  const [backendOk, setBackendOk] = useState(null);
  const [portfolioResults, setPortfolioResults] = useState(null);

  const recheckBackend = () => {
    setBackendOk(null);
    checkBackend().then((r) => setBackendOk(!!r)).catch(() => setBackendOk(false));
  };

  useEffect(() => {
    recheckBackend();
    getSymbols()
      .then((s) => { if (s?.length) setSymbols(s); setBackendOk(true); })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (mode === 'single') {
      dataCentralAPI.status(form.symbol)
        .then((s) => { setCentralStatus(s); setBackendOk(true); })
        .catch(() => setCentralStatus(null));
    }
  }, [form.symbol, mode]);

  // Resume polling on mount
  useEffect(() => {
    const savedEvo = localStorage.getItem('evo_task_id');
    if (savedEvo && !evoTaskId) startEvoPolling(savedEvo);
    const savedPortfolio = localStorage.getItem('portfolio_task_id');
    if (savedPortfolio && !portfolioTaskId) startPortfolioPolling(savedPortfolio);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Fetch portfolio results when done
  useEffect(() => {
    if (portfolioStatus?.status === 'done' && portfolioTaskId && !portfolioResults) {
      evolutionAPI.getPortfolioResults(portfolioTaskId)
        .then(setPortfolioResults)
        .catch(() => {});
    }
  }, [portfolioStatus?.status, portfolioTaskId, portfolioResults]);

  const set_ = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  const toggleSymbol = (s) => {
    setSelectedSymbols((prev) =>
      prev.includes(s) ? prev.filter((x) => x !== s) : [...prev, s]
    );
  };

  const startEvolution = async () => {
    setLoading(true);
    setError(null);
    try {
      if (mode === 'portfolio') {
        if (selectedSymbols.length < 2) {
          setError('Portfolio precisa de pelo menos 2 moedas.');
          return;
        }
        const res = await evolutionAPI.startPortfolio({
          symbols: selectedSymbols,
          timeframe: form.timeframe,
          population_size: Number(form.population_size),
          generations: Number(form.generations),
          capital: Number(form.capital),
          position_size: Number(form.position_size),
          days: Number(form.days),
          portfolio_method: form.portfolio_method,
          wf_windows: Number(form.wf_windows),
          wf_aggregation: form.wf_aggregation,
        });
        setPortfolioResults(null);
        startPortfolioPolling(res.task_id);
      } else {
        const res = await evolutionAPI.start({
          ...form,
          population_size: Number(form.population_size),
          generations: Number(form.generations),
          capital: Number(form.capital),
          position_size: Number(form.position_size),
          days: Number(form.days),
          max_workers: Number(form.max_workers),
          wf_windows: Number(form.wf_windows),
          wf_aggregation: form.wf_aggregation,
        });
        startEvoPolling(res.task_id);
      }
    } catch (e) {
      const detail = e.response?.data?.detail;
      const errMsg = typeof detail === 'string' ? detail
        : Array.isArray(detail) ? detail.map((x) => x.msg || JSON.stringify(x)).join(', ')
        : e.message || 'Erro ao iniciar';
      setError(errMsg);
    } finally { setLoading(false); }
  };

  const cancelEvolution = async () => {
    try {
      if (mode === 'portfolio' && portfolioTaskId) {
        await evolutionAPI.cancelPortfolio(portfolioTaskId);
        stopPortfolioPolling();
      } else if (evoTaskId) {
        await evolutionAPI.cancel(evoTaskId);
        stopEvoPolling();
      }
    } catch (e) {
      console.error('Erro ao cancelar:', e);
    }
  };

  const status = mode === 'portfolio' ? portfolioStatus : evoStatus;
  const taskId = mode === 'portfolio' ? portfolioTaskId : evoTaskId;
  const fitnessHistory = evoFitnessHistory;
  const isRunning = mode === 'portfolio'
    ? (portfolioStatus?.status === 'downloading' || portfolioStatus?.status === 'evolving' || portfolioStatus?.status === 'optimizing')
    : evoStatus?.status === 'running';
  const isDone = mode === 'portfolio' ? portfolioStatus?.status === 'done' : evoStatus?.status === 'done';

  // Single mode progress
  const pctSingle = evoStatus ? Math.round((evoStatus.generation / Math.max(evoStatus.total_generations, 1)) * 100) : 0;

  // Portfolio mode progress
  const portfolioSymbols = portfolioStatus?.symbols || [];
  const portfolioDoneCount = portfolioSymbols.filter(s => portfolioStatus?.symbol_status?.[s] === 'done').length;
  const pctPortfolio = portfolioSymbols.length > 0
    ? Math.round((portfolioDoneCount / portfolioSymbols.length) * 100)
    : 0;

  return (
    <div>
      <div style={{ marginBottom: 24 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 16, marginBottom: 8 }}>
          <div style={{ fontSize: 22, fontWeight: 700, color: '#e2e8f0' }}>Evolution Engine</div>
          <div style={{ display: 'flex', gap: 6 }}>
            <button style={S.modeBtn(mode === 'single')} onClick={() => setMode('single')}>Single</button>
            <button style={S.modeBtn(mode === 'portfolio')} onClick={() => setMode('portfolio')}>Portfolio</button>
          </div>
        </div>
        <div style={{ fontSize: 13, color: '#718096', marginTop: 4 }}>
          {mode === 'portfolio'
            ? 'Evolui estrategias para multiplas moedas e constroi portfolio otimizado'
            : 'Evolucao automatica de estrategias econofisicas via Differential Evolution'}
        </div>
        {isRunning && (
          <div style={{ marginTop: 10, display: 'inline-flex', alignItems: 'center', gap: 8, padding: '6px 14px', background: 'rgba(72,187,120,0.1)', border: '1px solid rgba(72,187,120,0.3)', borderRadius: 20 }}>
            <span style={{ width: 8, height: 8, borderRadius: '50%', background: '#48bb78', display: 'inline-block', animation: 'pulse 2s infinite' }} />
            <span style={{ fontSize: 12, color: '#48bb78', fontWeight: 600 }}>
              Rodando em background - pode trocar de aba livremente
            </span>
          </div>
        )}
        {backendOk === false && (
          <div style={{ marginTop: 12, padding: '10px 14px', background: 'rgba(245,101,101,0.12)', border: '1px solid rgba(245,101,101,0.3)', borderRadius: 8, fontSize: 12, color: '#f56565' }}>
            <div>Backend nao acessivel. Inicie o backend primeiro.</div>
            <button type="button" onClick={recheckBackend} style={{ marginTop: 8, padding: '6px 12px', background: 'rgba(124,106,247,0.3)', border: '1px solid rgba(124,106,247,0.5)', borderRadius: 6, color: '#c4b5fd', cursor: 'pointer', fontSize: 12 }}>Tentar novamente</button>
          </div>
        )}
      </div>

      <div style={S.layout}>
        {/* Config Panel */}
        <div style={S.panel}>
          <div style={S.panelTitle}>Configuracao</div>

          {/* Data Central */}
          {mode === 'single' && (
            <div style={{ marginBottom: 16, padding: 12, background: 'rgba(124,106,247,0.08)', borderRadius: 8, border: '1px solid rgba(124,106,247,0.2)' }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: '#a78bfa', marginBottom: 8 }}>Central de dados (base 5m)</div>
              <div style={{ fontSize: 11, color: '#94a3b8', marginBottom: 8 }}>
                {centralStatus?.candles_5m ? (
                  <>Aprox. {centralStatus.days_approx} dias em 5m para <strong style={{ color: '#e2e8f0' }}>{form.symbol}</strong>.</>
                ) : (
                  <>Nenhum dado na base para <strong style={{ color: '#e2e8f0' }}>{form.symbol}</strong>. Baixe primeiro.</>
                )}
              </div>
              <button
                style={{ ...S.btn, marginTop: 0, padding: '8px 14px', fontSize: 12 }}
                onClick={async () => {
                  setDownloadLoading(true); setDownloadResult(null);
                  try {
                    const r = await dataCentralAPI.downloadBase(form.symbol, 730);
                    setDownloadResult(r);
                    dataCentralAPI.status(form.symbol).then(setCentralStatus);
                  } catch (e) { setDownloadResult({ error: e.response?.data?.detail || e.message }); }
                  finally { setDownloadLoading(false); }
                }}
                disabled={downloadLoading}
              >
                {downloadLoading ? `Baixando ${form.symbol}...` : 'Baixar base 5m (2 anos)'}
              </button>
              {downloadResult && !downloadResult.error && (
                <span style={{ fontSize: 11, color: '#48bb78', marginLeft: 8 }}>{downloadResult.total_candles_5m_in_db} candles</span>
              )}
              {downloadResult?.error && (
                <span style={{ fontSize: 11, color: '#f56565', marginLeft: 8 }}>{downloadResult.error}</span>
              )}
            </div>
          )}

          {/* Symbol Selection */}
          {mode === 'single' ? (
            <div style={S.formGroup}>
              <label style={S.label}>Simbolo</label>
              <select style={S.select} value={form.symbol} onChange={(e) => set_('symbol', e.target.value)}>
                {symbols.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </div>
          ) : (
            <div style={S.formGroup}>
              <label style={S.label}>Moedas do Portfolio ({selectedSymbols.length} selecionadas)</label>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 4 }}>
                {symbols.map((s) => (
                  <span
                    key={s}
                    style={S.chip(selectedSymbols.includes(s))}
                    onClick={() => toggleSymbol(s)}
                  >
                    {selectedSymbols.includes(s) ? 'V ' : ''}{s.replace('USDT', '')}
                  </span>
                ))}
              </div>
              {selectedSymbols.length < 2 && (
                <div style={{ fontSize: 11, color: '#f56565', marginTop: 4 }}>Selecione pelo menos 2 moedas</div>
              )}
            </div>
          )}

          <div style={S.formRow}>
            <div style={S.formGroup}>
              <label style={S.label}>Timeframe</label>
              <select style={S.select} value={form.timeframe} onChange={(e) => set_('timeframe', e.target.value)}>
                {TIMEFRAMES.map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
            </div>
            <div style={S.formGroup}>
              <label style={S.label}>Dias de historico</label>
              <input style={S.input} type="number" value={form.days} onChange={(e) => set_('days', e.target.value)} min={7} max={730} />
            </div>
          </div>

          <div style={S.formRow}>
            <div style={S.formGroup}>
              <label style={S.label}>Populacao</label>
              <input style={S.input} type="number" value={form.population_size} onChange={(e) => set_('population_size', e.target.value)} min={5} max={100} />
            </div>
            <div style={S.formGroup}>
              <label style={S.label}>Geracoes</label>
              <input style={S.input} type="number" value={form.generations} onChange={(e) => set_('generations', e.target.value)} min={5} max={200} />
            </div>
          </div>

          <div style={S.formRow}>
            <div style={S.formGroup}>
              <label style={S.label}>Capital (USDT)</label>
              <input style={S.input} type="number" value={form.capital} onChange={(e) => set_('capital', e.target.value)} />
            </div>
            <div style={S.formGroup}>
              <label style={S.label}>Tamanho Pos.</label>
              <input style={S.input} type="number" value={form.position_size} onChange={(e) => set_('position_size', e.target.value)} />
            </div>
          </div>

          {/* Walk-Forward Config */}
          <div style={{ marginTop: 12, padding: 12, background: 'rgba(72,187,120,0.06)', borderRadius: 8, border: '1px solid rgba(72,187,120,0.15)' }}>
            <div style={{ fontSize: 12, fontWeight: 600, color: '#48bb78', marginBottom: 8 }}>Walk-Forward Validation</div>
            <div style={S.formRow}>
              <div style={S.formGroup}>
                <label style={S.label}>Janelas</label>
                <select style={S.select} value={form.wf_windows} onChange={(e) => set_('wf_windows', e.target.value)}>
                  <option value={1}>1 (split unico 70/30)</option>
                  <option value={3}>3 janelas</option>
                  <option value={5}>5 janelas</option>
                  <option value={7}>7 janelas</option>
                </select>
              </div>
              <div style={S.formGroup}>
                <label style={S.label}>Agregacao</label>
                <select style={S.select} value={form.wf_aggregation} onChange={(e) => set_('wf_aggregation', e.target.value)}>
                  <option value="mean">Media (balanced)</option>
                  <option value="min">Minimo (conservador)</option>
                  <option value="median">Mediana (robusto)</option>
                </select>
              </div>
            </div>
            <div style={{ fontSize: 10, color: '#4a5568', marginTop: 2 }}>
              Mais janelas = validacao mais robusta mas mais lenta
            </div>
          </div>

          {/* Portfolio Method */}
          {mode === 'portfolio' && (
            <div style={{ marginTop: 12 }}>
              <div style={S.formGroup}>
                <label style={S.label}>Metodo de Otimizacao</label>
                <select style={S.select} value={form.portfolio_method} onChange={(e) => set_('portfolio_method', e.target.value)}>
                  {PORTFOLIO_METHODS.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
                </select>
              </div>
            </div>
          )}

          {!isRunning ? (
            <button style={S.btn} onClick={startEvolution} disabled={loading}>
              {loading ? 'Iniciando...' : mode === 'portfolio' ? `Evoluir Portfolio (${selectedSymbols.length} moedas)` : 'Iniciar Evolucao'}
            </button>
          ) : (
            <button style={S.btnCancel} onClick={cancelEvolution}>
              Cancelar Evolucao
            </button>
          )}

          {error && (
            <div style={{ marginTop: 12, color: '#f56565', fontSize: 12, background: 'rgba(245,101,101,0.08)', borderRadius: 8, padding: '8px 12px' }}>
              {error}
            </div>
          )}
        </div>

        {/* Results Panel */}
        <div>
          {/* Portfolio Progress */}
          {mode === 'portfolio' && portfolioStatus && (
            <div style={{ ...S.panel, marginBottom: 20 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                <div style={{ fontSize: 14, fontWeight: 700, color: '#e2e8f0' }}>
                  {portfolioStatus.status === 'done' ? 'Portfolio Concluido' :
                   portfolioStatus.status === 'error' ? 'Erro' :
                   portfolioStatus.status === 'optimizing' ? 'Otimizando pesos...' :
                   portfolioStatus.status === 'downloading' ? 'Baixando dados das moedas...' :
                   'Evoluindo moedas...'}
                </div>
                <div style={{ fontSize: 12, color: '#718096' }}>
                  {portfolioDoneCount}/{portfolioSymbols.length} moedas
                </div>
              </div>

              <div style={S.progress}>
                <div style={{ height: '100%', width: `${pctPortfolio}%`, background: portfolioStatus.status === 'error' ? '#f56565' : '#7c6af7', borderRadius: 3, transition: 'width 0.5s ease' }} />
              </div>

              {/* Per-symbol status */}
              <div style={{ marginTop: 14, display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                {portfolioSymbols.map(s => {
                  const ss = portfolioStatus.symbol_status?.[s] || 'pending';
                  const gen = portfolioStatus.symbol_generation?.[s] || 0;
                  const bf = portfolioStatus.symbol_best_fitness?.[s] || -999;
                  const color = ss === 'done' ? '#48bb78' : ss === 'running' ? '#ecc94b' : ss === 'downloading' ? '#63b3ed' : ss === 'error' ? '#f56565' : '#4a5568';
                  return (
                    <div key={s} style={{ background: '#0f1117', borderRadius: 8, padding: '8px 12px', border: `1px solid ${color}30`, minWidth: 110 }}>
                      <div style={{ fontSize: 12, fontWeight: 700, color }}>{s.replace('USDT', '')}</div>
                      <div style={{ fontSize: 10, color: '#718096', marginTop: 2 }}>
                        {ss === 'done' ? `Fitness ${bf.toFixed(3)}` :
                         ss === 'running' ? `Gen ${gen}/${portfolioStatus.total_generations}` :
                         ss === 'downloading' ? 'Baixando...' :
                         ss === 'error' ? 'Erro' : 'Aguardando'}
                      </div>
                    </div>
                  );
                })}
              </div>

              {portfolioStatus.error && (
                <div style={{ marginTop: 12, color: '#f56565', fontSize: 12, background: 'rgba(245,101,101,0.08)', borderRadius: 8, padding: '8px 12px' }}>
                  Erro: {portfolioStatus.error}
                </div>
              )}
            </div>
          )}

          {/* Portfolio Results */}
          {mode === 'portfolio' && portfolioResults?.portfolio && (
            <>
              {/* Portfolio Metrics */}
              <div style={{ ...S.panel, marginBottom: 20 }}>
                <div style={S.panelTitle}>Metricas do Portfolio</div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 12, marginBottom: 20 }}>
                  {[
                    { label: 'Sharpe Portfolio', value: portfolioResults.portfolio.portfolio_sharpe?.toFixed(3), color: '#a78bfa' },
                    { label: 'Retorno Anual', value: `${(portfolioResults.portfolio.portfolio_return * 100)?.toFixed(1)}%`, color: '#48bb78' },
                    { label: 'Volatilidade', value: `${(portfolioResults.portfolio.portfolio_volatility * 100)?.toFixed(1)}%`, color: '#ecc94b' },
                    { label: 'Diversificacao', value: `${portfolioResults.portfolio.diversification_ratio?.toFixed(2)}x`, color: '#63b3ed' },
                  ].map(({ label, value, color }) => (
                    <div key={label} style={{ background: '#0f1117', borderRadius: 8, padding: '12px 14px' }}>
                      <div style={{ fontSize: 10, color: '#718096', marginBottom: 4, fontWeight: 600, textTransform: 'uppercase' }}>{label}</div>
                      <div style={{ fontSize: 20, fontWeight: 700, color }}>{value ?? '---'}</div>
                    </div>
                  ))}
                </div>

                {/* Weights */}
                <div style={{ marginBottom: 20 }}>
                  <div style={{ fontSize: 13, fontWeight: 600, color: '#94a3b8', marginBottom: 10 }}>Pesos do Portfolio ({portfolioResults.portfolio.method})</div>
                  <PortfolioWeights weights={portfolioResults.portfolio.weights} />
                </div>

                {/* Correlation */}
                <div>
                  <div style={{ fontSize: 13, fontWeight: 600, color: '#94a3b8', marginBottom: 10 }}>Matriz de Correlacao</div>
                  <CorrelationMatrix matrix={portfolioResults.portfolio.correlation_matrix} />
                </div>
              </div>

              {/* Best genomes per symbol */}
              {portfolioResults.genomes_per_symbol && (
                <div style={S.panel}>
                  <div style={S.panelTitle}>Melhores Genomas por Moeda</div>
                  {Object.entries(portfolioResults.genomes_per_symbol).map(([symbol, genomes]) => (
                    <div key={symbol} style={{ marginBottom: 16 }}>
                      <div style={{ fontSize: 13, fontWeight: 700, color: '#a78bfa', marginBottom: 8 }}>
                        {symbol} (peso: {((portfolioResults.portfolio?.weights?.[symbol] || 0) * 100).toFixed(1)}%)
                      </div>
                      <div style={{ overflowX: 'auto' }}>
                        <table style={S.table}>
                          <thead>
                            <tr>
                              {['#', 'Fitness', 'Sharpe', 'DD', 'Trades', 'L/S', 'Win%', 'PF'].map(h => (
                                <th key={h} style={S.th}>{h}</th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {genomes.map((g, i) => (
                              <tr key={g.genome_id}>
                                <td style={S.td}>#{i + 1}</td>
                                <td style={S.td}><FitnessBadge value={g.fitness} /></td>
                                <td style={S.td}><span style={{ color: g.sharpe >= 1 ? '#48bb78' : '#ecc94b', fontWeight: 600 }}>{g.sharpe?.toFixed(3)}</span></td>
                                <td style={S.td}><span style={{ color: g.max_drawdown < 15 ? '#48bb78' : '#f56565', fontWeight: 600 }}>{g.max_drawdown?.toFixed(1)}%</span></td>
                                <td style={S.td}>{g.n_trades}</td>
                                <td style={S.td}>{g.n_longs || 0}/{g.n_shorts || 0}</td>
                                <td style={S.td}><span style={{ color: (g.win_rate || 0) >= 0.5 ? '#48bb78' : '#f56565' }}>{((g.win_rate || 0) * 100).toFixed(1)}%</span></td>
                                <td style={S.td}>{g.profit_factor?.toFixed(2)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}

          {/* Single Mode: Progress */}
          {mode === 'single' && evoStatus && (
            <div style={{ ...S.panel, marginBottom: 20 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                <div style={{ fontSize: 14, fontWeight: 700, color: '#e2e8f0' }}>
                  {evoStatus.status === 'done' ? 'Evolucao Concluida' :
                   evoStatus.status === 'error' ? 'Erro' :
                   evoStatus.status === 'cancelling' ? 'Cancelando...' :
                   'Evoluindo...'}
                </div>
                <div style={{ fontSize: 12, color: '#718096' }}>
                  Geracao {evoStatus.generation} / {evoStatus.total_generations}
                </div>
              </div>
              <div style={S.progress}>
                <div style={{ height: '100%', width: `${pctSingle}%`, background: evoStatus.status === 'error' ? '#f56565' : '#7c6af7', borderRadius: 3, transition: 'width 0.5s ease' }} />
              </div>
              <div style={{ fontSize: 11, color: '#718096', marginTop: 4, textAlign: 'right' }}>{pctSingle}%</div>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 12, marginTop: 14 }}>
                {[
                  { label: 'Melhor Fitness', value: evoStatus.best_fitness?.toFixed(4), color: '#a78bfa' },
                  { label: 'Media Fitness', value: evoStatus.avg_fitness?.toFixed(4), color: '#e2e8f0' },
                  { label: 'Top Sharpe', value: evoStatus.population?.[0]?.sharpe?.toFixed(3), color: evoStatus.population?.[0]?.sharpe >= 1 ? '#48bb78' : '#ecc94b' },
                ].map(({ label, value, color }) => (
                  <div key={label} style={{ background: '#0f1117', borderRadius: 8, padding: '10px 14px' }}>
                    <div style={{ fontSize: 10, color: '#718096', marginBottom: 4, fontWeight: 600, textTransform: 'uppercase' }}>{label}</div>
                    <div style={{ fontSize: 18, fontWeight: 700, color }}>{value ?? '---'}</div>
                  </div>
                ))}
              </div>

              {evoStatus.error && (
                <div style={{ marginTop: 12, color: '#f56565', fontSize: 12, background: 'rgba(245,101,101,0.08)', borderRadius: 8, padding: '8px 12px' }}>
                  Erro: {evoStatus.error}
                </div>
              )}
            </div>
          )}

          {/* Single Mode: Fitness Chart */}
          {mode === 'single' && fitnessHistory.length > 1 && (
            <div style={{ ...S.panel, marginBottom: 20 }}>
              <div style={S.panelTitle}>Evolucao do Fitness</div>
              <ResponsiveContainer width="100%" height={200}>
                <LineChart data={fitnessHistory} margin={{ top: 5, right: 10, left: -20, bottom: 5 }}>
                  <CartesianGrid stroke="#1e2433" strokeDasharray="4 4" vertical={false} />
                  <XAxis dataKey="generation" stroke="#4a5568" tick={{ fontSize: 10, fill: '#718096' }} />
                  <YAxis stroke="#4a5568" tick={{ fontSize: 10, fill: '#718096' }} />
                  <Tooltip contentStyle={{ background: '#1a1d27', border: '1px solid #2d3748', borderRadius: 8, fontSize: 12 }} labelFormatter={(v) => `Geracao ${v}`} />
                  <Line type="monotone" dataKey="best_fitness" stroke="#7c6af7" strokeWidth={2} dot={false} name="Melhor" />
                  <Line type="monotone" dataKey="avg_fitness" stroke="#4a5568" strokeWidth={1} strokeDasharray="4 2" dot={false} name="Media" />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* Single Mode: Results Table */}
          {mode === 'single' && evoStatus?.population?.length > 0 && (
            <div style={S.panel}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
                <div style={S.panelTitle}>Top Genomas</div>
                {evoStatus.status === 'done' && (
                  <div style={{ fontSize: 12, color: '#48bb78' }}>Clique Deploy para criar robo</div>
                )}
              </div>
              <div style={{ overflowX: 'auto' }}>
                <table style={S.table}>
                  <thead>
                    <tr>
                      {['#', 'Gen', 'Fitness', 'Sharpe', 'Brier', 'DD', 'Trades', 'L/S', 'Win%', 'PF', 'SL%', 'TP%', evoStatus.status === 'done' ? 'Deploy' : ''].map((h) => (
                        <th key={h} style={S.th}>{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {evoStatus.population.map((g, i) => (
                      <tr key={g.genome_id} style={{ background: i === 0 ? 'rgba(124,106,247,0.04)' : 'transparent' }}>
                        <td style={S.td}>
                          <span style={{ fontWeight: 700, color: i === 0 ? '#ffd700' : i === 1 ? '#c0c0c0' : i === 2 ? '#cd7f32' : '#718096' }}>
                            #{i + 1}
                          </span>
                        </td>
                        <td style={S.td}>{g.generation}</td>
                        <td style={S.td}><FitnessBadge value={g.fitness} /></td>
                        <td style={S.td}>
                          <span style={{ color: g.sharpe >= 1 ? '#48bb78' : g.sharpe >= 0 ? '#ecc94b' : '#f56565', fontWeight: 600 }}>
                            {g.sharpe?.toFixed(3)}
                          </span>
                        </td>
                        <td style={S.td}>
                          <span style={{ color: g.brier_score < 0.2 ? '#48bb78' : g.brier_score < 0.25 ? '#ecc94b' : '#f56565', fontWeight: 600 }}>
                            {g.brier_score?.toFixed(4)}
                          </span>
                        </td>
                        <td style={S.td}>
                          <span style={{ color: g.max_drawdown < 15 ? '#48bb78' : g.max_drawdown < 30 ? '#ecc94b' : '#f56565', fontWeight: 600 }}>
                            {g.max_drawdown?.toFixed(1)}%
                          </span>
                        </td>
                        <td style={S.td}>{g.n_trades}</td>
                        <td style={S.td}>{g.n_longs || 0}/{g.n_shorts || 0}</td>
                        <td style={S.td}>
                          <span style={{ color: (g.win_rate || 0) >= 0.5 ? '#48bb78' : '#f56565', fontWeight: 600 }}>
                            {((g.win_rate || 0) * 100).toFixed(1)}%
                          </span>
                        </td>
                        <td style={S.td}>
                          <span style={{ color: (g.profit_factor || 1) > 1.2 ? '#48bb78' : '#f56565', fontWeight: 600 }}>
                            {g.profit_factor?.toFixed(2)}
                          </span>
                        </td>
                        <td style={S.td}>{g.genome?.stop_loss_pct != null ? `${Number(g.genome.stop_loss_pct).toFixed(2)}%` : '---'}</td>
                        <td style={S.td}>{g.genome?.take_profit_pct != null ? `${Number(g.genome.take_profit_pct).toFixed(2)}%` : '---'}</td>
                        {evoStatus.status === 'done' && (
                          <td style={S.td}>
                            <button style={S.btnDeploy} onClick={() => setDeployTarget(g)}>
                              Deploy
                            </button>
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Placeholder */}
          {!status && !portfolioResults && (
            <div style={{ ...S.panel, textAlign: 'center', padding: '80px 40px', color: '#718096' }}>
              <div style={{ fontSize: 56, marginBottom: 20 }}>{'{ }'}</div>
              <div style={{ fontSize: 16, fontWeight: 600, color: '#94a3b8', marginBottom: 8 }}>Evolution Engine</div>
              <div style={{ fontSize: 13, lineHeight: 1.7, maxWidth: 440, margin: '0 auto' }}>
                {mode === 'portfolio' ? (
                  <>
                    Selecione moedas e configure os parametros.<br />
                    O sistema vai evoluir estrategias para cada moeda, calcular a correlacao entre elas e otimizar os pesos do portfolio para maximizar diversificacao.
                  </>
                ) : (
                  <>
                    Configure os parametros e inicie a evolucao.<br />
                    O sistema testa centenas de combinacoes de parametros econofisicos
                    (Hurst, Kalman, DFA, Levy, Tsallis, Lyapunov) com trades LONG e SHORT,
                    leverage dinamico, e walk-forward validation.
                  </>
                )}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Deploy Modal */}
      {deployTarget && (
        <DeployModal
          genome={deployTarget}
          taskId={evoTaskId}
          onClose={() => setDeployTarget(null)}
          onDeployed={(robot) => {
            setDeployTarget(null);
            alert(`Robo criado!\nNome: ${robot.name}\nID: ${robot.robot_id}\nFitness: ${robot.fitness?.toFixed(4)}`);
          }}
        />
      )}
    </div>
  );
}
