/**
 * Gráfico de Evolução do Fitness
 * Mostra fitness médio, melhor fitness e evolução ao longo das gerações
 */

import React from 'react';
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
  ReferenceLine,
} from 'recharts';

export default function FitnessChart({ evolutionData, currentGeneration }) {
  if (!evolutionData || evolutionData.length === 0) {
    return (
      <div className="bg-white rounded-lg shadow-sm border border-gray-200 p-6">
        <h3 className="text-lg font-semibold text-gray-900 mb-4">
          📈 Evolução do Fitness
        </h3>
        <div className="flex items-center justify-center h-64 text-gray-400">
          <div className="text-center">
            <p className="text-sm">Inicie uma evolução para ver o gráfico</p>
          </div>
        </div>
      </div>
    );
  }

  // Calculate statistics
  const lastGen = evolutionData[evolutionData.length - 1];
  const firstGen = evolutionData[0];
  const improvement = lastGen.best_fitness - firstGen.best_fitness;
  const improvementPercent = ((improvement / Math.abs(firstGen.best_fitness)) * 100).toFixed(1);

  // Agrupa dados para melhor visualização quando há muitos pontos
  const groupData = (data, maxPoints = 150) => {
    if (data.length <= maxPoints) return data;

    const groupSize = Math.ceil(data.length / maxPoints);
    const grouped = [];

    for (let i = 0; i < data.length; i += groupSize) {
      const group = data.slice(i, i + groupSize);
      const avgGen = Math.round(group.reduce((sum, g) => sum + g.generation, 0) / group.length);

      grouped.push({
        generation: avgGen,
        'Melhor Fitness': Math.max(...group.map(g => g.best_fitness)),
        'Fitness Médio': group.reduce((sum, g) => sum + g.avg_fitness, 0) / group.length,
        'Fitness Min': Math.min(...group.map(g => g.min_fitness)),
      });
    }

    return grouped;
  };

  // Format and group data for chart
  const rawData = evolutionData.map((gen) => ({
    generation: gen.generation,
    best_fitness: gen.best_fitness,
    avg_fitness: gen.avg_fitness,
    min_fitness: gen.min_fitness,
  }));

  const chartData = groupData(rawData);

  // Ajusta visualização baseado na quantidade de dados
  const dataPointCount = chartData.length;
  const showDots = dataPointCount <= 50; // Mostra pontos apenas se houver <= 50 pontos agrupados
  const dotSize = dataPointCount > 30 ? 1 : dataPointCount > 15 ? 2 : 3;

  const CustomTooltip = ({ active, payload, label }) => {
    if (active && payload && payload.length) {
      return (
        <div className="bg-white border border-gray-200 rounded-lg shadow-lg p-3">
          <p className="font-semibold text-gray-900 mb-2">Geração {label}</p>
          {payload.map((entry, index) => (
            <p key={index} style={{ color: entry.color }} className="text-sm">
              {entry.name}: {entry.value.toFixed(4)}
            </p>
          ))}
        </div>
      );
    }
    return null;
  };

  return (
    <div className="bg-white rounded-lg shadow-sm border border-gray-200 p-6">
      <div className="flex items-center justify-between mb-4">
        <h3 className="text-lg font-semibold text-gray-900">
          📈 Evolução do Fitness
        </h3>
        <div className="flex items-center gap-4 text-sm">
          <div className="text-right">
            <span className="text-gray-500">Melhoria:</span>
            <span
              className={`ml-2 font-semibold ${
                improvement > 0 ? 'text-green-600' : 'text-red-600'
              }`}
            >
              {improvement > 0 ? '+' : ''}
              {improvement.toFixed(4)} ({improvementPercent}%)
            </span>
          </div>
        </div>
      </div>

      <ResponsiveContainer width="100%" height={300}>
        <LineChart
          data={chartData}
          margin={{ top: 5, right: 30, left: 20, bottom: 5 }}
        >
          <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
          <XAxis
            dataKey="generation"
            label={{ value: 'Geração', position: 'insideBottom', offset: -5 }}
            stroke="#6b7280"
            interval="preserveStartEnd"
            minTickGap={30}
          />
          <YAxis
            label={{ value: 'Fitness', angle: -90, position: 'insideLeft' }}
            stroke="#6b7280"
          />
          <Tooltip content={<CustomTooltip />} />
          <Legend
            wrapperStyle={{ paddingTop: '20px' }}
            iconType="line"
          />
          {currentGeneration && (
            <ReferenceLine
              x={currentGeneration}
              stroke="#3b82f6"
              strokeDasharray="3 3"
              label={{ value: 'Atual', position: 'top' }}
            />
          )}
          <Line
            type="monotone"
            dataKey="Melhor Fitness"
            stroke="#10b981"
            strokeWidth={2}
            dot={showDots ? { r: dotSize } : false}
            activeDot={{ r: 5 }}
          />
          <Line
            type="monotone"
            dataKey="Fitness Médio"
            stroke="#3b82f6"
            strokeWidth={2}
            dot={showDots ? { r: Math.max(1, dotSize - 1) } : false}
          />
          <Line
            type="monotone"
            dataKey="Fitness Min"
            stroke="#ef4444"
            strokeWidth={1}
            strokeDasharray="5 5"
            dot={showDots ? { r: Math.max(1, dotSize - 1) } : false}
          />
        </LineChart>
      </ResponsiveContainer>

      {/* Statistics */}
      <div className="grid grid-cols-4 gap-4 mt-4 pt-4 border-t border-gray-200">
        <div className="text-center">
          <div className="text-xs text-gray-500 mb-1">Gerações</div>
          <div className="text-lg font-semibold text-gray-900">
            {lastGen.generation + 1}
          </div>
        </div>
        <div className="text-center">
          <div className="text-xs text-gray-500 mb-1">Melhor Fitness</div>
          <div className="text-lg font-semibold text-green-600">
            {lastGen.best_fitness.toFixed(4)}
          </div>
        </div>
        <div className="text-center">
          <div className="text-xs text-gray-500 mb-1">Fitness Médio</div>
          <div className="text-lg font-semibold text-blue-600">
            {lastGen.avg_fitness.toFixed(4)}
          </div>
        </div>
        <div className="text-center">
          <div className="text-xs text-gray-500 mb-1">Convergência</div>
          <div className="text-lg font-semibold text-gray-700">
            {((lastGen.best_fitness / lastGen.avg_fitness) * 100).toFixed(0)}%
          </div>
        </div>
      </div>
    </div>
  );
}
