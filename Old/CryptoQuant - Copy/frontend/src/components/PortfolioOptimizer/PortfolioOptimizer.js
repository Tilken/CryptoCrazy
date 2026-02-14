import React, { useState } from 'react';
import { optimizePortfolio, listOptimizationMethods } from '../../services/api';

export default function PortfolioOptimizer() {
  const [method, setMethod] = useState('hrp');
  const [strategyIds, setStrategyIds] = useState('');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);

  const handleOptimize = async () => {
    setLoading(true);
    setResult(null);
    try {
      const ids = strategyIds ? strategyIds.split(',').map((s) => s.trim()).filter(Boolean) : null;
      const res = await optimizePortfolio({
        method,
        strategy_ids: ids?.length ? ids : null,
      });
      setResult(res.data);
    } catch (e) {
      setResult({ error: e.response?.data?.detail || e.message });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="card">
      <h2>Portfolio Optimizer</h2>
      <p className="text-slate-400 text-sm mb-4">
        Otimização de pesos (HRP, RMT ou equal weight). Passe IDs de estratégias ou símbolos.
      </p>
      <div className="label-row">
        <label>Method</label>
        <select value={method} onChange={(e) => setMethod(e.target.value)}>
          <option value="hrp">Hierarchical Risk Parity</option>
          <option value="rmt">Random Matrix Theory</option>
          <option value="equal">Equal Weight</option>
        </select>
      </div>
      <div className="label-row">
        <label>Strategy IDs</label>
        <input
          placeholder="id1, id2, id3"
          value={strategyIds}
          onChange={(e) => setStrategyIds(e.target.value)}
          className="flex-1"
        />
      </div>
      <button onClick={handleOptimize} disabled={loading}>
        {loading ? 'Otimizando...' : 'Otimizar'}
      </button>
      {result && (
        <div className="mt-4 p-3 bg-slate-800 rounded">
          {result.error ? (
            <p className="text-red-400">{result.error}</p>
          ) : (
            <pre className="text-sm text-green-300">{JSON.stringify(result, null, 2)}</pre>
          )}
        </div>
      )}
    </div>
  );
}
