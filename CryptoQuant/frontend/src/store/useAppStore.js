/**
 * Global state management com Zustand
 */

import create from 'zustand';
import { devtools, persist } from 'zustand/middleware';

export const useAppStore = create(
  devtools(
    persist(
      (set, get) => ({
        // Market data
        selectedSymbol: 'BTCUSDT',
        selectedInterval: '1h',
        marketData: null,
        regime: null,

        setSymbol: (symbol) => set({ selectedSymbol: symbol }),
        setInterval: (interval) => set({ selectedInterval: interval }),
        setMarketData: (data) => set({ marketData: data }),
        setRegime: (regime) => set({ regime }),

        // Evolution
        evolutionTasks: {},
        activeEvolutionIds: [], // Array of active evolution task IDs

        addEvolutionTask: (taskId, config) =>
          set((state) => ({
            evolutionTasks: {
              ...state.evolutionTasks,
              [taskId]: {
                id: taskId,
                config,
                status: 'pending',
                progress: 0,
                result: null,
                startedAt: Date.now(),
              },
            },
            activeEvolutionIds: [...state.activeEvolutionIds, taskId],
          })),

        updateEvolutionTask: (taskId, updates) =>
          set((state) => {
            const task = state.evolutionTasks[taskId];
            const newStatus = updates.status;

            // Remove from active list if completed, failed, or cancelled
            const shouldRemoveFromActive =
              newStatus === 'completed' || newStatus === 'failed' || newStatus === 'cancelled';

            return {
              evolutionTasks: {
                ...state.evolutionTasks,
                [taskId]: {
                  ...task,
                  ...updates,
                },
              },
              activeEvolutionIds: shouldRemoveFromActive
                ? state.activeEvolutionIds.filter((id) => id !== taskId)
                : state.activeEvolutionIds,
            };
          }),

        removeEvolutionTask: (taskId) =>
          set((state) => {
            const { [taskId]: removed, ...rest } = state.evolutionTasks;
            return {
              evolutionTasks: rest,
              activeEvolutionIds: state.activeEvolutionIds.filter((id) => id !== taskId),
            };
          }),

        clearCompletedTasks: () =>
          set((state) => {
            const activeTasks = {};
            Object.entries(state.evolutionTasks).forEach(([id, task]) => {
              if (task.status === 'running' || task.status === 'pending') {
                activeTasks[id] = task;
              }
            });
            return { evolutionTasks: activeTasks };
          }),

        // Strategies
        strategies: [],

        addStrategy: (strategy) =>
          set((state) => ({
            strategies: [...state.strategies, strategy],
          })),

        removeStrategy: (strategyId) =>
          set((state) => ({
            strategies: state.strategies.filter((s) => s.id !== strategyId),
          })),

        // Portfolio
        portfolio: null,

        setPortfolio: (portfolio) => set({ portfolio }),

        // UI state
        sidebarOpen: true,

        toggleSidebar: () => set((state) => ({ sidebarOpen: !state.sidebarOpen })),
      }),
      {
        name: 'cryptoquant-storage',
        // Do NOT persist evolutionTasks: they grow unbounded (fitness_history) and cause QuotaExceededError.
        // activeEvolutionIds is persisted so after refresh we can still poll and refill evolutionTasks in memory.
        partialize: (state) => ({
          selectedSymbol: state.selectedSymbol,
          selectedInterval: state.selectedInterval,
          sidebarOpen: state.sidebarOpen,
          activeEvolutionIds: state.activeEvolutionIds,
        }),
      },
    ),
  ),
);

