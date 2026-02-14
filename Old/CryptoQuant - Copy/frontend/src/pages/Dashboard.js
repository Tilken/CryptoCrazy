/**
 * Dashboard - Visão geral do sistema CryptoQuant
 */

import React from 'react';
import { useQuery } from 'react-query';
import axios from 'axios';
import {
  ChartBarIcon,
  CurrencyDollarIcon,
  CogIcon,
  ArrowTrendingUpIcon,
  PlayIcon,
  CheckCircleIcon,
  ClockIcon,
} from '@heroicons/react/24/outline';
import LoadingSpinner from '../components/Common/LoadingSpinner';
import ErrorMessage from '../components/Common/ErrorMessage';

const API_BASE_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';

// Metric Card Component
function MetricCard({ title, value, subtitle, icon: Icon, trend, color = 'blue' }) {
  const colorClasses = {
    blue: 'border-blue-500 text-blue-600',
    green: 'border-green-500 text-green-600',
    yellow: 'border-yellow-500 text-yellow-600',
    purple: 'border-purple-500 text-purple-600',
  };

  return (
    <div className={`card border-l-4 ${colorClasses[color]}`}>
      <div className="flex items-start justify-between">
        <div className="flex-1">
          <p className="text-sm text-gray-600 dark:text-gray-400 mb-1">{title}</p>
          <p className="text-3xl font-bold mb-1">{value}</p>
          {subtitle && (
            <p className="text-sm text-gray-500">{subtitle}</p>
          )}
          {trend && (
            <p className={`text-xs mt-2 ${trend > 0 ? 'text-green-600' : 'text-red-600'}`}>
              {trend > 0 ? '↑' : '↓'} {Math.abs(trend).toFixed(1)}%
            </p>
          )}
        </div>
        {Icon && (
          <div className={`p-3 rounded-lg bg-${color}-100 dark:bg-${color}-900/20`}>
            <Icon className={`w-8 h-8 ${colorClasses[color]}`} />
          </div>
        )}
      </div>
    </div>
  );
}

// Activity Item Component
function ActivityItem({ time, type, description, status }) {
  const statusColors = {
    success: 'bg-green-100 text-green-800',
    pending: 'bg-yellow-100 text-yellow-800',
    failed: 'bg-red-100 text-red-800',
  };

  const typeIcons = {
    trade: ArrowTrendingUpIcon,
    strategy: CogIcon,
    mining: ChartBarIcon,
  };

  const Icon = typeIcons[type] || ClockIcon;

  return (
    <div className="flex items-center gap-4 p-3 hover:bg-gray-50 dark:hover:bg-gray-800 rounded-lg transition-colors">
      <div className="flex-shrink-0 p-2 bg-gray-100 dark:bg-gray-800 rounded-lg">
        <Icon className="w-5 h-5 text-gray-600 dark:text-gray-400" />
      </div>
      <div className="flex-1 min-w-0">
        <p className="text-sm font-medium text-gray-900 dark:text-white truncate">
          {description}
        </p>
        <p className="text-xs text-gray-500 dark:text-gray-400">{time}</p>
      </div>
      <span className={`px-2 py-1 text-xs font-medium rounded-full ${statusColors[status]}`}>
        {status}
      </span>
    </div>
  );
}

