/**
 * Gráfico de Equity Curve usando Recharts.
 */
import React from 'react';
import {
  AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, ReferenceLine,
} from 'recharts';

const formatDate = (ts) => {
  if (!ts) return '';
  const d = new Date(ts);
  return d.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' });
};

const formatCurrency = (val) =>
  val?.toLocaleString('pt-BR', { style: 'currency', currency: 'USD', minimumFractionDigits: 0 });

function CustomTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  const val = payload[0]?.value;
  const initial = payload[0]?.payload?.initial;
  const diff = val - initial;

  return (
    <div style={{
      background: '#1a1d27', border: '1px solid #2d3748',
      borderRadius: 8, padding: '10px 14px', fontSize: 13,
    }}>
      <div style={{ color: '#94a3b8', marginBottom: 4 }}>{formatDate(label)}</div>
      <div style={{ color: '#e2e8f0', fontWeight: 600 }}>{formatCurrency(val)}</div>
      {initial && (
        <div style={{ color: diff >= 0 ? '#48bb78' : '#f56565', fontSize: 12 }}>
          {diff >= 0 ? '+' : ''}{formatCurrency(diff)}
        </div>
      )}
    </div>
  );
}

export default function EquityCurve({ data = [], height = 250, initialCapital = null }) {
  if (!data.length) {
    return (
      <div style={{
        height, display: 'flex', alignItems: 'center', justifyContent: 'center',
        color: '#718096', fontSize: 14, background: '#13161f',
        borderRadius: 12, border: '1px solid #1e2433',
      }}>
        Sem dados de equity
      </div>
    );
  }

  const enriched = data.map((d) => ({ ...d, initial: initialCapital ?? data[0]?.equity }));
  const values = data.map((d) => d.equity);
  const minVal = Math.min(...values);
  const maxVal = Math.max(...values);
  const isProfit = values[values.length - 1] >= values[0];

  return (
    <div style={{
      background: '#13161f', borderRadius: 12,
      border: '1px solid #1e2433', padding: '16px 8px',
    }}>
      <ResponsiveContainer width="100%" height={height}>
        <AreaChart data={enriched} margin={{ top: 10, right: 20, left: 10, bottom: 0 }}>
          <defs>
            <linearGradient id="equityGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor={isProfit ? '#48bb78' : '#f56565'} stopOpacity={0.25} />
              <stop offset="95%" stopColor={isProfit ? '#48bb78' : '#f56565'} stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" stroke="#1e2433" />
          <XAxis
            dataKey="timestamp"
            tickFormatter={formatDate}
            tick={{ fill: '#718096', fontSize: 11 }}
            axisLine={{ stroke: '#1e2433' }}
            tickLine={false}
            minTickGap={60}
            interval="preserveStartEnd"
          />
          <YAxis
            domain={[minVal * 0.995, maxVal * 1.005]}
            tickFormatter={(v) => `$${v.toLocaleString()}`}
            tick={{ fill: '#718096', fontSize: 11 }}
            axisLine={{ stroke: '#1e2433' }}
            tickLine={false}
            width={72}
          />
          <Tooltip content={<CustomTooltip />} />
          {initialCapital && (
            <ReferenceLine
              y={initialCapital}
              stroke="#718096"
              strokeDasharray="4 4"
              label={{ value: 'Inicial', fill: '#718096', fontSize: 11 }}
            />
          )}
          <Area
            type="monotone"
            dataKey="equity"
            stroke={isProfit ? '#48bb78' : '#f56565'}
            strokeWidth={2}
            fill="url(#equityGrad)"
            dot={false}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
