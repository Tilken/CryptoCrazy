import React from 'react';

export default function StatisticsCard({ title, value, subtitle, change, format = 'number' }) {
  let changeLabel = null;
  if (typeof change === 'number') {
    const sign = change >= 0 ? '+' : '';
    changeLabel = `${sign}${change.toFixed(2)}%`;
  }

  return (
    <div className="card">
      <div className="text-sm text-slate-500 mb-1">{title}</div>
      <div className="text-2xl font-semibold text-slate-100">{value}</div>
      <div className="mt-1 flex items-center justify-between text-xs text-slate-500">
        <span>{subtitle}</span>
        {changeLabel && (
          <span className={change >= 0 ? 'text-emerald-400' : 'text-red-400'}>
            {changeLabel}
          </span>
        )}
      </div>
    </div>
  );
}

