import React, { useState, useEffect } from 'react';
import { healthCheck } from '../../services/api';

export default function LiveMonitor() {
  const [apiStatus, setApiStatus] = useState(null);
  const [wsConnected, setWsConnected] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const check = async () => {
      try {
        const res = await healthCheck();
        if (!cancelled) setApiStatus(res.data);
      } catch {
        if (!cancelled) setApiStatus(null);
      }
    };
    check();
    const t = setInterval(check, 10000);
    return () => {
      cancelled = true;
      clearInterval(t);
    };
  }, []);

  useEffect(() => {
    const wsUrl = (process.env.REACT_APP_API_URL || 'http://localhost:8000').replace(/^http/, 'ws');
    const ws = new WebSocket(`${wsUrl}/ws/live-monitor`);
    ws.onopen = () => setWsConnected(true);
    ws.onclose = () => setWsConnected(false);
    ws.onerror = () => setWsConnected(false);
    return () => ws.close();
  }, []);

  return (
    <div className="card">
      <h2>Live Monitor</h2>
      <p className="text-slate-400 text-sm mb-4">
        Status da API e WebSocket para updates em tempo real.
      </p>
      <div className="space-y-2">
        <p>
          API:{' '}
          {apiStatus ? (
            <span className="text-green-400">
              {apiStatus.status} (v{apiStatus.version})
            </span>
          ) : (
            <span className="text-red-400">Offline</span>
          )}
        </p>
        <p>
          WebSocket:{' '}
          {wsConnected ? (
            <span className="text-green-400">Conectado</span>
          ) : (
            <span className="text-amber-400">Desconectado</span>
          )}
        </p>
      </div>
    </div>
  );
}
