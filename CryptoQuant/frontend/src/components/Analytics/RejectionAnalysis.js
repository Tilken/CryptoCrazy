/**
 * Análise de Padrões de Rejeição
 * Usa ML para analisar estratégias rejeitadas e sugerir melhorias
 */

import React, { useState } from 'react';
import { useQuery, useMutation } from 'react-query';
import api from '../../services/api';
import {
  ChartBarIcon,
  LightBulbIcon,
  ArrowPathIcon,
  DocumentArrowDownIcon,
} from '@heroicons/react/24/outline';

export default function RejectionAnalysis({ currentConfig, onApplySuggestion }) {
  const [showDetails, setShowDetails] = useState(false);

  // Fetch rejection analysis
  const {
    data: analysis,
    isLoading,
    refetch,
  } = useQuery('rejectionAnalysis', async () => {
    const response = await api.get('/analytics/rejections/analyze');
    return response.data.analysis;
  });

  // Get config suggestions
  const suggestionMutation = useMutation(
    (config) => api.post('/analytics/rejections/suggest-config', { current_config: config }),
    {
      onSuccess: (data) => {
        console.log('Suggestions received:', data.data.suggestions);
      },
    }
  );

  // Export report
  const exportMutation = useMutation(() => api.get('/analytics/rejections/export'), {
    onSuccess: () => {
      alert('Relatório exportado com sucesso!');
    },
  });

  if (isLoading) {
    return (
      <div className="bg-white rounded-lg shadow-sm border border-gray-200 p-6">
        <div className="flex items-center justify-center h-32">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-blue-600"></div>
        </div>
      </div>
    );
  }

  if (!analysis || analysis.total_rejections === 0) {
    return (
      <div className="bg-white rounded-lg shadow-sm border border-gray-200 p-6">
        <h3 className="text-lg font-semibold text-gray-900 mb-4 flex items-center gap-2">
          <ChartBarIcon className="w-5 h-5" />
          Análise de Rejeições
        </h3>
        <div className="text-center text-gray-500 py-8">
          <p>Nenhuma rejeição registrada ainda.</p>
          <p className="text-sm mt-2">Execute evoluções para coletar dados.</p>
        </div>
      </div>
    );
  }

  const { rejection_types, recommendations, common_patterns, metric_thresholds } = analysis;

  return (
    <div className="space-y-4">
      {/* Main Analysis Card */}
      <div className="bg-white rounded-lg shadow-sm border border-gray-200 p-6">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-lg font-semibold text-gray-900 flex items-center gap-2">
            <ChartBarIcon className="w-5 h-5" />
            Análise de Rejeições
          </h3>
          <div className="flex items-center gap-2">
            <button
              onClick={() => refetch()}
              className="p-2 text-gray-500 hover:text-blue-600 rounded-lg hover:bg-blue-50"
              title="Recarregar"
            >
              <ArrowPathIcon className="w-5 h-5" />
            </button>
            <button
              onClick={() => exportMutation.mutate()}
              className="p-2 text-gray-500 hover:text-green-600 rounded-lg hover:bg-green-50"
              title="Exportar Relatório"
            >
              <DocumentArrowDownIcon className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Summary */}
        <div className="grid grid-cols-2 gap-4 mb-6">
          <div className="bg-gray-50 rounded-lg p-4">
            <div className="text-sm text-gray-500 mb-1">Total de Rejeições</div>
            <div className="text-2xl font-bold text-gray-900">{analysis.total_rejections}</div>
          </div>
          <div className="bg-gray-50 rounded-lg p-4">
            <div className="text-sm text-gray-500 mb-1">Motivo Principal</div>
            <div className="text-lg font-semibold text-gray-900 capitalize">
              {rejection_types.most_common?.replace('_', ' ')}
            </div>
          </div>
        </div>

        {/* Rejection Types Distribution */}
        <div className="mb-6">
          <h4 className="text-sm font-semibold text-gray-700 mb-3">Distribuição por Tipo</h4>
          <div className="space-y-2">
            {Object.entries(rejection_types.distribution).map(([type, data]) => (
              <div key={type} className="flex items-center gap-3">
                <div className="w-32 text-sm text-gray-600 capitalize">
                  {type.replace('_', ' ')}
                </div>
                <div className="flex-1 bg-gray-200 rounded-full h-6 relative overflow-hidden">
                  <div
                    className="bg-gradient-to-r from-red-500 to-red-600 h-full rounded-full flex items-center justify-end px-2"
                    style={{ width: `${data.percentage}%` }}
                  >
                    <span className="text-xs font-semibold text-white">{data.percentage}%</span>
                  </div>
                </div>
                <div className="w-16 text-sm text-gray-500 text-right">{data.count}</div>
              </div>
            ))}
          </div>
        </div>

        {/* Recommendations */}
        {recommendations && recommendations.length > 0 && (
          <div className="border-t border-gray-200 pt-4">
            <h4 className="text-sm font-semibold text-gray-700 mb-3 flex items-center gap-2">
              <LightBulbIcon className="w-5 h-5 text-yellow-500" />
              Recomendações
            </h4>
            <div className="space-y-2">
              {recommendations.map((rec, idx) => (
                <div key={idx} className="bg-yellow-50 border border-yellow-200 rounded-lg p-3">
                  <p className="text-sm text-gray-700">{rec}</p>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Toggle Details */}
        <button
          onClick={() => setShowDetails(!showDetails)}
          className="mt-4 text-sm text-blue-600 hover:text-blue-700 font-medium"
        >
          {showDetails ? 'Ocultar Detalhes' : 'Ver Detalhes'}
        </button>
      </div>

      {/* Detailed Patterns */}
      {showDetails && common_patterns && common_patterns.length > 0 && (
        <div className="bg-white rounded-lg shadow-sm border border-gray-200 p-6">
          <h4 className="text-sm font-semibold text-gray-700 mb-4">Padrões Identificados</h4>
          <div className="space-y-3">
            {common_patterns.map((pattern, idx) => (
              <div key={idx} className="border-l-4 border-orange-500 pl-4 py-2">
                <div className="font-medium text-gray-900 mb-1">{pattern.description}</div>
                <div className="text-sm text-gray-600 mb-2">
                  Frequência: {pattern.frequency} ocorrências
                </div>
                <div className="text-sm text-blue-600 italic">{pattern.suggestion}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Metric Thresholds */}
      {showDetails && metric_thresholds && (
        <div className="bg-white rounded-lg shadow-sm border border-gray-200 p-6">
          <h4 className="text-sm font-semibold text-gray-700 mb-4">Análise de Métricas</h4>
          <div className="grid grid-cols-2 gap-4">
            {Object.entries(metric_thresholds).map(([metric, stats]) => (
              <div key={metric} className="bg-gray-50 rounded-lg p-4">
                <div className="text-sm font-medium text-gray-900 mb-2 capitalize">
                  {metric.replace('_', ' ')}
                </div>
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div>
                    <span className="text-gray-500">Média:</span>{' '}
                    <span className="font-semibold">{stats.mean}</span>
                  </div>
                  <div>
                    <span className="text-gray-500">Mediana:</span>{' '}
                    <span className="font-semibold">{stats.median}</span>
                  </div>
                  <div>
                    <span className="text-gray-500">Min:</span>{' '}
                    <span className="font-semibold">{stats.min}</span>
                  </div>
                  <div>
                    <span className="text-gray-500">Max:</span>{' '}
                    <span className="font-semibold">{stats.max}</span>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Config Suggestions */}
      <div className="bg-white rounded-lg shadow-sm border border-gray-200 p-6">
        <h4 className="text-sm font-semibold text-gray-700 mb-4">Sugestões de Configuração</h4>
        <button
          onClick={() => suggestionMutation.mutate(currentConfig)}
          disabled={suggestionMutation.isLoading}
          className="btn-primary w-full"
        >
          {suggestionMutation.isLoading ? 'Analisando...' : 'Gerar Sugestões de Ajustes'}
        </button>

        {suggestionMutation.data && (
          <div className="mt-4 space-y-3">
            {Object.entries(suggestionMutation.data.data.suggestions.suggestions || {}).map(
              ([param, suggestion]) => (
                <div key={param} className="bg-blue-50 border border-blue-200 rounded-lg p-4">
                  <div className="flex items-center justify-between mb-2">
                    <span className="font-medium text-gray-900 capitalize">
                      {param.replace('_', ' ')}
                    </span>
                    <button
                      onClick={() => onApplySuggestion && onApplySuggestion(param, suggestion.suggested)}
                      className="text-xs bg-blue-600 text-white px-3 py-1 rounded-md hover:bg-blue-700"
                    >
                      Aplicar
                    </button>
                  </div>
                  <div className="text-sm text-gray-700 space-y-1">
                    <div>
                      Atual: <span className="font-semibold">{suggestion.current}</span> →
                      Sugerido: <span className="font-semibold text-blue-600">{suggestion.suggested}</span>
                    </div>
                    <div className="text-xs text-gray-600 italic">{suggestion.reason}</div>
                  </div>
                </div>
              )
            )}
          </div>
        )}
      </div>
    </div>
  );
}
