/**
 * Seletor de dados em cache
 */

import React from 'react';
import { useQuery } from 'react-query';
import api from '../../services/api';
import {
  CheckCircleIcon,
  XCircleIcon,
  ClockIcon,
} from '@heroicons/react/24/outline';

export default function CacheSelector({ selectedSymbol, selectedInterval, onSelect }) {
  // Fetch cached data
  const { data: cachedData, isLoading } = useQuery(
    'cachedDataList',
    async () => {
      const response = await api.get('/api/v1/cache/cached');
      return response.data.data || response.data;
    },
    {
      refetchInterval: 10000, // Atualiza a cada 10 segundos
    },
  );

  if (isLoading) {
    return (
      <div className="card">
        <h3 className="text-sm font-medium text-gray-700 mb-3">Dados em Cache</h3>
        <div className="text-center py-4 text-gray-500">Carregando...</div>
      </div>
    );
  }

  if (!cachedData || cachedData.length === 0) {
    return (
      <div className="card">
        <h3 className="text-sm font-medium text-gray-700 mb-3">Dados em Cache</h3>
        <div className="text-center py-4 text-gray-500">
          <XCircleIcon className="w-8 h-8 mx-auto text-gray-400 mb-2" />
          <p className="text-sm">Nenhum dado em cache</p>
          <p className="text-xs mt-1">Use Data Manager para baixar</p>
        </div>
      </div>
    );
  }

  // Group by symbol
  const groupedData = cachedData.reduce((acc, item) => {
    if (!acc[item.symbol]) {
      acc[item.symbol] = [];
    }
    acc[item.symbol].push(item);
    return acc;
  }, {});

  const isSelected = (symbol, interval) => {
    return symbol === selectedSymbol && interval === selectedInterval;
  };

  return (
    <div className="card">
      <div className="flex items-center justify-between mb-3">
        <h3 className="text-sm font-medium text-gray-700">Dados em Cache</h3>
        <span className="text-xs text-gray-500">{cachedData.length} datasets</span>
      </div>

      <div className="space-y-3 max-h-96 overflow-y-auto">
        {Object.entries(groupedData).map(([symbol, items]) => (
          <div key={symbol} className="border border-gray-200 rounded-lg p-3">
            <div className="font-medium text-gray-900 mb-2">{symbol}</div>

            <div className="space-y-1">
              {items.map((item) => {
                const selected = isSelected(item.symbol, item.interval);
                return (
                  <button
                    key={`${item.symbol}-${item.interval}`}
                    onClick={() => onSelect(item.symbol, item.interval)}
                    className={`w-full text-left px-3 py-2 rounded-md text-sm transition-colors ${
                      selected
                        ? 'bg-primary-100 text-primary-800 border-2 border-primary-400'
                        : 'bg-gray-50 text-gray-700 hover:bg-gray-100 border border-gray-200'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <div className="flex items-center space-x-2">
                        {selected ? (
                          <CheckCircleIcon className="w-4 h-4 text-primary-600" />
                        ) : (
                          <ClockIcon className="w-4 h-4 text-gray-400" />
                        )}
                        <span className="font-medium">{item.interval}</span>
                      </div>
                      <span className="text-xs text-gray-500">
                        {item.candle_count.toLocaleString()} candles
                      </span>
                    </div>

                    <div className="mt-1 text-xs text-gray-500 ml-6">
                      {item.first_date} → {item.last_date}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </div>

      <div className="mt-3 pt-3 border-t border-gray-200">
        <div className="flex items-center justify-between text-xs text-gray-500">
          <span>Total de candles:</span>
          <span className="font-medium">
            {cachedData.reduce((sum, item) => sum + item.candle_count, 0).toLocaleString()}
          </span>
        </div>
      </div>
    </div>
  );
}
