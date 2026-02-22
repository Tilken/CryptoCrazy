import React, { useState, useEffect } from 'react';
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from 'recharts';
import { getSymbols, evolutionAPI, dataCentralAPI, checkBackend } from '../services/api';
import useStore from '../store/useStore';

const TIMEFRAMES = ['5m', '15m', '30m', '1h', '2h', '4h', '1d'];
const SYMBOLS_DEFAULT = ['BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'BNBUSDT', 'XRPUSDT', 'ADAUSDT', 'DOGEUSDT', 'AVAXUSDT', 'DOTUSDT', 'LINKUSDT'];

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
  const addToast = useStore(s => s.addToast);

  const deploy = async () => {
    setLoading(true);
    try {
      const res = await evolutionAPI.deploy(taskId, genome.genome_id, { name, mode, capital: Number(capital) });
      onDeployed(res);
      onClose();
    } catch (e) {
      addToast('Erro ao deployar: ' + (e.response?.data?.detail || e.message), 'error');
    } finally { setLoading(false); }
  };

  return (
    <div style={{ position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.75)', zIndex: 1000, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div style={{ background: '#13161f', border: '1px solid #2d3748', borderRadius: 16, padding: 32, minWidth: 380 }}>
        <div style={{ fontSize: 16, fontWeight: 700, color: '#e2e8f0', marginBottom: 8 }}>Deploy Genoma como Robo</div>
        <div style={S.formGroup}>
          <label style={S.label}>Nome do Robo</label>
          <input style={S.input} value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <div style={S.formRow}>
          <div style={S.formGroup}>
            <label style={S.label}>Modo</label>
            <select style={S.select} value={mode} onChange={(e) => setMode(e.target.value)}>
              <option value="paper">Paper Trading</option>
              <option value="real">Real</option>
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

function PortfolioWeights({ weights }) {
  if (!weights) return null;
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
      {Object.entries(weights).sort((a,b)=>b[1]-a[1]).map(([s, w]) => (
        <div key={s} style={{ background: '#0f1117', padding: '8px 12px', borderRadius: 8, border: '1px solid #1e2433', minWidth: 80 }}>
          <div style={{ fontSize: 10, color: '#718096' }}>{s.replace('USDT','')}</div>
          <div style={{ fontSize: 14, fontWeight: 700, color: '#a78bfa' }}>{(w*100).toFixed(1)}%</div>
        </div>
      ))}
    </div>
  );
}

export default function Evolution() {
  const evoTaskId = useStore((s) => s.evoTaskId);
  const evoStatus = useStore((s) => s.evoStatus);
  const evoFitnessHistory = useStore((s) => s.evoFitnessHistory);
  const startEvoPolling = useStore((s) => s.startEvoPolling);
  const stopEvoPolling = useStore((s) => s.stopEvoPolling);
  const portfolioTaskId = useStore((s) => s.portfolioTaskId);
  const portfolioStatus = useStore((s) => s.portfolioStatus);
  const startPortfolioPolling = useStore((s) => s.startPortfolioPolling);
  const stopPortfolioPolling = useStore((s) => s.stopPortfolioPolling);
  const addToast = useStore((s) => s.addToast);

  const [symbols, setSymbols] = useState(SYMBOLS_DEFAULT);
  const [mode, setMode] = useState('single');
  const [selectedSymbols, setSelectedSymbols] = useState(['BTCUSDT', 'ETHUSDT', 'SOLUSDT']);
  const [form, setForm] = useState({
    symbol: 'BTCUSDT', timeframe: '1h', population_size: 20, generations: 30,
    capital: 1000, position_size: 100, days: 30, max_workers: 1,
    wf_windows: 1, wf_aggregation: 'mean'
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [deployTarget, setDeployTarget] = useState(null);
  const [activeViewMethod, setActiveViewMethod] = useState('risk_parity');

  useEffect(() => {
    getSymbols().then(s => s?.length && setSymbols(s)).catch(()=>{});
    const savedEvo = localStorage.getItem('evo_task_id');
    if (savedEvo && !evoTaskId) startEvoPolling(savedEvo);
    const savedPortfolio = localStorage.getItem('portfolio_task_id');
    if (savedPortfolio && !portfolioTaskId) startPortfolioPolling(savedPortfolio);
  }, []);

  const set_ = (k, v) => setForm(f => ({ ...f, [k]: v }));
  const toggleSymbol = s => setSelectedSymbols(p => p.includes(s) ? p.filter(x => x !== s) : [...p, s]);

  const startEvolution = async () => {
    setLoading(true); setError(null);
    try {
      if (mode === 'portfolio') {
        const payload = { ...form, symbols: selectedSymbols };
        const res = await evolutionAPI.startPortfolio(payload);
        startPortfolioPolling(res.task_id);
      } else {
        const res = await evolutionAPI.start({ ...form });
        startEvoPolling(res.task_id);
      }
    } catch (e) { 
      const msg = e.response?.data?.detail;
      setError(typeof msg === 'string' ? msg : JSON.stringify(msg) || e.message);
    }
    finally { setLoading(false); }
  };

  const isRunning = mode === 'portfolio' ? ['downloading', 'evolving', 'optimizing', 'running'].includes(portfolioStatus?.status) : evoStatus?.status === 'running';
  const status = mode === 'portfolio' ? portfolioStatus : evoStatus;

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 24 }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
            <div style={{ fontSize: 22, fontWeight: 700, color: '#e2e8f0' }}>Evolution Engine</div>
            <div style={{ display: 'flex', gap: 6 }}>
              <button style={S.modeBtn(mode === 'single')} onClick={() => setMode('single')}>Single</button>
              <button style={S.modeBtn(mode === 'portfolio')} onClick={() => setMode('portfolio')}>Portfolio</button>
            </div>
          </div>
        </div>
      </div>

      <div style={S.layout}>
        <div style={S.panel}>
          <div style={S.panelTitle}>Configuracao</div>
          {mode === 'single' ? (
            <div style={S.formGroup}>
              <label style={S.label}>Simbolo</label>
              <select style={S.select} value={form.symbol} onChange={e => set_('symbol', e.target.value)}>
                {symbols.map(s => <option key={s} value={s}>{s}</option>)}
              </select>
            </div>
          ) : (
            <div style={S.formGroup}>
              <label style={S.label}>Moedas ({selectedSymbols.length})</label>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {symbols.map(s => <span key={s} style={S.chip(selectedSymbols.includes(s))} onClick={() => toggleSymbol(s)}>{s.replace('USDT','')}</span>)}
              </div>
            </div>
          )}
          <div style={S.formRow}>
            <div style={{ flex: 1 }}>
              <label style={S.label}>Frequência</label>
              <div style={{ padding: '9px 12px', background: '#0f1117', border: '1px solid #2d3748', borderRadius: 8, color: '#a78bfa', fontSize: 13, fontWeight: 700 }}>
                🔄 MULTI-TF (15m/1h/4h)
              </div>
            </div>
            <div style={S.formGroup}><label style={S.label}>Dias</label><input style={S.input} type="number" value={form.days} onChange={e=>set_('days',Number(e.target.value))} /></div>
          </div>
          <div style={S.formRow}>
            <div style={S.formGroup}><label style={S.label}>Pop.</label><input style={S.input} type="number" value={form.population_size} onChange={e=>set_('population_size',Number(e.target.value))} /></div>
            <div style={S.formGroup}><label style={S.label}>Gen.</label><input style={S.input} type="number" value={form.generations} onChange={e=>set_('generations',Number(e.target.value))} /></div>
          </div>
          {error && <div style={{ color: '#f56565', fontSize: 11, marginBottom: 12, fontWeight: 600, background: 'rgba(245,101,101,0.1)', padding: 8, borderRadius: 6 }}>⚠️ {error}</div>}
          {!isRunning ? (
            <button style={S.btn} onClick={startEvolution} disabled={loading}>{loading ? 'Iniciando...' : 'Iniciar Evolucao'}</button>
          ) : (
            <button style={S.btnCancel} onClick={() => mode === 'portfolio' ? stopPortfolioPolling() : stopEvoPolling()}>Cancelar</button>
          )}
        </div>

        <div>
          {/* Single Mode Progress Panel */}
          {mode === 'single' && status && (status.status === 'running' || status.status === 'done') && (
            <div style={{ ...S.panel, marginBottom: 20 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 18 }}>
                <div>
                  <div style={S.panelTitle}>
                    {status.status === 'running' ? '🧬 Evoluindo...' : '✅ Evolução Concluída'}
                  </div>
                  <div style={{ fontSize: 12, color: '#718096' }}>
                    {form.symbol} · {form.timeframe} · Geração {status.generation} de {form.generations}
                  </div>
                </div>
                <div style={{ textAlign: 'right' }}>
                  <div style={{ fontSize: 18, fontWeight: 800, color: '#48bb78' }}>{status.best_fitness?.toFixed(4)}</div>
                  <div style={{ fontSize: 10, color: '#718096', textTransform: 'uppercase' }}>Melhor Fitness</div>
                </div>
              </div>

              {/* Gráfico de Fitness */}
              <div style={{ height: 200, width: '100%', marginBottom: 20 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={evoFitnessHistory}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e2433" vertical={false} />
                    <XAxis dataKey="generation" stroke="#4a5568" fontSize={10} tickLine={false} axisLine={false} />
                    <YAxis stroke="#4a5568" fontSize={10} tickLine={false} axisLine={false} domain={['auto', 'auto']} />
                    <Tooltip 
                      contentStyle={{ background: '#13161f', border: '1px solid #2d3748', borderRadius: 8 }}
                      itemStyle={{ fontSize: 12 }}
                    />
                    <Line type="monotone" dataKey="best_fitness" stroke="#7c6af7" strokeWidth={2} dot={{ r: 3, fill: '#7c6af7' }} name="Melhor" />
                    <Line type="monotone" dataKey="avg_fitness" stroke="#48bb78" strokeWidth={2} strokeDasharray="5 5" dot={false} name="Média" />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}

          {/* Portfolio Progress Panel - RESTORED */}
          {mode === 'portfolio' && status && (['downloading', 'evolving', 'optimizing', 'running'].includes(status.status)) && (
            <div style={{ ...S.panel, marginBottom: 20 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                <div style={{ fontSize: 14, fontWeight: 700, color: '#e2e8f0' }}>
                  {status.status === 'downloading' ? '🌐 Baixando Dados...' : 
                   status.status === 'running' || status.status === 'evolving' ? '🧬 Evoluindo Moedas...' : '⚖️ Otimizando...'}
                </div>
                <div style={{ fontSize: 12, color: '#718096' }}>
                  {Object.values(status.symbol_status || {}).filter(s => s === 'done').length} / {status.symbols?.length} concluídas
                </div>
              </div>
              
              <div style={S.progress}>
                <div style={{ 
                  height: '100%', 
                  width: `${(Object.values(status.symbol_status || {}).filter(s => s === 'done').length / (status.symbols?.length || 1)) * 100}%`, 
                  background: '#7c6af7', 
                  transition: 'width 0.5s ease' 
                }} />
              </div>

              <div style={{ marginTop: 16, display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                {status.symbols?.map(s => {
                  const ss = status.symbol_status?.[s] || 'pending';
                  const gen = status.symbol_generation?.[s] || 0;
                  const bf = status.symbol_best_fitness?.[s] || -999;
                  const color = ss === 'done' ? '#48bb78' : ss === 'running' ? '#ecc94b' : ss === 'downloading' ? '#63b3ed' : '#4a5568';
                  
                  return (
                    <div key={s} style={{ background: '#0f1117', borderRadius: 8, padding: '10px 14px', border: `1px solid ${color}30`, minWidth: 120 }}>
                      <div style={{ fontSize: 12, fontWeight: 700, color }}>{s.replace('USDT','')}</div>
                      <div style={{ fontSize: 10, color: '#718096', marginTop: 4 }}>
                        {ss === 'done' ? `✅ Fit: ${bf.toFixed(3)}` : 
                         ss === 'running' ? `🧬 Gen ${gen}` : 
                         ss === 'downloading' ? '⏳ Baixando' : '💤 Aguardando'}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Portfolio Results Comparison */}
          {mode === 'portfolio' && status?.status === 'done' && status.comparison && (
            <div style={{ ...S.panel, marginBottom: 20 }}>
              <div style={S.panelTitle}>⚖️ Comparativo de Metodos de Alocacao</div>
              <table style={S.table}>
                <thead>
                  <tr>
                    <th style={S.th}>Metodo</th>
                    <th style={S.th}>Sharpe</th>
                    <th style={S.th}>Retorno Anual</th>
                    <th style={S.th}>Drawdown</th>
                    <th style={S.th}>Acao</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(status.comparison).map(([m, data]) => (
                    <tr key={m} style={{ background: activeViewMethod === m ? 'rgba(124,106,247,0.05)' : 'transparent' }}>
                      <td style={S.td}><strong>{data.method_label}</strong></td>
                      <td style={{ ...S.td, color: '#48bb78', fontWeight: 700 }}>{data.sharpe.toFixed(2)}</td>
                      <td style={S.td}>{(data.portfolio_return*100).toFixed(1)}%</td>
                      <td style={{ ...S.td, color: '#f56565' }}>{data.max_drawdown.toFixed(1)}%</td>
                      <td style={S.td}>
                        <button style={{ ...S.btnDeploy, fontSize: 10 }} onClick={() => setActiveViewMethod(m)}>Ver Pesos</button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              
              <div style={{ marginTop: 20, padding: 16, background: '#0f1117', borderRadius: 10, border: '1px solid #1e2433' }}>
                <div style={{ fontSize: 12, fontWeight: 700, color: '#7c6af7', marginBottom: 12 }}>
                  Pesos para: {status.comparison[activeViewMethod]?.method_label}
                </div>
                <PortfolioWeights weights={status.comparison[activeViewMethod]?.weights} />
              </div>
            </div>
          )}

          {/* Results per Symbol */}
          {mode === 'portfolio' && status?.status === 'done' && status.best_genomes_per_symbol && (
            <div style={S.panel}>
              <div style={S.panelTitle}>🛡️ Deploy de Comites Individuais</div>
              {Object.entries(status.best_genomes_per_symbol).map(([symbol, genomes]) => (
                <div key={symbol} style={{ display: 'flex', justifyContent: 'space-between', padding: '10px 0', borderBottom: '1px solid #1e2433' }}>
                  <div style={{ fontSize: 13, fontWeight: 700 }}>{symbol} <span style={{ color: '#718096', fontWeight: 400 }}>(Top 1 Fitness: {genomes[0].fitness.toFixed(3)})</span></div>
                  <button 
                    style={{ ...S.btnDeploy, background: 'rgba(72,187,120,0.1)', color: '#48bb78', border: '1px solid #48bb78' }}
                    onClick={async () => {
                      try {
                        const tid = status.symbol_task_ids[symbol];
                        await evolutionAPI.deployEnsemble(tid, { name: `${symbol} Consensus`, mode: 'paper', capital: form.capital }, 3);
                        addToast(`Comite ${symbol} (Top 3) deployado!`, 'success');
                      } catch (e) { addToast(e.message, 'error'); }
                    }}
                  >
                    Deploy Consensus (Top 3)
                  </button>
                </div>
              ))}
            </div>
          )}

          {/* Single Mode Table */}
          {mode === 'single' && status?.status === 'done' && (
            <div style={S.panel}>
              <div style={S.panelTitle}>Top Genomas</div>
              <table style={S.table}>
                <thead><tr>{['#', 'Fitness', 'Sharpe', 'Trades', 'Deploy'].map(h=><th key={h} style={S.th}>{h}</th>)}</tr></thead>
                <tbody>
                  {status.population?.map((g,i)=>(
                    <tr key={g.genome_id}><td style={S.td}>#{i+1}</td><td style={S.td}>{g.fitness.toFixed(4)}</td><td style={S.td}>{g.sharpe.toFixed(2)}</td><td style={S.td}>{g.n_trades}</td><td style={S.td}><button style={S.btnDeploy} onClick={()=>setDeployTarget(g)}>Deploy</button></td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {deployTarget && <DeployModal genome={deployTarget} taskId={evoTaskId || status?.task_id} onClose={()=>setDeployTarget(null)} onDeployed={()=>addToast('Robo criado!', 'success')} />}
    </div>
  );
}
