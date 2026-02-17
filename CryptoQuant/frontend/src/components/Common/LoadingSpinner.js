import React from 'react';

export default function LoadingSpinner({ size = 'medium', text = 'Carregando...' }) {
  const sizeClasses =
    size === 'large' ? 'w-12 h-12 border-4' : size === 'small' ? 'w-4 h-4 border-2' : 'w-8 h-8 border-[3px]';

  return (
    <div className="flex flex-col items-center justify-center space-y-3">
      <div
        className={`animate-spin rounded-full border-accent-500/30 border-t-accent-400 ${sizeClasses}`}
        style={{ borderStyle: 'solid' }}
      />
      {text && <span className="text-sm text-slate-500">{text}</span>}
    </div>
  );
}
