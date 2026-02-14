/**
 * Lista de evoluções ativas / recentes.
 */

import React from 'react';
import { useAppStore } from '../../store/useAppStore';

export default function ActiveEvolutions() {
  const evolutionTasks = useAppStore((s) => s.evolutionTasks);

  const tasks = Object.values(evolutionTasks || {}).sort((a, b) =>
    (a.id || '').localeCompare(b.id || ''),
  );

  if (!tasks.length) {
    return null;
  }

  return (
    <div className="card">
      <h2 className="text-lg font-semibold mb-3">Evoluções Recentes</h2>
      <div className="space-y-2">
        {tasks.map((task) => {
          const progressPct = Math.round((task.progress || 0) * 100);
          return (
            <div
              key={task.id}
              className="flex items-center justify-between text-sm text-gray-700"
            >
              <div className="flex-1">
                <div className="font-medium">
                  {task.config?.symbol || task.symbol} ({task.config?.interval || task.interval})
                </div>
                <div className="text-xs text-gray-500">
                  Status: {task.status || 'pending'} – Geração {task.current_generation || 0}
                </div>
              </div>
              <div className="w-32 ml-4">
                <div className="w-full bg-gray-200 rounded-full h-2 overflow-hidden">
                  <div
                    className="h-2 rounded-full bg-primary-500"
                    style={{ width: `${progressPct}%` }}
                  />
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

