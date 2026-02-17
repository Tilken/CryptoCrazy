/**
 * Header com controles globais - Dark theme
 */

import React from 'react';
import { useAppStore } from '../../store/useAppStore';
import { useWebSocket } from '../../hooks/useWebSocket';
import {
  BellIcon,
  Cog6ToothIcon,
  SignalIcon,
  SignalSlashIcon,
} from '@heroicons/react/24/outline';

export default function Header() {
  const { selectedSymbol, selectedInterval, setSymbol, setInterval } = useAppStore();
  const { isConnected } = useWebSocket('user-123'); // TODO: gerar clientId real

  const symbols = ['BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'BNBUSDT'];
  const intervals = ['1m', '5m', '15m', '1h', '4h', '1d'];

  return (
    <header className="h-14 bg-surface/50 backdrop-blur-xl border-b border-border flex items-center justify-between px-6 sticky top-0 z-20">
      {/* Left side - Market selector */}
      <div className="flex items-center gap-3">
        {/* Symbol selector */}
        <select
          value={selectedSymbol}
          onChange={(e) => setSymbol(e.target.value)}
          className="select"
        >
          {symbols.map((symbol) => (
            <option key={symbol} value={symbol}>
              {symbol}
            </option>
          ))}
        </select>

        {/* Interval selector */}
        <div className="flex items-center bg-surface rounded-lg border border-border p-0.5">
          {intervals.map((interval) => (
            <button
              key={interval}
              onClick={() => setInterval(interval)}
              className={`px-2.5 py-1 text-xs font-medium rounded-md transition-all duration-200 ${
                selectedInterval === interval
                  ? 'bg-accent-600 text-white shadow-sm'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {interval}
            </button>
          ))}
        </div>
      </div>

      {/* Right side - Status & actions */}
      <div className="flex items-center gap-3">
        {/* WebSocket status */}
        <div className={`flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium ${
          isConnected
            ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20'
            : 'bg-red-500/10 text-red-400 border border-red-500/20'
        }`}>
          {isConnected ? (
            <>
              <SignalIcon className="w-3.5 h-3.5" />
              <span>Live</span>
            </>
          ) : (
            <>
              <SignalSlashIcon className="w-3.5 h-3.5" />
              <span>Offline</span>
            </>
          )}
        </div>

        {/* Notifications */}
        <button className="p-2 rounded-lg hover:bg-card text-slate-400 hover:text-slate-200 transition-colors relative">
          <BellIcon className="w-5 h-5" />
          <span className="absolute top-1.5 right-1.5 w-2 h-2 bg-accent-500 rounded-full" />
        </button>

        {/* Settings */}
        <button className="p-2 rounded-lg hover:bg-card text-slate-400 hover:text-slate-200 transition-colors">
          <Cog6ToothIcon className="w-5 h-5" />
        </button>
      </div>
    </header>
  );
}
