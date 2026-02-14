import React from 'react';

export default function RegimeIndicator({ regime }) {
  if (!regime) return null;

  const { regime_type, hurst_exponent, entropy, confidence, description } = regime;

  const colorByRegime = {
    trending: 'bg-green-50 border-green-200',
    mean_reverting: 'bg-blue-50 border-blue-200',
    random_walk: 'bg-yellow-50 border-yellow-200',
  }[regime_type] || 'bg-gray-50 border-gray-200';

  return (
    <div className={`card flex flex-col md:flex-row md:items-center md:justify-between ${colorByRegime}`}>
      <div>
        <h2 className="text-xl font-semibold mb-2">Regime de Mercado</h2>
        <p className="text-gray-600">{description}</p>
      </div>
      <div className="mt-4 md:mt-0 flex flex-wrap gap-4">
        <div>
          <div className="text-xs text-gray-500 uppercase">Regime</div>
          <div className="text-lg font-semibold">
            {regime_type === 'trending' && 'Tendência'}
            {regime_type === 'mean_reverting' && 'Reversão à Média'}
            {regime_type === 'random_walk' && 'Random Walk'}
          </div>
        </div>
        <div>
          <div className="text-xs text-gray-500 uppercase">Hurst</div>
          <div className="text-lg font-semibold">{hurst_exponent.toFixed(2)}</div>
        </div>
        <div>
          <div className="text-xs text-gray-500 uppercase">Entropy</div>
          <div className="text-lg font-semibold">{entropy.toFixed(2)}</div>
        </div>
        <div>
          <div className="text-xs text-gray-500 uppercase">Confiança</div>
          <div className="text-lg font-semibold">{(confidence * 100).toFixed(0)}%</div>
        </div>
      </div>
    </div>
  );
}

