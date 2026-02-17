import React, { useState, useEffect } from 'react';
import { runBacktest, api } from '../../services/api';

const TEMPLATES = [
  { id: 'sma_cross', name: 'SMA Crossover', params: ['fast_period', 'slow_period'] },
  { id: 'rsi', name: 'RSI', params: ['rsi_period', 'rsi_overbought', 'rsi_oversold'] },
  { id: 'macd', name: 'MACD', params: ['macd_fast', 'macd_slow', 'macd_signal'] },
  { id: 'bollinger', name: 'Bollinger Bands', params: ['bb_period', 'bb_std'] },
];

export default function BacktestViewer({ initialStrategyIds }) {
  const [symbol, setSymbol] = useState('BTCUSDT');
  const [interval, setInterval] = useState('1h');
  const [days, setDays] = useState(180);
  const [template, setTemplate] = useState('sma_cross');
  const [fastPeriod, setFastPeriod] = useState(10);
  const [slowPeriod, setSlowPeriod] = useState(30);
  const [rsiPeriod, setRsiPeriod] = useState(14);
  const [rsiOverbought, setRsiOverbought] = useState(70);
  const [rsiOversold, setRsiOversold] = useState(30);
  const [loading, setLoading] = useState(false);
  const [metrics, setMetrics] = useState(null);
  const [savedStrategies, setSavedStrategies] = useState([]);
  const [selectedSavedId, setSelectedSavedId] = useState('');

  useEffect(() => {
    api.portfolio.listStrategies().then((r) => setSavedStrategies(r?.strategies || [])).catch(() => setSavedStrategies([]));
  }, []);

  useEffect(() => {
    if (Array.isArray(initialStrategyIds) && initialStrategyIds.length > 0 && savedStrategies.length > 0) {
      const first = String(initialStrategyIds[0]);
      if (savedStrategies.some((s) => String(s.id) === first)) {
        setSelectedSavedId(first);
      }
    }
  }, [initialStrategyIds, savedStrategies]);

  const useSavedStrategy = Boolean(selectedSavedId);
  const handleRun = async () => {
    setLoading(true);
    setMetrics(null);
    try {
      const body = {
        symbol,
        interval,
        days,
        fees: 0.001,
      };
      if (useSavedStrategy) {
        body.strategy_id = parseInt(selectedSavedId, 10);
        body.strategy = 'sma_cross'; // backend ignora template quando strategy_id está presente
      } else {
        body.strategy = template;
        body.fast_period = fastPeriod;
        body.slow_period = slowPeriod;
        body.rsi_period = rsiPeriod;
        body.rsi_overbought = rsiOverbought;
        body.rsi_oversold = rsiOversold;
      }
      const res = await runBacktest(body);
      setMetrics(res);
    } catch (e) {
      setMetrics({ error: e?.detail || e?.message || 'Erro ao rodar backtest' });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6 max-w-4xl">
      <div>
        <h1 className="text-xl font-semibold text-slate-100">Backtest Studio</h1>
        <p className="text-sm text-slate-500 mt-1">
          Escolha um template (SMA, RSI, MACD, Bollinger) ou uma estratégia salva da evolução. Dados: cache ou Bybit.
        </p>
      </div>
      <div className="card space-y-4">
        <h2 className="text-sm font-semibold text-slate-200">Estratégia</h2>
        <div>
          <label className="block text-xs text-slate-500 mb-1">Template</label>
          <select className="input" value={template} onChange={(e) => { setTemplate(e.target.value); setSelectedSavedId(''); }}>
            {TEMPLATES.map((t) => (
              <option key={t.id} value={t.id}>{t.name}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-xs text-slate-500 mb-1">Ou estratégia salva (evolução)</label>
          <select
            className="input"
            value={selectedSavedId}
            onChange={(e) => { setSelectedSavedId(e.target.value); if (e.target.value) setTemplate('sma_cross'); }}
          >
            <option value="">— Nenhuma —</option>
            {savedStrategies.map((s) => (
              <option key={s.id} value={s.id}>#{s.id} {s.name} ({s.symbol} {s.timeframe})</option>
            ))}
          </select>
          {savedStrategies.length === 0 && (
            <p className="text-xs text-slate-500 mt-1">Nenhuma estratégia salva. Rode uma evolução primeiro.</p>
          )}
        </div>
        <h2 className="text-sm font-semibold text-slate-200 mt-4">Parâmetros</h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs text-slate-500 mb-1">Symbol</label>
            <input className="input" value={symbol} onChange={(e) => setSymbol(e.target.value)} />
          </div>
          <div>
            <label className="block text-xs text-slate-500 mb-1">Interval</label>
            <select className="input" value={interval} onChange={(e) => setInterval(e.target.value)}>
              <option value="5m">5m</option>
              <option value="1h">1h</option>
              <option value="4h">4h</option>
              <option value="1d">1d</option>
            </select>
          </div>
          <div>
            <label className="block text-xs text-slate-500 mb-1">Days</label>
            <input type="number" className="input" value={days} onChange={(e) => setDays(Number(e.target.value))} />
          </div>
          {(template === 'sma_cross' || !useSavedStrategy) && (
            <>
              {template === 'sma_cross' && (
                <>
                  <div>
                    <label className="block text-xs text-slate-500 mb-1">SMA Fast</label>
                    <input type="number" className="input" value={fastPeriod} onChange={(e) => setFastPeriod(Number(e.target.value))} />
                  </div>
                  <div>
                    <label className="block text-xs text-slate-500 mb-1">SMA Slow</label>
                    <input type="number" className="input" value={slowPeriod} onChange={(e) => setSlowPeriod(Number(e.target.value))} />
                  </div>
                </>
              )}
              {template === 'rsi' && (
                <>
                  <div>
                    <label className="block text-xs text-slate-500 mb-1">RSI Period</label>
                    <input type="number" className="input" value={rsiPeriod} onChange={(e) => setRsiPeriod(Number(e.target.value))} />
                  </div>
                  <div>
                    <label className="block text-xs text-slate-500 mb-1">Overbought / Oversold</label>
                    <div className="flex gap-2">
                      <input type="number" className="input flex-1" value={rsiOverbought} onChange={(e) => setRsiOverbought(Number(e.target.value))} placeholder="70" />
                      <input type="number" className="input flex-1" value={rsiOversold} onChange={(e) => setRsiOversold(Number(e.target.value))} placeholder="30" />
                    </div>
                  </div>
                </>
              )}
            </>
          )}
        </div>
        <button type="button" className="btn btn-primary" onClick={handleRun} disabled={loading}>
          {loading ? 'Rodando...' : 'Rodar backtest'}
        </button>
      </div>
      {metrics && (
        <div className="card p-4 bg-surface border border-border">
          {metrics.error ? (
            <p className="text-red-400 text-sm">{metrics.error}</p>
          ) : (
            <ul className="text-slate-300 text-sm space-y-2">
              <li>Sharpe: {metrics.sharpe_ratio?.toFixed(4)}</li>
              <li>Return: {(metrics.total_return * 100)?.toFixed(2)}%</li>
              <li>Max DD: {(metrics.max_drawdown * 100)?.toFixed(2)}%</li>
              <li>Win rate: {(metrics.win_rate * 100)?.toFixed(1)}%</li>
              <li>Trades: {metrics.num_trades}</li>
              <li>Bars: {metrics.n_bars}</li>
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
