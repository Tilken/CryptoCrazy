/**
 * Componente para visualizar estatísticas de rejeições
 */

import React from 'react';
import {
  XCircleIcon,
  CheckCircleIcon,
  ArrowPathIcon,
  ChartBarIcon
} from '@heroicons/react/24/outline';

export default function RejectionStats({ task }) {
  if (!task) return null;

  const {
    total_tested = 0,
    total_duplicates = 0,
    rejection_stats = {},
    approved_count = 0,
    total_runs = 0,
  } = task;

  // Calculate stats
  const totalRejections = Object.values(rejection_stats).reduce((sum, count) => sum + count, 0);
  const approvalRate = total_runs > 0 ? ((approved_count / total_runs) * 100).toFixed(1) : 0;
  const duplicateRate = total_tested > 0 ? ((total_duplicates / total_tested) * 100).toFixed(1) : 0;

  // Get top rejection reasons
  const rejectionReasons = Object.entries(rejection_stats)
    .sort(([, a], [, b]) => b - a)
    .slice(0, 5);

  // Format reason names
  const formatReason = (reason) => {
    return reason
      .split('_')
      .map(word => word.charAt(0).toUpperCase() + word.slice(1))
      .join(' ');
  };

  // Get reason color
  const getReasonColor = (reason) => {
    if (reason.includes('sharpe')) return 'text-red-600 bg-red-50';
    if (reason.includes('hurst')) return 'text-orange-600 bg-orange-50';
    if (reason.includes('entropy')) return 'text-yellow-600 bg-yellow-50';
    if (reason.includes('validation')) return 'text-purple-600 bg-purple-50';
    if (reason.includes('trades')) return 'text-blue-600 bg-blue-50';
    return 'text-gray-600 bg-gray-50';
  };

  if (total_runs === 0) {
    return (
      <div className="card">
        <h3 className="text-lg font-semibold mb-3">📊 Estatísticas de Rejeição</h3>
        <div className="text-center text-gray-500 py-8">
          <ChartBarIcon className="w-12 h-12 mx-auto mb-2 opacity-50" />
          <p>Aguardando dados de evolução...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="card">
      <h3 className="text-lg font-semibold mb-4 flex items-center gap-2">
        <ChartBarIcon className="w-5 h-5 text-blue-600" />
        Estatísticas de Rejeição
      </h3>

      {/* Summary Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-6">
        <div className="bg-blue-50 rounded-lg p-3">
          <div className="text-xs text-blue-600 font-medium mb-1">Total Runs</div>
          <div className="text-2xl font-bold text-blue-900">{total_runs}</div>
        </div>

        <div className="bg-green-50 rounded-lg p-3">
          <div className="text-xs text-green-600 font-medium mb-1 flex items-center gap-1">
            <CheckCircleIcon className="w-3 h-3" />
            Aprovadas
          </div>
          <div className="text-2xl font-bold text-green-900">{approved_count}</div>
          <div className="text-xs text-green-600">{approvalRate}% taxa</div>
        </div>

        <div className="bg-red-50 rounded-lg p-3">
          <div className="text-xs text-red-600 font-medium mb-1 flex items-center gap-1">
            <XCircleIcon className="w-3 h-3" />
            Rejeitadas
          </div>
          <div className="text-2xl font-bold text-red-900">{totalRejections}</div>
          <div className="text-xs text-red-600">{(100 - parseFloat(approvalRate)).toFixed(1)}% taxa</div>
        </div>

        <div className="bg-yellow-50 rounded-lg p-3">
          <div className="text-xs text-yellow-600 font-medium mb-1 flex items-center gap-1">
            <ArrowPathIcon className="w-3 h-3" />
            Duplicatas
          </div>
          <div className="text-2xl font-bold text-yellow-900">{total_duplicates}</div>
          <div className="text-xs text-yellow-600">{duplicateRate}% taxa</div>
        </div>
      </div>

      {/* Rejection Reasons */}
      {rejectionReasons.length > 0 && (
        <div>
          <h4 className="text-sm font-semibold text-gray-700 mb-3">
            Top Motivos de Rejeição
          </h4>
          <div className="space-y-2">
            {rejectionReasons.map(([reason, count]) => {
              const percentage = totalRejections > 0 ? ((count / totalRejections) * 100).toFixed(1) : 0;
              return (
                <div key={reason} className="flex items-center gap-3">
                  <div className="flex-1">
                    <div className="flex items-center justify-between mb-1">
                      <span className={`text-sm font-medium px-2 py-1 rounded ${getReasonColor(reason)}`}>
                        {formatReason(reason)}
                      </span>
                      <span className="text-sm text-gray-600">
                        {count} ({percentage}%)
                      </span>
                    </div>
                    <div className="w-full bg-gray-200 rounded-full h-2">
                      <div
                        className={`h-2 rounded-full ${getReasonColor(reason).replace('text-', 'bg-').replace('bg-', 'bg-').split(' ')[1].replace('50', '400')}`}
                        style={{ width: `${percentage}%` }}
                      />
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Recommendations */}
      {totalRejections > 0 && approved_count === 0 && total_runs > 20 && (
        <div className="mt-4 p-3 bg-orange-50 border border-orange-200 rounded-lg">
          <div className="flex items-start gap-2">
            <div className="text-orange-600 font-bold text-lg">⚠️</div>
            <div className="flex-1">
              <div className="text-sm font-semibold text-orange-800 mb-1">
                Nenhuma Aprovação em {total_runs} Runs
              </div>
              <div className="text-xs text-orange-700">
                {rejectionReasons[0] && (
                  <div>
                    Principal problema: <strong>{formatReason(rejectionReasons[0][0])}</strong>
                    <div className="mt-1">
                      💡 Sugestão: {
                        rejectionReasons[0][0].includes('sharpe')
                          ? 'Reduza o Sharpe Mínimo para 0.3-0.4'
                          : rejectionReasons[0][0].includes('hurst') || rejectionReasons[0][0].includes('entropy')
                          ? 'Desmarque os Filtros de Física temporariamente'
                          : rejectionReasons[0][0].includes('validation')
                          ? 'Desmarque a Validação CPCV temporariamente'
                          : 'Reduza os requisitos de filtros'
                      }
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
