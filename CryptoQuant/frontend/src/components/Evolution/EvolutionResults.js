/**
 * Exibição de resultados da evolução
 */

import React from 'react';
import {
  CheckCircleIcon,
  XCircleIcon,
  ChartBarIcon,
  BeakerIcon,
  ShieldCheckIcon,
} from '@heroicons/react/24/outline';

export default function EvolutionResults({ result }) {
  if (!result) return null;

  const {
    best_train_fitness,
    best_test_fitness,
    generation,
    passed_filters,
    validation_passed,
    // Continuous Mining fields
    approved_count,
    total_runs,
    approval_rate,
    best_fitness_overall,
    saved_strategy_ids,
  } = result;

  // Check if this is a continuous mining result
  const isContinuousMining = typeof approved_count === 'number';

  // Overall success
  const success =
    passed_filters && validation_passed && typeof best_test_fitness === 'number'
      ? best_test_fitness > 0.5
      : false;

  return (
    <div className="card">
      <div className="flex items-center justify-between mb-6">
        <h2 className="text-xl font-semibold">
          {isContinuousMining ? 'Resultados do Mining' : 'Resultados'}
        </h2>

        {isContinuousMining ? (
          <div className="flex items-center space-x-2 text-blue-600">
            <CheckCircleIcon className="w-6 h-6" />
            <span className="font-medium">Mining Concluído</span>
          </div>
        ) : success ? (
          <div className="flex items-center space-x-2 text-green-600">
            <CheckCircleIcon className="w-6 h-6" />
            <span className="font-medium">Aprovada</span>
          </div>
        ) : (
          <div className="flex items-center space-x-2 text-red-600">
            <XCircleIcon className="w-6 h-6" />
            <span className="font-medium">Reprovada</span>
          </div>
        )}
      </div>

      {/* Continuous Mining Summary */}
      {isContinuousMining && (
        <div className="bg-gradient-to-br from-green-50 to-blue-50 border-2 border-green-300 rounded-lg p-6 mb-6">
          <div className="flex items-center space-x-2 mb-4">
            <CheckCircleIcon className="w-6 h-6 text-green-600" />
            <h3 className="text-lg font-semibold text-green-900">
              Mining Completo - {approved_count} Estratégias Salvas!
            </h3>
          </div>

          <div className="grid grid-cols-4 gap-4 mb-4">
            <div className="bg-white rounded-lg p-3 shadow-sm">
              <div className="text-xs text-gray-600 mb-1">Estratégias Aprovadas</div>
              <div className="text-2xl font-bold text-green-600">{approved_count}</div>
            </div>

            <div className="bg-white rounded-lg p-3 shadow-sm">
              <div className="text-xs text-gray-600 mb-1">Total de Runs</div>
              <div className="text-2xl font-bold text-blue-600">{total_runs}</div>
            </div>

            <div className="bg-white rounded-lg p-3 shadow-sm">
              <div className="text-xs text-gray-600 mb-1">Taxa de Aprovação</div>
              <div className="text-2xl font-bold text-purple-600">
                {approval_rate ? `${approval_rate.toFixed(1)}%` : '—'}
              </div>
            </div>

            <div className="bg-white rounded-lg p-3 shadow-sm">
              <div className="text-xs text-gray-600 mb-1">Melhor Fitness</div>
              <div className="text-2xl font-bold text-orange-600">
                {best_fitness_overall ? best_fitness_overall.toFixed(4) : '—'}
              </div>
            </div>
          </div>

          {saved_strategy_ids && saved_strategy_ids.length > 0 && (
            <div className="bg-white rounded-lg p-3 shadow-sm">
              <div className="text-xs text-gray-600 mb-2">
                IDs das Estratégias Salvas
              </div>
              <div className="flex flex-wrap gap-2">
                {saved_strategy_ids.map((id) => (
                  <span
                    key={id}
                    className="px-2 py-1 bg-green-100 text-green-800 text-xs font-medium rounded"
                  >
                    #{id}
                  </span>
                ))}
              </div>
            </div>
          )}

          <div className="mt-4 text-sm text-green-800">
            ✓ Todas as estratégias foram validadas e salvas no banco de dados.
          </div>
        </div>
      )}

      {/* Metrics (only for single evolution) */}
      {!isContinuousMining && (
      <div className="grid grid-cols-3 gap-4 mb-6">
        <div className="bg-gray-50 rounded-lg p-4">
          <div className="flex items-center space-x-2 text-gray-600 mb-2">
            <ChartBarIcon className="w-5 h-5" />
            <span className="text-sm">Fitness (Train)</span>
          </div>
          <div className="text-2xl font-bold text-gray-900">
            {typeof best_train_fitness === 'number'
              ? best_train_fitness.toFixed(4)
              : '—'}
          </div>
        </div>

        <div className="bg-gray-50 rounded-lg p-4">
          <div className="flex items-center space-x-2 text-gray-600 mb-2">
            <ChartBarIcon className="w-5 h-5" />
            <span className="text-sm">Fitness (Test)</span>
          </div>
          <div className="text-2xl font-bold text-gray-900">
            {typeof best_test_fitness === 'number'
              ? best_test_fitness.toFixed(4)
              : '—'}
          </div>
        </div>

        <div className="bg-gray-50 rounded-lg p-4">
          <div className="flex items-center space-x-2 text-gray-600 mb-2">
            <BeakerIcon className="w-5 h-5" />
            <span className="text-sm">Gerações</span>
          </div>
          <div className="text-2xl font-bold text-gray-900">
            {generation != null ? generation : '—'}
          </div>
        </div>
      </div>
      )}

      {/* Validation checks (only for single evolution) */}
      {!isContinuousMining && (
      <div className="space-y-3">
        <h3 className="text-sm font-medium text-gray-700 mb-2">Validações</h3>

        <div
          className={`flex items-center space-x-3 p-3 rounded-lg ${
            passed_filters ? 'bg-green-50' : 'bg-red-50'
          }`}
        >
          {passed_filters ? (
            <CheckCircleIcon className="w-5 h-5 text-green-600 flex-shrink-0" />
          ) : (
            <XCircleIcon className="w-5 h-5 text-red-600 flex-shrink-0" />
          )}
          <span
            className={`text-sm ${
              passed_filters ? 'text-green-800' : 'text-red-800'
            }`}
          >
            Filtros de Física (Hurst + Entropy)
          </span>
        </div>

        <div
          className={`flex items-center space-x-3 p-3 rounded-lg ${
            validation_passed ? 'bg-green-50' : 'bg-red-50'
          }`}
        >
          {validation_passed ? (
            <CheckCircleIcon className="w-5 h-5 text-green-600 flex-shrink-0" />
          ) : (
            <XCircleIcon className="w-5 h-5 text-red-600 flex-shrink-0" />
          )}
          <span
            className={`text-sm ${
              validation_passed ? 'text-green-800' : 'text-red-800'
            }`}
          >
            Validação Estatística (CPCV + DSR)
          </span>
        </div>

        <div
          className={`flex items-center space-x-3 p-3 rounded-lg ${
            typeof best_test_fitness === 'number' && best_test_fitness > 0.5
              ? 'bg-green-50'
              : 'bg-red-50'
          }`}
        >
          {typeof best_test_fitness === 'number' && best_test_fitness > 0.5 ? (
            <CheckCircleIcon className="w-5 h-5 text-green-600 flex-shrink-0" />
          ) : (
            <XCircleIcon className="w-5 h-5 text-red-600 flex-shrink-0" />
          )}
          <span
            className={`text-sm ${
              typeof best_test_fitness === 'number' && best_test_fitness > 0.5
                ? 'text-green-800'
                : 'text-red-800'
            }`}
          >
            Out-of-Sample (Sharpe &gt; 0.5)
          </span>
        </div>
      </div>
      )}

      {/* Actions */}
      <div className="mt-6 flex space-x-3">
        <button type="button" className="btn btn-primary flex-1">
          Ver Detalhes Completos
        </button>
        {success && (
          <button type="button" className="btn btn-secondary flex-1">
            Adicionar ao Portfólio
          </button>
        )}
      </div>
    </div>
  );
}

