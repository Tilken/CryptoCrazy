/**
 * Header com controles globais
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
    <header className="h-16 bg-white border-b border-gray-200 flex items-center justify-between px-6">
      {/* Left side - Market selector */}
      <div className="flex items-center space-x-4">
        {/* Symbol selector */}
        <select
          value={selectedSymbol}
          onChange={(e) => setSymbol(e.target.value)}
          className="input max-w-xs"
        >
          {symbols.map((symbol) => (
            <option key={symbol} value={symbol}>
              {symbol}
            </option>
          ))}
        </select>

        {/* Interval selector */}
        <select
          value={selectedInterval}
          onChange={(e) => setInterval(e.target.value)}
          className="input max-w-xs"
        >
          {intervals.map((interval) => (
            <option key={interval} value={interval}>
              {interval}
            </option>
          ))}
        </select>
      </div>

      {/* Right side - Status & actions */}
      <div className="flex items-center space-x-4">
        {/* WebSocket status */}
        <div className="flex items-center space-x-2">
          {isConnected ? (
            <>
              <SignalIcon className="w-5 h-5 text-green-500 animate-pulse" />
              <span className="text-sm text-gray-600">Live</span>
            </>
          ) : (
            <>
              <SignalSlashIcon className="w-5 h-5 text-red-500" />
              <span className="text-sm text-gray-600">Offline</span>
            </>
          )}
        </div>

        {/* Notifications */}
        <button className="p-2 rounded-lg hover:bg-gray-100 transition-colors relative">
          <BellIcon className="w-6 h-6 text-gray-600" />
          <span className="absolute top-1 right-1 w-2 h-2 bg-red-500 rounded-full" />
        </button>

        {/* Settings */}
        <button className="p-2 rounded-lg hover:bg-gray-100 transition-colors">
          <Cog6ToothIcon className="w-6 h-6 text-gray-600" />
        </button>
      </div>
    </header>
  );
}

