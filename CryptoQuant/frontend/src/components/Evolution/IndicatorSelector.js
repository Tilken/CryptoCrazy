/**
 * Seletor de Indicadores e Parâmetros
 * Similar ao StrategyQuant
 */

import React, { useState } from 'react';
import {
  PlusIcon,
  MinusIcon,
  ChartBarIcon,
  Cog6ToothIcon,
} from '@heroicons/react/24/outline';

// Indicadores disponíveis
const AVAILABLE_INDICATORS = [
  {
    id: 'sma',
    name: 'SMA - Simple Moving Average',
    category: 'Trend',
    params: [
      { name: 'period', label: 'Period', type: 'number', default: 20, min: 2, max: 200 },
    ],
  },
  {
    id: 'ema',
    name: 'EMA - Exponential Moving Average',
    category: 'Trend',
    params: [
      { name: 'period', label: 'Period', type: 'number', default: 12, min: 2, max: 200 },
    ],
  },
  {
    id: 'rsi',
    name: 'RSI - Relative Strength Index',
    category: 'Momentum',
    params: [
      { name: 'period', label: 'Period', type: 'number', default: 14, min: 2, max: 50 },
      { name: 'overbought', label: 'Overbought', type: 'number', default: 70, min: 50, max: 90 },
      { name: 'oversold', label: 'Oversold', type: 'number', default: 30, min: 10, max: 50 },
    ],
  },
  {
    id: 'macd',
    name: 'MACD - Moving Average Convergence Divergence',
    category: 'Momentum',
    params: [
      { name: 'fast', label: 'Fast Period', type: 'number', default: 12, min: 2, max: 50 },
      { name: 'slow', label: 'Slow Period', type: 'number', default: 26, min: 2, max: 100 },
      { name: 'signal', label: 'Signal Period', type: 'number', default: 9, min: 2, max: 50 },
    ],
  },
  {
    id: 'bbands',
    name: 'Bollinger Bands',
    category: 'Volatility',
    params: [
      { name: 'period', label: 'Period', type: 'number', default: 20, min: 2, max: 100 },
      { name: 'std', label: 'Std Dev', type: 'number', default: 2.0, min: 0.5, max: 5.0, step: 0.1 },
    ],
  },
  {
    id: 'atr',
    name: 'ATR - Average True Range',
    category: 'Volatility',
    params: [
      { name: 'period', label: 'Period', type: 'number', default: 14, min: 2, max: 50 },
    ],
  },
  {
    id: 'stoch',
    name: 'Stochastic Oscillator',
    category: 'Momentum',
    params: [
      { name: 'k_period', label: 'K Period', type: 'number', default: 14, min: 2, max: 50 },
      { name: 'd_period', label: 'D Period', type: 'number', default: 3, min: 2, max: 20 },
    ],
  },
  {
    id: 'adx',
    name: 'ADX - Average Directional Index',
    category: 'Trend',
    params: [
      { name: 'period', label: 'Period', type: 'number', default: 14, min: 2, max: 50 },
    ],
  },
  {
    id: 'cci',
    name: 'CCI - Commodity Channel Index',
    category: 'Momentum',
    params: [
      { name: 'period', label: 'Period', type: 'number', default: 20, min: 2, max: 100 },
    ],
  },
  {
    id: 'obv',
    name: 'OBV - On Balance Volume',
    category: 'Volume',
    params: [],
  },
  {
    id: 'vwap',
    name: 'VWAP - Volume Weighted Average Price',
    category: 'Volume',
    params: [],
  },
  {
    id: 'mfi',
    name: 'MFI - Money Flow Index',
    category: 'Volume',
    params: [
      { name: 'period', label: 'Period', type: 'number', default: 14, min: 2, max: 50 },
    ],
  },
  {
    id: 'williams_r',
    name: 'Williams %R',
    category: 'Momentum',
    params: [
      { name: 'period', label: 'Period', type: 'number', default: 14, min: 2, max: 50 },
    ],
  },
  {
    id: 'roc',
    name: 'ROC - Rate of Change',
    category: 'Momentum',
    params: [
      { name: 'period', label: 'Period', type: 'number', default: 12, min: 2, max: 50 },
    ],
  },
  {
    id: 'trix',
    name: 'TRIX - Triple Exponential Average',
    category: 'Trend',
    params: [
      { name: 'period', label: 'Period', type: 'number', default: 15, min: 5, max: 50 },
    ],
  },
  {
    id: 'dema',
    name: 'DEMA - Double Exponential Moving Average',
    category: 'Trend',
    params: [
      { name: 'period', label: 'Period', type: 'number', default: 21, min: 2, max: 200 },
    ],
  },
  {
    id: 'tema',
    name: 'TEMA - Triple Exponential Moving Average',
    category: 'Trend',
    params: [
      { name: 'period', label: 'Period', type: 'number', default: 21, min: 2, max: 200 },
    ],
  },
  {
    id: 'keltner',
    name: 'Keltner Channels',
    category: 'Volatility',
    params: [
      { name: 'period', label: 'Period', type: 'number', default: 20, min: 5, max: 100 },
      { name: 'multiplier', label: 'Multiplier', type: 'number', default: 2.0, min: 0.5, max: 5.0, step: 0.1 },
    ],
  },
  {
    id: 'donchian',
    name: 'Donchian Channels',
    category: 'Volatility',
    params: [
      { name: 'period', label: 'Period', type: 'number', default: 20, min: 5, max: 100 },
    ],
  },
  {
    id: 'vortex',
    name: 'Vortex Indicator',
    category: 'Trend',
    params: [
      { name: 'period', label: 'Period', type: 'number', default: 14, min: 5, max: 50 },
    ],
  },
  {
    id: 'aroon',
    name: 'Aroon Indicator',
    category: 'Trend',
    params: [
      { name: 'period', label: 'Period', type: 'number', default: 25, min: 5, max: 100 },
    ],
  },
  {
    id: 'psar',
    name: 'Parabolic SAR',
    category: 'Trend',
    params: [
      { name: 'acceleration', label: 'Acceleration', type: 'number', default: 0.02, min: 0.01, max: 0.2, step: 0.01 },
      { name: 'maximum', label: 'Maximum', type: 'number', default: 0.2, min: 0.1, max: 0.5, step: 0.1 },
    ],
  },
  {
    id: 'supertrend',
    name: 'SuperTrend',
    category: 'Trend',
    params: [
      { name: 'period', label: 'Period', type: 'number', default: 10, min: 5, max: 50 },
      { name: 'multiplier', label: 'Multiplier', type: 'number', default: 3.0, min: 1.0, max: 10.0, step: 0.5 },
    ],
  },
  {
    id: 'ichimoku',
    name: 'Ichimoku Cloud',
    category: 'Trend',
    params: [
      { name: 'conversion', label: 'Conversion', type: 'number', default: 9, min: 5, max: 20 },
      { name: 'base', label: 'Base', type: 'number', default: 26, min: 10, max: 50 },
      { name: 'lagging', label: 'Lagging', type: 'number', default: 52, min: 20, max: 100 },
    ],
  },
];

