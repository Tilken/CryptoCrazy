/**
 * Visualização de progresso em tempo real
 */

import React from 'react';
import { XMarkIcon } from '@heroicons/react/24/outline';

export default function EvolutionProgress({ task, onCancel }) {
  if (!task) return null;

  const { status, progress, current_generation, best_fitness, message } = task;

  // Progress percentage
  const progressPercent = Math.round((progress || 0) * 100);

  // Status color
  const statusColors = {
    pending: 'bg-slate-500',
    running: 'bg-accent-500',
    completed: 'bg-emerald-500',
    failed: 'bg-red-500',
    cancelled: 'bg-amber-500',
  };

  const statusColor = statusColors[status] || 'bg-slate-500';

  return (
    <div className="card">
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-sm font-semibold text-slate-100">Progresso da Evolução</h2>

        {status === 'running' && (
          <button
            onClick={onCancel}
            className="btn btn-secondary flex items-center space-x-2"
          >
            <XMarkIcon className="w-5 h-5" />
            <span>Cancelar</span>
          </button>
        )}
      </div>

      {/* Status badge */}
      <div className="mb-4">
        <span
          className={`inline-flex items-center px-3 py-1 rounded-full text-sm font-medium text-white ${statusColor}`}
        >
          {status ? status.toUpperCase() : 'PENDING'}
        </span>
      </div>

      {/* Progress bar */}
      <div className="mb-6">
        <div className="flex items-center justify-between text-sm text-slate-400 mb-2">
          <span>{message || 'Processando...'}</span>
          <span className="font-medium">{progressPercent}%</span>
        </div>

        <div className="w-full bg-border rounded-full h-3 overflow-hidden">
          <div
            className={`h-full transition-all duration-500 ${
              status === 'running' ? 'bg-accent-500 animate-pulse' : 'bg-emerald-500'
            }`}
            style={{ width: `${progressPercent}%` }}
          />
        </div>
      </div>

      {/* Metrics */}
      {status === 'running' && (
        <div className="grid grid-cols-2 gap-4">
          <div className="bg-surface rounded-lg p-4">
            <div className="text-sm text-slate-400 mb-1">Geração Atual</div>
            <div className="text-2xl font-bold text-slate-100">
              {current_generation || 0}
            </div>
          </div>

          <div className="bg-surface rounded-lg p-4">
            <div className="text-sm text-slate-400 mb-1">Melhor Fitness (in-sample)</div>
            <div className="text-2xl font-bold text-slate-100">
              {typeof best_fitness === 'number' ? best_fitness.toFixed(4) : '—'}
            </div>
            <p className="text-xs text-slate-500 mt-1">
              Aprovação exige filtros + validação; veja &quot;Estatísticas de Rejeição&quot; abaixo.
            </p>
          </div>
        </div>
      )}

      {/* Continuous Mining Stats */}
      {task.config?.continuous_mode && status === 'running' && (
        <div className="mt-4 bg-accent-500/10 border border-accent-500/20 rounded-lg p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-semibold text-accent-300 flex items-center">
              Mining Contínuo Ativo
            </h3>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <div className="text-xs text-accent-400 mb-1">Aprovadas</div>
              <div className="text-sm font-semibold text-accent-300">
                {task.approved_count || 0} / {task.config.target_strategies}
              </div>
            </div>

            <div>
              <div className="text-xs text-accent-400 mb-1">Total Runs</div>
              <div className="text-sm font-semibold text-accent-300">
                {task.total_runs || 0}
              </div>
            </div>

            <div>
              <div className="text-xs text-accent-400 mb-1">Taxa</div>
              <div className="text-sm font-semibold text-accent-300">
                {task.approval_rate
                  ? `${task.approval_rate.toFixed(1)}%`
                  : '—'}
              </div>
            </div>
          </div>

          {/* Progress bar para mining */}
          <div className="mt-3">
            <div className="flex items-center justify-between text-xs text-accent-400 mb-1">
              <span>Progresso do Mining</span>
              <span>
                {Math.round(
                  ((task.approved_count || 0) / (task.config.target_strategies || 1)) * 100,
                )}%
              </span>
            </div>
            <div className="w-full bg-accent-500/20 rounded-full h-2 overflow-hidden">
              <div
                className="h-full bg-accent-600 transition-all duration-500"
                style={{
                  width: `${Math.min(
                    100,
                    ((task.approved_count || 0) / (task.config.target_strategies || 1)) * 100,
                  )}%`,
                }}
              />
            </div>
          </div>
        </div>
      )}

      {/* Live log (optional) */}
      <div className="mt-4 max-h-40 overflow-y-auto bg-background text-emerald-400/70 rounded-lg p-3 font-mono text-xs border border-border">
        <div>
          [{new Date().toLocaleTimeString()}] {message || 'Aguardando updates...'}
        </div>
      </div>
    </div>
  );
}

