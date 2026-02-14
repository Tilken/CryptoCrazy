/**
 * Generation Chart - Gráfico de Fitness por Geração
 *
 * Mostra a evolução do fitness (Sharpe Ratio) ao longo das gerações:
 * - Fitness Médio (linha azul)
 * - Melhor Fitness (linha verde)
 * - Fitness Teste/OOS (linha laranja tracejada)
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
} from 'recharts';

export default function GenerationChart({ fitnessHistory }) {
  if (!fitnessHistory || fitnessHistory.length === 0) {
    return (
      <div className="w-full h-64 flex items-center justify-center bg-gray-50 dark:bg-gray-800 rounded-lg">
        <p className="text-gray-500">Aguardando primeira geração...</p>
      </div>
    );
  }

  // Process data for chart
  const chartData = fitnessHistory.map(item => ({
    generation: item.generation || item.gen,
    avgFitness: item.avg_fitness || item.average || 0,
    maxFitness: item.max_fitness || item.best || 0,
    testFitness: item.test_fitness || item.oos || null,
  }));

  return (
    <div className="w-full">
      <ResponsiveContainer width="100%" height={300}>
        <LineChart
          data={chartData}
          margin={{ top: 5, right: 30, left: 20, bottom: 5 }}
        >
          <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
          <XAxis
            dataKey="generation"
            label={{ value: 'Geração', position: 'insideBottom', offset: -5 }}
            stroke="#9CA3AF"
          />
          <YAxis
            label={{ value: 'Fitness (Sharpe Ratio)', angle: -90, position: 'insideLeft' }}
            stroke="#9CA3AF"
          />
          <Tooltip
            contentStyle={{
              backgroundColor: '#1F2937',
              border: '1px solid #374151',
              borderRadius: '0.5rem',
              color: '#F3F4F6',
            }}
            formatter={(value, name) => {
              const labels = {
                avgFitness: 'Fitness Médio',
                maxFitness: 'Melhor Fitness',
                testFitness: 'Fitness Teste (OOS)',
              };
              return [value.toFixed(3), labels[name] || name];
            }}
          />
          <Legend
            wrapperStyle={{ color: '#9CA3AF' }}
            formatter={(value) => {
              const labels = {
                avgFitness: 'Fitness Médio',
                maxFitness: 'Melhor Fitness',
                testFitness: 'Fitness Teste (OOS)',
              };
              return labels[value] || value;
            }}
          />

          {/* Average Fitness Line (Blue) */}
          <Line
            type="monotone"
            dataKey="avgFitness"
            stroke="#3B82F6"
            strokeWidth={2}
            dot={{ r: 3 }}
            activeDot={{ r: 5 }}
            name="avgFitness"
          />

          {/* Max Fitness Line (Green) */}
          <Line
            type="monotone"
            dataKey="maxFitness"
            stroke="#10B981"
            strokeWidth={2}
            dot={{ r: 4 }}
            activeDot={{ r: 6 }}
            name="maxFitness"
          />

          {/* Test Fitness Line (Orange, Dashed) */}
          <Line
            type="monotone"
            dataKey="testFitness"
            stroke="#F59E0B"
            strokeWidth={2}
            strokeDasharray="5 5"
            dot={{ r: 3 }}
            activeDot={{ r: 5 }}
            name="testFitness"
            connectNulls
          />
        </LineChart>
      </ResponsiveContainer>

      {/* Stats Summary */}
      {chartData.length > 0 && (
        <div className="mt-4 grid grid-cols-3 gap-4 text-center">
          <div className="p-3 bg-blue-50 dark:bg-blue-900/20 rounded-lg">
            <p className="text-xs text-gray-600 dark:text-gray-400">Fitness Médio</p>
            <p className="text-lg font-bold text-blue-600">
              {chartData[chartData.length - 1].avgFitness.toFixed(3)}
            </p>
          </div>
          <div className="p-3 bg-green-50 dark:bg-green-900/20 rounded-lg">
            <p className="text-xs text-gray-600 dark:text-gray-400">Melhor Fitness</p>
            <p className="text-lg font-bold text-green-600">
              {chartData[chartData.length - 1].maxFitness.toFixed(3)}
            </p>
          </div>
          <div className="p-3 bg-orange-50 dark:bg-orange-900/20 rounded-lg">
            <p className="text-xs text-gray-600 dark:text-gray-400">Gerações</p>
            <p className="text-lg font-bold text-orange-600">
              {chartData.length}
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
