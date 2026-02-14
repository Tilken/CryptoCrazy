import React from 'react';

export default function LoadingSpinner({ size = 'medium' }) {
  const sizeClasses =
    size === 'large' ? 'w-12 h-12 border-4' : size === 'small' ? 'w-4 h-4 border-2' : 'w-8 h-8 border-3';

  return (
    <div className="flex flex-col items-center justify-center space-y-2">
      <div
        className={`animate-spin rounded-full border-t-transparent border-primary-500 ${sizeClasses}`}
        style={{ borderStyle: 'solid' }}
      />
      <span className="text-sm text-gray-500">Carregando...</span>
    </div>
  );
}

