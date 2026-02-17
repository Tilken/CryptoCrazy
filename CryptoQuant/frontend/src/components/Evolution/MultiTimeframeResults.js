/**
 * Resultados Multi-Timeframe
 * Exibe performance da estratégia em múltiplos timeframes
 */

import React from 'react';

export default function MultiTimeframeResults({ results }) {
  if (!results || results.length === 0) {
    return null;
  }

  // Filter out error results
  const validResults = results.filter((r) => !r.error);

  if (validResults.length === 0) {
    return (
      <div className="card">
        <h3 className="text-sm font-semibold text-slate-100 mb-4">
          Multi-Timeframe Results
        </h3>
        <p className="text-sm text-red-400">
          Erro ao testar em múltiplos timeframes. Verifique os logs.
        </p>
      </div>
    );
  }

  // Calculate statistics
  const avgTestSharpe = validResults.reduce((sum, r) => sum + (r.test_sharpe || 0), 0) / validResults.length;
  const avgTrainSharpe = validResults.reduce((sum, r) => sum + (r.train_sharpe || 0), 0) / validResults.length;

  const bestTimeframe = validResults.reduce((best, r) =>
    (r.test_sharpe || 0) > (best.test_sharpe || 0) ? r : best
  );

  const worstTimeframe = validResults.reduce((worst, r) =>
    (r.test_sharpe || 0) < (worst.test_sharpe || 0) ? r : worst
  );

  return (
    <div className="card">
      <h3 className="text-sm font-semibold text-slate-100 mb-4">
        Multi-Timeframe Testing
      </h3>

      {/* Summary Stats */}
      <div className="grid grid-cols-3 gap-4 mb-6">
        <div className="bg-accent-500/10 rounded-lg p-4">
          <div className="text-xs text-accent-400 mb-1">Média Sharpe (Test)</div>
          <div className="text-2xl font-bold text-accent-400">
            {avgTestSharpe.toFixed(2)}
          </div>
        </div>
        <div className="bg-emerald-500/10 rounded-lg p-4">
          <div className="text-xs text-emerald-400 mb-1">Melhor TF</div>
          <div className="text-2xl font-bold text-emerald-400">
            {bestTimeframe.timeframe}
          </div>
          <div className="text-xs text-emerald-400 mt-1">
            Sharpe: {(bestTimeframe.test_sharpe || 0).toFixed(2)}
          </div>
        </div>
        <div className="bg-red-500/10 rounded-lg p-4">
          <div className="text-xs text-red-400 mb-1">Pior TF</div>
          <div className="text-2xl font-bold text-red-400">
            {worstTimeframe.timeframe}
          </div>
          <div className="text-xs text-red-400 mt-1">
            Sharpe: {(worstTimeframe.test_sharpe || 0).toFixed(2)}
          </div>
        </div>
      </div>

      {/* Detailed Results Table */}
      <div className="overflow-x-auto">
        <table className="min-w-full divide-y divide-border">
          <thead className="bg-surface">
            <tr>
              <th className="px-4 py-3 text-left text-xs font-medium text-slate-500 uppercase tracking-wider">
                Timeframe
              </th>
              <th className="px-4 py-3 text-left text-xs font-medium text-slate-500 uppercase tracking-wider">
                Train Sharpe
              </th>
              <th className="px-4 py-3 text-left text-xs font-medium text-slate-500 uppercase tracking-wider">
                Test Sharpe
              </th>
              <th className="px-4 py-3 text-left text-xs font-medium text-slate-500 uppercase tracking-wider">
                Trades (Test)
              </th>
              <th className="px-4 py-3 text-left text-xs font-medium text-slate-500 uppercase tracking-wider">
                Win Rate (Test)
              </th>
              <th className="px-4 py-3 text-left text-xs font-medium text-slate-500 uppercase tracking-wider">
                Candles
              </th>
            </tr>
          </thead>
          <tbody className="bg-card divide-y divide-border">
            {validResults.map((result, idx) => {
              const isBest = result.timeframe === bestTimeframe.timeframe;
              const isWorst = result.timeframe === worstTimeframe.timeframe;
              const isPrimary = result.note === "Primary timeframe";

              return (
                <tr
                  key={idx}
                  className={`${
                    isPrimary
                      ? 'bg-accent-500/10'
                      : isBest
                      ? 'bg-emerald-500/10'
                      : isWorst
                      ? 'bg-red-500/10'
                      : ''
                  }`}
                >
                  <td className="px-4 py-3 whitespace-nowrap">
                    <div className="flex items-center">
                      <span className="text-sm font-medium text-slate-100">
                        {result.timeframe}
                      </span>
                      {isPrimary && (
                        <span className="ml-2 text-xs bg-accent-500/10 text-accent-400 px-2 py-0.5 rounded">
                          Primary
                        </span>
                      )}
                      {isBest && !isPrimary && (
                        <span className="ml-2 text-xs bg-emerald-500/10 text-emerald-400 px-2 py-0.5 rounded">
                          Best
                        </span>
                      )}
                      {isWorst && !isPrimary && (
                        <span className="ml-2 text-xs bg-red-500/10 text-red-400 px-2 py-0.5 rounded">
                          Worst
                        </span>
                      )}
                    </div>
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap">
                    <span className="text-sm text-slate-100">
                      {(result.train_sharpe || 0).toFixed(2)}
                    </span>
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap">
                    <span
                      className={`text-sm font-semibold ${
                        (result.test_sharpe || 0) > 0.5
                          ? 'text-emerald-400'
                          : (result.test_sharpe || 0) > 0
                          ? 'text-amber-400'
                          : 'text-red-400'
                      }`}
                    >
                      {(result.test_sharpe || 0).toFixed(2)}
                    </span>
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap">
                    <span className="text-sm text-slate-100">
                      {result.test_trades || 0}
                    </span>
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap">
                    <span className="text-sm text-slate-100">
                      {((result.test_win_rate || 0) * 100).toFixed(1)}%
                    </span>
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap">
                    <span className="text-sm text-slate-500">
                      {(result.candles || 0).toLocaleString()}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Consistency Score */}
      <div className="mt-4 p-4 bg-surface rounded-lg">
        <div className="flex items-center justify-between">
          <span className="text-sm text-slate-300">Consistency Score:</span>
          <span className="text-sm font-semibold text-slate-100">
            {(() => {
              const positiveResults = validResults.filter((r) => (r.test_sharpe || 0) > 0).length;
              const consistency = (positiveResults / validResults.length) * 100;
              return `${consistency.toFixed(0)}% (${positiveResults}/${validResults.length} timeframes positivos)`;
            })()}
          </span>
        </div>
        <div className="mt-2 w-full bg-border rounded-full h-2">
          <div
            className="bg-accent-600 h-2 rounded-full"
            style={{
              width: `${(validResults.filter((r) => (r.test_sharpe || 0) > 0).length / validResults.length) * 100}%`,
            }}
          />
        </div>
      </div>
    </div>
  );
}
