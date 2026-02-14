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
              },
            },
          })),

        updateEvolutionTask: (taskId, updates) =>
          set((state) => ({
            evolutionTasks: {
              ...state.evolutionTasks,
              [taskId]: {
                ...state.evolutionTasks[taskId],
                ...updates,
              },
            },
          })),

        removeEvolutionTask: (taskId) =>
          set((state) => {
            const { [taskId]: removed, ...rest } = state.evolutionTasks;
            return { evolutionTasks: rest };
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
        partialize: (state) => ({
          selectedSymbol: state.selectedSymbol,
          selectedInterval: state.selectedInterval,
          sidebarOpen: state.sidebarOpen,
        }),
      },
    ),
  ),
);

