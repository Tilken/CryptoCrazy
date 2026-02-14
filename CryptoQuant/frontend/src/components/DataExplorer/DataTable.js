import React from 'react';

export default function DataTable({ data }) {
  if (!data || data.length === 0) {
    return <div className="text-sm text-gray-500">Sem dados para exibir.</div>;
  }

  return (
    <div className="overflow-x-auto">
      <table className="min-w-full text-sm text-left text-gray-700">
        <thead className="bg-gray-100">
          <tr>
            <th className="px-3 py-2">Time</th>
            <th className="px-3 py-2">Open</th>
            <th className="px-3 py-2">High</th>
            <th className="px-3 py-2">Low</th>
            <th className="px-3 py-2">Close</th>
            <th className="px-3 py-2">Volume</th>
          </tr>
        </thead>
        <tbody>
          {data.map((row) => (
            <tr key={row.time} className="border-b last:border-0">
              <td className="px-3 py-2 text-xs text-gray-500">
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

