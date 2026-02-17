/**
 * Data Explorer - Visualizacao de dados e regime
 */

import React, { useState } from 'react';
import { useQuery } from 'react-query';
import { useAppStore } from '../store/useAppStore';
import api from '../services/api';

// Components
import PriceChart from '../components/Charts/PriceChart';
import RegimeIndicator from '../components/DataExplorer/RegimeIndicator';
import StatisticsCard from '../components/DataExplorer/StatisticsCard';
import DataTable from '../components/DataExplorer/DataTable';
import LoadingSpinner from '../components/Common/LoadingSpinner';
import ErrorMessage from '../components/Common/ErrorMessage';

export default function DataExplorer() {
  const { selectedSymbol, selectedInterval, setMarketData, setRegime } = useAppStore();
  const [days, setDays] = useState(180);

  const {
    data: marketData,
    isLoading: isLoadingData,
    error: dataError,
    refetch: refetchData,
  } = useQuery(
    ['marketData', selectedSymbol, selectedInterval, days],
    () => api.data.fetch(selectedSymbol, selectedInterval, days),
    {
      onSuccess: (data) => {
        setMarketData(data);
      },
    },
  );

  const {
    data: ohlcvData,
    isLoading: isLoadingOHLCV,
  } = useQuery(
    ['ohlcv', selectedSymbol, selectedInterval],
    () => api.data.getOHLCV(selectedSymbol, selectedInterval, 500),
  );

  const {
    data: regimeData,
    isLoading: isLoadingRegime,
  } = useQuery(
    ['regime', selectedSymbol, selectedInterval],
    () => api.data.getRegime(selectedSymbol, selectedInterval, 500),
    {
      onSuccess: (data) => setRegime(data),
    },
  );

  const isLoading = isLoadingData || isLoadingOHLCV || isLoadingRegime;

  return (
    <div className="space-y-6 max-w-7xl">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold text-slate-100">Data Explorer</h1>
          <p className="text-sm text-slate-500 mt-1">
            Analise de dados de mercado e deteccao de regime
          </p>
        </div>

        <div className="flex items-center gap-3">
          <label className="text-xs text-slate-400">Historico (dias):</label>
          <input
            type="number"
            min="30"
            max="365"
            value={days}
            onChange={(e) => setDays(parseInt(e.target.value, 10) || 30)}
            className="input w-24"
          />
          <button
            onClick={() => refetchData()}
            className="btn btn-primary"
            disabled={isLoading}
          >
            {isLoading ? 'Carregando...' : 'Atualizar'}
          </button>
        </div>
      </div>

      {dataError && (
        <ErrorMessage
          title="Erro ao carregar dados"
          message={dataError.detail || 'Tente novamente mais tarde'}
        />
      )}

      {isLoading && (
        <div className="flex items-center justify-center h-64">
          <LoadingSpinner size="large" />
        </div>
      )}

      {!isLoading && marketData && (
        <>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
            <StatisticsCard
              title="Preco Atual"
              value={`$${marketData.price_range.current.toLocaleString('en-US', {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
              })}`}
              change={marketData.statistics.mean_return * 252 * 100}
              format="currency"
            />
            <StatisticsCard
              title="Volatilidade"
              value={`${(marketData.statistics.volatility * Math.sqrt(252) * 100).toFixed(1)}%`}
              subtitle="Anualizada"
              format="percentage"
            />
            <StatisticsCard
              title="Sharpe Ratio"
              value={marketData.statistics.sharpe_estimate.toFixed(2)}
              subtitle="Buy & Hold"
              format="number"
            />
            <StatisticsCard
              title="Total de Candles"
              value={marketData.total_candles.toLocaleString()}
              subtitle={`${marketData.start_date.split('T')[0]} - ${marketData.end_date.split('T')[0]}`}
              format="number"
            />
          </div>

          {regimeData && <RegimeIndicator regime={regimeData} />}

          <div className="card">
            <h2 className="text-sm font-semibold text-slate-200 mb-4">Grafico de Precos</h2>
            {ohlcvData && <PriceChart data={ohlcvData.data} symbol={selectedSymbol} />}
          </div>

          <div className="card">
            <h2 className="text-sm font-semibold text-slate-200 mb-4">Dados Recentes</h2>
            {ohlcvData && <DataTable data={ohlcvData.data.slice(-20)} />}
          </div>
        </>
      )}
    </div>
  );
}
