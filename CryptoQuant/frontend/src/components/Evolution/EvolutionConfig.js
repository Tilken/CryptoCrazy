/**
 * Painel de configuração da evolução
 */

import React from 'react';
import { PlayIcon } from '@heroicons/react/24/solid';

export default function EvolutionConfig({ config, onChange, onStart, isRunning, disabled }) {
  const handleChange = (key, value) => {
    onChange({ ...config, [key]: value });
  };

  return (
    <div className="card">
      <h2 className="text-sm font-semibold text-slate-100 mb-6">Configuração</h2>

      <div className="space-y-6">
        {/* Population */}
        <div>
          <label className="block text-sm font-semibold text-slate-300 mb-2">
            Tamanho da População
          </label>
          <input
            type="number"
            min="20"
            max="1000"
            value={config.population_size}
            onChange={(e) => handleChange('population_size', parseInt(e.target.value, 10) || 20)}
            className="input"
            disabled={isRunning}
          />
          <p className="text-xs text-slate-500 mt-1">
            Recomendado: 100-500 (maior = melhor, mas mais lento)
          </p>
        </div>

        {/* Generations */}
        <div>
          <label className="block text-sm font-semibold text-slate-300 mb-2">
            Número de Gerações
          </label>
          <input
            type="number"
            min="10"
            max="500"
            value={config.n_generations}
            onChange={(e) => handleChange('n_generations', parseInt(e.target.value, 10) || 10)}
            className="input"
            disabled={isRunning}
          />
          <p className="text-xs text-slate-500 mt-1">Recomendado: 50-200</p>
        </div>

        {/* Fitness Formula */}
        <div>
          <label className="block text-sm font-semibold text-slate-300 mb-2">
            Fórmula de Fitness
          </label>
          <select
            value={config.fitness_formula || 'sharpe_simple'}
            onChange={(e) => handleChange('fitness_formula', e.target.value)}
            className="input"
            disabled={isRunning}
          >
            <option value="sharpe_simple">Sharpe simples (Sharpe + bônus/penalidade)</option>
            <option value="sharpe_with_dd">Sharpe + DD (0.7×Sharpe + 0.3×(1−|DD|))</option>
          </select>
          <p className="text-xs text-slate-500 mt-1">
            sharpe_with_dd controla risco (drawdown) de forma explícita.
          </p>
        </div>

        {/* Train/Test Split */}
        <div>
          <label className="block text-sm font-semibold text-slate-300 mb-2">
            Train/Test Split: {(config.train_split * 100).toFixed(0)}% /{' '}
            {((1 - config.train_split) * 100).toFixed(0)}%
          </label>
          <input
            type="range"
            min="0.5"
            max="0.9"
            step="0.05"
            value={config.train_split}
            onChange={(e) => handleChange('train_split', parseFloat(e.target.value) || 0.7)}
            className="w-full"
            disabled={isRunning}
          />
        </div>

        {/* Max Indicators per Strategy */}
        <div className="border-t border-border pt-4 bg-accent-500/10 p-4 rounded">
          <label className="block text-sm font-semibold text-slate-300 mb-2">
            🎯 Máximo de Indicadores por Estratégia
          </label>
          <input
            type="number"
            min="1"
            max="20"
            value={config.max_indicators_per_strategy || 6}
            onChange={(e) => handleChange('max_indicators_per_strategy', parseInt(e.target.value, 10) || 6)}
            className="input"
            disabled={isRunning}
          />
          <p className="text-xs text-slate-400 mt-2">
            Cada estratégia usará <strong>até {config.max_indicators_per_strategy || 6} indicadores</strong> selecionados aleatoriamente do pool disponível.
          </p>
          <p className="text-xs text-accent-400 mt-1">
            💡 Previne overfitting: você pode selecionar 20 indicadores, mas cada estratégia usa apenas {config.max_indicators_per_strategy || 6}.
          </p>
        </div>

        {/* Multi-Timeframe */}
        <div className="border-t border-border pt-4">
          <label className="flex items-center space-x-2 mb-3">
            <input
              type="checkbox"
              checked={config.use_multi_timeframe || false}
              onChange={(e) => handleChange('use_multi_timeframe', e.target.checked)}
              className="rounded"
              disabled={isRunning}
            />
            <span className="text-sm font-semibold text-slate-300">
              Multi-Timeframe Testing 🔥
            </span>
          </label>

          {config.use_multi_timeframe && (
            <div className="ml-6 space-y-2">
              <p className="text-xs text-slate-500 mb-2">
                Testar estratégia em múltiplos timeframes
              </p>
              <div className="flex flex-wrap gap-2">
                {['15m', '1h', '4h', '1d'].map((tf) => (
                  <label key={tf} className="flex items-center space-x-1">
                    <input
                      type="checkbox"
                      checked={(config.test_timeframes || ['1h']).includes(tf)}
                      onChange={(e) => {
                        const current = config.test_timeframes || ['1h'];
                        const updated = e.target.checked
                          ? [...current, tf]
                          : current.filter((t) => t !== tf);
                        handleChange('test_timeframes', updated.length > 0 ? updated : ['1h']);
                      }}
                      className="rounded"
                      disabled={isRunning}
                    />
                    <span className="text-xs text-slate-300">{tf}</span>
                  </label>
                ))}
              </div>
              <p className="text-xs text-accent-400 mt-2">
                ✓ Estratégia será testada em {(config.test_timeframes || ['1h']).length} timeframe(s)
              </p>
            </div>
          )}
        </div>

        {/* Filters */}
        <div className="border-t border-border pt-4">
          <h3 className="text-sm font-semibold text-slate-300 mb-3">Filtros</h3>

          <label className="flex items-center space-x-2 mb-3">
            <input
              type="checkbox"
              checked={config.use_filters}
              onChange={(e) => handleChange('use_filters', e.target.checked)}
              className="rounded"
              disabled={isRunning}
            />
            <span className="text-sm">Usar filtros de física (Hurst + Entropy)</span>
          </label>

          <div className="space-y-3 ml-6">
            <div>
              <label className="block text-sm text-slate-400 mb-1">Sharpe Mínimo</label>
              <input
                type="number"
                min="0"
                max="5"
                step="0.1"
                value={config.min_sharpe}
                onChange={(e) => handleChange('min_sharpe', parseFloat(e.target.value) || 0)}
                className="input"
                disabled={isRunning || !config.use_filters}
              />
            </div>

            <div>
              <label className="block text-sm text-slate-400 mb-1">Mín. Trades/Semana</label>
              <input
                type="number"
                min="0"
                max="10"
                step="0.1"
                value={config.min_trades_per_week}
                onChange={(e) =>
                  handleChange('min_trades_per_week', parseFloat(e.target.value) || 0)
                }
                className="input"
                disabled={isRunning || !config.use_filters}
              />
            </div>

            <div>
              <label className="block text-sm text-slate-400 mb-1">
                Máx. Gap de Dados (horas)
              </label>
              <input
                type="number"
                min="0"
                max="1000"
                step="1"
                value={config.max_allowed_data_gap_hours ?? 96.0}
                onChange={(e) =>
                  handleChange(
                    'max_allowed_data_gap_hours',
                    parseFloat(e.target.value) || 0,
                  )
                }
                className="input"
                disabled={isRunning || !config.use_filters}
              />
              <p className="text-xs text-slate-500 mt-1">
                Estratégias em datasets com gaps maiores que este valor serão rejeitadas.
              </p>
            </div>
          </div>
        </div>

        {/* Validation */}
        <div className="border-t border-border pt-4">
          <h3 className="text-sm font-semibold text-slate-300 mb-3">Validação</h3>

          <label className="flex items-center space-x-2 mb-3">
            <input
              type="checkbox"
              checked={config.validate_best}
              onChange={(e) => handleChange('validate_best', e.target.checked)}
              className="rounded"
              disabled={isRunning}
            />
            <span className="text-sm">Validar melhor estratégia (CPCV + DSR)</span>
          </label>

          <label className="flex items-center space-x-2">
            <input
              type="checkbox"
              checked={config.use_monte_carlo}
              onChange={(e) => handleChange('use_monte_carlo', e.target.checked)}
              className="rounded"
              disabled={isRunning}
            />
            <span className="text-sm">Simulação Monte Carlo</span>
          </label>

          {config.use_monte_carlo && (
            <div className="ml-6 mt-3">
              <label className="block text-sm text-slate-400 mb-1">Nº de Simulações</label>
              <input
                type="number"
                min="10"
                max="1000"
                value={config.monte_carlo_simulations}
                onChange={(e) =>
                  handleChange(
                    'monte_carlo_simulations',
                    parseInt(e.target.value, 10) || config.monte_carlo_simulations,
                  )
                }
                className="input"
                disabled={isRunning}
              />
            </div>
          )}
        </div>

        {/* Continuous Mining */}
        <div className="border-t border-border pt-4">
          <h3 className="text-sm font-semibold text-slate-300 mb-3">
            🔄 Continuous Mining
          </h3>

          <label className="flex items-center space-x-2 mb-3">
            <input
              type="checkbox"
              checked={config.continuous_mode || false}
              onChange={(e) => handleChange('continuous_mode', e.target.checked)}
              className="rounded"
              disabled={isRunning}
            />
            <span className="text-sm font-medium">
              Ativar Mining Contínuo
            </span>
          </label>

          {config.continuous_mode && (
            <div className="space-y-3 ml-6">
              <div>
                <label className="block text-sm text-slate-400 mb-1">
                  Target de Estratégias
                </label>
                <input
                  type="number"
                  min="1"
                  max="100"
                  value={config.target_strategies || 10}
                  onChange={(e) =>
                    handleChange('target_strategies', parseInt(e.target.value, 10) || 10)
                  }
                  className="input"
                  disabled={isRunning}
                />
                <p className="text-xs text-slate-500 mt-1">
                  Quantas estratégias aprovadas você quer
                </p>
              </div>

              <label className="flex items-center space-x-2">
                <input
                  type="checkbox"
                  checked={config.auto_save ?? true}
                  onChange={(e) => handleChange('auto_save', e.target.checked)}
                  className="rounded"
                  disabled={isRunning}
                />
                <span className="text-sm">Salvar automaticamente</span>
              </label>

              <div className="bg-accent-500/10 border border-accent-500/20 rounded-lg p-3 mt-3">
                <p className="text-xs text-accent-300">
                  <strong>Mining contínuo:</strong> Roda evoluções em loop até ter{' '}
                  {config.target_strategies || 10} estratégias aprovadas (que passam nos filtros
                  e validação).
                </p>
              </div>
            </div>
          )}
        </div>

        {/* Start button */}
        <button
          onClick={onStart}
          disabled={isRunning || disabled}
          className="btn btn-primary w-full flex items-center justify-center space-x-2"
        >
          <PlayIcon className="w-5 h-5" />
          <span>{isRunning ? 'Evolução em Andamento...' : 'Iniciar Evolução'}</span>
        </button>
      </div>
    </div>
  );
}

