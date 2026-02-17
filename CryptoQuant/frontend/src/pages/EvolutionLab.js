/**
 * Evolution Lab - Interface para evolucao genetica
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
import CacheSelector from '../components/Evolution/CacheSelector';
import IndicatorSelector from '../components/Evolution/IndicatorSelector';
import FitnessChart from '../components/Evolution/FitnessChart';
import MultiTimeframeResults from '../components/Evolution/MultiTimeframeResults';
import RejectionStats from '../components/Evolution/RejectionStats';
import EvolutionPresets from '../components/Evolution/EvolutionPresets';
import LoadingSpinner from '../components/Common/LoadingSpinner';

export default function EvolutionLab() {
  const {
    selectedSymbol,
    selectedInterval,
    evolutionTasks,
    activeEvolutionIds,
    addEvolutionTask,
    updateEvolutionTask,
    removeEvolutionTask,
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
    max_indicators_per_strategy: 6,
    use_multi_timeframe: false,
    test_timeframes: ['1h'],
    continuous_mode: false,
    target_strategies: 10,
    auto_save: true,
    fitness_formula: 'sharpe_simple',
    max_allowed_data_gap_hours: 96.0,
  });

  const [selectedIndicators, setSelectedIndicators] = useState([]);
  const [localSymbol, setLocalSymbol] = useState(selectedSymbol);
  const [localInterval, setLocalInterval] = useState(selectedInterval);
  const [selectedTaskId, setSelectedTaskId] = useState(null);

  const parseMiningStats = (message) => {
    if (!message || !message.includes('Mining:')) return {};

    const stats = {};

    const approvedMatch = message.match(/Mining:\s*(\d+)\/(\d+)/);
    if (approvedMatch) {
      stats.approved_count = parseInt(approvedMatch[1], 10);
      stats.target_strategies = parseInt(approvedMatch[2], 10);
    }

    const runMatch = message.match(/Run\s+(\d+)/);
    if (runMatch) {
      stats.total_runs = parseInt(runMatch[1], 10);
    }

    const rateMatch = message.match(/Taxa:\s+([\d.]+)%/);
    if (rateMatch) {
      stats.approval_rate = parseFloat(rateMatch[1]);
    }

    return stats;
  };

  const startEvolutionMutation = useMutation(
    (evolutionConfig) =>
      api.evolution.start({
        symbol: localSymbol,
        interval: localInterval,
        days: 180,
        ...evolutionConfig,
      }),
    {
      onSuccess: (data) => {
        const taskId = data.task_id;

        addEvolutionTask(taskId, {
          symbol: localSymbol,
          interval: localInterval,
          ...config,
        });

        setSelectedTaskId(taskId);
      },
      onError: (error) => {
        alert(`Erro ao iniciar evolucao: ${error.detail || error.message}`);
      },
    },
  );

  useEffect(() => {
    if (!activeEvolutionIds || activeEvolutionIds.length === 0) return;

    const unsubscribers = activeEvolutionIds.map((taskId) => {
      return subscribe(`evolution:${taskId}`, (data) => {
        const miningStats = parseMiningStats(data.message);

        updateEvolutionTask(taskId, {
          status: data.status,
          progress: data.progress,
          current_generation: data.current_generation,
          best_fitness: data.best_fitness,
          avg_fitness: data.avg_fitness,
          fitness_history: data.fitness_history,
          message: data.message,
          result: data.result,
          ...miningStats,
        });
      });
    });

    return () => {
      unsubscribers.forEach((unsub) => unsub && unsub());
    };
  }, [activeEvolutionIds, subscribe, updateEvolutionTask]);

  const activeTasksQuery = useQuery(
    ['evolutionStatus', activeEvolutionIds],
    async () => {
      if (!activeEvolutionIds || activeEvolutionIds.length === 0) return null;

      const statusPromises = activeEvolutionIds.map(async (taskId) => {
        try {
          const data = await api.evolution.getStatus(taskId);
          return { taskId, data, error: null };
        } catch (error) {
          console.error(`Error fetching status for ${taskId}:`, error);
          const is404 = error?.status === 404 || error?.detail?.includes('not found');
          return { taskId, data: null, error: is404 ? '404' : 'other' };
        }
      });

      return Promise.all(statusPromises);
    },
    {
      enabled: activeEvolutionIds && activeEvolutionIds.length > 0,
      refetchInterval: 2000,
      onSuccess: (results) => {
        if (!results) return;

        results.forEach(({ taskId, data, error }) => {
          if (error === '404') {
            console.log(`Task ${taskId} not found (404), removing from active list`);
            removeEvolutionTask(taskId);
            return;
          }

          if (!data) return;

          const miningStats = parseMiningStats(data.message);

          updateEvolutionTask(taskId, {
            status: data.status,
            progress: data.progress,
            current_generation: data.current_generation,
            best_fitness: data.best_fitness,
            avg_fitness: data.avg_fitness,
            fitness_history: data.fitness_history,
            message: data.message,
            result: data.result,
            ...miningStats,
          });
        });
      },
    },
  );

  const handleStartEvolution = () => {
    if (startEvolutionMutation.isLoading) return;

    let message = `Iniciar evolucao genetica?\n\n` +
      `Symbol: ${localSymbol}\n` +
      `Interval: ${localInterval}\n` +
      `Populacao: ${config.population_size}\n` +
      `Geracoes: ${config.n_generations}\n` +
      `Indicadores: ${selectedIndicators.length}\n`;

    if (config.continuous_mode) {
      message += `\nCONTINUOUS MINING ATIVO\n` +
        `Target: ${config.target_strategies} estrategias aprovadas\n` +
        `Auto-save: ${config.auto_save ? 'Sim' : 'Nao'}\n\n` +
        `O mining vai rodar em loop ate atingir o target.\n` +
        `Isso pode levar varios minutos.`;
    } else {
      message += `\nIsso pode levar varios minutos.`;
    }

    const confirmed = window.confirm(message);

    if (confirmed) {
      startEvolutionMutation.mutate({
        ...config,
        symbol: localSymbol,
        interval: localInterval,
        indicators: selectedIndicators,
      });
    }
  };

  const handleCacheSelect = (symbol, interval) => {
    setLocalSymbol(symbol);
    setLocalInterval(interval);
  };

  const handleLoadPreset = (presetConfig) => {
    setConfig({ ...config, ...presetConfig });
  };

  const handleLoadIndicators = (presetIndicators) => {
    setSelectedIndicators(presetIndicators);
  };

  const displayTaskId = selectedTaskId || (activeEvolutionIds && activeEvolutionIds[activeEvolutionIds.length - 1]);
  const activeTask = displayTaskId ? evolutionTasks[displayTaskId] : null;

  useEffect(() => {
    if (!selectedTaskId && activeEvolutionIds && activeEvolutionIds.length > 0) {
      setSelectedTaskId(activeEvolutionIds[activeEvolutionIds.length - 1]);
    }
  }, [activeEvolutionIds, selectedTaskId]);

  const handleClearAll = () => {
    if (window.confirm('Limpar todas as evolucoes ativas? Isso vai remover todas as tasks em execucao.')) {
      activeEvolutionIds.forEach((taskId) => {
        removeEvolutionTask(taskId);
      });
    }
  };

  return (
    <div className="space-y-6 max-w-[1600px]">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold text-slate-100">Evolution Lab</h1>
          <p className="text-sm text-slate-500 mt-1">
            Evolucao genetica de estrategias com validacao rigorosa
          </p>
        </div>
        {activeEvolutionIds && activeEvolutionIds.length > 0 && (
          <button
            onClick={handleClearAll}
            className="btn btn-danger text-xs"
            title="Limpar todas as evolucoes ativas"
          >
            Limpar Tudo
          </button>
        )}
      </div>

      {/* Active evolutions */}
      <ActiveEvolutions
        selectedTaskId={selectedTaskId}
        onSelectTask={setSelectedTaskId}
      />

      {/* Main content */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left Sidebar - Cache & Indicators */}
        <div className="lg:col-span-3 space-y-4">
          <CacheSelector
            selectedSymbol={localSymbol}
            selectedInterval={localInterval}
            onSelect={handleCacheSelect}
          />

          <IndicatorSelector
            selectedIndicators={selectedIndicators}
            onChange={setSelectedIndicators}
          />
        </div>

        {/* Center - Configuration */}
        <div className="lg:col-span-3 space-y-4">
          <EvolutionPresets
            currentConfig={config}
            currentIndicators={selectedIndicators}
            onLoadPreset={handleLoadPreset}
            onLoadIndicators={handleLoadIndicators}
          />

          <EvolutionConfig
            config={config}
            onChange={setConfig}
            onStart={handleStartEvolution}
            isRunning={activeEvolutionIds && activeEvolutionIds.length > 0}
            disabled={startEvolutionMutation.isLoading}
          />
        </div>

        {/* Right - Progress & Results */}
        <div className="lg:col-span-6 space-y-4">
          {/* Progress */}
          {activeTask && (
            <EvolutionProgress
              task={activeTask}
              onCancel={async () => {
                try {
                  await api.evolution.cancel(displayTaskId);
                  updateEvolutionTask(displayTaskId, { status: 'cancelled' });
                } catch (e) {
                  console.error('Erro ao cancelar evolucao', e);
                }
              }}
            />
          )}

          {/* Fitness Chart */}
          {activeTask && activeTask.fitness_history && activeTask.fitness_history.length > 0 && (
            <FitnessChart
              evolutionData={activeTask.fitness_history}
              currentGeneration={activeTask.current_generation}
            />
          )}

          {/* Rejection Stats (running or completed so user sees why 0 approved) */}
          {activeTask && (activeTask.status === 'running' || activeTask.status === 'completed') && (
            <RejectionStats task={activeTask} />
          )}

          {/* Results */}
          {activeTask && activeTask.status === 'completed' && activeTask.result && (
            <EvolutionResults result={activeTask.result} />
          )}

          {/* Multi-Timeframe Results */}
          {activeTask && activeTask.result && activeTask.result.multi_timeframe_results && (
            <MultiTimeframeResults results={activeTask.result.multi_timeframe_results} />
          )}

          {/* Empty state */}
          {!activeTask && (
            <div className="card text-center py-16">
              <div className="mx-auto w-12 h-12 rounded-xl bg-accent-500/10 flex items-center justify-center mb-4">
                <svg
                  className="w-6 h-6 text-accent-400"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth={1.5}
                    d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z"
                  />
                </svg>
              </div>
              <h3 className="text-sm font-medium text-slate-300 mb-1">
                Nenhuma evolucao ativa
              </h3>
              <p className="text-xs text-slate-500">
                Configure os parametros e clique em &quot;Iniciar Evolucao&quot;
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
