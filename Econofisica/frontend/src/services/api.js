import axios from 'axios';

// Em dev o Vite faz proxy de /api e /ws para o backend (vite.config.js). Usar /api evita 404 e CORS.
const BASE = import.meta.env.VITE_API_URL || '/api';

const api = axios.create({ baseURL: BASE, timeout: 30000 });

// ── Robôs ──────────────────────────────────────────────────────────────────

export const getRobots = () => api.get('/robots/').then(r => r.data);
export const getRobot = (id) => api.get(`/robots/${id}`).then(r => r.data);
export const createRobot = (data) => api.post('/robots/', data).then(r => r.data);
export const updateRobot = (id, data) => api.put(`/robots/${id}`, data).then(r => r.data);
export const deleteRobot = (id) => api.delete(`/robots/${id}`);

export const startRobot = (id) => api.post(`/robots/${id}/start`).then(r => r.data);
export const stopRobot = (id) => api.post(`/robots/${id}/stop`).then(r => r.data);
export const pauseRobot = (id) => api.post(`/robots/${id}/pause`).then(r => r.data);

export const getRobotTrades = (id, limit = 100) =>
  api.get(`/robots/${id}/trades`, { params: { limit } }).then(r => r.data);
export const getRobotLogs = (id, limit = 50) =>
  api.get(`/robots/${id}/logs`, { params: { limit } }).then(r => r.data);

// ── Dados de Mercado ───────────────────────────────────────────────────────

export const getSymbols = () => api.get('/data/symbols').then(r => r.data.symbols);
export const getKlines = (symbol, interval, limit = 200) =>
  api.get('/data/klines', { params: { symbol, interval, limit } }).then(r => r.data);
/** Klines da central (base 5m). Use como fallback quando Bybit direto falhar. */
export const getKlinesFromCentral = (symbol, interval, limit = 300) =>
  api.get('/data/klines-from-central', { params: { symbol, interval, limit } }).then(r => r.data);
export const getTicker = (symbol) =>
  api.get('/data/ticker', { params: { symbol } }).then(r => r.data);

// Central de dados (base 5m para Evolution) — dados da API Bybit; download de 2 anos pode levar 2–5 min
const DOWNLOAD_BASE_TIMEOUT_MS = 300000; // 5 min

export const dataCentralAPI = {
  downloadBase: (symbol, days) =>
    api.post('/data/download-base', { symbol: symbol || 'BTCUSDT', days: days ?? 730 }, { timeout: DOWNLOAD_BASE_TIMEOUT_MS }).then(r => r.data),
  status: (symbol) => api.get('/data/central-status', { params: { symbol: symbol || 'BTCUSDT' } }).then(r => r.data),
};

// ── Backtest ───────────────────────────────────────────────────────────────

export const runBacktest = (payload) =>
  api.post('/backtest/run', payload).then(r => r.data);

// ── Evolution Engine ───────────────────────────────────────────────────────

export const evolutionAPI = {
  start: (config) => api.post('/evolution/start', config).then(r => r.data),
  getStatus: (taskId) => api.get(`/evolution/${taskId}/status`).then(r => r.data),
  getResults: (taskId, topN = 10) => api.get(`/evolution/${taskId}/results`, { params: { top_n: topN } }).then(r => r.data),
  deploy: (taskId, genomeId, body) => api.post(`/evolution/${taskId}/deploy/${genomeId}`, body).then(r => r.data),
  cancel: (taskId) => api.post(`/evolution/${taskId}/cancel`).then(r => r.data),
  getHistory: () => api.get('/evolution/history').then(r => r.data),
  getActive: () => api.get('/evolution/active').then(r => r.data),
  // Portfolio
  startPortfolio: (config) => api.post('/evolution/portfolio/start', config, { timeout: 15000 }).then(r => r.data),
  getPortfolioStatus: (taskId) => api.get(`/evolution/portfolio/${taskId}/status`).then(r => r.data),
  getPortfolioResults: (taskId) => api.get(`/evolution/portfolio/${taskId}/results`).then(r => r.data),
  cancelPortfolio: (taskId) => api.post(`/evolution/portfolio/${taskId}/cancel`).then(r => r.data),
};

// ── WebSocket ──────────────────────────────────────────────────────────────

// WebSocket: em dev o Vite faz proxy de /ws para o backend; usar mesmo host que o front
const WS_BASE = import.meta.env.VITE_WS_URL || (typeof location !== 'undefined' ? `${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}` : 'ws://localhost:5173');

export const createWebSocket = (robotId = null) => {
  const url = robotId ? `${WS_BASE}/ws/${robotId}` : `${WS_BASE}/ws`;
  return new WebSocket(url);
};

/** Verifica se o backend está acessível (GET /api/health). Timeout 8s. */
export const checkBackend = async () => {
  const timeout = 8000;
  try {
    const r = await api.get('/health', { timeout });
    return r.data;
  } catch {
    return null;
  }
};

export default api;
