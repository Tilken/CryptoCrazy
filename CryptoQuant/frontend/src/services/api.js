/**
 * API Client para backend CryptoQuant
 */

import axios from 'axios';

const API_BASE_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';

// Create axios instance
const apiClient = axios.create({
  baseURL: `${API_BASE_URL}/api/v1`,
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Request interceptor
apiClient.interceptors.request.use(
  (config) => {
    // Add auth token if exists
    const token = localStorage.getItem('auth_token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error),
);

// Response interceptor
apiClient.interceptors.response.use(
  (response) => response.data,
  (error) => {
    if (error.response) {
      // Server responded with error
      console.error('API Error:', error.response.data);
      return Promise.reject(error.response.data);
    } else if (error.request) {
      // No response received
      console.error('Network Error:', error.request);
      return Promise.reject({ detail: 'Network error. Please check your connection.' });
    } else {
      console.error('Error:', error.message);
      return Promise.reject({ detail: error.message });
    }
  },
);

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
      apiClient.post('/cache/download', { symbol, interval, days }),
  },

  // Evolution endpoints
  evolution: {
    start: (config) =>
      apiClient.post('/evolution/start', config),

    getStatus: (taskId) =>
      apiClient.get(`/evolution/status/${taskId}`),

    cancel: (taskId) =>
      apiClient.delete(`/evolution/cancel/${taskId}`),
  },

  // Backtest endpoints
  backtest: {
    run: (strategyId, config) =>
      apiClient.post('/backtest/run', { strategy_id: strategyId, ...config }),

    getResults: (backtestId) =>
      apiClient.get(`/backtest/results/${backtestId}`),
  },

  // Portfolio endpoints
  portfolio: {
    optimize: (strategies, config) =>
      apiClient.post('/portfolio/optimize', { strategies, ...config }),

    getPerformance: (portfolioId) =>
      apiClient.get(`/portfolio/performance/${portfolioId}`),
  },

  // Cache endpoints (raw axios needed for DataManager)
  get: (url) => axios.get(`${API_BASE_URL}${url}`),
  post: (url, data) => axios.post(`${API_BASE_URL}${url}`, data),
  delete: (url) => axios.delete(`${API_BASE_URL}${url}`),
};

// Backwards-compatible named helpers (usados em alguns componentes antigos)
export const runBacktest = (body) => {
  const { strategy_id, ...rest } = body || {};
  return api.backtest.run(strategy_id, rest);
};

export const optimizePortfolio = (body) => {
  return api.portfolio.optimize(body.strategies, body);
};

export const healthCheck = () => {
  return apiClient.get('/health');
};

export default api;
