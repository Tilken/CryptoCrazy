import React, { useState, useEffect } from 'react';
import { getSymbols, portfolioAPI, runBacktest } from '../services/api';
import EquityCurve from '../components/Charts/EquityCurve';
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, BarChart, Bar } from 'recharts';
import useStore from '../store/useStore';

const S = {
  container: { padding: '24px' },
  header: { marginBottom: 24 },
  title: { fontSize: 22, fontWeight: 800, color: '#e2e8f0' },
  layout: { display: 'grid', gridTemplateColumns: '350px 1fr', gap: 24, alignItems: 'start' },
  sidebar: { background: '#13161f', border: '1px solid #1e2433', borderRadius: 16, padding: '24px', position: 'sticky', top: 20 },
  panel: { background: '#13161f', border: '1px solid #1e2433', borderRadius: 16, padding: '24px', marginBottom: 24 },
  label: { display: 'block', fontSize: 11, color: '#718096', marginBottom: 6, fontWeight: 700, textTransform: 'uppercase' },
  input: { width: '100%', padding: '10px 12px', borderRadius: 8, background: '#0f1117', border: '1px solid #2d3748', color: '#e2e8f0', fontSize: 13, outline: 'none', marginBottom: 16 },
  select: { width: '100%', padding: '10px 12px', borderRadius: 8, background: '#0f1117', border: '1px solid #2d3748', color: '#e2e8f0', fontSize: 13, cursor: 'pointer', marginBottom: 16 },
  btn: { width: '100%', padding: '14px', borderRadius: 10, fontSize: 14, fontWeight: 800, cursor: 'pointer', border: 'none', background: '#7c6af7', color: '#fff' },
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
  })
};

const METHODS = [
  { value: 'equal', label: '📊 Equal Weights' },
  { value: 'risk_parity', label: '⚖️ Risk Parity' },
  { value: 'min_variance', label: '📉 Min Variance' }
];

export default function Portfolio() {
  const [symbols, setSymbols] = useState([]);
  const [selectedSymbols, setSelectedSymbols] = useState(['BTCUSDT']);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const setArchitecting = useStore(s => s.setArchitecting);
  const addToast = useStore(s => s.addToast);
  const [config, setConfig] = useState({
    method: 'risk_parity',
    n_agents: 5,
    days: 30,
    name: 'Comitê Multi-Ativo'
  });

  useEffect(() => { getSymbols().then(setSymbols); }, []);

  const toggleSymbol = s => setSelectedSymbols(p => p.includes(s) ? p.filter(x => x !== s) : [...p, s]);

  const handleGenerate = async () => {
    if (selectedSymbols.length === 0) return addToast("Selecione pelo menos um ativo.", 'error');
    setLoading(true);
    setArchitecting(true);
    setResult(null);
    try {
      // 1. Criar o portfólio (SALVA NO BANCO)
      const portfolio = await portfolioAPI.autoArchitect({
        name: config.name,
        symbols: selectedSymbols,
        n_agents: config.n_agents,
        method: config.method
      });

      // 2. Tenta rodar o backtest (VALIDAÇÃO OPCIONAL)
      try {
        const backtest = await runBacktest({
          symbol: selectedSymbols[0],
          timeframe: '15m',
          days: config.days,
          capital: 10000,
          portfolio_id: portfolio.id
        });
        setResult({ ...backtest, portfolio_info: portfolio });
      } catch (btErr) {
        console.warn("Backtest de validação falhou, mas portfólio foi salvo.", btErr);
        addToast(`Comitê "${config.name}" criado e salvo na biblioteca, mas a simulação de validação falhou para ${selectedSymbols[0]}. Você pode tentar o backtest manual depois.`, 'warning');
        setResult({ portfolio_info: portfolio, partial: true });
      }

    } catch (e) {
      addToast("Erro ao arquitetar: " + (e.response?.data?.detail || e.message), 'error');
    } finally { 
      setLoading(false); 
      setArchitecting(false);
    }
  };

  return (
    <div style={S.container}>
      <div style={S.header}>
        <h1 style={S.title}>Arquiteto de Portfólio 🏛️</h1>
        <p style={{ color: '#718096', fontSize: 14 }}>Crie comitês multi-ativo baseados em genomas de alta performance.</p>
      </div>

      <div style={S.layout}>
        <div style={S.sidebar}>
          <label style={S.label}>Ativos do Comitê ({selectedSymbols.length})</label>
          <div style={S.chipContainer}>
            {symbols.map(s => (
              <span key={s} style={S.chip(selectedSymbols.includes(s))} onClick={() => toggleSymbol(s)}>
                {s.replace('USDT','')}
              </span>
            ))}
          </div>

          <label style={S.label}>Método</label>
          <select style={S.select} value={config.method} onChange={e => setConfig({...config, method: e.target.value})}>
            {METHODS.map(m => <option key={m.value} value={m.value}>{m.label}</option>)}
          </select>

          <label style={S.label}>Total de Agentes</label>
          <input style={S.input} type="number" value={config.n_agents} onChange={e => setConfig({...config, n_agents: Number(e.target.value)})} />

          <label style={S.label}>Dias de Validação</label>
          <input style={S.input} type="number" value={config.days} onChange={e => setConfig({...config, days: Number(e.target.value)})} />

          <button style={S.btn} onClick={handleGenerate} disabled={loading}>
            {loading ? 'ARQUITETANDO...' : '🚀 GERAR COMITÊ'}
          </button>
        </div>

        <div style={{ minWidth: 0 }}>
          {result?.partial && (
            <div style={{ background: 'rgba(236,201,75,0.1)', border: '1px solid #ecc94b', padding: 16, borderRadius: 12, marginBottom: 24, color: '#ecc94b', fontSize: 13 }}>
              ⚠️ O comitê foi salvo com sucesso, mas não foi possível gerar a simulação automática. Isso geralmente ocorre por falta de dados históricos no primeiro ativo selecionado.
            </div>
          )}
          {result && !result.partial ? (
            <>
              <div style={S.gridStats}>
                <div style={S.statCard}><div style={S.statLabel}>Sharpe</div><div style={{...S.statValue, color:'#7c6af7'}}>{result.sharpe_ratio?.toFixed(3)}</div></div>
                <div style={S.statCard}><div style={S.statLabel}>Win Rate</div><div style={{...S.statValue, color:'#48bb78'}}>{result.win_rate?.toFixed(1)}%</div></div>
                <div style={S.statCard}><div style={S.statLabel}>Max DD</div><div style={{...S.statValue, color:'#f56565'}}>{result.max_drawdown_pct?.toFixed(2)}%</div></div>
                <div style={S.statCard}><div style={S.statLabel}>Trades</div><div style={S.statValue}>{result.total_trades}</div></div>
              </div>
              <div style={S.panel}>
                <div style={{ fontSize: 14, fontWeight: 700, color: '#e2e8f0', marginBottom: 20 }}>📈 Performance Combinada</div>
                <EquityCurve data={result.equity_curve} height={350} initialCapital={result.capital_initial} />
              </div>
            </>
          ) : (
            <div style={{ ...S.panel, height: 500, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', color: '#4a5568' }}>
              <div style={{ fontSize: 64, marginBottom: 20 }}>🏛️</div>
              <div style={{ fontSize: 18, fontWeight: 700, color: '#718096' }}>Arquiteto de Investimentos</div>
              <p style={{ fontSize: 13, textAlign: 'center', maxWidth: 400, marginTop: 10 }}>Selecione múltiplos ativos e gere um comitê diversificado.</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
