/**
 * Data Manager - Gerenciamento de dados históricos
 * Interface clara: stats no topo, opção recomendada (1m + resample), download por timeframe, tabela legível.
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
  CubeTransparentIcon,
} from '@heroicons/react/24/outline';
import LoadingSpinner from '../components/Common/LoadingSpinner';

export default function DataManager() {
  const queryClient = useQueryClient();
  const [selectedSymbol, setSelectedSymbol] = useState('BTCUSDT');
  const [selectedInterval, setSelectedInterval] = useState('1h');
  const [selectedDays, setSelectedDays] = useState(1460);
  const [build1mSymbol, setBuild1mSymbol] = useState('BTCUSDT');
  const [build1mDays, setBuild1mDays] = useState(1460);

  const { data: cachedData, isLoading: loadingCached } = useQuery(
    'cachedData',
    async () => {
      const response = await api.get('/api/v1/cache/cached');
      const data = response.data?.data ?? response.data;
      return Array.isArray(data) ? data : [];
    },
    { refetchInterval: 5000 },
  );

  const { data: cacheStats, isLoading: loadingStats } = useQuery(
    'cacheStats',
    async () => {
      const response = await api.get('/api/v1/cache/stats');
      return response.data?.data ?? response.data;
    },
    { refetchInterval: 5000 },
  );

  const { data: availableData } = useQuery('availableSymbols', async () => {
    const response = await api.get('/api/v1/cache/available-symbols');
    return response.data?.data ?? response.data;
  });

  const downloadMutation = useMutation(
    async (payload) => {
      const response = await api.post('/api/v1/cache/download', payload);
      return response.data?.data ?? response.data;
    },
    {
      onSuccess: () => {
        queryClient.invalidateQueries('cachedData');
        queryClient.invalidateQueries('cacheStats');
        alert('Download concluido com sucesso!');
      },
      onError: (error) => {
        alert(`Erro no download: ${error.response?.data?.detail || error.message}`);
      },
    },
  );

  const build1mMutation = useMutation(
    async (payload) => api.data.download1mBuild(payload),
    {
      onSuccess: (data) => {
        queryClient.invalidateQueries('cachedData');
        queryClient.invalidateQueries('cacheStats');
        const sum = data?.summary;
        const msg = sum
          ? `1m: ${(sum['1m'] ?? 0).toLocaleString()} | 5m: ${sum['5m'] ?? 0} | 15m: ${sum['15m'] ?? 0} | 1h: ${sum['1h'] ?? 0} | 4h: ${sum['4h'] ?? 0} | 1d: ${sum['1d'] ?? 0}`
          : 'Concluído.';
        alert(`Base 1m + timeframes construídos.\n${msg}`);
      },
      onError: (err) => {
        alert(`Erro: ${err?.detail || err?.message || 'Falha no download 1m/build'}`);
      },
    },
  );

  const deleteMutation = useMutation(
    async ({ symbol, interval }) => {
      const response = await api.delete(`/api/v1/cache/delete/${symbol}/${interval}`);
      return response.data?.data ?? response.data;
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
      `Baixar ${selectedDays} dias de dados?\n\nSímbolo: ${selectedSymbol}\nIntervalo: ${selectedInterval}\n\nIsso pode demorar alguns minutos.`,
    );
    if (confirmed) {
      downloadMutation.mutate({ symbol: selectedSymbol, interval: selectedInterval, days: selectedDays });
    }
  };

  const handleDownload1mBuild = () => {
    if (build1mMutation.isLoading) return;
    const confirmed = window.confirm(
      `Recomendado: baixar dados em 1 minuto e gerar 5m, 15m, 1h, 4h e 1d a partir deles.\n\nSímbolo: ${build1mSymbol}\nPeríodo: ${build1mDays} dias (${build1mDays === 1460 ? '4 anos' : build1mDays + ' dias'})\n\nPode demorar vários minutos (especialmente 4 anos). Continuar?`,
    );
    if (confirmed) {
      build1mMutation.mutate({ symbol: build1mSymbol, days: build1mDays });
    }
  };

  const handleDelete = (symbol, interval) => {
    const confirmed = window.confirm(`Deletar dados de ${symbol} ${interval}?\n\nEsta acao nao pode ser desfeita.`);
    if (confirmed) {
      deleteMutation.mutate({ symbol, interval });
    }
  };

  const statCards = [
    { icon: ServerIcon, label: 'Simbolos Cached', value: cacheStats?.total_symbols || 0, color: 'accent' },
    { icon: ClockIcon, label: 'Intervalos', value: cacheStats?.total_intervals || 0, color: 'emerald' },
    { icon: ChartBarIcon, label: 'Total Candles', value: (cacheStats?.total_candles || 0).toLocaleString(), color: 'violet' },
    { icon: ServerIcon, label: 'Tamanho Total', value: `${cacheStats?.total_size_mb || 0} MB`, color: 'amber' },
  ];

  const colorMap = {
    accent: { bg: 'bg-accent-500/10', text: 'text-accent-400' },
    emerald: { bg: 'bg-emerald-500/10', text: 'text-emerald-400' },
    violet: { bg: 'bg-violet-500/10', text: 'text-violet-400' },
    amber: { bg: 'bg-amber-500/10', text: 'text-amber-400' },
  };

  return (
    <div className="space-y-6 max-w-7xl">
      <div>
        <h1 className="text-xl font-semibold text-slate-100">Gerenciamento de Dados</h1>
        <p className="text-sm text-slate-500 mt-1">Gerencia dados historicos cached localmente (SQLite)</p>
      </div>

      {/* Stats Cards */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        {statCards.map((stat, i) => {
          const c = colorMap[stat.color];
          return (
            <div key={i} className="card">
              <div className="flex items-center gap-3">
                <div className={`p-2.5 rounded-lg ${c.bg}`}>
                  <stat.icon className={`w-5 h-5 ${c.text}`} />
                </div>
                <div>
                  <div className="text-xs text-slate-500">{stat.label}</div>
                  <div className="text-xl font-bold text-slate-100">
                    {loadingStats ? '...' : stat.value}
                  </div>
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {/* Recomendado: Base 1m + resample */}
      <div className="card border-accent-500/20 bg-accent-500/5">
        <h2 className="text-sm font-semibold text-accent-200 mb-1 flex items-center gap-2">
          <CubeTransparentIcon className="w-5 h-5" />
          Recomendado: Base 1 minuto
        </h2>
        <p className="text-xs text-slate-400 mb-4">
          Baixa dados em 1m (Bybit) e gera 5m, 15m, 1h, 4h e 1d por agregação. Uma única base garante consistência entre timeframes.
        </p>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <div>
            <label className="block text-xs font-medium text-slate-400 mb-1.5">Símbolo</label>
            <select value={build1mSymbol} onChange={(e) => setBuild1mSymbol(e.target.value)} className="input" disabled={build1mMutation.isLoading}>
              {availableData?.symbols?.map((s) => (<option key={s} value={s}>{s}</option>))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-400 mb-1.5">Período (dias)</label>
            <select value={build1mDays} onChange={(e) => setBuild1mDays(Number(e.target.value))} className="input" disabled={build1mMutation.isLoading}>
              <option value={90}>90 dias</option>
              <option value={180}>180 dias (6 meses)</option>
              <option value={365}>1 ano</option>
              <option value={730}>2 anos</option>
              <option value={1460}>4 anos</option>
            </select>
          </div>
          <div className="flex items-end">
            <button onClick={handleDownload1mBuild} disabled={build1mMutation.isLoading} className="btn btn-primary w-full flex items-center justify-center gap-2">
              <CubeTransparentIcon className="w-4 h-4" />
              <span>{build1mMutation.isLoading ? 'Baixando 1m e gerando timeframes...' : 'Baixar 1m e gerar timeframes'}</span>
            </button>
          </div>
        </div>
        {build1mMutation.isLoading && (
          <div className="mt-4 p-3 bg-accent-500/10 rounded-lg flex items-center gap-3">
            <LoadingSpinner size="small" text="" />
            <span className="text-xs text-accent-300">Download 1m em andamento; em seguida serão gerados 5m, 15m, 1h, 4h, 1d. Pode demorar vários minutos.</span>
          </div>
        )}
      </div>

      {/* Download por timeframe (alternativa) */}
      <div className="card">
        <h2 className="text-sm font-semibold text-slate-200 mb-4">Baixar um timeframe específico</h2>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <div>
            <label className="block text-xs font-medium text-slate-400 mb-1.5">Símbolo</label>
            <select value={selectedSymbol} onChange={(e) => setSelectedSymbol(e.target.value)} className="input" disabled={downloadMutation.isLoading}>
              {availableData?.symbols?.map((symbol) => (<option key={symbol} value={symbol}>{symbol}</option>))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-400 mb-1.5">Intervalo</label>
            <select value={selectedInterval} onChange={(e) => setSelectedInterval(e.target.value)} className="input" disabled={downloadMutation.isLoading}>
              {availableData?.intervals?.map((interval) => (<option key={interval} value={interval}>{interval}</option>))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-400 mb-1.5">Período (dias)</label>
            <select value={selectedDays} onChange={(e) => setSelectedDays(parseInt(e.target.value))} className="input" disabled={downloadMutation.isLoading}>
              <option value={30}>30 dias</option>
              <option value={90}>90 dias</option>
              <option value={180}>180 dias</option>
              <option value={365}>1 ano</option>
              <option value={730}>2 anos</option>
              <option value={1460}>4 anos</option>
            </select>
          </div>
          <div className="flex items-end">
            <button onClick={handleDownload} disabled={downloadMutation.isLoading} className="btn btn-secondary w-full flex items-center justify-center gap-2">
              <CloudArrowDownIcon className="w-4 h-4" />
              <span>{downloadMutation.isLoading ? 'Baixando...' : 'Baixar'}</span>
            </button>
          </div>
        </div>
        {downloadMutation.isLoading && (
          <div className="mt-4 p-3 bg-accent-500/5 border border-accent-500/10 rounded-lg flex items-center gap-3">
            <LoadingSpinner size="small" text="" />
            <span className="text-xs text-accent-300">Download em progresso...</span>
          </div>
        )}
      </div>

      {/* Cached Data Table - agrupado por símbolo */}
      <div className="card">
        <h2 className="text-sm font-semibold text-slate-200 mb-4">Dados em cache (agrupado por símbolo)</h2>
        {loadingCached ? (
          <div className="flex justify-center py-8"><LoadingSpinner /></div>
        ) : cachedData && cachedData.length > 0 ? (
          (() => {
            const bySymbol = (cachedData || []).reduce((acc, item) => {
              const s = item.symbol ?? '?';
              if (!acc[s]) acc[s] = [];
              acc[s].push(item);
              return acc;
            }, {});
            const symbols = Object.keys(bySymbol).sort();
            return (
              <div className="overflow-x-auto space-y-6">
                {symbols.map((symbol) => (
                  <div key={symbol} className="rounded-lg border border-border/60 overflow-hidden">
                    <div className="px-4 py-2.5 bg-surface/80 border-b border-border text-sm font-semibold text-slate-200 flex items-center gap-2">
                      <span>{symbol}</span>
                      <span className="text-xs font-normal text-slate-500">({bySymbol[symbol].length} timeframe{bySymbol[symbol].length !== 1 ? 's' : ''})</span>
                    </div>
                    <table className="w-full text-left">
                      <thead>
                        <tr className="border-b border-border bg-surface/40">
                          <th className="px-4 py-2 text-xs font-semibold text-slate-400 uppercase tracking-wider">Intervalo</th>
                          <th className="px-4 py-2 text-xs font-semibold text-slate-400 uppercase tracking-wider text-right">Candles</th>
                          <th className="px-4 py-2 text-xs font-semibold text-slate-400 uppercase tracking-wider">Primeiro</th>
                          <th className="px-4 py-2 text-xs font-semibold text-slate-400 uppercase tracking-wider">Último</th>
                          <th className="px-4 py-2 text-xs font-semibold text-slate-400 uppercase tracking-wider text-right">Tamanho</th>
                          <th className="px-4 py-2 text-xs font-semibold text-slate-400 uppercase tracking-wider w-12">Ações</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {bySymbol[symbol].map((item, idx) => (
                          <tr key={`${symbol}-${item.interval}-${idx}`} className="hover:bg-white/5 transition-colors">
                            <td className="px-4 py-2.5 font-medium text-slate-300">{item.interval}</td>
                            <td className="px-4 py-2.5 text-slate-300 text-right font-mono text-sm">{(item.candle_count ?? 0).toLocaleString()}</td>
                            <td className="px-4 py-2.5 text-slate-400 text-sm">{item.first_date ?? '—'}</td>
                            <td className="px-4 py-2.5 text-slate-400 text-sm">{item.last_date ?? '—'}</td>
                            <td className="px-4 py-2.5 text-slate-300 text-right font-mono text-sm">{item.size_mb ?? 0} MB</td>
                            <td className="px-4 py-2.5">
                              <button onClick={() => handleDelete(item.symbol, item.interval)} disabled={deleteMutation.isLoading} className="p-1.5 rounded text-red-400 hover:bg-red-500/10 hover:text-red-300 transition-colors" title="Deletar">
                                <TrashIcon className="w-4 h-4" />
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ))}
              </div>
            );
          })()
        ) : (
          <div className="text-center py-12 text-slate-500">
            <ServerIcon className="w-10 h-10 mx-auto text-slate-600 mb-2" />
            <p className="text-sm">Nenhum dado em cache</p>
            <p className="text-xs text-slate-600 mt-1">Use &quot;Baixar 1m e gerar timeframes&quot; ou &quot;Baixar um timeframe específico&quot; acima.</p>
          </div>
        )}
      </div>
    </div>
  );
}
