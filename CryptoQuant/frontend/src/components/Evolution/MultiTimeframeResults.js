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
      <div className="bg-white rounded-lg shadow-sm border border-gray-200 p-6">
        <h3 className="text-lg font-semibold text-gray-900 mb-4">
          📊 Multi-Timeframe Results
        </h3>
        <p className="text-sm text-red-600">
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
    <div className="bg-white rounded-lg shadow-sm border border-gray-200 p-6">
      <h3 className="text-lg font-semibold text-gray-900 mb-4">
        📊 Multi-Timeframe Testing
      </h3>

      {/* Summary Stats */}
      <div className="grid grid-cols-3 gap-4 mb-6">
        <div className="bg-blue-50 rounded-lg p-4">
          <div className="text-xs text-blue-600 mb-1">Média Sharpe (Test)</div>
          <div className="text-2xl font-bold text-blue-700">
            {avgTestSharpe.toFixed(2)}
          </div>
        </div>
        <div className="bg-green-50 rounded-lg p-4">
          <div className="text-xs text-green-600 mb-1">Melhor TF</div>
          <div className="text-2xl font-bold text-green-700">
            {bestTimeframe.timeframe}
          </div>
          <div className="text-xs text-green-600 mt-1">
            Sharpe: {(bestTimeframe.test_sharpe || 0).toFixed(2)}
          </div>
        </div>
        <div className="bg-red-50 rounded-lg p-4">
          <div className="text-xs text-red-600 mb-1">Pior TF</div>
          <div className="text-2xl font-bold text-red-700">
            {worstTimeframe.timeframe}
          </div>
          <div className="text-xs text-red-600 mt-1">
            Sharpe: {(worstTimeframe.test_sharpe || 0).toFixed(2)}
          </div>
        </div>
      </div>

      {/* Detailed Results Table */}
      <div className="overflow-x-auto">
        <table className="min-w-full divide-y divide-gray-200">
          <thead className="bg-gray-50">
            <tr>
              <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                Timeframe
              </th>
              <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                Train Sharpe
              </th>
              <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                Test Sharpe
              </th>
              <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                Trades (Test)
              </th>
              <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                Win Rate (Test)
              </th>
              <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                Candles
              </th>
            </tr>
          </thead>
          <tbody className="bg-white divide-y divide-gray-200">
            {validResults.map((result, idx) => {
              const isBest = result.timeframe === bestTimeframe.timeframe;
              const isWorst = result.timeframe === worstTimeframe.timeframe;
              const isPrimary = result.note === "Primary timeframe";

              return (
                <tr
                  key={idx}
                  className={`${
                    isPrimary
                      ? 'bg-blue-50'
                      : isBest
                      ? 'bg-green-50'
                      : isWorst
                      ? 'bg-red-50'
                      : ''
                  }`}
                >
                  <td className="px-4 py-3 whitespace-nowrap">
                    <div className="flex items-center">
                      <span className="text-sm font-medium text-gray-900">
                        {result.timeframe}
                      </span>
                      {isPrimary && (
                        <span className="ml-2 text-xs bg-blue-100 text-blue-700 px-2 py-0.5 rounded">
                          Primary
                        </span>
                      )}
                      {isBest && !isPrimary && (
                        <span className="ml-2 text-xs bg-green-100 text-green-700 px-2 py-0.5 rounded">
                          Best
                        </span>
                      )}
                      {isWorst && !isPrimary && (
                        <span className="ml-2 text-xs bg-red-100 text-red-700 px-2 py-0.5 rounded">
                          Worst
                        </span>
                      )}
                    </div>
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap">
                    <span className="text-sm text-gray-900">
                      {(result.train_sharpe || 0).toFixed(2)}
                    </span>
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap">
                    <span
                      className={`text-sm font-semibold ${
                        (result.test_sharpe || 0) > 0.5
                          ? 'text-green-600'
                          : (result.test_sharpe || 0) > 0
                          ? 'text-yellow-600'
                          : 'text-red-600'
                      }`}
                    >
                      {(result.test_sharpe || 0).toFixed(2)}
                    </span>
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap">
                    <span className="text-sm text-gray-900">
                      {result.test_trades || 0}
                    </span>
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap">
                    <span className="text-sm text-gray-900">
                      {((result.test_win_rate || 0) * 100).toFixed(1)}%
                    </span>
                  </td>
                  <td className="px-4 py-3 whitespace-nowrap">
                    <span className="text-sm text-gray-500">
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
      <div className="mt-4 p-4 bg-gray-50 rounded-lg">
        <div className="flex items-center justify-between">
          <span className="text-sm text-gray-700">Consistency Score:</span>
          <span className="text-sm font-semibold text-gray-900">
            {(() => {
              const positiveResults = validResults.filter((r) => (r.test_sharpe || 0) > 0).length;
              const consistency = (positiveResults / validResults.length) * 100;
              return `${consistency.toFixed(0)}% (${positiveResults}/${validResults.length} timeframes positivos)`;
            })()}
          </span>
        </div>
        <div className="mt-2 w-full bg-gray-200 rounded-full h-2">
          <div
            className="bg-blue-600 h-2 rounded-full"
            style={{
              width: `${(validResults.filter((r) => (r.test_sharpe || 0) > 0).length / validResults.length) * 100}%`,
            }}
          />
        </div>
      </div>
    </div>
  );
}
