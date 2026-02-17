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
    if (reason.includes('sharpe')) return 'text-red-400 bg-red-500/10';
    if (reason.includes('hurst')) return 'text-amber-400 bg-amber-500/10';
    if (reason.includes('entropy')) return 'text-amber-400 bg-amber-500/10';
    if (reason.includes('validation')) return 'text-violet-400 bg-violet-500/10';
    if (reason.includes('trades')) return 'text-accent-400 bg-accent-500/10';
    if (reason.includes('multi_timeframe')) return 'text-orange-400 bg-orange-500/10';
    if (reason.includes('data_quality')) return 'text-cyan-400 bg-cyan-500/10';
    if (reason.includes('filter_error')) return 'text-rose-400 bg-rose-500/10';
    return 'text-slate-400 bg-surface';
  };

  if (total_runs === 0) {
    return (
      <div className="card">
        <h3 className="text-sm font-semibold text-slate-100 mb-3">Estatísticas de Rejeição</h3>
        <div className="text-center text-slate-500 py-8">
          <ChartBarIcon className="w-12 h-12 mx-auto mb-2 opacity-50" />
          <p>Aguardando dados de evolução...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="card">
      <h3 className="text-sm font-semibold text-slate-100 mb-4 flex items-center gap-2">
        <ChartBarIcon className="w-5 h-5 text-accent-400" />
        Estatísticas de Rejeição
      </h3>

      {/* Summary Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-6">
        <div className="bg-accent-500/10 rounded-lg p-3">
          <div className="text-xs text-accent-400 font-medium mb-1">Total Runs</div>
          <div className="text-2xl font-bold text-accent-200">{total_runs}</div>
        </div>

        <div className="bg-emerald-500/10 rounded-lg p-3">
          <div className="text-xs text-emerald-400 font-medium mb-1 flex items-center gap-1">
            <CheckCircleIcon className="w-3 h-3" />
            Aprovadas
          </div>
          <div className="text-2xl font-bold text-emerald-200">{approved_count}</div>
          <div className="text-xs text-emerald-400">{approvalRate}% taxa</div>
        </div>

        <div className="bg-red-500/10 rounded-lg p-3">
          <div className="text-xs text-red-400 font-medium mb-1 flex items-center gap-1">
            <XCircleIcon className="w-3 h-3" />
            Rejeitadas
          </div>
          <div className="text-2xl font-bold text-red-300">{totalRejections}</div>
          <div className="text-xs text-red-400">{(100 - parseFloat(approvalRate)).toFixed(1)}% taxa</div>
        </div>

        <div className="bg-amber-500/10 rounded-lg p-3">
          <div className="text-xs text-amber-400 font-medium mb-1 flex items-center gap-1">
            <ArrowPathIcon className="w-3 h-3" />
            Duplicatas
          </div>
          <div className="text-2xl font-bold text-amber-200">{total_duplicates}</div>
          <div className="text-xs text-amber-400">{duplicateRate}% taxa</div>
        </div>
      </div>

      {/* Rejection Reasons */}
      {rejectionReasons.length > 0 && (
        <div>
          <h4 className="text-sm font-semibold text-slate-300 mb-3">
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
                      <span className="text-sm text-slate-400">
                        {count} ({percentage}%)
                      </span>
                    </div>
                    <div className="w-full bg-border rounded-full h-2">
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
        <div className="mt-4 p-3 bg-amber-500/10 border border-amber-500/20 rounded-lg">
          <div className="flex items-start gap-2">
            <div className="text-amber-400 font-bold text-lg">!</div>
            <div className="flex-1">
              <div className="text-sm font-semibold text-amber-300 mb-1">
                Nenhuma Aprovação em {total_runs} Runs
              </div>
              <div className="text-xs text-amber-400">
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
                          : rejectionReasons[0][0].includes('multi_timeframe')
                          ? 'Desative Multi-Timeframe ou verifique dados/cache dos outros timeframes'
                          : rejectionReasons[0][0].includes('data_quality')
                          ? 'Aumente Máx. Gap de Dados (horas) ou use dados com menos gaps'
                          : rejectionReasons[0][0].includes('filter_error')
                          ? 'Erro ao executar o filtro: veja o log do backend ou rejections_*.jsonl'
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
