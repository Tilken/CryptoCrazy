import React, { useState, useEffect, useRef } from 'react';
import { getSymbols, runBacktest, portfolioAPI, getKlines } from '../services/api';
import EquityCurve from '../components/Charts/EquityCurve';
import { createChart } from 'lightweight-charts';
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
  modeSelector: { display: 'flex', gap: 8, marginBottom: 20 },
  modeBtn: (active) => ({ flex: 1, padding: '10px', borderRadius: 8, fontSize: 12, fontWeight: 700, cursor: 'pointer', border: active ? '1px solid #7c6af7' : '1px solid #2d3748', background: active ? 'rgba(124,106,247,0.1)' : 'transparent', color: active ? '#a78bfa' : '#718096' }),
};

function TradeChart({ candles, trades }) {
  const chartContainerRef = useRef();
  const chartRef = useRef();

  useEffect(() => {
    if (!candles || candles.length === 0) return;

    const chart = createChart(chartContainerRef.current, {
      layout: { background: { color: '#13161f' }, textColor: '#d1d4dc' },
      grid: { vertLines: { color: '#1e222d' }, horzLines: { color: '#1e222d' } },
      width: chartContainerRef.current.clientWidth,
      height: 400,
    });

    const candlestickSeries = chart.addCandlestickSeries({
      upColor: '#26a69a', downColor: '#ef5350', borderVisible: false,
      wickUpColor: '#26a69a', wickDownColor: '#ef5350',
    });

    candlestickSeries.setData(candles);

    // Marcações de Trades
    const markers = [];
    trades.forEach(t => {
      const time = Math.floor(new Date(t.entry_time).getTime() / 1000);
      const exitTime = t.exit_time ? Math.floor(new Date(t.exit_time).getTime() / 1000) : null;
      
      markers.push({
        time: time,
        position: t.direction === 'long' ? 'belowBar' : 'aboveBar',
        color: t.direction === 'long' ? '#26a69a' : '#ef5350',
        shape: t.direction === 'long' ? 'arrowUp' : 'arrowDown',
        text: t.direction.toUpperCase(),
      });

      if (exitTime) {
        markers.push({
          time: exitTime,
          position: t.direction === 'long' ? 'aboveBar' : 'belowBar',
          color: '#e2e8f0',
          shape: 'circle',
          text: 'EXIT',
        });
      }
    });

    candlestickSeries.setMarkers(markers.sort((a, b) => a.time - b.time));
    chartRef.current = chart;

    return () => chart.remove();
  }, [candles, trades]);

  return <div ref={chartContainerRef} style={{ borderRadius: 12, overflow: 'hidden', border: '1px solid #1e2433' }} />;
}

