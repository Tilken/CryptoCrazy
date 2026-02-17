/**
 * Lista de evoluções ativas / recentes.
 */

import React from 'react';
import { useAppStore } from '../../store/useAppStore';
import { TrashIcon } from '@heroicons/react/24/outline';

export default function ActiveEvolutions({ selectedTaskId, onSelectTask }) {
  const { evolutionTasks, clearCompletedTasks } = useAppStore();

  const tasks = Object.values(evolutionTasks || {})
    .sort((a, b) => (b.startedAt || 0) - (a.startedAt || 0)) // Most recent first
    .slice(0, 10); // Show max 10 tasks

  if (!tasks.length) {
    return null;
  }

  const getStatusColor = (status) => {
    switch (status) {
      case 'running':
        return 'bg-accent-500';
      case 'completed':
        return 'bg-emerald-500';
      case 'failed':
        return 'bg-red-500';
      case 'cancelled':
        return 'bg-slate-500';
      default:
        return 'bg-amber-500';
    }
  };

  const getStatusIcon = (status) => {
    switch (status) {
      case 'running':
        return '🔄';
      case 'completed':
        return '✅';
      case 'failed':
        return '❌';
      case 'cancelled':
        return '⛔';
      default:
        return '⏳';
    }
  };

  return (
    <div className="card">
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-sm font-semibold text-slate-100">Evoluções Ativas</h2>
        <button
          onClick={clearCompletedTasks}
          className="text-xs text-slate-500 hover:text-red-400 flex items-center gap-1"
          title="Limpar tarefas completadas"
        >
          <TrashIcon className="w-4 h-4" />
          Limpar
        </button>
      </div>
      <div className="space-y-2">
        {tasks.map((task) => {
          const progressPct = Math.round((task.progress || 0) * 100);
          const isSelected = task.id === selectedTaskId;

          return (
            <button
              key={task.id}
              onClick={() => onSelectTask && onSelectTask(task.id)}
              className={`w-full flex items-center justify-between text-sm text-left p-3 rounded-lg border-2 transition-all ${
                isSelected
                  ? 'border-accent-500/30 bg-accent-500/10'
                  : 'border-border hover:border-border-light hover:bg-card-hover'
              }`}
            >
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2">
                  <span className="text-lg">{getStatusIcon(task.status)}</span>
                  <div className="font-medium truncate text-slate-200">
                    {task.config?.symbol || task.symbol} ({task.config?.interval || task.interval})
                  </div>
                </div>
                <div className="text-xs text-slate-500 mt-1">
                  Status: {task.status || 'pending'} – Geração {task.current_generation || 0}
                  {task.config?.continuous_mode && (
                    <span className="ml-2 text-accent-400">
                      🔄 Mining: {task.approved_count || 0}/{task.config?.target_strategies || 0}
                    </span>
                  )}
                </div>
              </div>
              <div className="w-32 ml-4 flex-shrink-0">
                <div className="w-full bg-border rounded-full h-2 overflow-hidden">
                  <div
                    className={`h-2 rounded-full ${getStatusColor(task.status)}`}
                    style={{ width: `${progressPct}%` }}
                  />
                </div>
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}

