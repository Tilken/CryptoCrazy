import React from 'react';

export default function DataTable({ data }) {
  if (!data || data.length === 0) {
    return <div className="text-sm text-slate-500">Sem dados para exibir.</div>;
  }

  return (
    <div className="overflow-x-auto">
      <table className="min-w-full text-sm text-left text-slate-300">
        <thead className="bg-surface border-b border-border">
          <tr>
            <th className="px-3 py-2 text-slate-400">Time</th>
            <th className="px-3 py-2 text-slate-400">Open</th>
            <th className="px-3 py-2 text-slate-400">High</th>
            <th className="px-3 py-2 text-slate-400">Low</th>
            <th className="px-3 py-2 text-slate-400">Close</th>
            <th className="px-3 py-2 text-slate-400">Volume</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {data.map((row) => (
            <tr key={row.time} className="hover:bg-card-hover">
              <td className="px-3 py-2 text-xs text-slate-500">
                {new Date(row.time * 1000).toLocaleString()}
              </td>
              <td className="px-3 py-2">{row.open.toFixed(4)}</td>
              <td className="px-3 py-2">{row.high.toFixed(4)}</td>
              <td className="px-3 py-2">{row.low.toFixed(4)}</td>
              <td className="px-3 py-2">{row.close.toFixed(4)}</td>
              <td className="px-3 py-2">{row.volume.toFixed(2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

