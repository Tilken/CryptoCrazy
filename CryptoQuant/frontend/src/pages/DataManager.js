/**
 * Data Manager - Gerenciamento de dados históricos
 */

import React, { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from 'react-query';
import api from '../services/api';
import {
  CloudArrowDownIcon,
  TrashIcon,
  ServerIcon,
  ChartBarIcon,
  ClockIcon,
} from '@heroicons/react/24/outline';
import LoadingSpinner from '../components/Common/LoadingSpinner';

export default function DataManager() {
  const queryClient = useQueryClient();
  const [selectedSymbol, setSelectedSymbol] = useState('BTCUSDT');
  const [selectedInterval, setSelectedInterval] = useState('1h');
  const [selectedDays, setSelectedDays] = useState(1460); // 4 anos

  // Fetch cached data
  const { data: cachedData, isLoading: loadingCached } = useQuery(
    'cachedData',
    async () => {
      const response = await api.get('/api/v1/cache/cached');
      return response.data.data || response.data; // Handle both axios interceptor and raw
    },
    {
      refetchInterval: 5000, // Atualiza a cada 5 segundos
    },
  );

  // Fetch cache stats
  const { data: cacheStats, isLoading: loadingStats } = useQuery(
    'cacheStats',
    async () => {
      const response = await api.get('/api/v1/cache/stats');
      return response.data.data || response.data;
    },
    {
      refetchInterval: 5000,
    },
  );

  // Fetch available symbols
  const { data: availableData } = useQuery('availableSymbols', async () => {
    const response = await api.get('/api/v1/cache/available-symbols');
    return response.data.data || response.data;
  });

  // Download mutation
  const downloadMutation = useMutation(
    async (payload) => {
      const response = await api.post('/api/v1/cache/download', payload);
      return response.data.data || response.data;
    },
    {
      onSuccess: () => {
        queryClient.invalidateQueries('cachedData');
        queryClient.invalidateQueries('cacheStats');
        alert('Download concluído com sucesso!');
      },
      onError: (error) => {
        alert(`Erro no download: ${error.message}`);
      },
    },
  );

  // Delete mutation
  const deleteMutation = useMutation(
    async ({ symbol, interval }) => {
      const response = await api.delete(`/api/v1/cache/delete/${symbol}/${interval}`);
      return response.data.data || response.data;
    },
    {
      onSuccess: () => {
        queryClient.invalidateQueries('cachedData');
        queryClient.invalidateQueries('cacheStats');
      },
      onError: (error) => {
        alert(`Erro ao deletar: ${error.message}`);
      },
    },
  );

  const handleDownload = () => {
    if (downloadMutation.isLoading) return;

    const confirmed = window.confirm(
      `Baixar ${selectedDays} dias de dados?\n\n` +
        `Symbol: ${selectedSymbol}\n` +
        `Interval: ${selectedInterval}\n\n` +
        `Isso pode demorar alguns minutos.`,
    );

    if (confirmed) {
      downloadMutation.mutate({
        symbol: selectedSymbol,
        interval: selectedInterval,
        days: selectedDays,
      });
    }
  };

  const handleDelete = (symbol, interval) => {
    const confirmed = window.confirm(
      `Deletar dados de ${symbol} ${interval}?\n\nEsta ação não pode ser desfeita.`,
    );

    if (confirmed) {
      deleteMutation.mutate({ symbol, interval });
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div>
        <h1 className="text-3xl font-bold text-gray-900">Gerenciamento de Dados</h1>
        <p className="text-gray-500 mt-1">
          Gerencia dados históricos cached localmente (SQLite)
        </p>
      </div>

      {/* Stats Cards */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <div className="card">
          <div className="flex items-center space-x-3">
            <div className="p-3 bg-blue-100 rounded-lg">
              <ServerIcon className="w-6 h-6 text-blue-600" />
            </div>
            <div>
              <div className="text-sm text-gray-600">Símbolos Cached</div>
              <div className="text-2xl font-bold text-gray-900">
                {loadingStats ? '...' : cacheStats?.total_symbols || 0}
              </div>
            </div>
          </div>
        </div>

        <div className="card">
          <div className="flex items-center space-x-3">
            <div className="p-3 bg-green-100 rounded-lg">
              <ClockIcon className="w-6 h-6 text-green-600" />
            </div>
            <div>
              <div className="text-sm text-gray-600">Intervalos</div>
              <div className="text-2xl font-bold text-gray-900">
                {loadingStats ? '...' : cacheStats?.total_intervals || 0}
              </div>
            </div>
          </div>
        </div>

        <div className="card">
          <div className="flex items-center space-x-3">
            <div className="p-3 bg-purple-100 rounded-lg">
              <ChartBarIcon className="w-6 h-6 text-purple-600" />
            </div>
            <div>
              <div className="text-sm text-gray-600">Total Candles</div>
              <div className="text-2xl font-bold text-gray-900">
                {loadingStats
                  ? '...'
                  : (cacheStats?.total_candles || 0).toLocaleString()}
              </div>
            </div>
          </div>
        </div>

        <div className="card">
          <div className="flex items-center space-x-3">
            <div className="p-3 bg-orange-100 rounded-lg">
              <ServerIcon className="w-6 h-6 text-orange-600" />
            </div>
            <div>
              <div className="text-sm text-gray-600">Tamanho Total</div>
              <div className="text-2xl font-bold text-gray-900">
                {loadingStats ? '...' : `${cacheStats?.total_size_mb || 0} MB`}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Download Form */}
      <div className="card">
        <h2 className="text-xl font-semibold mb-4">Baixar Novos Dados</h2>

        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Símbolo
            </label>
            <select
              value={selectedSymbol}
              onChange={(e) => setSelectedSymbol(e.target.value)}
              className="input"
              disabled={downloadMutation.isLoading}
            >
              {availableData?.symbols?.map((symbol) => (
                <option key={symbol} value={symbol}>
                  {symbol}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Intervalo
            </label>
            <select
              value={selectedInterval}
              onChange={(e) => setSelectedInterval(e.target.value)}
              className="input"
              disabled={downloadMutation.isLoading}
            >
              {availableData?.intervals?.map((interval) => (
                <option key={interval} value={interval}>
                  {interval}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Período (dias)
            </label>
            <select
              value={selectedDays}
              onChange={(e) => setSelectedDays(parseInt(e.target.value))}
              className="input"
              disabled={downloadMutation.isLoading}
            >
              <option value={30}>30 dias (1 mês)</option>
              <option value={90}>90 dias (3 meses)</option>
              <option value={180}>180 dias (6 meses)</option>
              <option value={365}>365 dias (1 ano)</option>
              <option value={730}>730 dias (2 anos)</option>
              <option value={1460}>1460 dias (4 anos)</option>
            </select>
          </div>

          <div className="flex items-end">
            <button
              onClick={handleDownload}
              disabled={downloadMutation.isLoading}
              className="btn btn-primary w-full flex items-center justify-center space-x-2"
            >
              <CloudArrowDownIcon className="w-5 h-5" />
              <span>{downloadMutation.isLoading ? 'Baixando...' : 'Baixar Dados'}</span>
            </button>
          </div>
        </div>

        {downloadMutation.isLoading && (
          <div className="mt-4 p-4 bg-blue-50 border border-blue-200 rounded-lg">
            <div className="flex items-center space-x-3">
              <LoadingSpinner size="small" />
              <span className="text-sm text-blue-800">
                Download em progresso... Isso pode demorar alguns minutos.
              </span>
            </div>
          </div>
        )}
      </div>

      {/* Cached Data Table */}
      <div className="card">
        <h2 className="text-xl font-semibold mb-4">Dados em Cache</h2>

        {loadingCached ? (
          <div className="flex justify-center py-8">
            <LoadingSpinner />
          </div>
        ) : cachedData && cachedData.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">
                    Símbolo
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">
                    Intervalo
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">
                    Candles
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">
                    Primeiro
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">
                    Último
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">
                    Tamanho
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">
                    Ações
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-200">
                {cachedData.map((item, index) => (
                  <tr key={index} className="hover:bg-gray-50">
                    <td className="px-4 py-3 text-sm font-medium text-gray-900">
                      {item.symbol}
                    </td>
                    <td className="px-4 py-3 text-sm text-gray-600">{item.interval}</td>
                    <td className="px-4 py-3 text-sm text-gray-600">
                      {item.candle_count.toLocaleString()}
                    </td>
                    <td className="px-4 py-3 text-sm text-gray-600">{item.first_date}</td>
                    <td className="px-4 py-3 text-sm text-gray-600">{item.last_date}</td>
                    <td className="px-4 py-3 text-sm text-gray-600">{item.size_mb} MB</td>
                    <td className="px-4 py-3">
                      <button
                        onClick={() => handleDelete(item.symbol, item.interval)}
                        disabled={deleteMutation.isLoading}
                        className="text-red-600 hover:text-red-800"
                        title="Deletar"
                      >
                        <TrashIcon className="w-5 h-5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="text-center py-8 text-gray-500">
            <ServerIcon className="w-12 h-12 mx-auto text-gray-400 mb-2" />
            <p>Nenhum dado em cache</p>
            <p className="text-sm mt-1">Use o formulário acima para baixar dados históricos</p>
          </div>
        )}
      </div>
    </div>
  );
}
