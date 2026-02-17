/**
 * Sistema de Presets para Configuração de Evolução
 * Permite salvar e carregar configurações pré-definidas
 */

import React, { useState, useEffect } from 'react';
import {
  BookmarkIcon,
  PlusIcon,
  TrashIcon,
  ArrowDownTrayIcon,
  CheckIcon,
  PencilIcon,
} from '@heroicons/react/24/outline';

// Presets padrão baseados em CONFIGURACAO_OTIMIZADA.md
const DEFAULT_PRESETS = {
  'teste_rapido': {
    name: '🚀 Teste Rápido',
    description: 'Configuração permissiva para aprovações rápidas',
    config: {
      population_size: 100,
      n_generations: 50,
      train_split: 0.7,
      max_indicators_per_strategy: 4,
      use_filters: false,
      min_sharpe: 0.3,
      min_trades_per_week: 0.5,
      validate_best: false,
      use_monte_carlo: false,
      use_multi_timeframe: false,
      test_timeframes: ['1h'],
      continuous_mode: true,
      target_strategies: 5,
      auto_save: true,
    },
    indicators: [
      { id: 'ind_rsi_1', type: 'rsi', params: { period: { min: 10, max: 30, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_macd_1', type: 'macd', params: { fast: { min: 8, max: 16, step: 1 }, slow: { min: 20, max: 32, step: 1 }, signal: { min: 7, max: 11, step: 1 } }, paramRanges: { fast: true, slow: true, signal: true } },
      { id: 'ind_bbands_1', type: 'bbands', params: { period: { min: 15, max: 25, step: 1 }, std: { min: 1.5, max: 2.5, step: 0.1 } }, paramRanges: { period: true, std: true } },
      { id: 'ind_ema_1', type: 'ema', params: { period: { min: 8, max: 16, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_ema_2', type: 'ema', params: { period: { min: 20, max: 32, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_atr_1', type: 'atr', params: { period: { min: 10, max: 20, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_stoch_1', type: 'stoch', params: { k_period: { min: 10, max: 18, step: 1 }, d_period: { min: 2, max: 5, step: 1 } }, paramRanges: { k_period: true, d_period: true } },
      { id: 'ind_adx_1', type: 'adx', params: { period: { min: 10, max: 18, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_cci_1', type: 'cci', params: { period: { min: 15, max: 25, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_williams_1', type: 'williams_r', params: { period: { min: 10, max: 18, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_vwap_1', type: 'vwap', params: {}, paramRanges: {} },
    ]
  },
  'intermediario': {
    name: '⚙️ Intermediário',
    description: 'Configuração balanceada para estratégias sólidas',
    config: {
      population_size: 100,
      n_generations: 50,
      train_split: 0.7,
      max_indicators_per_strategy: 5,
      use_filters: true,
      min_sharpe: 0.5,
      min_trades_per_week: 1.0,
      validate_best: true,
      use_monte_carlo: false,
      use_multi_timeframe: false,
      test_timeframes: ['1h'],
      continuous_mode: true,
      target_strategies: 10,
      auto_save: true,
    },
    indicators: [
      { id: 'ind_rsi_1', type: 'rsi', params: { period: { min: 10, max: 30, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_macd_1', type: 'macd', params: { fast: { min: 8, max: 16, step: 1 }, slow: { min: 20, max: 32, step: 1 }, signal: { min: 7, max: 11, step: 1 } }, paramRanges: { fast: true, slow: true, signal: true } },
      { id: 'ind_bbands_1', type: 'bbands', params: { period: { min: 15, max: 25, step: 1 }, std: { min: 1.5, max: 2.5, step: 0.1 } }, paramRanges: { period: true, std: true } },
      { id: 'ind_ema_1', type: 'ema', params: { period: { min: 8, max: 16, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_ema_2', type: 'ema', params: { period: { min: 20, max: 32, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_atr_1', type: 'atr', params: { period: { min: 10, max: 20, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_stoch_1', type: 'stoch', params: { k_period: { min: 10, max: 18, step: 1 }, d_period: { min: 2, max: 5, step: 1 } }, paramRanges: { k_period: true, d_period: true } },
      { id: 'ind_adx_1', type: 'adx', params: { period: { min: 10, max: 18, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_cci_1', type: 'cci', params: { period: { min: 15, max: 25, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_williams_1', type: 'williams_r', params: { period: { min: 10, max: 18, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_vwap_1', type: 'vwap', params: {}, paramRanges: {} },
      { id: 'ind_dema_1', type: 'dema', params: { period: { min: 15, max: 27, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_mfi_1', type: 'mfi', params: { period: { min: 10, max: 18, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_roc_1', type: 'roc', params: { period: { min: 8, max: 16, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_vortex_1', type: 'vortex', params: { period: { min: 10, max: 18, step: 1 } }, paramRanges: { period: true } },
    ]
  },
  'producao': {
    name: '🏆 Produção',
    description: 'Configuração rigorosa para estratégias de qualidade',
    config: {
      population_size: 100,
      n_generations: 50,
      train_split: 0.7,
      max_indicators_per_strategy: 5,
      use_filters: true,
      min_sharpe: 0.8,
      min_trades_per_week: 1.5,
      validate_best: true,
      use_monte_carlo: true,
      monte_carlo_simulations: 100,
      use_multi_timeframe: true,
      test_timeframes: ['1h', '4h', '1d'],
      continuous_mode: true,
      target_strategies: 30,
      auto_save: true,
    },
    indicators: [
      // Trend (6)
      { id: 'ind_ema_1', type: 'ema', params: { period: { min: 8, max: 16, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_dema_1', type: 'dema', params: { period: { min: 15, max: 27, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_tema_1', type: 'tema', params: { period: { min: 15, max: 27, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_adx_1', type: 'adx', params: { period: { min: 10, max: 18, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_vortex_1', type: 'vortex', params: { period: { min: 10, max: 18, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_aroon_1', type: 'aroon', params: { period: { min: 20, max: 30, step: 1 } }, paramRanges: { period: true } },
      // Momentum (5)
      { id: 'ind_rsi_1', type: 'rsi', params: { period: { min: 10, max: 30, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_macd_1', type: 'macd', params: { fast: { min: 8, max: 16, step: 1 }, slow: { min: 20, max: 32, step: 1 }, signal: { min: 7, max: 11, step: 1 } }, paramRanges: { fast: true, slow: true, signal: true } },
      { id: 'ind_stoch_1', type: 'stoch', params: { k_period: { min: 10, max: 18, step: 1 }, d_period: { min: 2, max: 5, step: 1 } }, paramRanges: { k_period: true, d_period: true } },
      { id: 'ind_cci_1', type: 'cci', params: { period: { min: 15, max: 25, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_williams_1', type: 'williams_r', params: { period: { min: 10, max: 18, step: 1 } }, paramRanges: { period: true } },
      // Volatility (3)
      { id: 'ind_bbands_1', type: 'bbands', params: { period: { min: 15, max: 25, step: 1 }, std: { min: 1.5, max: 2.5, step: 0.1 } }, paramRanges: { period: true, std: true } },
      { id: 'ind_atr_1', type: 'atr', params: { period: { min: 10, max: 20, step: 1 } }, paramRanges: { period: true } },
      { id: 'ind_keltner_1', type: 'keltner', params: { period: { min: 15, max: 25, step: 1 }, multiplier: { min: 1.5, max: 2.5, step: 0.1 } }, paramRanges: { period: true, multiplier: true } },
      // Volume (2)
      { id: 'ind_vwap_1', type: 'vwap', params: {}, paramRanges: {} },
      { id: 'ind_mfi_1', type: 'mfi', params: { period: { min: 10, max: 18, step: 1 } }, paramRanges: { period: true } },
    ]
  }
};

export default function EvolutionPresets({
  currentConfig,
  currentIndicators,
  onLoadPreset,
  onLoadIndicators
}) {
  const [presets, setPresets] = useState(DEFAULT_PRESETS);
  const [customPresets, setCustomPresets] = useState({});
  const [showSaveDialog, setShowSaveDialog] = useState(false);
  const [newPresetName, setNewPresetName] = useState('');
  const [newPresetDesc, setNewPresetDesc] = useState('');
  const [selectedPreset, setSelectedPreset] = useState(null);
  const [editingPresetKey, setEditingPresetKey] = useState(null);

  // Load custom presets from localStorage
  useEffect(() => {
    const saved = localStorage.getItem('evolution_custom_presets');
    if (saved) {
      try {
        setCustomPresets(JSON.parse(saved));
      } catch (e) {
        console.error('Failed to load custom presets:', e);
      }
    }
  }, []);

  // Save custom presets to localStorage
  useEffect(() => {
    if (Object.keys(customPresets).length > 0) {
      localStorage.setItem('evolution_custom_presets', JSON.stringify(customPresets));
    }
  }, [customPresets]);

  const handleSavePreset = () => {
    if (!newPresetName.trim()) {
      alert('Digite um nome para o preset');
      return;
    }

    const presetKey = editingPresetKey || newPresetName.toLowerCase().replace(/\s+/g, '_');

    setCustomPresets({
      ...customPresets,
      [presetKey]: {
        name: newPresetName,
        description: newPresetDesc || 'Preset personalizado',
        config: { ...currentConfig },
        indicators: currentIndicators ? [...currentIndicators] : [],
        custom: true,
      }
    });

    setNewPresetName('');
    setNewPresetDesc('');
    setShowSaveDialog(false);
    setEditingPresetKey(null);
  };

  const handleEditPreset = (presetKey) => {
    const preset = customPresets[presetKey];
    if (preset) {
      setNewPresetName(preset.name);
      setNewPresetDesc(preset.description);
      setEditingPresetKey(presetKey);
      setShowSaveDialog(true);
      // Load preset config and indicators
      onLoadPreset(preset.config);
      if (preset.indicators && onLoadIndicators) {
        onLoadIndicators(preset.indicators);
      }
    }
  };

  const handleDeletePreset = (presetKey) => {
    if (window.confirm('Tem certeza que deseja excluir este preset?')) {
      const updated = { ...customPresets };
      delete updated[presetKey];
      setCustomPresets(updated);
    }
  };

  const handleLoadPreset = (presetKey) => {
    const preset = presets[presetKey] || customPresets[presetKey];
    if (preset) {
      onLoadPreset(preset.config);
      if (preset.indicators && onLoadIndicators) {
        onLoadIndicators(preset.indicators);
      }
      setSelectedPreset(presetKey);
      // Auto-clear selection after 2 seconds
      setTimeout(() => setSelectedPreset(null), 2000);
    }
  };

  const allPresets = { ...presets, ...customPresets };

  return (
    <div className="card p-4 mb-4">
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <BookmarkIcon className="w-5 h-5 text-accent-400" />
          <h3 className="text-sm font-semibold text-slate-100">Presets de Configuração</h3>
        </div>
        <button
          onClick={() => {
            setEditingPresetKey(null);
            setNewPresetName('');
            setNewPresetDesc('');
            setShowSaveDialog(!showSaveDialog);
          }}
          className="flex items-center gap-1 px-3 py-1 text-sm bg-accent-600 text-white rounded hover:bg-accent-500"
        >
          <PlusIcon className="w-4 h-4" />
          Salvar Atual
        </button>
      </div>

      {/* Save Dialog */}
      {showSaveDialog && (
        <div className="mb-4 p-4 bg-accent-500/10 border border-accent-500/20 rounded-lg">
          <h4 className="font-semibold text-slate-100 mb-2">
            {editingPresetKey ? 'Editar Preset' : 'Salvar Configuração Atual'}
          </h4>
          <div className="space-y-2">
            <input
              type="text"
              placeholder="Nome do preset"
              value={newPresetName}
              onChange={(e) => setNewPresetName(e.target.value)}
              className="input w-full"
              autoFocus
            />
            <input
              type="text"
              placeholder="Descrição (opcional)"
              value={newPresetDesc}
              onChange={(e) => setNewPresetDesc(e.target.value)}
              className="input w-full"
            />
            <div className="flex gap-2">
              <button
                onClick={handleSavePreset}
                className="btn-primary flex-1"
              >
                {editingPresetKey ? 'Atualizar' : 'Salvar'}
              </button>
              <button
                onClick={() => {
                  setShowSaveDialog(false);
                  setEditingPresetKey(null);
                }}
                className="btn-secondary flex-1"
              >
                Cancelar
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Presets Grid */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {Object.entries(allPresets).map(([key, preset]) => (
          <div
            key={key}
            className={`border rounded-lg p-3 transition-all cursor-pointer ${
              selectedPreset === key
                ? 'border-emerald-500/30 bg-emerald-500/5'
                : 'border-border hover:border-accent-500/30'
            }`}
            onClick={() => handleLoadPreset(key)}
          >
            <div className="flex items-start justify-between mb-2">
              <div className="flex items-center gap-2">
                <h4 className="font-semibold text-slate-100">{preset.name}</h4>
                {selectedPreset === key && (
                  <CheckIcon className="w-5 h-5 text-emerald-400" />
                )}
              </div>
              {preset.custom && (
                <div className="flex items-center gap-1">
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      handleEditPreset(key);
                    }}
                    className="text-accent-400 hover:text-accent-300"
                    title="Editar preset"
                  >
                    <PencilIcon className="w-4 h-4" />
                  </button>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      handleDeletePreset(key);
                    }}
                    className="text-red-400 hover:text-red-300"
                    title="Deletar preset"
                  >
                    <TrashIcon className="w-4 h-4" />
                  </button>
                </div>
              )}
            </div>
            <p className="text-xs text-slate-400 mb-3">{preset.description}</p>

            {/* Config Preview */}
            <div className="grid grid-cols-2 gap-2 text-xs mb-2">
              <div className="flex items-center justify-between">
                <span className="text-slate-500">Pop:</span>
                <span className="font-medium">{preset.config.population_size}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-500">Gen:</span>
                <span className="font-medium">{preset.config.n_generations}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-500">Máx Ind:</span>
                <span className="font-medium">{preset.config.max_indicators_per_strategy}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-500">Sharpe:</span>
                <span className="font-medium">{preset.config.min_sharpe}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-500">Filtros:</span>
                <span className={preset.config.use_filters ? 'text-emerald-400' : 'text-slate-500'}>
                  {preset.config.use_filters ? '✓' : '✗'}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-500">Validar:</span>
                <span className={preset.config.validate_best ? 'text-emerald-400' : 'text-slate-500'}>
                  {preset.config.validate_best ? '✓' : '✗'}
                </span>
              </div>
            </div>

            {/* Indicators Count */}
            {preset.indicators && (
              <div className="text-xs bg-accent-500/10 rounded px-2 py-1 mb-2">
                <span className="text-accent-400 font-medium">
                  📊 {preset.indicators.length} indicadores inclusos
                </span>
              </div>
            )}

            {/* Load Button */}
            <button
              className="w-full mt-3 flex items-center justify-center gap-1 px-3 py-1 text-xs bg-accent-600 text-white rounded hover:bg-accent-500"
            >
              <ArrowDownTrayIcon className="w-3 h-3" />
              Carregar
            </button>
          </div>
        ))}
      </div>

      {/* Info */}
      <div className="mt-3 p-2 bg-surface rounded text-xs text-slate-400">
        💡 <strong>Dica:</strong> Clique em um preset para carregar a configuração.
        Use "Salvar Atual" para criar seu próprio preset personalizado.
      </div>
    </div>
  );
}
