/**
 * API Client para backend CryptoQuant
 */

import axios from 'axios';

const API_BASE_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';

// Create axios instance (default timeout 30s)
const apiClient = axios.create({
  baseURL: `${API_BASE_URL}/api/v1`,
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Long-running client for endpoints that may take minutes (data downloads, evolution start)
const longClient = axios.create({
  baseURL: `${API_BASE_URL}/api/v1`,
  timeout: 300000, // 5 minutes
  headers: {
    'Content-Type': 'application/json',
  },
});

// Shared interceptor setup for both clients
const setupInterceptors = (client) => {
  client.interceptors.request.use(
    (config) => {
      const token = localStorage.getItem('auth_token');
      if (token) {
        config.headers.Authorization = `Bearer ${token}`;
      }
      return config;
    },
    (error) => Promise.reject(error),
  );

  client.interceptors.response.use(
    (response) => response.data,
    (error) => {
      if (error.response) {
        console.error('API Error:', error.response.data);
        return Promise.reject(error.response.data);
      } else if (error.request) {
        console.error('Network Error:', error.request);
        return Promise.reject({ detail: 'Network error. Please check your connection.' });
      } else {
        console.error('Error:', error.message);
        return Promise.reject({ detail: error.message });
      }
    },
  );
};

setupInterceptors(apiClient);
setupInterceptors(longClient);

// API methods
export const api = {
  // Data endpoints
  data: {
    fetch: (symbol, interval, days) =>
      apiClient.post('/data/fetch', { symbol, interval, days }),

    getRegime: (symbol, interval = '1h', lookback = 500) =>
      apiClient.get(`/data/regime/${symbol}`, { params: { interval, lookback } }),

    getOHLCV: (symbol, interval = '1h', limit = 500) =>
      apiClient.get(`/data/ohlcv/${symbol}`, { params: { interval, limit } }),

    // Cache endpoints
    getCacheStatus: () =>
      apiClient.get('/cache/status'),

    getFromCache: (symbol, interval, days) =>
      apiClient.post('/cache/get', { symbol, interval, days }),

    downloadAndCache: (symbol, interval, days) =>
      longClient.post('/cache/download', { symbol, interval, days }),

    /** Baixa 1m e constrói 5m, 15m, 1h, 4h, 1d por resample (recomendado). */
    download1mBuild: (payload) =>
      longClient.post('/cache/download-1m-build', payload),
  },

  // Evolution endpoints
  evolution: {
    start: (config) =>
      longClient.post('/evolution/start', config),

    getStatus: (taskId) =>
      apiClient.get(`/evolution/status/${taskId}`),

    cancel: (taskId) =>
      apiClient.delete(`/evolution/cancel/${taskId}`),
  },

  // Backtest endpoints
  backtest: {
    run: (strategyId, config) =>
      longClient.post('/backtest/run', { strategy_id: strategyId, ...config }),

    getResults: (backtestId) =>
      apiClient.get(`/backtest/results/${backtestId}`),

    listStrategies: () =>
      apiClient.get('/backtest/strategies').catch(() => []),
  },

  // Portfolio endpoints
  portfolio: {
    /** Optimize portfolio. Body: { strategy_ids: number[], method?, name?, ... } */
    optimize: (body) =>
      apiClient.post('/portfolio/optimize', {
        strategy_ids: Array.isArray(body?.strategy_ids) ? body.strategy_ids : [],
        ...body,
      }),

    getPerformance: (portfolioId) =>
      apiClient.get(`/portfolio/performance/${portfolioId}`),

    listMethods: () =>
      apiClient.get('/portfolio/methods').catch(() => ({ methods: [] })),

    /** List saved strategies (from evolution) for portfolio composition */
    listStrategies: (params) =>
      apiClient.get('/portfolio/strategies', { params }).catch(() => ({ strategies: [] })),
  },

  // Validation endpoints
  validation: {
    walkForward: (body) =>
      longClient.post('/validation/walk-forward', body),
  },

  // Cache endpoints (raw axios needed for DataManager)
  get: (url) => axios.get(`${API_BASE_URL}${url}`),
  post: (url, data) => axios.post(`${API_BASE_URL}${url}`, data),
  delete: (url) => axios.delete(`${API_BASE_URL}${url}`),
};

// Backwards-compatible named helpers (usados em alguns componentes antigos)
export const runBacktest = (body) => {
  const b = body || {};
  const id = b.strategy_id ?? b.strategy ?? 'sma_cross';
  const { strategy_id, strategy, ...rest } = b;
  return api.backtest.run(id, rest);
};

export const optimizePortfolio = (body) => {
  const b = body || {};
  const ids = b.strategy_ids ?? b.strategies ?? [];
  const strategy_ids = Array.isArray(ids) ? ids.map((x) => (typeof x === 'number' ? x : parseInt(String(x).trim(), 10))).filter((n) => !Number.isNaN(n)) : [];
  return api.portfolio.optimize({ ...b, strategy_ids });
};

export const listStrategies = () => api.backtest.listStrategies();
export const listOptimizationMethods = () => api.portfolio.listMethods();

/** Health is at root, not under /api/v1 */
export const healthCheck = () => {
  return axios.get(`${API_BASE_URL}/health`).then((res) => res.data);
};

export default api;
