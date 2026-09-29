/**
 * Estado global usando Zustand.
 *
 * Mantém:
 *   - Lista de robôs com status em tempo real
 *   - Conexão WebSocket global
 *   - Eventos recentes
 *   - Estado da Evolution Engine (persiste entre navegações)
 */
import { create } from 'zustand';
import { createWebSocket, evolutionAPI, factoryAPI } from '../services/api';

const useStore = create((set, get) => ({
  // ── Robôs ────────────────────────────────────────────────────────────────
  robots: [],
  setRobots: (robots) => set({ robots }),
  updateRobotStats: (robotId, stats) =>
    set((state) => ({
      robots: state.robots.map((r) =>
        r.id === robotId ? { ...r, realtime_stats: stats } : r
      ),
    })),

  // ── WebSocket ────────────────────────────────────────────────────────────
  ws: null,
  wsConnected: false,
  recentEvents: [],   // últimos N eventos recebidos
  _wsReconnectDelay: 1000,  // UI4 fix: exponential backoff

  connectWebSocket: () => {
    const existing = get().ws;
    if (existing && existing.readyState === WebSocket.OPEN) return;

    const ws = createWebSocket();

    ws.onopen = () => {
      set({ ws, wsConnected: true, _wsReconnectDelay: 1000 }); // UI4 fix: reset on success
      console.log('[WS] Conectado');
    };

    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        get()._handleWsMessage(msg);
      } catch (e) {
        // ignora mensagens não-JSON (pong, etc.)
      }
    };

    ws.onclose = () => {
      set({ wsConnected: false });
      // UI4 fix: exponential backoff (1s -> 2s -> 4s -> ... -> 30s max)
      const delay = get()._wsReconnectDelay;
      const maxDelay = 30000;
      console.log(`[WS] Desconectado — reconectando em ${delay/1000}s...`);
      set({ _wsReconnectDelay: Math.min(delay * 2, maxDelay) });
      setTimeout(() => get().connectWebSocket(), delay);
    };

    ws.onerror = (err) => {
      console.error('[WS] Erro:', err);
    };

    set({ ws });
  },

  disconnectWebSocket: () => {
    const ws = get().ws;
    if (ws) ws.close();
    set({ ws: null, wsConnected: false });
  },

  _handleWsMessage: (msg) => {
    const { event, robot_id, data } = msg;

    // Adiciona ao log de eventos recentes
    set((state) => ({
      recentEvents: [{ event, robot_id, data, ts: Date.now() }, ...state.recentEvents].slice(0, 100),
    }));

    if (event === 'robot_status' && robot_id) {
      get().updateRobotStats(robot_id, data);
    }
  },

  // ── Evolution Engine ─────────────────────────────────────────────────────
  // Estado persiste durante toda a sessão (troca de abas não afeta)
  evoTaskId: localStorage.getItem('evo_task_id') || null,
  evoStatus: null,
  evoFitnessHistory: [],
  evoPollInterval: null,

  startEvoPolling: (taskId) => {
    const existing = get().evoPollInterval;
    if (existing) clearInterval(existing);

    // Persiste taskId para sobreviver reload de página
    localStorage.setItem('evo_task_id', taskId);
    set({ evoTaskId: taskId, evoStatus: null, evoFitnessHistory: [] });

    const poll = setInterval(async () => {
      try {
        const res = await evolutionAPI.getStatus(taskId);
        set((state) => {
          // Acumula histórico de fitness sem duplicatas
          let hist = state.evoFitnessHistory;
          if (res.generation > 0 && !hist.some((p) => p.generation === res.generation)) {
            hist = [...hist, {
              generation: res.generation,
              best_fitness: res.best_fitness,
              avg_fitness: res.avg_fitness,
            }];
          }
          return { evoStatus: res, evoFitnessHistory: hist };
        });

        // Para o polling quando a evolução termina
        if (res.status === 'done' || res.status === 'error') {
          clearInterval(get().evoPollInterval);
          set({ evoPollInterval: null });
          // NÃO remove do localStorage — preserva resultados após F5
        }
      } catch (e) {
        if (e.response?.status === 404) {
          // Backend reiniciou e perdeu estado — limpa
          clearInterval(get().evoPollInterval);
          set({ evoPollInterval: null, evoTaskId: null, evoStatus: null, evoFitnessHistory: [] });
          localStorage.removeItem('evo_task_id');
        } else if (e.response?.status >= 500) {
          get().addToast('Erro ao consultar evolucao', 'warning');
        }
      }
    }, 3000);

    set({ evoPollInterval: poll });
  },

  stopEvoPolling: () => {
    const interval = get().evoPollInterval;
    if (interval) clearInterval(interval);
    set({ evoPollInterval: null, evoTaskId: null, evoStatus: null, evoFitnessHistory: [] });
    localStorage.removeItem('evo_task_id');
  },

  // ── Portfolio Evolution ──────────────────────────────────────────────────
  portfolioTaskId: localStorage.getItem('portfolio_task_id') || null,
  portfolioStatus: null,
  portfolioPollInterval: null,

  startPortfolioPolling: (taskId) => {
    const existing = get().portfolioPollInterval;
    if (existing) clearInterval(existing);

    localStorage.setItem('portfolio_task_id', taskId);
    set({ portfolioTaskId: taskId, portfolioStatus: null });

    const poll = setInterval(async () => {
      try {
        const res = await evolutionAPI.getPortfolioStatus(taskId);
        set({ portfolioStatus: res });

        if (res.status === 'done' || res.status === 'error') {
          clearInterval(get().portfolioPollInterval);
          set({ portfolioPollInterval: null });
          // NÃO remove do localStorage — preserva resultados após F5
        }
      } catch (e) {
        if (e.response?.status === 404) {
          // Backend reiniciou e perdeu estado — limpa
          clearInterval(get().portfolioPollInterval);
          set({ portfolioPollInterval: null, portfolioTaskId: null, portfolioStatus: null });
          localStorage.removeItem('portfolio_task_id');
        } else if (e.response?.status >= 500) {
          get().addToast('Erro ao consultar portfolio', 'warning');
        }
      }
    }, 4000);

    set({ portfolioPollInterval: poll });
  },

  stopPortfolioPolling: () => {
    const interval = get().portfolioPollInterval;
    if (interval) clearInterval(interval);
    set({ portfolioPollInterval: null, portfolioTaskId: null, portfolioStatus: null });
    localStorage.removeItem('portfolio_task_id');
  },

  // ── Alpha Factory ──────────────────────────────────────────────────────
  factoryTaskId: localStorage.getItem('factory_task_id') || null,
  factoryStatus: null,
  factoryLogs: [],
  factoryPollInterval: null,

  startFactoryPolling: (taskId) => {
    const existing = get().factoryPollInterval;
    if (existing) clearInterval(existing);

    localStorage.setItem('factory_task_id', taskId);
    set({ factoryTaskId: taskId, factoryStatus: null, factoryLogs: [] });

    const poll = setInterval(async () => {
      try {
        const data = await factoryAPI.getStatus(taskId);
        const logs = data.logs && Array.isArray(data.logs)
          ? data.logs
          : get().factoryLogs;
        set({ factoryStatus: data, factoryLogs: logs });

        if (data.status === 'done' || data.status === 'error') {
          clearInterval(get().factoryPollInterval);
          set({ factoryPollInterval: null });
        }
      } catch (e) {
        if (e.response?.status === 404) {
          clearInterval(get().factoryPollInterval);
          set({ factoryPollInterval: null, factoryTaskId: null, factoryStatus: null, factoryLogs: [] });
          localStorage.removeItem('factory_task_id');
        }
      }
    }, 3000);

    set({ factoryPollInterval: poll });
  },

  stopFactoryPolling: () => {
    const interval = get().factoryPollInterval;
    if (interval) clearInterval(interval);
    set({ factoryPollInterval: null, factoryTaskId: null, factoryStatus: null, factoryLogs: [] });
    localStorage.removeItem('factory_task_id');
  },

  // ── Downloads Ativos (Asset Manager / Data Central) ─────────────────────
  // Formato: { [symbol]: { status: 'downloading' | 'done' | 'error', progress?: number } }
  activeDownloads: {},

  setDownloadStatus: (symbol, statusObj) =>
    set((state) => ({
      activeDownloads: { ...state.activeDownloads, [symbol]: statusObj },
    })),

  clearDownload: (symbol) =>
    set((state) => {
      const next = { ...state.activeDownloads };
      delete next[symbol];
      return { activeDownloads: next };
    }),

  // ── Portfólio & Backtest (Indicadores de Atividade) ───────────────────
  isBacktesting: false,
  setBacktesting: (val) => set({ isBacktesting: val }),
  
  isArchitecting: false,
  setArchitecting: (val) => set({ isArchitecting: val }),

  // ── Toasts (notificacoes) ────────────────────────────────────────────────
  toasts: [],
  addToast: (message, type = 'info', duration = 5000) => set((state) => ({
    toasts: [...state.toasts, { id: Date.now() + Math.random(), message, type, duration }].slice(-5),
  })),
  removeToast: (id) => set((state) => ({
    toasts: state.toasts.filter(t => t.id !== id),
  })),

  // ── UI ───────────────────────────────────────────────────────────────────
  sidebarOpen: true,
  toggleSidebar: () => set((s) => ({ sidebarOpen: !s.sidebarOpen })),
}));

export default useStore;
