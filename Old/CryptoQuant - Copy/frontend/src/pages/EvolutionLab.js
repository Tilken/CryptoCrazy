/**
 * Evolution Lab - Interface para evolução genética
 */

import React, { useState, useEffect } from 'react';
import { useMutation, useQuery } from 'react-query';
import { useAppStore } from '../store/useAppStore';
import { useWebSocket } from '../hooks/useWebSocket';
import api from '../services/api';

// Components
import EvolutionConfig from '../components/Evolution/EvolutionConfig';
import EvolutionProgress from '../components/Evolution/EvolutionProgress';
import EvolutionResults from '../components/Evolution/EvolutionResults';
import ActiveEvolutions from '../components/Evolution/ActiveEvolutions';
import LoadingSpinner from '../components/Common/LoadingSpinner';

export default function EvolutionLab() {
  const {
    selectedSymbol,
    selectedInterval,
    evolutionTasks,
    addEvolutionTask,
    updateEvolutionTask,
  } = useAppStore();
  const { subscribe } = useWebSocket('user-123');

  const [config, setConfig] = useState({
    population_size: 100,
    n_generations: 50,
    train_split: 0.7,
    use_filters: true,
    min_sharpe: 0.5,
    min_trades_per_week: 1.0,
    validate_best: true,
    use_monte_carlo: true,
    monte_carlo_simulations: 100,
    // Continuous Mining
    continuous_mode: false,
    target_strategies: 10,
    auto_save: true,
  });

  const [activeTaskId, setActiveTaskId] = useState(null);

  // Helper: Parse mining stats from message
  const parseMiningStats = (message) => {
    if (!message || !message.includes('Mining:')) return {};

    const stats = {};

    // Extract: "Mining: 3/10 estratégias"
    const approvedMatch = message.match(/Mining:\s*(\d+)\/(\d+)/);
    if (approvedMatch) {
      stats.approved_count = parseInt(approvedMatch[1], 10);
      stats.target_strategies = parseInt(approvedMatch[2], 10);
    }

    // Extract: "Run 12"
    const runMatch = message.match(/Run\s+(\d+)/);
    if (runMatch) {
      stats.total_runs = parseInt(runMatch[1], 10);
    }

    // Extract: "Taxa: 25.0%"
    const rateMatch = message.match(/Taxa:\s+([\d.]+)%/);
    if (rateMatch) {
      stats.approval_rate = parseFloat(rateMatch[1]);
    }

    return stats;
  };

  // Start evolution mutation
  const startEvolutionMutation = useMutation(
    (evolutionConfig) =>
      api.evolution.start({
        symbol: selectedSymbol,
        interval: selectedInterval,
        days: 180,
        ...evolutionConfig,
      }),
    {
      onSuccess: (data) => {
        const taskId = data.task_id;
        setActiveTaskId(taskId);

        addEvolutionTask(taskId, {
          symbol: selectedSymbol,
          interval: selectedInterval,
          ...config,
        });
      },
      onError: (error) => {
        alert(`Erro ao iniciar evolução: ${error.detail || error.message}`);
      },
    },
  );

  // Subscribe to WebSocket updates for active task
  useEffect(() => {
    if (!activeTaskId) return;

    const unsubscribe = subscribe(`evolution:${activeTaskId}`, (data) => {
      const miningStats = parseMiningStats(data.message);

      updateEvolutionTask(activeTaskId, {
        status: data.status,
        progress: data.progress,
        current_generation: data.current_generation,
        best_fitness: data.best_fitness,
        message: data.message,
        result: data.result,
        config, // Pass config to progress component
        ...miningStats, // Add mining stats
      });
    });

    return unsubscribe;
  }, [activeTaskId, subscribe, updateEvolutionTask, config]);

  // Poll status fallback (se WebSocket falhar)
  useQuery(
    ['evolutionStatus', activeTaskId],
    () => api.evolution.getStatus(activeTaskId),
    {
      enabled: !!activeTaskId,
      refetchInterval: 2000, // Poll every 2 seconds
      onSuccess: (data) => {
        const miningStats = parseMiningStats(data.message);

        updateEvolutionTask(activeTaskId, {
          status: data.status,
          progress: data.progress,
          current_generation: data.current_generation,
          best_fitness: data.best_fitness,
          message: data.message,
          result: data.result,
          config, // Pass config to progress component
          ...miningStats, // Add mining stats
        });

        // Stop polling if completed or failed
        if (data.status === 'completed' || data.status === 'failed') {
          setActiveTaskId(null);
        }
      },
    },
  );

  const handleStartEvolution = () => {
    if (startEvolutionMutation.isLoading) return;

    let message = `Iniciar evolução genética?\n\n` +
      `Symbol: ${selectedSymbol}\n` +
      `Interval: ${selectedInterval}\n` +
      `População: ${config.population_size}\n` +
      `Gerações: ${config.n_generations}\n`;

    if (config.continuous_mode) {
      message += `\n🔄 CONTINUOUS MINING ATIVO\n` +
        `Target: ${config.target_strategies} estratégias aprovadas\n` +
        `Auto-save: ${config.auto_save ? 'Sim' : 'Não'}\n\n` +
        `O mining vai rodar em loop até atingir o target.\n` +
        `Isso pode levar vários minutos.`;
    } else {
      message += `\nIsso pode levar vários minutos.`;
    }

    const confirmed = window.confirm(message);

    if (confirmed) {
      startEvolutionMutation.mutate(config);
    }
  };

  const activeTask = activeTaskId ? evolutionTasks[activeTaskId] : null;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div>
        <h1 className="text-3xl font-bold text-gray-900">Evolution Lab</h1>
        <p className="text-gray-500 mt-1">
          Evolução genética de estratégias com validação rigorosa
        </p>
      </div>

      {/* Active evolutions */}
      <ActiveEvolutions />

      {/* Main content */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left - Configuration */}
        <div className="lg:col-span-1">
          <EvolutionConfig
            config={config}
            onChange={setConfig}
            onStart={handleStartEvolution}
            isRunning={!!activeTask && activeTask.status === 'running'}
            disabled={startEvolutionMutation.isLoading}
          />
        </div>

        {/* Right - Progress & Results */}
        <div className="lg:col-span-2 space-y-6">
          {/* Progress */}
          {activeTask && (
            <EvolutionProgress
              task={activeTask}
              onCancel={async () => {
                try {
                  await api.evolution.cancel(activeTaskId);
                } catch (e) {
                  // log silencioso, UI já marca como cancelado via polling/WS
                  console.error('Erro ao cancelar evolução', e);
                }
                setActiveTaskId(null);
              }}
            />
          )}

          {/* Results */}
          {activeTask && activeTask.status === 'completed' && activeTask.result && (
            <EvolutionResults result={activeTask.result} />
          )}

          {/* Empty state */}
          {!activeTask && (
            <div className="card text-center py-12">
              <div className="text-gray-400 mb-4">
                <svg
                  className="mx-auto h-12 w-12"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth={2}
                    d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z"
                  />
                </svg>
              </div>
              <h3 className="text-lg font-medium text-gray-900 mb-2">
                Nenhuma evolução ativa
              </h3>
              <p className="text-gray-500">
                Configure os parâmetros à esquerda e clique em &quot;Iniciar Evolução&quot;
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

