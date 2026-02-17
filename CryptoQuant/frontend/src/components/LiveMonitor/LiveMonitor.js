import React, { useState, useEffect } from 'react';
import { healthCheck } from '../../services/api';
import { SignalIcon, SignalSlashIcon, CpuChipIcon } from '@heroicons/react/24/outline';

export default function LiveMonitor() {
  const [apiStatus, setApiStatus] = useState(null);
  const [wsConnected, setWsConnected] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const check = async () => {
      try {
        const data = await healthCheck();
        if (!cancelled) setApiStatus(data);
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
    const base = process.env.REACT_APP_API_URL || 'http://localhost:8000';
    const wsUrl = base.replace(/^http/, 'ws');
    const ws = new WebSocket(`${wsUrl}/ws/live-monitor`);
    ws.onopen = () => setWsConnected(true);
    ws.onclose = () => setWsConnected(false);
    ws.onerror = () => setWsConnected(false);
    return () => ws.close();
  }, []);

  return (
    <div className="space-y-6 max-w-4xl">
      <div>
        <h1 className="text-xl font-semibold text-slate-100">Live Monitor</h1>
        <p className="text-sm text-slate-500 mt-1">
          Status da API e WebSocket para updates em tempo real.
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="card flex items-center gap-4">
          <div className={`p-3 rounded-lg ${apiStatus ? 'bg-emerald-500/10' : 'bg-red-500/10'}`}>
            {apiStatus ? (
              <CpuChipIcon className="w-8 h-8 text-emerald-400" />
            ) : (
              <SignalSlashIcon className="w-8 h-8 text-red-400" />
            )}
          </div>
          <div>
            <p className="text-sm text-slate-500">API Backend</p>
            <p className="font-medium text-slate-100">
              {apiStatus ? (
                <>Online · {apiStatus.status} (v{apiStatus.version})</>
              ) : (
                <>Offline</>
              )}
            </p>
          </div>
        </div>

        <div className="card flex items-center gap-4">
          <div className={`p-3 rounded-lg ${wsConnected ? 'bg-emerald-500/10' : 'bg-amber-500/10'}`}>
            {wsConnected ? (
              <SignalIcon className="w-8 h-8 text-emerald-400" />
            ) : (
              <SignalSlashIcon className="w-8 h-8 text-amber-400" />
            )}
          </div>
          <div>
            <p className="text-sm text-slate-500">WebSocket</p>
            <p className="font-medium text-slate-100">
              {wsConnected ? 'Conectado' : 'Desconectado'}
            </p>
          </div>
        </div>
      </div>

      <div className="card">
        <h2 className="text-sm font-semibold text-slate-200 mb-3">Dicas</h2>
        <ul className="text-sm text-slate-400 space-y-1 list-disc list-inside">
          <li>Certifique-se de que o backend está rodando em {process.env.REACT_APP_API_URL || 'http://localhost:8000'}</li>
          <li>WebSocket conecta em ws://.../ws/live-monitor para alertas em tempo real</li>
          <li>O header da aplicação também exibe o status da conexão WS</li>
        </ul>
      </div>
    </div>
  );
}
