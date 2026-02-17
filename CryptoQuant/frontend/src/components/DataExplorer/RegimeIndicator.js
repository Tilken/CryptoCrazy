import React from 'react';

export default function RegimeIndicator({ regime }) {
  if (!regime) return null;

  const { regime_type, hurst_exponent, entropy, confidence, description } = regime;

  const colorByRegime = {
    trending: 'bg-emerald-500/10 border-emerald-500/30',
    mean_reverting: 'bg-accent-500/10 border-accent-500/30',
    random_walk: 'bg-amber-500/10 border-amber-500/30',
  }[regime_type] || 'bg-surface border-border';

  return (
    <div className={`card flex flex-col md:flex-row md:items-center md:justify-between border ${colorByRegime}`}>
      <div>
        <h2 className="text-xl font-semibold mb-2 text-slate-100">Regime de Mercado</h2>
        <p className="text-slate-400">{description}</p>
      </div>
      <div className="mt-4 md:mt-0 flex flex-wrap gap-4">
        <div>
          <div className="text-xs text-slate-500 uppercase">Regime</div>
          <div className="text-lg font-semibold text-slate-200">
            {regime_type === 'trending' && 'Tendência'}
            {regime_type === 'mean_reverting' && 'Reversão à Média'}
            {regime_type === 'random_walk' && 'Random Walk'}
          </div>
        </div>
        <div>
          <div className="text-xs text-slate-500 uppercase">Hurst</div>
          <div className="text-lg font-semibold text-slate-200">{hurst_exponent.toFixed(2)}</div>
        </div>
        <div>
          <div className="text-xs text-slate-500 uppercase">Entropy</div>
          <div className="text-lg font-semibold text-slate-200">{entropy.toFixed(2)}</div>
        </div>
        <div>
          <div className="text-xs text-slate-500 uppercase">Confiança</div>
          <div className="text-lg font-semibold text-slate-200">{(confidence * 100).toFixed(0)}%</div>
        </div>
      </div>
    </div>
  );
}

