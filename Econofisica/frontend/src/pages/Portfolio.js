import React, { useState, useEffect, useRef, useCallback } from 'react';
import { getSymbols, portfolioAPI, runBacktest } from '../services/api';
import EquityCurve from '../components/Charts/EquityCurve';
import useStore from '../store/useStore';

const BACKTEST_TIMEFRAMES = ['5m', '15m', '30m', '1h', '4h'];

const S = {
  container: { padding: '24px' },
  header: { marginBottom: 24 },
  title: { fontSize: 22, fontWeight: 800, color: '#e2e8f0' },
  layout: { display: 'grid', gridTemplateColumns: '350px 1fr', gap: 24, alignItems: 'start' },
  sidebar: { background: '#13161f', border: '1px solid #1e2433', borderRadius: 16, padding: '24px', position: 'sticky', top: 20 },
  panel: { background: '#13161f', border: '1px solid #1e2433', borderRadius: 16, padding: '24px', marginBottom: 24 },
  label: { display: 'block', fontSize: 11, color: '#718096', marginBottom: 6, fontWeight: 700, textTransform: 'uppercase' },
  input: { width: '100%', padding: '10px 12px', borderRadius: 8, background: '#0f1117', border: '1px solid #2d3748', color: '#e2e8f0', fontSize: 13, outline: 'none', marginBottom: 16, boxSizing: 'border-box' },
  select: { width: '100%', padding: '10px 12px', borderRadius: 8, background: '#0f1117', border: '1px solid #2d3748', color: '#e2e8f0', fontSize: 13, cursor: 'pointer', marginBottom: 16 },
  btn: { width: '100%', padding: '14px', borderRadius: 10, fontSize: 14, fontWeight: 800, cursor: 'pointer', border: 'none', background: '#7c6af7', color: '#fff' },
  btnSm: { padding: '6px 14px', borderRadius: 7, fontSize: 12, fontWeight: 700, cursor: 'pointer', border: 'none', background: '#7c6af7', color: '#fff' },
  btnDanger: { padding: '6px 12px', borderRadius: 7, fontSize: 11, fontWeight: 700, cursor: 'pointer', border: '1px solid #f5656540', background: 'rgba(245,101,101,0.08)', color: '#f56565' },
  btnGhost: { padding: '5px 10px', borderRadius: 6, fontSize: 11, fontWeight: 600, cursor: 'pointer', border: '1px solid #2d3748', background: 'transparent', color: '#718096' },
  gridStats: { display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 16, marginBottom: 24 },
  statCard: { background: '#13161f', border: '1px solid #1e2433', borderRadius: 12, padding: '16px' },
  statLabel: { fontSize: 10, color: '#718096', fontWeight: 700, textTransform: 'uppercase' },
  statValue: { fontSize: 20, fontWeight: 800, color: '#e2e8f0', marginTop: 4 },
  chipContainer: { display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 16 },
  chip: (selected) => ({
    padding: '6px 12px', borderRadius: 20, fontSize: 11, fontWeight: 700, cursor: 'pointer',
    border: selected ? '1px solid #7c6af7' : '1px solid #2d3748',
    background: selected ? 'rgba(124,106,247,0.15)' : 'transparent',
    color: selected ? '#a78bfa' : '#718096',
  }),
  tfChip: (selected) => ({
    padding: '4px 10px', borderRadius: 6, fontSize: 11, fontWeight: 600, cursor: 'pointer',
    border: selected ? '1px solid #63b3ed' : '1px solid #2d3748',
    background: selected ? 'rgba(99,179,237,0.12)' : 'transparent',
    color: selected ? '#63b3ed' : '#4a5568',
  }),
  table: { width: '100%', borderCollapse: 'collapse' },
  th: { textAlign: 'left', fontSize: 10, fontWeight: 600, color: '#718096', padding: '8px 12px', borderBottom: '1px solid #1e2433', textTransform: 'uppercase' },
  td: { padding: '10px 12px', fontSize: 12, color: '#cbd5e0', borderBottom: '1px solid #1a1d27' },
  tab: (active) => ({
    padding: '10px 24px', borderRadius: '8px 8px 0 0', fontSize: 13, fontWeight: 700, cursor: 'pointer',
    border: 'none', borderBottom: active ? '2px solid #7c6af7' : '2px solid transparent',
    background: active ? 'rgba(124,106,247,0.08)' : 'transparent',
    color: active ? '#a78bfa' : '#718096',
  }),
};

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