export default function Dashboard() {
  // Fetch dashboard summary
  const { data: summary, isLoading, error } = useQuery(
    'dashboardSummary',
    async () => {
      const response = await axios.get(`${API_BASE_URL}/api/v1/live/dashboard/summary`);
      return response.data;
    },
    {
      refetchInterval: 5000, // Refresh every 5 seconds
    }
  );

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-96">
        <LoadingSpinner />
      </div>
    );
  }

  if (error) {
    return <ErrorMessage message={error.message || 'Erro ao carregar dashboard'} />;
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div>
        <h1 className="text-2xl font-bold mb-2">Dashboard</h1>
        <p className="text-gray-600 dark:text-gray-400">
          Visão geral do sistema CryptoQuant
        </p>
      </div>

      {/* Metrics Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          title="Active Sessions"
          value={summary?.active_sessions || 0}
          subtitle={`${summary?.paused_sessions || 0} pausadas`}
          icon={PlayIcon}
          color="green"
        />
        <MetricCard
          title="Total Strategies"
          value={summary?.total_strategies || 0}
          subtitle={`${summary?.active_strategies || 0} ativas, ${summary?.validated_strategies || 0} validadas`}
          icon={CogIcon}
          color="blue"
        />
        <MetricCard
          title="Open Positions"
          value={summary?.open_positions || 0}
          subtitle="Em todas as sessões"
          icon={ArrowTrendingUpIcon}
          color="yellow"
        />
        <MetricCard
          title="Total P&L"
          value={`$${(summary?.total_pnl || 0).toFixed(2)}`}
          subtitle={`Capital: $${(summary?.total_capital || 0).toFixed(2)}`}
          icon={CurrencyDollarIcon}
          color="purple"
          trend={summary?.total_pnl > 0 ? 5.2 : -2.1}
        />
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Performance Chart */}
        <div className="card">
          <h3 className="text-lg font-semibold mb-4">Performance Overview</h3>
          <div className="h-64 flex items-center justify-center bg-gray-50 dark:bg-gray-800 rounded-lg">
            <p className="text-gray-500">Gráfico de performance (em desenvolvimento)</p>
          </div>
        </div>

        {/* Sessions Status */}
        <div className="card">
          <h3 className="text-lg font-semibold mb-4">Active Sessions</h3>
          {summary?.sessions && summary.sessions.length > 0 ? (
            <div className="space-y-3">
              {summary.sessions.map((session, idx) => (
                <div key={idx} className="flex items-center justify-between p-3 bg-gray-50 dark:bg-gray-800 rounded-lg">
                  <div>
                    <p className="font-medium">{session.name}</p>
                    <p className="text-sm text-gray-600 dark:text-gray-400">
                      {session.trading_mode.toUpperCase()} | Win Rate: {session.win_rate.toFixed(1)}%
                    </p>
                  </div>
                  <div className="text-right">
                    <p className="font-semibold">${session.current_capital.toFixed(2)}</p>
                    <p className={`text-sm ${session.total_pnl >= 0 ? 'text-green-600' : 'text-red-600'}`}>
                      {session.total_pnl >= 0 ? '+' : ''}{session.total_pnl.toFixed(2)}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="h-64 flex items-center justify-center bg-gray-50 dark:bg-gray-800 rounded-lg">
              <p className="text-gray-500">Nenhuma sessão ativa</p>
            </div>
          )}
        </div>
      </div>

      {/* Recent Activity */}
      <div className="card">
        <h3 className="text-lg font-semibold mb-4">Recent Activity</h3>
        <div className="space-y-2">
          {/* Mock data for now - replace with real API data */}
          <ActivityItem
            time="2 min ago"
            type="trade"
            description="Opened LONG position on BTCUSDT @ $45,230"
            status="success"
          />
          <ActivityItem
            time="15 min ago"
            type="strategy"
            description="Strategy #42 validated with Sharpe 1.85"
            status="success"
          />
          <ActivityItem
            time="1 hour ago"
            type="mining"
            description="Generation 25/50 completed - Best Fitness: 1.92"
            status="pending"
          />
          <ActivityItem
            time="2 hours ago"
            type="trade"
            description="Closed SHORT position on ETHUSDT - P&L: +$125.50"
            status="success"
          />
        </div>
      </div>

      {/* Quick Actions */}
      <div className="card">
        <h3 className="text-lg font-semibold mb-4">Quick Actions</h3>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <button
            onClick={() => window.location.href = '#/evolution'}
            className="btn btn-secondary flex items-center justify-center gap-2"
          >
            <ChartBarIcon className="w-5 h-5" />
            Start Mining
          </button>
          <button
            onClick={() => window.location.href = '#/backtest'}
            className="btn btn-secondary flex items-center justify-center gap-2"
          >
            <CogIcon className="w-5 h-5" />
            Run Backtest
          </button>
          <button
            onClick={() => window.location.href = '#/portfolio'}
            className="btn btn-secondary flex items-center justify-center gap-2"
          >
            <ChartBarIcon className="w-5 h-5" />
            Optimize Portfolio
          </button>
          <button
            onClick={() => window.location.href = '#/live'}
            className="btn btn-secondary flex items-center justify-center gap-2"
          >
            <PlayIcon className="w-5 h-5" />
            Live Trading
          </button>
        </div>
      </div>
    </div>
  );
}
