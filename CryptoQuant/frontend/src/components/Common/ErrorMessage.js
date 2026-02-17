import React from 'react';

export default function ErrorMessage({ title = 'Erro', message }) {
  return (
    <div className="card border-red-500/20 bg-red-500/5">
      <div className="flex items-start gap-3">
        <div className="p-1.5 rounded-lg bg-red-500/10 flex-shrink-0">
          <svg className="w-4 h-4 text-red-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-2.5L13.732 4c-.77-.833-1.964-.833-2.732 0L4.082 16.5c-.77.833.192 2.5 1.732 2.5z" />
          </svg>
        </div>
        <div>
          <h3 className="text-sm font-medium text-red-400">{title}</h3>
          <p className="text-sm text-slate-400 mt-0.5">{message}</p>
        </div>
      </div>
    </div>
  );
}
