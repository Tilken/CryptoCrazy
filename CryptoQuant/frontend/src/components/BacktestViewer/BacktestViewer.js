import React, { useState } from 'react';
import { runBacktest, listStrategies } from '../../services/api';

export default function BacktestViewer() {
  const [symbol, setSymbol] = useState('BTCUSDT');
  const [interval, setInterval] = useState('1h');
  const [days, setDays] = useState(180);
  const [fastPeriod, setFastPeriod] = useState(10);
  const [slowPeriod, setSlowPeriod] = useState(30);
  const [loading, setLoading] = useState(false);
  const [metrics, setMetrics] = useState(null);

  const handleRun = async () => {
    setLoading(true);
    setMetrics(null);
    try {
      const res = await runBacktest({
        symbol,
        interval,
        days,
        strategy: 'sma_cross',
        fast_period: fastPeriod,
        slow_period: slowPeriod,
        fees: 0.001,
      });
      setMetrics(res.data);
    } catch (e) {
      setMetrics({ error: e.response?.data?.detail || e.message });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="card">
      <h2>Backtest Viewer</h2>
      <p className="text-slate-400 text-sm mb-4">
        Executar backtest com estratégia SMA Crossover. Use dados em cache ou Bybit.
      </p>
      <div className="label-row">
        <label>Symbol</label>
        <input value={symbol} onChange={(e) => setSymbol(e.target.value)} />
        <label>Interval</label>
        <select value={interval} onChange={(e) => setInterval(e.target.value)}>
          <option value="1h">1h</option>
          <option value="4h">4h</option>
          <option value="1d">1d</option>
        </select>
        <label>Days</label>
        <input type="number" value={days} onChange={(e) => setDays(Number(e.target.value))} />
      </div>
      <div className="label-row">
        <label>SMA Fast</label>
        <input type="number" value={fastPeriod} onChange={(e) => setFastPeriod(Number(e.target.value))} />
        <label>SMA Slow</label>
        <input type="number" value={slowPeriod} onChange={(e) => setSlowPeriod(Number(e.target.value))} />
      </div>
      <button onClick={handleRun} disabled={loading}>
        {loading ? 'Rodando...' : 'Rodar backtest'}
      </button>
      {metrics && (
        <div className="mt-4 p-3 bg-slate-800 rounded">
          {metrics.error ? (
            <p className="text-red-400">{metrics.error}</p>
          ) : (
            <ul className="text-green-300 text-sm space-y-1">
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