export default function Backtest() {
  const [symbols, setSymbols] = useState([]);
  const [portfolios, setPortfolios] = useState([]);
  const [mode, setMode] = useState('single'); // 'single' ou 'portfolio'
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [candles, setCandles] = useState([]);
  const setBacktesting = useStore(s => s.setBacktesting);
  const addToast = useStore(s => s.addToast);

  const [form, setForm] = useState({
    symbol: 'BTCUSDT',
    portfolio_id: '',
    timeframe: '15m',
    days: 30,
    capital: 10000,
    position_size: 1000
  });

  useEffect(() => {
    getSymbols().then(setSymbols);
    portfolioAPI.list().then(setPortfolios);
  }, []);

  const handleRun = async () => {
    setLoading(true);
    setBacktesting(true);
    setResult(null);
    try {
      const res = await runBacktest({
        ...form,
        symbol: mode === 'single' ? form.symbol : (portfolios.find(p => p.id === form.portfolio_id)?.symbols?.[0] || 'BTCUSDT'),
        portfolio_id: mode === 'portfolio' ? form.portfolio_id : null
      });
      setResult(res);

      // Busca candles para o gráfico (do primeiro ativo do portfólio ou do símbolo único)
      const sym = mode === 'single' ? form.symbol : (portfolios.find(p => p.id === form.portfolio_id)?.symbols?.[0] || 'BTCUSDT');
      
      // Limite dinâmico: 288 candles por dia (5m) ou 24 (1h)
      const limit = Math.min(2000, Math.max(300, form.days * 24));
      const candleData = await getKlines(sym, form.timeframe, limit);
      setCandles(candleData.candles);

    } catch (e) {
      addToast("Falha no Backtest: " + (e.response?.data?.detail || e.message), 'error');
    } finally {
      setLoading(false);
      setBacktesting(false);
    }
  };

  return (
    <div style={S.container}>
      <div style={S.header}>
        <h1 style={S.title}>Laboratório de Backtest 🧪</h1>
        <p style={{ color: '#718096', fontSize: 14 }}>Simule o comportamento de estratégias ou portfólios inteiros com dados históricos reais.</p>
      </div>

      <div style={S.layout}>
        <div style={S.sidebar}>
          <div style={S.modeSelector}>
            <button style={S.modeBtn(mode === 'single')} onClick={() => setMode('single')}>Único</button>
            <button style={S.modeBtn(mode === 'portfolio')} onClick={() => setMode('portfolio')}>Portfólio</button>
          </div>

          {mode === 'single' ? (
            <>
              <label style={S.label}>Ativo</label>
              <select style={S.select} value={form.symbol} onChange={e => setForm({...form, symbol: e.target.value})}>
                {symbols.map(s => <option key={s} value={s}>{s}</option>)}
              </select>
            </>
          ) : (
            <>
              <label style={S.label}>Selecionar Portfólio Salvo</label>
              <select style={S.select} value={form.portfolio_id} onChange={e => setForm({...form, portfolio_id: e.target.value})}>
                <option value="">Selecione...</option>
                {portfolios.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </>
          )}

          <label style={S.label}>Timeframe</label>
          <select style={S.select} value={form.timeframe} onChange={e => setForm({...form, timeframe: e.target.value})}>
            {['5m', '15m', '1h', '4h', '1d'].map(tf => <option key={tf} value={tf}>{tf}</option>)}
          </select>

          <label style={S.label}>Janela (Dias)</label>
          <input style={S.input} type="number" value={form.days} onChange={e => setForm({...form, days: Number(e.target.value)})} />

          <label style={S.label}>Capital Inicial (USDT)</label>
          <input style={S.input} type="number" value={form.capital} onChange={e => setForm({...form, capital: Number(e.target.value)})} />

          <button style={S.btn} onClick={handleRun} disabled={loading || (mode === 'portfolio' && !form.portfolio_id)}>
            {loading ? 'SIMULANDO...' : '🧪 RODAR BACKTEST'}
          </button>
        </div>

        <div style={{ minWidth: 0 }}>
          {result ? (
            <>
              <div style={S.gridStats}>
                <div style={S.statCard}><div style={S.statLabel}>Sharpe</div><div style={{...S.statValue, color:'#7c6af7'}}>{result.sharpe_ratio?.toFixed(3)}</div></div>
                <div style={S.statCard}><div style={S.statLabel}>Retorno</div><div style={{...S.statValue, color:'#48bb78'}}>{result.total_pnl_pct?.toFixed(2)}%</div></div>
                <div style={S.statCard}><div style={S.statLabel}>Max DD</div><div style={{...S.statValue, color:'#f56565'}}>{result.max_drawdown_pct?.toFixed(2)}%</div></div>
                <div style={S.statCard}><div style={S.statLabel}>Win Rate</div><div style={S.statValue}>{result.win_rate?.toFixed(1)}%</div></div>
              </div>

              <div style={S.panel}>
                <div style={{ fontSize: 14, fontWeight: 700, color: '#e2e8f0', marginBottom: 20 }}>📊 Gráfico de Execução & Trades</div>
                <TradeChart candles={candles} trades={result.trades || []} />
              </div>

              <div style={S.panel}>
                <div style={{ fontSize: 14, fontWeight: 700, color: '#e2e8f0', marginBottom: 20 }}>📈 Curva de Patrimônio</div>
                <EquityCurve data={result.equity_curve} height={300} initialCapital={result.capital_initial} />
              </div>
            </>
          ) : (
            <div style={{ ...S.panel, height: 500, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', color: '#4a5568' }}>
              <div style={{ fontSize: 64, marginBottom: 20 }}>🧪</div>
              <div style={{ fontSize: 18, fontWeight: 700, color: '#718096' }}>Laboratório de Validação</div>
              <p style={{ fontSize: 13, textAlign: 'center', maxWidth: 400, marginTop: 10 }}>Configure os parâmetros e visualize cada entrada e saída do comitê no gráfico.</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
