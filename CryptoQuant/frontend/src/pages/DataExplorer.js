/**
 * Data Explorer - Visualização de dados e regime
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

  // Fetch market data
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

  // Fetch OHLCV for chart
  const {
    data: ohlcvData,
    isLoading: isLoadingOHLCV,
  } = useQuery(
    ['ohlcv', selectedSymbol, selectedInterval],
    () => api.data.getOHLCV(selectedSymbol, selectedInterval, 500),
  );

  // Fetch regime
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
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold text-gray-900">Data Explorer</h1>
          <p className="text-gray-500 mt-1">
            Análise de dados de mercado e detecção de regime
          </p>
        </div>

        <div className="flex items-center space-x-3">
          <label className="text-sm text-gray-600">Histórico (dias):</label>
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
            {isLoading ? 'Carregando...' : '🔄 Atualizar'}
          </button>
        </div>
      </div>

      {/* Error state */}
      {dataError && (
        <ErrorMessage
          title="Erro ao carregar dados"
          message={dataError.detail || 'Tente novamente mais tarde'}
        />
      )}

      {/* Loading state */}
      {isLoading && (
        <div className="flex items-center justify-center h-64">
          <LoadingSpinner size="large" />
        </div>
      )}

      {/* Content */}
      {!isLoading && marketData && (
        <>
          {/* Statistics cards */}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
            <StatisticsCard
              title="Preço Atual"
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
              subtitle={`${marketData.start_date.split('T')[0]} - ${
                marketData.end_date.split('T')[0]
              }`}
              format="number"
            />
          </div>

          {/* Regime indicator */}
          {regimeData && <RegimeIndicator regime={regimeData} />}

          {/* Price chart */}
          <div className="card">
            <h2 className="text-xl font-semibold mb-4">Gráfico de Preços</h2>
            {ohlcvData && <PriceChart data={ohlcvData.data} symbol={selectedSymbol} />}
          </div>

          {/* Data table */}
          <div className="card">
            <h2 className="text-xl font-semibold mb-4">Dados Recentes</h2>
            {ohlcvData && <DataTable data={ohlcvData.data.slice(-20)} />}
          </div>
        </>
      )}
    </div>
  );
}