function SavedPortfolioCard({ portfolio, onDelete, onRefresh, addToast }) {
  const [expanded, setExpanded] = useState(false);
  const [renaming, setRenaming] = useState(false);
  const [newName, setNewName] = useState(portfolio.name);
  const [btLoading, setBtLoading] = useState(false);
  const [btDays, setBtDays] = useState(90);
  const [btCapital, setBtCapital] = useState(10000);
  const [btTimeframes, setBtTimeframes] = useState(['15m', '1h']);
  const [btResults, setBtResults] = useState(null); // {tf: result}
  const [btActiveTab, setBtActiveTab] = useState(null);

  const methodLabels = {
    equal: 'Equal Weights', risk_parity: 'Risk Parity',
    min_variance: 'Min Variance', inverse_variance: 'Inverse Variance',
    te_weighted: 'TE-Weighted',
  };

  const toggleTf = tf => setBtTimeframes(p => p.includes(tf) ? p.filter(x => x !== tf) : [...p, tf]);

  const handleRename = async () => {
    if (!newName.trim()) return;
    try {
      await portfolioAPI.rename(portfolio.id, newName.trim());
      addToast('Portfolio renomeado.', 'success');
      setRenaming(false);
      onRefresh();
    } catch (e) {
      addToast('Erro ao renomear: ' + (e.response?.data?.detail || e.message), 'error');
    }
  };

  const handleBacktest = async () => {
    if (btTimeframes.length === 0) return addToast('Selecione pelo menos 1 timeframe.', 'error');
    setBtLoading(true);
    setBtResults(null);
    const results = {};
    const firstSym = portfolio.symbols?.[0] || 'BTCUSDT';

    // Run all timeframes in parallel
    const promises = btTimeframes.map(async (tf) => {
      try {
        const res = await runBacktest({
          symbol: firstSym,
          timeframe: tf,
          days: btDays,
          capital: btCapital,
          portfolio_id: portfolio.id,
        });
        results[tf] = res;
      } catch (e) {
        results[tf] = { error: e.response?.data?.detail || e.message };
      }
    });
    await Promise.all(promises);
    setBtResults(results);
    setBtActiveTab(btTimeframes[0]);
    setBtLoading(false);
  };

  return (
    <div style={{ background: '#13161f', border: '1px solid #1e2433', borderRadius: 12, marginBottom: 12, overflow: 'hidden' }}>
      {/* Header */}
      <div
        style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '14px 18px', cursor: 'pointer' }}
        onClick={() => setExpanded(e => !e)}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
          {renaming ? (
            <div style={{ display: 'flex', gap: 6 }} onClick={e => e.stopPropagation()}>
              <input
                style={{ padding: '4px 8px', borderRadius: 6, background: '#0f1117', border: '1px solid #7c6af7', color: '#e2e8f0', fontSize: 13, fontWeight: 700, width: 200 }}
                value={newName}
                onChange={e => setNewName(e.target.value)}
                onKeyDown={e => e.key === 'Enter' && handleRename()}
                autoFocus
              />
              <button style={{ ...S.btnSm, fontSize: 10, padding: '4px 10px' }} onClick={handleRename}>OK</button>
              <button style={S.btnGhost} onClick={() => { setRenaming(false); setNewName(portfolio.name); }}>X</button>
            </div>
          ) : (
            <div style={{ fontSize: 14, fontWeight: 700, color: '#e2e8f0' }}>{portfolio.name}</div>
          )}
          <span style={{ fontSize: 10, color: '#718096', background: '#0f1117', padding: '3px 8px', borderRadius: 6, fontWeight: 600 }}>
            {methodLabels[portfolio.method] || portfolio.method}
          </span>
          <div style={{ display: 'flex', gap: 4 }}>
            {portfolio.symbols?.map(s => (
              <span key={s} style={{ fontSize: 10, color: '#a78bfa', background: 'rgba(124,106,247,0.1)', padding: '2px 6px', borderRadius: 4, fontWeight: 600 }}>
                {s.replace('USDT','')}
              </span>
            ))}
          </div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <span style={{ fontSize: 11, color: '#4a5568' }}>{portfolio.n_genomes} genomas</span>
          <span style={{ fontSize: 11, color: '#4a5568' }}>
            {portfolio.created_at ? new Date(portfolio.created_at).toLocaleDateString('pt-BR') : ''}
          </span>
          <span style={{ fontSize: 12, color: '#718096', transition: 'transform 0.2s', transform: expanded ? 'rotate(180deg)' : 'rotate(0deg)' }}>&#9660;</span>
        </div>
      </div>

      {/* Expanded */}
      {expanded && (
        <div style={{ padding: '0 18px 16px', borderTop: '1px solid #1a1d27' }}>
          {/* Genomes table */}
          {portfolio.genomes?.length > 0 ? (
            <table style={{ ...S.table, marginTop: 12 }}>
              <thead>
                <tr>
                  <th style={S.th}>Simbolo</th>
                  <th style={S.th}>Fitness</th>
                  <th style={S.th}>Sharpe</th>
                  <th style={S.th}>Trades</th>
                  <th style={S.th}>Max DD</th>
                  <th style={S.th}>PF</th>
                  <th style={S.th}>Peso</th>
                  <th style={S.th}>ID</th>
                </tr>
              </thead>
              <tbody>
                {portfolio.genomes.map(g => (
                  <tr key={g.genome_id}>
                    <td style={{ ...S.td, fontWeight: 700, color: '#a78bfa' }}>{g.symbol?.replace('USDT','')}</td>
                    <td style={{ ...S.td, fontWeight: 700, color: '#48bb78' }}>{g.fitness?.toFixed(4)}</td>
                    <td style={{ ...S.td, color: (g.sharpe ?? 0) > 0 ? '#48bb78' : '#f56565' }}>{g.sharpe?.toFixed(2)}</td>
                    <td style={S.td}>{g.n_trades}</td>
                    <td style={{ ...S.td, color: '#f56565' }}>{g.max_drawdown?.toFixed(2)}%</td>
                    <td style={S.td}>{g.profit_factor?.toFixed(2)}</td>
                    <td style={{ ...S.td, color: '#7c6af7', fontWeight: 700 }}>{(g.weight * 100).toFixed(1)}%</td>
                    <td style={{ ...S.td, fontSize: 10, color: '#4a5568', fontFamily: 'monospace' }}>{g.genome_id?.slice(0, 8)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div style={{ padding: 12, fontSize: 12, color: '#4a5568' }}>Genomas nao encontrados no banco.</div>
          )}

          {/* Multi-TF Backtest Section */}
          <div style={{ marginTop: 16, padding: 16, background: '#0f1117', borderRadius: 10, border: '1px solid #1e2433' }}>
            <div style={{ fontSize: 12, fontWeight: 700, color: '#e2e8f0', marginBottom: 10 }}>Backtest Multi-Timeframe</div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap', marginBottom: 10 }}>
              <div style={{ display: 'flex', gap: 4 }}>
                {BACKTEST_TIMEFRAMES.map(tf => (
                  <span key={tf} style={S.tfChip(btTimeframes.includes(tf))} onClick={() => toggleTf(tf)}>{tf}</span>
                ))}
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <span style={{ fontSize: 10, color: '#718096' }}>Dias:</span>
                <input
                  style={{ width: 60, padding: '4px 8px', borderRadius: 6, background: '#13161f', border: '1px solid #2d3748', color: '#e2e8f0', fontSize: 12 }}
                  type="number" value={btDays} onChange={e => setBtDays(Number(e.target.value))}
                />
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <span style={{ fontSize: 10, color: '#718096' }}>Capital:</span>
                <input
                  style={{ width: 80, padding: '4px 8px', borderRadius: 6, background: '#13161f', border: '1px solid #2d3748', color: '#e2e8f0', fontSize: 12 }}
                  type="number" value={btCapital} onChange={e => setBtCapital(Number(e.target.value))}
                />
              </div>
              <button style={{ ...S.btnSm, fontSize: 11, padding: '5px 16px' }} onClick={handleBacktest} disabled={btLoading}>
                {btLoading ? 'Rodando...' : 'Rodar Backtest'}
              </button>
            </div>

            {/* Results comparison table */}
            {btResults && (
              <>
                <table style={{ ...S.table, marginTop: 8 }}>
                  <thead>
                    <tr>
                      <th style={S.th}>Timeframe</th>
                      <th style={S.th}>Sharpe</th>
                      <th style={S.th}>Retorno</th>
                      <th style={S.th}>Win Rate</th>
                      <th style={S.th}>Max DD</th>
                      <th style={S.th}>Trades</th>
                      <th style={S.th}>Alpha</th>
                      <th style={S.th}>Detalhes</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(btResults).map(([tf, res]) => (
                      <tr key={tf} style={{ background: btActiveTab === tf ? 'rgba(99,179,237,0.05)' : 'transparent' }}>
                        {res.error ? (
                          <>
                            <td style={{ ...S.td, fontWeight: 700 }}>{tf}</td>
                            <td colSpan={6} style={{ ...S.td, color: '#f56565' }}>Erro: {res.error}</td>
                            <td style={S.td}>-</td>
                          </>
                        ) : (
                          <>
                            <td style={{ ...S.td, fontWeight: 700 }}>{tf}</td>
                            <td style={{ ...S.td, color: (res.sharpe_ratio ?? 0) > 0 ? '#48bb78' : '#f56565', fontWeight: 700 }}>{res.sharpe_ratio?.toFixed(3)}</td>
                            <td style={{ ...S.td, color: (res.total_pnl_pct ?? 0) > 0 ? '#48bb78' : '#f56565' }}>{res.total_pnl_pct?.toFixed(2)}%</td>
                            <td style={S.td}>{res.win_rate?.toFixed(1)}%</td>
                            <td style={{ ...S.td, color: '#f56565' }}>{res.max_drawdown_pct?.toFixed(2)}%</td>
                            <td style={S.td}>{res.total_trades}</td>
                            <td style={{ ...S.td, color: (res.benchmark?.alpha ?? 0) > 0 ? '#48bb78' : '#f56565', fontWeight: 700 }}>{res.benchmark?.alpha?.toFixed(2)}%</td>
                            <td style={S.td}>
                              <button style={{ ...S.btnGhost, color: btActiveTab === tf ? '#63b3ed' : '#718096', borderColor: btActiveTab === tf ? '#63b3ed' : '#2d3748' }} onClick={() => setBtActiveTab(tf)}>
                                Ver
                              </button>
                            </td>
                          </>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>

                {/* Equity curve for selected TF */}
                {btActiveTab && btResults[btActiveTab] && !btResults[btActiveTab].error && (
                  <div style={{ marginTop: 16 }}>
                    <div style={{ fontSize: 11, fontWeight: 700, color: '#63b3ed', marginBottom: 8 }}>
                      Equity Curve — {btActiveTab} ({btResults[btActiveTab].total_trades} trades, {btResults[btActiveTab].candles_used} candles)
                    </div>
                    <EquityCurve data={btResults[btActiveTab].equity_curve} height={250} initialCapital={btCapital} />
                  </div>
                )}
              </>
            )}
          </div>

          {/* Action buttons */}
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 12 }}>
            <button style={S.btnGhost} onClick={(e) => { e.stopPropagation(); setRenaming(true); }}>
              Renomear
            </button>
            <button style={S.btnDanger} onClick={async () => { await onDelete(portfolio.id); onRefresh(); }}>
              Excluir
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

const PHASE_LABELS = {
  downloading: 'Baixando dados...',
  wf_matrix: 'Walk-Forward Matrix (WFM)',
  mc_execution: 'Monte Carlo Execution (MC)',
  spp: 'System Parameter Permutation (SPP)',
  done: 'Concluido',
  waiting: 'Aguardando...',
};

const STAGE_COLORS = { true: '#48bb78', false: '#f56565' };

function ValidationPanel({ portfolios, addToast }) {
  const [selectedPortfolioId, setSelectedPortfolioId] = useState('');
  const [days, setDays] = useState(90);
  const [capital, setCapital] = useState(1000);
  const [loading, setLoading] = useState(false);
  const [taskId, setTaskId] = useState(null);
  const [status, setStatus] = useState(null);
  const pollRef = useRef(null);

  const stopPolling = useCallback(() => {
    if (pollRef.current) {
      clearInterval(pollRef.current);
      pollRef.current = null;
    }
  }, []);

  useEffect(() => () => stopPolling(), [stopPolling]);

  const handleStart = async () => {
    if (!selectedPortfolioId) return addToast('Selecione um portfolio.', 'error');
    setLoading(true);
    setStatus(null);
    setTaskId(null);
    try {
      const res = await portfolioAPI.startValidation(selectedPortfolioId, { days, capital, position_size: 100 });
      setTaskId(res.task_id);
      addToast(`Validacao iniciada (${res.n_genomes} genomas, ${res.symbols.length} simbolos).`, 'success');

      // Start polling
      pollRef.current = setInterval(async () => {
        try {
          const s = await portfolioAPI.getValidationStatus(res.task_id);
          setStatus(s);
          if (s.status === 'done' || s.status === 'error') {
            stopPolling();
            setLoading(false);
            if (s.status === 'done') {
              addToast(`Validacao concluida: ${s.candidates_remaining}/${s.candidates_initial} aprovados.`, 'success');
            } else {
              addToast('Validacao terminou com erro.', 'error');
            }
          }
        } catch {
          // ignore transient errors
        }
      }, 3000);
    } catch (e) {
      addToast('Erro ao iniciar validacao: ' + (e.response?.data?.detail || e.message), 'error');
      setLoading(false);
    }
  };

  const selectedPortfolio = portfolios.find(p => p.id === selectedPortfolioId);

  return (
    <div>
      {/* Config */}
      <div style={S.panel}>
        <div style={{ fontSize: 15, fontWeight: 700, color: '#e2e8f0', marginBottom: 16 }}>Pipeline de Validacao (WFM + MC + SPP)</div>
        <p style={{ fontSize: 12, color: '#718096', marginBottom: 16 }}>
          Testa robustez dos genomas do portfolio: Walk-Forward Matrix (5x5 grade), Monte Carlo Execution (100 sims), System Parameter Permutation (±10% em 41 params). Genomas sao eliminados progressivamente.
        </p>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 120px 120px auto', gap: 12, alignItems: 'end' }}>
          <div>
            <label style={S.label}>Portfolio</label>
            <select style={S.select} value={selectedPortfolioId} onChange={e => setSelectedPortfolioId(e.target.value)}>
              <option value="">Selecione um portfolio...</option>
              {portfolios.map(p => (
                <option key={p.id} value={p.id}>{p.name} ({p.n_genomes} genomas)</option>
              ))}
            </select>
          </div>
          <div>
            <label style={S.label}>Dias</label>
            <input style={S.input} type="number" value={days} onChange={e => setDays(Number(e.target.value))} />
          </div>
          <div>
            <label style={S.label}>Capital</label>
            <input style={S.input} type="number" value={capital} onChange={e => setCapital(Number(e.target.value))} />
          </div>
          <button style={{ ...S.btn, width: 180, marginBottom: 16 }} onClick={handleStart} disabled={loading || !selectedPortfolioId}>
            {loading ? 'VALIDANDO...' : 'INICIAR VALIDACAO'}
          </button>
        </div>

        {/* Selected portfolio preview */}
        {selectedPortfolio && (
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 4 }}>
            {selectedPortfolio.symbols?.map(s => (
              <span key={s} style={{ fontSize: 10, color: '#a78bfa', background: 'rgba(124,106,247,0.1)', padding: '3px 8px', borderRadius: 4, fontWeight: 600 }}>{s.replace('USDT','')}</span>
            ))}
            <span style={{ fontSize: 10, color: '#718096' }}>| {selectedPortfolio.method} | {selectedPortfolio.n_genomes} genomas</span>
          </div>
        )}
      </div>

      {/* Progress */}
      {status && status.status === 'running' && (
        <div style={{ ...S.panel, borderColor: '#7c6af730' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
            <div style={{ fontSize: 14, fontWeight: 700, color: '#a78bfa' }}>
              Fase: {PHASE_LABELS[status.phase] || status.phase}
            </div>
            <div style={{ fontSize: 12, color: '#718096' }}>
              {status.candidates_remaining}/{status.candidates_initial} candidatos restantes
            </div>
          </div>
          {/* Progress bar */}
          <div style={{ height: 6, background: '#1e2433', borderRadius: 3, overflow: 'hidden' }}>
            <div style={{
              height: '100%', borderRadius: 3,
              background: 'linear-gradient(90deg, #7c6af7, #a78bfa)',
              width: `${status.phase === 'wf_matrix' ? 33 : status.phase === 'mc_execution' ? 66 : status.phase === 'spp' ? 90 : 10}%`,
              transition: 'width 0.5s',
            }} />
          </div>
          <div style={{ display: 'flex', gap: 24, marginTop: 12 }}>
            {['wf_matrix', 'mc_execution', 'spp'].map(phase => {
              const phaseOrder = { wf_matrix: 1, mc_execution: 2, spp: 3 };
              const currentOrder = phaseOrder[status.phase] || 0;
              const thisOrder = phaseOrder[phase];
              const isDone = status.status === 'done' || currentOrder > thisOrder;
              const isCurrent = currentOrder === thisOrder;
              return (
                <div key={phase} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <span style={{
                    width: 8, height: 8, borderRadius: '50%',
                    background: isDone ? '#48bb78' : isCurrent ? '#a78bfa' : '#2d3748',
                  }} />
                  <span style={{ fontSize: 11, color: isDone ? '#48bb78' : isCurrent ? '#a78bfa' : '#4a5568', fontWeight: isCurrent ? 700 : 400 }}>
                    {phase === 'wf_matrix' ? 'WFM' : phase === 'mc_execution' ? 'MC' : 'SPP'}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Results */}
      {status && (status.status === 'done' || status.status === 'error') && (
        <div style={S.panel}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
            <div style={{ fontSize: 15, fontWeight: 700, color: '#e2e8f0' }}>
              Resultado da Validacao
            </div>
            <div style={{
              fontSize: 12, fontWeight: 700, padding: '4px 12px', borderRadius: 6,
              background: status.candidates_remaining > 0 ? 'rgba(72,187,120,0.1)' : 'rgba(245,101,101,0.1)',
              color: status.candidates_remaining > 0 ? '#48bb78' : '#f56565',
            }}>
              {status.candidates_remaining}/{status.candidates_initial} aprovados
            </div>
          </div>

          {status.status === 'error' && (
            <div style={{ padding: 12, background: 'rgba(245,101,101,0.08)', border: '1px solid #f5656540', borderRadius: 8, color: '#f56565', fontSize: 12, marginBottom: 16 }}>
              Erro no pipeline. Verifique se os dados estao disponiveis para os simbolos.
            </div>
          )}

          {status.results?.length > 0 && (
            <table style={S.table}>
              <thead>
                <tr>
                  <th style={S.th}>Simbolo</th>
                  <th style={S.th}>Genome</th>
                  <th style={S.th}>WFM</th>
                  <th style={S.th}>Stability</th>
                  <th style={S.th}>MC</th>
                  <th style={S.th}>MC p5</th>
                  <th style={S.th}>SPP</th>
                  <th style={S.th}>Robustness</th>
                  <th style={S.th}>Resultado</th>
                </tr>
              </thead>
              <tbody>
                {status.results.map(r => (
                  <tr key={r.genome_id} style={{ background: r.overall_passes ? 'rgba(72,187,120,0.03)' : 'transparent' }}>
                    <td style={{ ...S.td, fontWeight: 700, color: '#a78bfa' }}>{r.symbol?.replace('USDT','')}</td>
                    <td style={{ ...S.td, fontSize: 10, fontFamily: 'monospace', color: '#718096' }}>{r.genome_id?.slice(0, 8)}</td>
                    {/* WFM */}
                    <td style={{ ...S.td, fontWeight: 700, color: STAGE_COLORS[!!r.wf_matrix?.passes] }}>
                      {r.wf_matrix ? (r.wf_matrix.passes ? 'PASS' : 'FAIL') : '-'}
                    </td>
                    <td style={S.td}>{r.wf_matrix?.stability_ratio?.toFixed(2) ?? '-'}</td>
                    {/* MC */}
                    <td style={{ ...S.td, fontWeight: 700, color: STAGE_COLORS[!!r.mc_execution?.passes] }}>
                      {r.mc_execution ? (r.mc_execution.passes ? 'PASS' : 'FAIL') : '-'}
                    </td>
                    <td style={S.td}>{r.mc_execution?.p5_sortino?.toFixed(3) ?? '-'}</td>
                    {/* SPP */}
                    <td style={{ ...S.td, fontWeight: 700, color: STAGE_COLORS[!!r.spp?.passes] }}>
                      {r.spp ? (r.spp.passes ? 'PASS' : 'FAIL') : '-'}
                    </td>
                    <td style={S.td}>{r.spp?.robustness_score ? `${(r.spp.robustness_score * 100).toFixed(0)}%` : '-'}</td>
                    {/* Overall */}
                    <td style={S.td}>
                      <span style={{
                        fontSize: 11, fontWeight: 700, padding: '3px 10px', borderRadius: 5,
                        background: r.overall_passes ? 'rgba(72,187,120,0.15)' : 'rgba(245,101,101,0.1)',
                        color: r.overall_passes ? '#48bb78' : '#f56565',
                      }}>
                        {r.stages_passed}/3 {r.overall_passes ? 'APROVADO' : 'REPROVADO'}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {/* Legend */}
          <div style={{ marginTop: 16, padding: 12, background: '#0f1117', borderRadius: 8, fontSize: 11, color: '#4a5568', lineHeight: 1.7 }}>
            <strong style={{ color: '#718096' }}>Criterios:</strong> WFM: stability_ratio &gt; 1.5 e mean_sortino &gt; 0 | MC: p5_sortino &gt; 0 (95% confidence) | SPP: robustness_score &ge; 60%
          </div>
        </div>
      )}

      {/* Empty state */}
      {!status && (
        <div style={{ ...S.panel, height: 250, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', color: '#4a5568' }}>
          <div style={{ fontSize: 48, marginBottom: 16 }}>&#9878;</div>
          <div style={{ fontSize: 16, fontWeight: 700, color: '#718096' }}>Validacao de Robustez</div>
          <p style={{ fontSize: 12, color: '#4a5568', textAlign: 'center', maxWidth: 400, marginTop: 8 }}>
            Selecione um portfolio salvo e rode o pipeline WFM + MC + SPP para verificar se os genomas sao robustos ou overfitted.
          </p>
        </div>
      )}
    </div>
  );
}

function CorrelationHeatmap({ portfolioId }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const load = async () => {
    if (!portfolioId) return;
    setLoading(true);
    setError(null);
    try {
      const result = await portfolioAPI.getCorrelationMatrix(portfolioId);
      setData(result);
    } catch (e) {
      setError(e.response?.data?.detail || e.message);
    } finally {
      setLoading(false);
    }
  };

  // Reset when portfolio changes
  useEffect(() => {
    setData(null);
    setError(null);
  }, [portfolioId]);

  if (!portfolioId) return <div style={{color:'#718096',padding:20}}>Selecione um portfolio para ver correlacoes</div>;
  if (!data && !loading) return (
    <div style={{...S.panel, display:'flex', flexDirection:'column', alignItems:'center', justifyContent:'center', minHeight:200}}>
      <div style={{fontSize:16,fontWeight:700,color:'#718096',marginBottom:12}}>Matriz de Correlacao</div>
      <p style={{fontSize:12,color:'#4a5568',textAlign:'center',maxWidth:400,marginBottom:16}}>
        Calcula a correlacao de Pearson entre as curvas de retorno dos genomas do portfolio. Valores altos (&gt;0.8) indicam concentracao excessiva.
      </p>
      <button onClick={load} style={{padding:'10px 20px',borderRadius:8,background:'#7c6af7',color:'#fff',border:'none',cursor:'pointer',fontWeight:600}}>
        Calcular Correlacao
      </button>
    </div>
  );
  if (loading) return <div style={{color:'#94a3b8',padding:20}}>Calculando correlacoes...</div>;
  if (error) return <div style={{color:'#f56565',padding:20}}>Erro: {error}</div>;

  const { genome_ids, correlation_matrix, avg_correlation, max_correlation, min_correlation, diversification_warning } = data;

  const getColor = (val) => {
    const abs = Math.abs(val);
    if (abs >= 0.8) return 'rgba(245,101,101,0.6)';
    if (abs >= 0.5) return 'rgba(236,201,75,0.4)';
    if (abs >= 0.3) return 'rgba(72,187,120,0.3)';
    return 'rgba(72,187,120,0.15)';
  };

  return (
    <div style={S.panel}>
      <div style={{fontSize:15,fontWeight:700,color:'#e2e8f0',marginBottom:16}}>Matriz de Correlacao</div>

      {diversification_warning && (
        <div style={{background:'rgba(245,101,101,0.1)',border:'1px solid rgba(245,101,101,0.3)',borderRadius:8,padding:'10px 14px',marginBottom:16,color:'#f56565',fontSize:13}}>
          Aviso: Correlacao alta detectada (&gt; 0.8). Portfolio pode ter concentracao excessiva.
        </div>
      )}

      <div style={{display:'flex',gap:16,marginBottom:16,fontSize:12,color:'#94a3b8'}}>
        <span>Correlacao Media: <b style={{color:'#e2e8f0'}}>{avg_correlation}</b></span>
        <span>Max: <b style={{color: max_correlation > 0.8 ? '#f56565' : '#e2e8f0'}}>{max_correlation}</b></span>
        <span>Min: <b style={{color:'#e2e8f0'}}>{min_correlation}</b></span>
      </div>

      <div style={{overflowX:'auto'}}>
        <table style={{borderCollapse:'collapse',fontSize:11,width:'100%'}}>
          <thead>
            <tr>
              <th style={{padding:'6px 8px',color:'#718096',textAlign:'left'}}></th>
              {genome_ids.map(gid => (
                <th key={gid} style={{padding:'6px 8px',color:'#94a3b8',fontWeight:600,maxWidth:80,overflow:'hidden',textOverflow:'ellipsis'}}>
                  {gid.slice(0, 8)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {genome_ids.map(gi => (
              <tr key={gi}>
                <td style={{padding:'6px 8px',color:'#94a3b8',fontWeight:600}}>{gi.slice(0, 8)}</td>
                {genome_ids.map(gj => {
                  const val = correlation_matrix[gi]?.[gj] ?? 0;
                  return (
                    <td key={gj} style={{
                      padding:'6px 8px',textAlign:'center',
                      background: gi === gj ? 'rgba(113,128,150,0.1)' : getColor(val),
                      color: '#e2e8f0',fontWeight: Math.abs(val) > 0.7 ? 700 : 400,
                      borderRadius: 4,
                    }}>
                      {gi === gj ? '1.00' : val.toFixed(2)}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div style={{marginTop:12,textAlign:'right'}}>
        <button onClick={load} style={{...S.btnGhost,fontSize:11}}>Recalcular</button>
      </div>
    </div>
  );
}

export default function Portfolio() {
  const [symbols, setSymbols] = useState([]);
  const [selectedSymbols, setSelectedSymbols] = useState(['BTCUSDT']);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [comparison, setComparison] = useState(null);
  const [selectedGenomes, setSelectedGenomes] = useState([]);
  const [activeViewMethod, setActiveViewMethod] = useState('risk_parity');
  const [bestMethod, setBestMethod] = useState(null);
  const [result, setResult] = useState(null);
  const [savedPortfolios, setSavedPortfolios] = useState([]);
  const [activeTab, setActiveTab] = useState('saved');
  const [corrPortfolioId, setCorrPortfolioId] = useState('');
  const setArchitecting = useStore(s => s.setArchitecting);
  const addToast = useStore(s => s.addToast);
  const [config, setConfig] = useState({
    n_agents: 5,
    days: 30,
    name: 'Comite Multi-Ativo'
  });

  const loadSavedPortfolios = () => {
    portfolioAPI.listDetailed().then(setSavedPortfolios).catch(() => setSavedPortfolios([]));
  };

  useEffect(() => {
    getSymbols().then(setSymbols);
    loadSavedPortfolios();
  }, []);

  const toggleSymbol = s => setSelectedSymbols(p => p.includes(s) ? p.filter(x => x !== s) : [...p, s]);

  const handleCompare = async () => {
    if (selectedSymbols.length < 2) return addToast("Selecione pelo menos 2 ativos para comparar.", 'error');
    setLoading(true);
    setComparison(null);
    setSelectedGenomes([]);
    setResult(null);
    try {
      const res = await portfolioAPI.autoArchitectCompare({
        name: config.name,
        symbols: selectedSymbols,
        n_agents: config.n_agents,
      });
      setComparison(res.comparison);
      setBestMethod(res.best_method);
      setActiveViewMethod(res.best_method || 'risk_parity');
      setSelectedGenomes(res.selected_genomes || []);
      setActiveTab('create');
    } catch (e) {
      addToast("Erro ao comparar: " + (e.response?.data?.detail || e.message), 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleSave = async (method) => {
    setSaving(true);
    setArchitecting(true);
    try {
      const portfolio = await portfolioAPI.autoArchitect({
        name: config.name,
        symbols: selectedSymbols,
        n_agents: config.n_agents,
        method: method,
      });

      try {
        const backtest = await runBacktest({
          symbol: selectedSymbols[0],
          timeframe: '15m',
          days: config.days,
          capital: 10000,
          portfolio_id: portfolio.id
        });
        setResult({ ...backtest, portfolio_info: portfolio });
        addToast(`Comite "${config.name}" salvo com metodo ${method}!`, 'success');
      } catch (btErr) {
        console.warn("Backtest de validacao falhou, mas portfolio foi salvo.", btErr);
        addToast(`Comite "${config.name}" criado e salvo, mas simulacao falhou.`, 'warning');
        setResult({ portfolio_info: portfolio, partial: true });
      }
      loadSavedPortfolios();
    } catch (e) {
      addToast("Erro ao salvar: " + (e.response?.data?.detail || e.message), 'error');
    } finally {
      setSaving(false);
      setArchitecting(false);
    }
  };

  const handleDeletePortfolio = async (id) => {
    try {
      await portfolioAPI.delete(id);
      addToast("Portfolio excluido.", 'success');
    } catch (e) {
      addToast("Erro ao excluir: " + e.message, 'error');
    }
  };

  return (
    <div style={S.container}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 }}>
        <div>
          <h1 style={{ fontSize: 22, fontWeight: 800, color: '#e2e8f0', margin: 0 }}>Arquiteto de Portfolio</h1>
          <p style={{ color: '#718096', fontSize: 13, margin: '4px 0 0' }}>Gerencie e crie comites multi-ativo otimizados.</p>
        </div>
        <div style={{ display: 'flex', gap: 4 }}>
          <button style={S.tab(activeTab === 'saved')} onClick={() => setActiveTab('saved')}>
            Portfolios Salvos ({savedPortfolios.length})
          </button>
          <button style={S.tab(activeTab === 'create')} onClick={() => setActiveTab('create')}>
            Criar Novo
          </button>
          <button style={S.tab(activeTab === 'validate')} onClick={() => setActiveTab('validate')}>
            Validacao
          </button>
          <button style={S.tab(activeTab === 'correlation')} onClick={() => setActiveTab('correlation')}>
            Correlacao
          </button>
        </div>
      </div>

      {/* ─── TAB: Saved Portfolios ─── */}
      {activeTab === 'saved' && (
        <div>
          {savedPortfolios.length === 0 ? (
            <div style={{ ...S.panel, height: 300, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', color: '#4a5568' }}>
              <div style={{ fontSize: 48, marginBottom: 16 }}>&#128203;</div>
              <div style={{ fontSize: 16, fontWeight: 700, color: '#718096' }}>Nenhum portfolio salvo</div>
              <p style={{ fontSize: 12, color: '#4a5568', marginTop: 8 }}>Crie um novo portfolio na aba "Criar Novo".</p>
              <button style={{ ...S.btnSm, marginTop: 16, padding: '10px 24px' }} onClick={() => setActiveTab('create')}>
                Criar Portfolio
              </button>
            </div>
          ) : (
            savedPortfolios.map(p => (
              <SavedPortfolioCard key={p.id} portfolio={p} onDelete={handleDeletePortfolio} onRefresh={loadSavedPortfolios} addToast={addToast} />
            ))
          )}
        </div>
      )}

      {/* ─── TAB: Validation ─── */}
      {activeTab === 'validate' && (
        <ValidationPanel portfolios={savedPortfolios} addToast={addToast} />
      )}

      {/* ─── TAB: Correlation ─── */}
      {activeTab === 'correlation' && (
        <div>
          <div style={S.panel}>
            <div style={{fontSize:15,fontWeight:700,color:'#e2e8f0',marginBottom:16}}>Selecionar Portfolio</div>
            <select
              style={S.select}
              value={corrPortfolioId}
              onChange={e => setCorrPortfolioId(e.target.value)}
            >
              <option value="">Selecione um portfolio...</option>
              {savedPortfolios.map(p => (
                <option key={p.id} value={p.id}>{p.name} ({p.n_genomes} genomas)</option>
              ))}
            </select>
          </div>
          <CorrelationHeatmap portfolioId={corrPortfolioId} />
        </div>
      )}

      {/* ─── TAB: Create New ─── */}
      {activeTab === 'create' && (
        <div style={S.layout}>
          <div style={S.sidebar}>
            <label style={S.label}>Ativos do Comite ({selectedSymbols.length})</label>
            <div style={S.chipContainer}>
              {symbols.map(s => (
                <span key={s} style={S.chip(selectedSymbols.includes(s))} onClick={() => toggleSymbol(s)}>
                  {s.replace('USDT','')}
                </span>
              ))}
            </div>

            <label style={S.label}>Nome do Portfolio</label>
            <input style={S.input} value={config.name} onChange={e => setConfig({...config, name: e.target.value})} />

            <label style={S.label}>Total de Agentes</label>
            <input style={S.input} type="number" value={config.n_agents} onChange={e => setConfig({...config, n_agents: Number(e.target.value)})} />

            <label style={S.label}>Dias de Validacao (Backtest)</label>
            <input style={S.input} type="number" value={config.days} onChange={e => setConfig({...config, days: Number(e.target.value)})} />

            <button style={S.btn} onClick={handleCompare} disabled={loading}>
              {loading ? 'COMPARANDO...' : 'COMPARAR METODOS'}
            </button>
          </div>

          <div style={{ minWidth: 0 }}>
            {/* Comparison Table */}
            {comparison && (
              <div style={S.panel}>
                <div style={{ fontSize: 15, fontWeight: 700, color: '#e2e8f0', marginBottom: 18 }}>
                  Comparativo de Metodos de Alocacao
                </div>
                <table style={S.table}>
                  <thead>
                    <tr>
                      <th style={S.th}>Metodo</th>
                      <th style={S.th}>Sharpe</th>
                      <th style={S.th}>Retorno Anual</th>
                      <th style={S.th}>Volatilidade</th>
                      <th style={S.th}>Drawdown</th>
                      <th style={S.th}>Diversif.</th>
                      <th style={S.th}>Acao</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(comparison).map(([m, data]) => (
                      <tr key={m} style={{ background: activeViewMethod === m ? 'rgba(124,106,247,0.05)' : 'transparent' }}>
                        <td style={S.td}>
                          <strong>{data.method_label}</strong>
                          {m === bestMethod && <span style={{ marginLeft: 8, fontSize: 9, color: '#48bb78', fontWeight: 700, background: 'rgba(72,187,120,0.1)', padding: '2px 6px', borderRadius: 4 }}>MELHOR</span>}
                        </td>
                        <td style={{ ...S.td, color: (data.portfolio_sharpe ?? 0) > 0 ? '#48bb78' : '#f56565', fontWeight: 700 }}>
                          {(data.portfolio_sharpe ?? 0).toFixed(2)}
                        </td>
                        <td style={S.td}>{((data.portfolio_return ?? 0)*100).toFixed(1)}%</td>
                        <td style={S.td}>{((data.portfolio_volatility ?? 0)*100).toFixed(1)}%</td>
                        <td style={{ ...S.td, color: '#f56565' }}>{(data.max_drawdown ?? 0).toFixed(1)}%</td>
                        <td style={S.td}>{(data.diversification_ratio ?? 0).toFixed(2)}x</td>
                        <td style={S.td}>
                          <div style={{ display: 'flex', gap: 6 }}>
                            <button style={{ ...S.btnSm, fontSize: 10, background: activeViewMethod === m ? '#7c6af7' : 'rgba(124,106,247,0.15)', color: activeViewMethod === m ? '#fff' : '#a78bfa' }} onClick={() => setActiveViewMethod(m)}>
                              Ver Pesos
                            </button>
                            <button
                              style={{ ...S.btnSm, fontSize: 10, background: 'rgba(72,187,120,0.1)', color: '#48bb78', border: '1px solid #48bb78' }}
                              onClick={() => handleSave(m)}
                              disabled={saving}
                            >
                              {saving ? '...' : 'Salvar'}
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>

                <div style={{ marginTop: 20, padding: 16, background: '#0f1117', borderRadius: 10, border: '1px solid #1e2433' }}>
                  <div style={{ fontSize: 12, fontWeight: 700, color: '#7c6af7', marginBottom: 12 }}>
                    Pesos para: {comparison[activeViewMethod]?.method_label}
                  </div>
                  <PortfolioWeights weights={comparison[activeViewMethod]?.weights} />
                </div>
              </div>
            )}

            {/* Selected Genomes Table */}
            {selectedGenomes.length > 0 && (
              <div style={S.panel}>
                <div style={{ fontSize: 15, fontWeight: 700, color: '#e2e8f0', marginBottom: 18 }}>
                  Genomas Selecionados ({selectedGenomes.length})
                </div>
                <table style={S.table}>
                  <thead>
                    <tr>
                      <th style={S.th}>#</th>
                      <th style={S.th}>Simbolo</th>
                      <th style={S.th}>Fitness</th>
                      <th style={S.th}>Sharpe</th>
                      <th style={S.th}>Trades</th>
                      <th style={S.th}>Max DD</th>
                      <th style={S.th}>Profit Factor</th>
                      <th style={S.th}>Genome ID</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedGenomes.map((g, i) => (
                      <tr key={g.genome_id}>
                        <td style={S.td}>{i + 1}</td>
                        <td style={{ ...S.td, fontWeight: 700, color: '#a78bfa' }}>{g.symbol?.replace('USDT','')}</td>
                        <td style={{ ...S.td, fontWeight: 700, color: '#48bb78' }}>{g.fitness?.toFixed(4)}</td>
                        <td style={{ ...S.td, color: (g.sharpe ?? 0) > 0 ? '#48bb78' : '#f56565' }}>{g.sharpe?.toFixed(2)}</td>
                        <td style={S.td}>{g.n_trades}</td>
                        <td style={{ ...S.td, color: '#f56565' }}>{g.max_drawdown?.toFixed(2)}%</td>
                        <td style={S.td}>{g.profit_factor?.toFixed(2)}</td>
                        <td style={{ ...S.td, fontSize: 10, color: '#4a5568', fontFamily: 'monospace' }}>{g.genome_id?.slice(0, 8)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {/* Backtest Result */}
            {result?.partial && (
              <div style={{ background: 'rgba(236,201,75,0.1)', border: '1px solid #ecc94b', padding: 16, borderRadius: 12, marginBottom: 24, color: '#ecc94b', fontSize: 13 }}>
                O comite foi salvo com sucesso, mas nao foi possivel gerar a simulacao automatica.
              </div>
            )}
            {result && !result.partial && (
              <>
                <div style={S.gridStats}>
                  <div style={S.statCard}><div style={S.statLabel}>Sharpe</div><div style={{...S.statValue, color:'#7c6af7'}}>{result.sharpe_ratio?.toFixed(3)}</div></div>
                  <div style={S.statCard}><div style={S.statLabel}>Win Rate</div><div style={{...S.statValue, color:'#48bb78'}}>{result.win_rate?.toFixed(1)}%</div></div>
                  <div style={S.statCard}><div style={S.statLabel}>Max DD</div><div style={{...S.statValue, color:'#f56565'}}>{result.max_drawdown_pct?.toFixed(2)}%</div></div>
                  <div style={S.statCard}><div style={S.statLabel}>Trades</div><div style={S.statValue}>{result.total_trades}</div></div>
                </div>
                <div style={S.panel}>
                  <div style={{ fontSize: 14, fontWeight: 700, color: '#e2e8f0', marginBottom: 20 }}>Performance Combinada</div>
                  <EquityCurve data={result.equity_curve} height={350} initialCapital={result.capital_initial} />
                </div>
              </>
            )}

            {/* Empty State */}
            {!comparison && !result && (
              <div style={{ ...S.panel, height: 400, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', color: '#4a5568' }}>
                <div style={{ fontSize: 64, marginBottom: 20 }}>&#9878;</div>
                <div style={{ fontSize: 18, fontWeight: 700, color: '#718096' }}>Criar Novo Portfolio</div>
                <p style={{ fontSize: 13, textAlign: 'center', maxWidth: 400, marginTop: 10 }}>Selecione 2+ ativos e compare metodos de alocacao (Equal, Risk Parity, Min Variance, Inverse Variance).</p>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
