import React, { useState, useEffect } from 'react';
import { optimizePortfolio } from '../../services/api';

export default function PortfolioOptimizer({ initialStrategyIds }) {
  const [method, setMethod] = useState('hrp');
  const [strategyIds, setStrategyIds] = useState('');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);

  useEffect(() => {
    if (Array.isArray(initialStrategyIds) && initialStrategyIds.length > 0) {
      setStrategyIds(initialStrategyIds.join(', '));
    }
  }, [initialStrategyIds]);

  const handleOptimize = async () => {
    setLoading(true);
    setResult(null);
    try {
      const ids = strategyIds ? strategyIds.split(',').map((s) => s.trim()).filter(Boolean) : [];
      const res = await optimizePortfolio({
        method,
        strategy_ids: ids.map((x) => (typeof x === 'number' ? x : parseInt(x, 10))),
      });
      setResult(res);
    } catch (e) {
      setResult({ error: e?.detail || e?.message || 'Erro ao otimizar' });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6 max-w-4xl">
      <div>
        <h1 className="text-xl font-semibold text-slate-100">Portfolio Optimizer</h1>
        <p className="text-sm text-slate-500 mt-1">
          Otimização de pesos (HRP, RMT ou equal weight). Passe IDs de estratégias ou símbolos.
        </p>
      </div>
      <div className="card space-y-4">
        <h2 className="text-sm font-semibold text-slate-200">Configuração</h2>
        <div>
          <label className="block text-xs text-slate-500 mb-1">Método</label>
            <select className="input" value={method} onChange={(e) => setMethod(e.target.value)}>
            <option value="hrp">Hierarchical Risk Parity</option>
            <option value="rmt">Random Matrix Theory</option>
            <option value="equal_weight">Equal Weight</option>
            <option value="max_sharpe">Max Sharpe</option>
          </select>
        </div>
        <div>
          <label className="block text-xs text-slate-500 mb-1">Strategy IDs (separados por vírgula)</label>
          <input
            className="input"
            placeholder="id1, id2, id3"
            value={strategyIds}
            onChange={(e) => setStrategyIds(e.target.value)}
          />
        </div>
        <button type="button" className="btn btn-primary" onClick={handleOptimize} disabled={loading}>
          {loading ? 'Otimizando...' : 'Otimizar'}
        </button>
      </div>
      {result && (
        <div className="space-y-6">
          {result.error ? (
            <div className="card p-4 bg-surface border border-border">
              <p className="text-red-400 text-sm">{result.error}</p>
            </div>
          ) : (
            <>
              {/* Resumo do portfólio */}
              <div className="card p-4 bg-surface border border-border">
                <h3 className="text-sm font-semibold text-slate-200 mb-3">Resumo do portfólio</h3>
                <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-sm">
                  <div>
                    <div className="text-slate-500">Método</div>
                    <div className="text-slate-100 font-medium">{result.method?.toUpperCase()}</div>
                  </div>
                  <div>
                    <div className="text-slate-500">Estratégias</div>
                    <div className="text-slate-100 font-medium">{result.num_strategies}</div>
                  </div>
                  <div>
                    <div className="text-slate-500">Retorno portfólio</div>
                    <div className={`font-medium ${(result.portfolio_return ?? 0) >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                      {result.portfolio_return != null ? `${(result.portfolio_return * 100).toFixed(2)}%` : '—'}
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-500">Sharpe portfólio</div>
                    <div className={`font-medium ${(result.portfolio_sharpe ?? 0) >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                      {result.portfolio_sharpe != null ? result.portfolio_sharpe.toFixed(3) : '—'}
                    </div>
                  </div>
                </div>
              </div>

              {/* Tabela estilo StrategyQuant: desempenho de cada estratégia + peso alocado */}
              {result.strategies && result.strategies.length > 0 && (
                <div className="card p-4 bg-surface border border-border">
                  <h3 className="text-sm font-semibold text-slate-200 mb-3">Estratégias no portfólio</h3>
                  <div className="overflow-x-auto border border-border rounded-lg">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className="border-b border-border bg-slate-800/50">
                          <th className="text-left py-2 px-3 text-slate-400 font-medium">#</th>
                          <th className="text-left py-2 px-3 text-slate-400 font-medium">Estratégia</th>
                          <th className="text-left py-2 px-3 text-slate-400 font-medium">Símbolo</th>
                          <th className="text-left py-2 px-3 text-slate-400 font-medium">TF</th>
                          <th className="text-right py-2 px-3 text-slate-400 font-medium">Sharpe</th>
                          <th className="text-right py-2 px-3 text-slate-400 font-medium">OOS Sharpe</th>
                          <th className="text-right py-2 px-3 text-slate-400 font-medium">Retorno</th>
                          <th className="text-right py-2 px-3 text-slate-400 font-medium">Peso</th>
                        </tr>
                      </thead>
                      <tbody>
                        {result.strategies.map((s) => (
                          <tr key={s.id} className="border-b border-border/50">
                            <td className="py-2 px-3 text-slate-300">{s.id}</td>
                            <td className="py-2 px-3 text-slate-200 truncate max-w-[200px]" title={s.name}>{s.name}</td>
                            <td className="py-2 px-3 text-slate-300">{s.symbol}</td>
                            <td className="py-2 px-3 text-slate-300">{s.timeframe}</td>
                            <td className="py-2 px-3 text-right text-slate-200">{s.sharpe_ratio != null ? s.sharpe_ratio.toFixed(3) : '—'}</td>
                            <td className="py-2 px-3 text-right text-slate-200">{s.oos_sharpe != null ? s.oos_sharpe.toFixed(3) : '—'}</td>
                            <td className="py-2 px-3 text-right text-slate-200">{s.total_return != null ? `${(s.total_return * 100).toFixed(2)}%` : '—'}</td>
                            <td className="py-2 px-3 text-right text-accent-400 font-medium">{s.weight != null ? `${(s.weight * 100).toFixed(1)}%` : '—'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* Matriz de correlação (valores entre -1 e 1) */}
              {result.correlation_matrix && result.correlation_matrix.length > 0 && (
                <div className="card p-4 bg-surface border border-border">
                  <h3 className="text-sm font-semibold text-slate-200 mb-2">Matriz de correlação</h3>
                  <p className="text-xs text-slate-500 mb-3">Valores entre -1 e 1. Correlação alta = estratégias parecidas (menos diversificação).</p>
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs border border-border rounded-lg">
                      <thead>
                        <tr className="bg-slate-800/50">
                          <th className="py-1 px-2 text-slate-500 font-medium w-8">#</th>
                          {result.strategies?.map((s, i) => (
                            <th key={s.id} className="py-1 px-2 text-slate-400 font-medium truncate max-w-[80px]" title={s.name}>{i + 1}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {result.correlation_matrix.map((row, i) => (
                          <tr key={i} className="border-t border-border/50">
                            <td className="py-1 px-2 text-slate-400 font-medium">{i + 1}</td>
                            {row.map((val, j) => (
                              <td key={j} className="py-1 px-2 text-right text-slate-300">
                                {typeof val === 'number' ? val.toFixed(2) : val}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
