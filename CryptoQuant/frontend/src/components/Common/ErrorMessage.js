import React from 'react';

export default function ErrorMessage({ title, message }) {
  return (
    <div className="card border-red-200 bg-red-50">
      <h2 className="text-sm font-semibold text-red-700 mb-1">{title}</h2>
      <p className="text-sm text-red-600">{message}</p>
    </div>
  );
}

