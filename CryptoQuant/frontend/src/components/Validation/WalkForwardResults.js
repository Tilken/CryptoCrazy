/**
 * Exibe resultados da validação Walk-Forward: curva de capital OOS e métricas agregadas.
 */
import React from 'react';
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  ReferenceLine,
} from 'recharts';

export default function WalkForwardResults({ result, onClose }) {
  if (!result) return null;

  const {
    avg_oos_sharpe,
    total_oos_return_compound,
    consistency,
    robustness_score,
    is_overfit,
    overfit_score,
    overfit_reasons,
    equity_curve_oos,
    periods,
    n_periods,
    symbol,
    interval,
  } = result;

  const chartData = (equity_curve_oos || []).map((eq, i) => ({ index: i, equity: eq }));

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold text-slate-100">Validação Walk-Forward</h3>
        {onClose && (
          <button type="button" className="text-slate-400 hover:text-slate-200" onClick={onClose}>
            ✕
          </button>
        )}
      </div>
      {symbol && (
        <p className="text-xs text-slate-500">
          {symbol} {interval} · {n_periods} períodos
        </p>
      )}

      {/* Métricas */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="bg-surface rounded-lg p-3">
          <div className="text-xs text-slate-500">Sharpe OOS (médio)</div>
          <div className="text-lg font-semibold text-slate-100">{avg_oos_sharpe != null ? avg_oos_sharpe.toFixed(3) : '—'}</div>
        </div>
        <div className="bg-surface rounded-lg p-3">
          <div className="text-xs text-slate-500">Retorno OOS (composto)</div>
          <div className={`text-lg font-semibold ${(total_oos_return_compound ?? 0) >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
            {total_oos_return_compound != null ? `${(total_oos_return_compound * 100).toFixed(2)}%` : '—'}
          </div>
        </div>
        <div className="bg-surface rounded-lg p-3">
          <div className="text-xs text-slate-500">Consistência</div>
          <div className="text-lg font-semibold text-slate-100">{consistency != null ? `${(consistency * 100).toFixed(0)}%` : '—'}</div>
        </div>
        <div className="bg-surface rounded-lg p-3">
          <div className="text-xs text-slate-500">Robustez</div>
          <div className="text-lg font-semibold text-slate-100">{robustness_score != null ? robustness_score.toFixed(1) : '—'}</div>
        </div>
      </div>

      {is_overfit && (
        <div className="bg-amber-500/10 border border-amber-500/30 rounded-lg p-3">
          <div className="text-xs font-semibold text-amber-400">Possível overfitting (score: {overfit_score?.toFixed(0) ?? '?'})</div>
          {overfit_reasons?.length > 0 && (
            <ul className="text-xs text-slate-300 mt-1 list-disc list-inside">
              {overfit_reasons.map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* Curva de capital OOS */}
      {chartData.length > 1 && (
        <div className="bg-surface rounded-lg p-3">
          <div className="text-xs text-slate-500 mb-2">Curva de capital (out-of-sample)</div>
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={chartData} margin={{ top: 5, right: 10, left: 0, bottom: 5 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" />
              <XAxis dataKey="index" tick={{ fontSize: 10 }} stroke="#64748b" />
              <YAxis tick={{ fontSize: 10 }} stroke="#64748b" domain={['auto', 'auto']} />
              <Tooltip
                contentStyle={{ backgroundColor: '#1e293b', border: '1px solid #334155' }}
                formatter={[(v) => v?.toFixed(4)]}
                labelFormatter={(i) => `Período ${i}`}
              />
              <ReferenceLine y={1} stroke="#64748b" strokeDasharray="2 2" />
              <Line type="monotone" dataKey="equity" stroke="#22c55e" strokeWidth={2} dot={false} name="Equity" />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Tabela por período (opcional) */}
      {periods?.length > 0 && (
        <div className="overflow-x-auto border border-border rounded-lg">
          <table className="w-full text-xs">
            <thead>
              <tr className="bg-slate-800/50 border-b border-border">
                <th className="text-left py-2 px-2 text-slate-400">#</th>
                <th className="text-right py-2 px-2 text-slate-400">Sharpe OOS</th>
                <th className="text-right py-2 px-2 text-slate-400">Retorno OOS</th>
                <th className="text-right py-2 px-2 text-slate-400">Degradação</th>
              </tr>
            </thead>
            <tbody>
              {periods.map((p) => (
                <tr key={p.period_id} className="border-b border-border/50">
                  <td className="py-1 px-2 text-slate-300">{p.period_id}</td>
                  <td className="py-1 px-2 text-right text-slate-200">{p.oos_sharpe?.toFixed(3) ?? '—'}</td>
                  <td className="py-1 px-2 text-right text-slate-200">{p.oos_return != null ? `${(p.oos_return * 100).toFixed(2)}%` : '—'}</td>
                  <td className="py-1 px-2 text-right text-slate-200">{p.degradation != null ? p.degradation.toFixed(2) : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
