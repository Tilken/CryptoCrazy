/**
 * Exibição de resultados da evolução
 */

import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  CheckCircleIcon,
  XCircleIcon,
  ChartBarIcon,
  BeakerIcon,
  BriefcaseIcon,
} from '@heroicons/react/24/outline';
import api from '../../services/api';
import WalkForwardResults from '../Validation/WalkForwardResults';

export default function EvolutionResults({ result }) {
  const navigate = useNavigate();
  const [showDetails, setShowDetails] = useState(false);
  const [strategyDetails, setStrategyDetails] = useState([]);
  const [loadingDetails, setLoadingDetails] = useState(false);
  const [wfResult, setWfResult] = useState(null);
  const [wfLoading, setWfLoading] = useState(false);
  const [wfError, setWfError] = useState(null);

  useEffect(() => {
    if (!showDetails || !result?.saved_strategy_ids?.length) {
      setStrategyDetails([]);
      return;
    }
    setLoadingDetails(true);
    api.portfolio
      .listStrategies({ params: { ids: result.saved_strategy_ids.join(',') } })
      .then((r) => setStrategyDetails(r?.strategies || []))
      .catch(() => setStrategyDetails([]))
      .finally(() => setLoadingDetails(false));
  }, [showDetails, result?.saved_strategy_ids]);

  if (!result) return null;

  const {
    best_train_fitness,
    best_test_fitness,
    generation,
    passed_filters,
    validation_passed,
    // Continuous Mining fields
    approved_count,
    total_runs,
    approval_rate,
    best_fitness_overall,
    saved_strategy_ids,
  } = result;

  // Check if this is a continuous mining result
  const isContinuousMining = typeof approved_count === 'number';

  // Overall success
  const success =
    passed_filters && validation_passed && typeof best_test_fitness === 'number'
      ? best_test_fitness > 0.5
      : false;

  return (
    <div className="card">
      <div className="flex items-center justify-between mb-6">
        <h2 className="text-sm font-semibold text-slate-100">
          {isContinuousMining ? 'Resultados do Mining' : 'Resultados'}
        </h2>

        {isContinuousMining ? (
          <div className="flex items-center space-x-2 text-accent-400">
            <CheckCircleIcon className="w-6 h-6" />
            <span className="font-medium">Mining Concluído</span>
          </div>
        ) : success ? (
          <div className="flex items-center space-x-2 text-emerald-400">
            <CheckCircleIcon className="w-6 h-6" />
            <span className="font-medium">Aprovada</span>
          </div>
        ) : (
          <div className="flex items-center space-x-2 text-red-400">
            <XCircleIcon className="w-6 h-6" />
            <span className="font-medium">Reprovada</span>
          </div>
        )}
      </div>

      {/* Continuous Mining Summary */}
      {isContinuousMining && (
        <div className="bg-emerald-500/10 border-2 border-emerald-500/20 rounded-lg p-6 mb-6">
          <div className="flex items-center space-x-2 mb-4">
            <CheckCircleIcon className="w-6 h-6 text-emerald-400" />
            <h3 className="text-sm font-semibold text-emerald-200">
              Mining Completo - {approved_count} Estratégias Salvas!
            </h3>
          </div>

          <div className="grid grid-cols-4 gap-4 mb-4">
            <div className="bg-card rounded-lg p-3">
              <div className="text-xs text-slate-400 mb-1">Estratégias Aprovadas</div>
              <div className="text-2xl font-bold text-emerald-400">{approved_count}</div>
            </div>

            <div className="bg-card rounded-lg p-3">
              <div className="text-xs text-slate-400 mb-1">Total de Runs</div>
              <div className="text-2xl font-bold text-accent-400">{total_runs}</div>
            </div>

            <div className="bg-card rounded-lg p-3">
              <div className="text-xs text-slate-400 mb-1">Taxa de Aprovação</div>
              <div className="text-2xl font-bold text-violet-400">
                {approval_rate ? `${approval_rate.toFixed(1)}%` : '—'}
              </div>
            </div>

            <div className="bg-card rounded-lg p-3">
              <div className="text-xs text-slate-400 mb-1">Melhor Fitness</div>
              <div className="text-2xl font-bold text-amber-400">
                {best_fitness_overall ? best_fitness_overall.toFixed(4) : '—'}
              </div>
            </div>
          </div>

          {saved_strategy_ids && saved_strategy_ids.length > 0 && (
            <div className="bg-card rounded-lg p-3 space-y-3">
              <div className="text-xs text-slate-400">
                IDs das Estratégias Salvas
              </div>
              <div className="flex flex-wrap gap-2">
                {saved_strategy_ids.map((id) => (
                  <span
                    key={id}
                    className="px-2 py-1 bg-emerald-500/10 text-emerald-300 text-xs font-medium rounded"
                  >
                    #{id}
                  </span>
                ))}
              </div>
              <button
                type="button"
                onClick={() =>
                  navigate('/portfolio', { state: { strategyIds: saved_strategy_ids } })
                }
                className="btn btn-primary flex items-center gap-2"
              >
                <BriefcaseIcon className="w-4 h-4" />
                Otimizar portfólio com estas
              </button>
            </div>
          )}

          <div className="mt-4 text-sm text-emerald-300">
            Todas as estratégias foram validadas e salvas no banco de dados. Próximo passo: otimizar pesos no Portfolio.
          </div>
        </div>
      )}

      {/* Metrics (only for single evolution) */}
      {!isContinuousMining && (
      <div className="grid grid-cols-3 gap-4 mb-6">
        <div className="bg-surface rounded-lg p-4">
          <div className="flex items-center space-x-2 text-slate-400 mb-2">
            <ChartBarIcon className="w-5 h-5" />
            <span className="text-sm">Fitness (Train)</span>
          </div>
          <div className="text-2xl font-bold text-slate-100">
            {typeof best_train_fitness === 'number'
              ? best_train_fitness.toFixed(4)
              : '—'}
          </div>
        </div>

        <div className="bg-surface rounded-lg p-4">
          <div className="flex items-center space-x-2 text-slate-400 mb-2">
            <ChartBarIcon className="w-5 h-5" />
            <span className="text-sm">Fitness (Test)</span>
          </div>
          <div className="text-2xl font-bold text-slate-100">
            {typeof best_test_fitness === 'number'
              ? best_test_fitness.toFixed(4)
              : '—'}
          </div>
        </div>

        <div className="bg-surface rounded-lg p-4">
          <div className="flex items-center space-x-2 text-slate-400 mb-2">
            <BeakerIcon className="w-5 h-5" />
            <span className="text-sm">Gerações</span>
          </div>
          <div className="text-2xl font-bold text-slate-100">
            {generation != null ? generation : '—'}
          </div>
        </div>
      </div>
      )}

      {/* Validation checks (only for single evolution) */}
      {!isContinuousMining && (
      <div className="space-y-3">
        <h3 className="text-sm font-semibold text-slate-300 mb-2">Validações</h3>

        <div
          className={`flex items-center space-x-3 p-3 rounded-lg ${
            passed_filters ? 'bg-emerald-500/10' : 'bg-red-500/10'
          }`}
        >
          {passed_filters ? (
            <CheckCircleIcon className="w-5 h-5 text-emerald-400 flex-shrink-0" />
          ) : (
            <XCircleIcon className="w-5 h-5 text-red-400 flex-shrink-0" />
          )}
          <span
            className={`text-sm ${
              passed_filters ? 'text-emerald-300' : 'text-red-300'
            }`}
          >
            Filtros de Física (Hurst + Entropy)
          </span>
        </div>

        <div
          className={`flex items-center space-x-3 p-3 rounded-lg ${
            validation_passed ? 'bg-emerald-500/10' : 'bg-red-500/10'
          }`}
        >
          {validation_passed ? (
            <CheckCircleIcon className="w-5 h-5 text-emerald-400 flex-shrink-0" />
          ) : (
            <XCircleIcon className="w-5 h-5 text-red-400 flex-shrink-0" />
          )}
          <span
            className={`text-sm ${
              validation_passed ? 'text-emerald-300' : 'text-red-300'
            }`}
          >
            Validação Estatística (CPCV + DSR)
          </span>
        </div>

        <div
          className={`flex items-center space-x-3 p-3 rounded-lg ${
            typeof best_test_fitness === 'number' && best_test_fitness > 0.5
              ? 'bg-emerald-500/10'
              : 'bg-red-500/10'
          }`}
        >
          {typeof best_test_fitness === 'number' && best_test_fitness > 0.5 ? (
            <CheckCircleIcon className="w-5 h-5 text-emerald-400 flex-shrink-0" />
          ) : (
            <XCircleIcon className="w-5 h-5 text-red-400 flex-shrink-0" />
          )}
          <span
            className={`text-sm ${
              typeof best_test_fitness === 'number' && best_test_fitness > 0.5
                ? 'text-emerald-300'
                : 'text-red-300'
            }`}
          >
            Out-of-Sample (Sharpe &gt; 0.5)
          </span>
        </div>
      </div>
      )}

      {/* Actions */}
      <div className="mt-6 flex space-x-3">
        <button
          type="button"
          className="btn btn-primary flex-1"
          onClick={() => setShowDetails(true)}
        >
          Ver Detalhes Completos
        </button>
        {isContinuousMining && saved_strategy_ids?.length > 0 && (
          <button
            type="button"
            className="btn btn-secondary flex-1"
            onClick={() => navigate('/portfolio', { state: { strategyIds: saved_strategy_ids } })}
          >
            Otimizar Portfólio
          </button>
        )}
        {!isContinuousMining && success && (
          <button type="button" className="btn btn-secondary flex-1" onClick={() => navigate('/portfolio')}>
            Ir ao Portfólio
          </button>
        )}
      </div>

      {/* Modal Detalhes */}
      {showDetails && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60" onClick={() => setShowDetails(false)}>
          <div className="card max-w-3xl w-full max-h-[90vh] overflow-auto" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-sm font-semibold text-slate-100">Detalhes do resultado</h3>
              <button type="button" className="text-slate-400 hover:text-slate-200" onClick={() => setShowDetails(false)}>✕</button>
            </div>
            <dl className="space-y-2 text-sm mb-4">
              {typeof best_train_fitness === 'number' && <><dt className="text-slate-500">Fitness (treino)</dt><dd className="text-slate-200">{best_train_fitness.toFixed(4)}</dd></>}
              {typeof best_test_fitness === 'number' && <><dt className="text-slate-500">Fitness (teste)</dt><dd className="text-slate-200">{best_test_fitness.toFixed(4)}</dd></>}
              {generation != null && <><dt className="text-slate-500">Gerações</dt><dd className="text-slate-200">{generation}</dd></>}
              {typeof approved_count === 'number' && <><dt className="text-slate-500">Aprovadas</dt><dd className="text-slate-200">{approved_count}</dd></>}
              {typeof total_runs === 'number' && <><dt className="text-slate-500">Total runs</dt><dd className="text-slate-200">{total_runs}</dd></>}
              {typeof approval_rate === 'number' && <><dt className="text-slate-500">Taxa aprovação</dt><dd className="text-slate-200">{approval_rate.toFixed(1)}%</dd></>}
              {saved_strategy_ids?.length > 0 && <><dt className="text-slate-500">IDs salvos</dt><dd className="text-slate-200">{saved_strategy_ids.join(', ')}</dd></>}
            </dl>

            <h4 className="text-xs font-semibold text-slate-400 uppercase tracking-wide mb-2">Desempenho de cada estratégia</h4>
            {loadingDetails ? (
              <p className="text-slate-500 text-sm">Carregando...</p>
            ) : strategyDetails.length > 0 ? (
              <div className="overflow-x-auto border border-border rounded-lg mb-4">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-border bg-surface">
                      <th className="text-left py-2 px-3 text-slate-400 font-medium">ID</th>
                      <th className="text-left py-2 px-3 text-slate-400 font-medium">Nome</th>
                      <th className="text-left py-2 px-3 text-slate-400 font-medium">Símbolo</th>
                      <th className="text-left py-2 px-3 text-slate-400 font-medium">TF</th>
                      <th className="text-right py-2 px-3 text-slate-400 font-medium">Sharpe</th>
                      <th className="text-right py-2 px-3 text-slate-400 font-medium">OOS Sharpe</th>
                      <th className="text-right py-2 px-3 text-slate-400 font-medium">Retorno</th>
                    </tr>
                  </thead>
                  <tbody>
                    {strategyDetails.map((s) => (
                      <tr key={s.id} className="border-b border-border/50">
                        <td className="py-2 px-3 text-slate-300">{s.id}</td>
                        <td className="py-2 px-3 text-slate-200 truncate max-w-[180px]" title={s.name}>{s.name}</td>
                        <td className="py-2 px-3 text-slate-300">{s.symbol}</td>
                        <td className="py-2 px-3 text-slate-300">{s.timeframe}</td>
                        <td className="py-2 px-3 text-right text-slate-200">{s.sharpe_ratio != null ? s.sharpe_ratio.toFixed(3) : '—'}</td>
                        <td className="py-2 px-3 text-right text-slate-200">{s.oos_sharpe != null ? s.oos_sharpe.toFixed(3) : '—'}</td>
                        <td className="py-2 px-3 text-right text-slate-200">{s.total_return != null ? `${(s.total_return * 100).toFixed(2)}%` : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : saved_strategy_ids?.length > 0 ? (
              <p className="text-slate-500 text-sm mb-4">IDs salvos: {saved_strategy_ids.join(', ')} (carregue a lista na página Portfolio)</p>
            ) : null}

            {wfError && (
              <div className="mb-4 p-3 bg-red-500/10 border border-red-500/30 rounded text-sm text-red-300">{wfError}</div>
            )}
            {wfLoading && (
              <p className="mb-4 text-slate-400 text-sm">Rodando validação Walk-Forward...</p>
            )}
            {wfResult && (
              <div className="mb-4 p-4 bg-surface border border-border rounded-lg">
                <WalkForwardResults result={wfResult} onClose={() => { setWfResult(null); setWfError(null); }} />
              </div>
            )}
            {saved_strategy_ids?.length > 0 && (
              <div className="flex flex-col sm:flex-row gap-2 flex-wrap">
                <button type="button" className="btn btn-primary flex-1" onClick={() => { setShowDetails(false); navigate('/portfolio', { state: { strategyIds: saved_strategy_ids } }); }}>
                  Otimizar portfólio com estas
                </button>
                <button type="button" className="btn btn-secondary flex-1" onClick={() => { setShowDetails(false); navigate('/backtest', { state: { strategyIds: saved_strategy_ids } }); }}>
                  Rodar Backtest
                </button>
                <button
                  type="button"
                  className="btn btn-secondary flex-1"
                  disabled={wfLoading}
                  onClick={() => {
                    setWfError(null);
                    setWfResult(null);
                    setWfLoading(true);
                    api.validation
                      .walkForward({ strategy_id: saved_strategy_ids[0], days: 180 })
                      .then(setWfResult)
                      .catch((e) => setWfError(e?.detail || e?.message || 'Erro ao rodar Walk-Forward'))
                      .finally(() => setWfLoading(false));
                  }}
                >
                  {wfLoading ? 'Rodando...' : 'Rodar Validação Walk-Forward'}
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