export default function IndicatorSelector({ selectedIndicators, onChange }) {
  const [expandedCategory, setExpandedCategory] = useState('Trend');
  const [editingIndicator, setEditingIndicator] = useState(null);

  // Group indicators by category
  const categories = [...new Set(AVAILABLE_INDICATORS.map((i) => i.category))];

  const addIndicator = (indicator) => {
    const newIndicator = {
      id: `${indicator.id}_${Date.now()}`,
      type: indicator.id,
      name: indicator.name,
      params: indicator.params.reduce((acc, param) => {
        acc[param.name] = param.default;
        return acc;
      }, {}),
    };

    onChange([...selectedIndicators, newIndicator]);
  };

  const removeIndicator = (id) => {
    onChange(selectedIndicators.filter((i) => i.id !== id));
  };

  const updateIndicatorParam = (id, paramName, value) => {
    onChange(
      selectedIndicators.map((ind) => {
        if (ind.id === id) {
          return {
            ...ind,
            params: { ...ind.params, [paramName]: value },
          };
        }
        return ind;
      }),
    );
  };

  const toggleRange = (id, paramName) => {
    onChange(
      selectedIndicators.map((ind) => {
        if (ind.id === id) {
          const currentValue = ind.params[paramName];
          const isRange = ind.paramRanges && ind.paramRanges[paramName];

          if (isRange) {
            // Convert back to single value
            return {
              ...ind,
              params: { ...ind.params, [paramName]: currentValue.min },
              paramRanges: { ...ind.paramRanges, [paramName]: false },
            };
          } else {
            // Convert to range
            const template = AVAILABLE_INDICATORS.find((i) => i.id === ind.type);
            const param = template?.params.find((p) => p.name === paramName);

            return {
              ...ind,
              params: {
                ...ind.params,
                [paramName]: {
                  min: currentValue,
                  max: param?.max || currentValue * 2,
                  step: param?.step || 1,
                },
              },
              paramRanges: { ...ind.paramRanges, [paramName]: true },
            };
          }
        }
        return ind;
      }),
    );
  };

  const updateRangeParam = (id, paramName, field, value) => {
    onChange(
      selectedIndicators.map((ind) => {
        if (ind.id === id) {
          return {
            ...ind,
            params: {
              ...ind.params,
              [paramName]: {
                ...ind.params[paramName],
                [field]: value,
              },
            },
          };
        }
        return ind;
      }),
    );
  };

  return (
    <div className="space-y-4">
      {/* Selected Indicators */}
      <div className="card">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-semibold text-slate-300 flex items-center space-x-2">
            <ChartBarIcon className="w-5 h-5" />
            <span>Indicadores Selecionados</span>
          </h3>
          <span className="text-xs text-slate-500">{selectedIndicators.length} ativos</span>
        </div>

        {selectedIndicators.length === 0 ? (
          <div className="text-center py-6 text-slate-500">
            <ChartBarIcon className="w-8 h-8 mx-auto text-slate-500 mb-2" />
            <p className="text-sm">Nenhum indicador selecionado</p>
            <p className="text-xs mt-1">Adicione indicadores abaixo</p>
          </div>
        ) : (
          <div className="space-y-2">
            {selectedIndicators.map((indicator) => {
              const template = AVAILABLE_INDICATORS.find((i) => i.id === indicator.type);
              const isEditing = editingIndicator === indicator.id;

              return (
                <div key={indicator.id} className="border border-border rounded-lg p-3">
                  <div className="flex items-start justify-between">
                    <div className="flex-1">
                      <div className="flex items-center space-x-2">
                        <span className="font-medium text-slate-100 text-sm">
                          {template?.name || indicator.name || indicator.type}
                        </span>
                        <span className="text-xs bg-surface text-slate-400 px-2 py-0.5 rounded">
                          {template?.category}
                        </span>
                      </div>

                      {/* Parameters */}
                      {isEditing && template && template.params.length > 0 && (
                        <div className="mt-3 space-y-3">
                          {template.params.map((param) => {
                            const isRange = indicator.paramRanges?.[param.name];
                            const value = indicator.params[param.name];

                            return (
                              <div key={param.name} className="border border-border rounded p-2">
                                <div className="flex items-center justify-between mb-2">
                                  <label className="block text-xs font-medium text-slate-300">
                                    {param.label}
                                  </label>
                                  <button
                                    onClick={() => toggleRange(indicator.id, param.name)}
                                    className="text-xs px-2 py-1 rounded bg-surface hover:bg-card-hover transition-colors"
                                  >
                                    {isRange ? '📊 Range' : '🔢 Fixo'}
                                  </button>
                                </div>

                                {isRange ? (
                                  <div className="grid grid-cols-3 gap-2">
                                    <div>
                                      <label className="block text-xs text-slate-500 mb-1">Min</label>
                                      <input
                                        type="number"
                                        value={value.min}
                                        onChange={(e) =>
                                          updateRangeParam(
                                            indicator.id,
                                            param.name,
                                            'min',
                                            parseFloat(e.target.value),
                                          )
                                        }
                                        min={param.min}
                                        max={value.max}
                                        step={param.step || 1}
                                        className="input text-sm"
                                      />
                                    </div>
                                    <div>
                                      <label className="block text-xs text-slate-500 mb-1">Max</label>
                                      <input
                                        type="number"
                                        value={value.max}
                                        onChange={(e) =>
                                          updateRangeParam(
                                            indicator.id,
                                            param.name,
                                            'max',
                                            parseFloat(e.target.value),
                                          )
                                        }
                                        min={value.min}
                                        max={param.max}
                                        step={param.step || 1}
                                        className="input text-sm"
                                      />
                                    </div>
                                    <div>
                                      <label className="block text-xs text-slate-500 mb-1">Step</label>
                                      <input
                                        type="number"
                                        value={value.step}
                                        onChange={(e) =>
                                          updateRangeParam(
                                            indicator.id,
                                            param.name,
                                            'step',
                                            parseFloat(e.target.value),
                                          )
                                        }
                                        min={param.step || 1}
                                        max={10}
                                        step={param.step || 1}
                                        className="input text-sm"
                                      />
                                    </div>
                                  </div>
                                ) : (
                                  <input
                                    type="number"
                                    value={value}
                                    onChange={(e) =>
                                      updateIndicatorParam(
                                        indicator.id,
                                        param.name,
                                        parseFloat(e.target.value),
                                      )
                                    }
                                    min={param.min}
                                    max={param.max}
                                    step={param.step || 1}
                                    className="input text-sm"
                                  />
                                )}
                              </div>
                            );
                          })}
                        </div>
                      )}

                      {!isEditing && template && template.params.length > 0 && (
                        <div className="mt-1 flex flex-wrap gap-2">
                          {template.params.map((param) => {
                            const value = indicator.params[param.name];
                            const isRange = indicator.paramRanges?.[param.name];

                            // Format value based on whether it's a range or fixed
                            const displayValue = isRange && typeof value === 'object'
                              ? `${value.min}-${value.max} (±${value.step})`
                              : value;

                            return (
                              <span
                                key={param.name}
                                className="text-xs text-slate-500"
                              >
                                {param.label}: {displayValue}
                                {isRange && <span className="ml-1 text-accent-400">📊</span>}
                              </span>
                            );
                          })}
                        </div>
                      )}
                    </div>

                    <div className="flex items-center space-x-1 ml-2">
                      {template && template.params.length > 0 && (
                        <button
                          onClick={() =>
                            setEditingIndicator(isEditing ? null : indicator.id)
                          }
                          className="p-1 text-slate-500 hover:text-slate-300 rounded"
                          title="Editar parâmetros"
                        >
                          <Cog6ToothIcon className="w-4 h-4" />
                        </button>
                      )}
                      <button
                        onClick={() => removeIndicator(indicator.id)}
                        className="p-1 text-red-400 hover:text-red-300 rounded"
                        title="Remover"
                      >
                        <MinusIcon className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Available Indicators */}
      <div className="card">
        <h3 className="text-sm font-semibold text-slate-300 mb-3">
          Adicionar Indicadores
        </h3>

        <div className="space-y-2">
          {categories.map((category) => {
            const indicators = AVAILABLE_INDICATORS.filter(
              (i) => i.category === category,
            );
            const isExpanded = expandedCategory === category;

            return (
              <div key={category} className="border border-border rounded-lg">
                <button
                  onClick={() =>
                    setExpandedCategory(isExpanded ? null : category)
                  }
                  className="w-full px-3 py-2 flex items-center justify-between text-sm font-semibold text-slate-300 hover:bg-card-hover"
                >
                  <span>{category}</span>
                  <span className="text-xs text-slate-500">
                    {indicators.length} indicadores
                  </span>
                </button>

                {isExpanded && (
                  <div className="border-t border-border p-2 space-y-1">
                    {indicators.map((indicator) => {
                      const alreadyAdded = selectedIndicators.some(
                        (i) => i.type === indicator.id,
                      );

                      return (
                        <button
                          key={indicator.id}
                          onClick={() => !alreadyAdded && addIndicator(indicator)}
                          disabled={alreadyAdded}
                          className={`w-full text-left px-3 py-2 rounded-md text-sm flex items-center justify-between transition-colors ${
                            alreadyAdded
                              ? 'bg-surface text-slate-500 cursor-not-allowed'
                              : 'hover:bg-accent-500/10 text-slate-300'
                          }`}
                        >
                          <span>{indicator.name}</span>
                          {!alreadyAdded && (
                            <PlusIcon className="w-4 h-4 text-accent-400" />
                          )}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
