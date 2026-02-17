/**
 * Dashboard - Visao geral do sistema CryptoQuant
 */

import React from 'react';
import { useQuery } from 'react-query';
import { useNavigate } from 'react-router-dom';
import axios from 'axios';
import {
  ChartBarIcon,
  CurrencyDollarIcon,
  CogIcon,
  ArrowTrendingUpIcon,
  PlayIcon,
  ClockIcon,
  BeakerIcon,
} from '@heroicons/react/24/outline';
import LoadingSpinner from '../components/Common/LoadingSpinner';
import ErrorMessage from '../components/Common/ErrorMessage';
import { healthCheck } from '../services/api';
import api from '../services/api';
import { useAppStore } from '../store/useAppStore';

const API_BASE_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';

function MetricCard({ title, value, subtitle, icon: Icon, trend, color = 'accent' }) {
  const colorMap = {
    accent: {
      iconBg: 'bg-accent-500/10',
      iconText: 'text-accent-400',
      border: 'border-l-accent-500',
    },
    emerald: {
      iconBg: 'bg-emerald-500/10',
      iconText: 'text-emerald-400',
      border: 'border-l-emerald-500',
    },
    amber: {
      iconBg: 'bg-amber-500/10',
      iconText: 'text-amber-400',
      border: 'border-l-amber-500',
    },
    violet: {
      iconBg: 'bg-violet-500/10',
      iconText: 'text-violet-400',
      border: 'border-l-violet-500',
    },
  };

  const c = colorMap[color] || colorMap.accent;

  return (
    <div className={`card border-l-2 ${c.border}`}>
      <div className="flex items-start justify-between">
        <div className="flex-1">
          <p className="text-xs text-slate-500 uppercase tracking-wider mb-2">{title}</p>
          <p className="text-2xl font-bold text-slate-100 animate-count">{value}</p>
          {subtitle && (
            <p className="text-xs text-slate-500 mt-1">{subtitle}</p>
          )}
          {trend != null && (
            <p className={`text-xs mt-2 font-medium ${trend > 0 ? 'text-emerald-400' : 'text-red-400'}`}>
              {trend > 0 ? '+' : ''}{Math.abs(trend).toFixed(1)}%
            </p>
          )}
        </div>
        {Icon && (
          <div className={`p-2.5 rounded-lg ${c.iconBg}`}>
            <Icon className={`w-6 h-6 ${c.iconText}`} />
          </div>
        )}
      </div>
    </div>
  );
}

function ActivityItem({ time, type, description, status }) {
  const statusClasses = {
    success: 'badge-success',
    pending: 'badge-warning',
    failed: 'badge-danger',
  };

  const typeIcons = {
    trade: ArrowTrendingUpIcon,
    strategy: CogIcon,
    mining: ChartBarIcon,
  };

  const Icon = typeIcons[type] || ClockIcon;

  return (
    <div className="flex items-center gap-3 p-3 hover:bg-card-hover rounded-lg transition-colors">
      <div className="flex-shrink-0 p-2 bg-surface rounded-lg">
        <Icon className="w-4 h-4 text-slate-400" />
      </div>
      <div className="flex-1 min-w-0">
        <p className="text-sm text-slate-200 truncate">{description}</p>
        <p className="text-xs text-slate-500 mt-0.5">{time}</p>
      </div>
      <span className={`badge ${statusClasses[status]}`}>{status}</span>
    </div>
  );
}

export default function Dashboard() {
  const navigate = useNavigate();
  const { selectedSymbol, evolutionTasks } = useAppStore();

  const { data: summary, isLoading: loadingSummary, error: summaryError } = useQuery(
    'dashboardSummary',
    async () => {
      const response = await axios.get(`${API_BASE_URL}/api/v1/live/dashboard/summary`);
      return response.data;
    },
    { refetchInterval: 30000, retry: 1 }
  );

  const { data: health, isLoading: loadingHealth } = useQuery(
    'health',
    () => healthCheck(),
    { refetchInterval: 15000, retry: 1 }
  );

  const { data: regime } = useQuery(
    ['regime', selectedSymbol],
    () => api.data.getRegime(selectedSymbol, '1h', 500),
    { enabled: !!selectedSymbol, staleTime: 60000 }
  );

  const evolutionList = Object.values(evolutionTasks || {});
  const hasSummary = !summaryError && summary;

  if (loadingSummary && evolutionList.length === 0) {
    return (
      <div className="flex items-center justify-center h-96">
        <LoadingSpinner />
      </div>
    );
  }

  return (
    <div className="space-y-6 max-w-7xl">
      <div>
        <h1 className="text-xl font-semibold text-slate-100">Dashboard</h1>
        <p className="text-sm text-slate-500 mt-1">Visao geral do sistema CryptoQuant</p>
      </div>

      {/* Status + Regime row */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <MetricCard
          title="API"
          value={loadingHealth ? '...' : health ? 'Online' : 'Offline'}
          subtitle={health ? `v${health.version}` : 'Inicie o backend'}
          icon={PlayIcon}
          color={health ? 'emerald' : 'amber'}
        />
        <MetricCard
          title="Regime"
          value={regime?.regime_type ? regime.regime_type.replace('_', ' ') : '—'}
          subtitle={regime ? `Hurst ${regime.hurst_exponent?.toFixed(2)}` : selectedSymbol}
          icon={ChartBarIcon}
          color="accent"
        />
        <MetricCard
          title="Evoluções"
          value={evolutionList.length}
          subtitle={`${evolutionList.filter((t) => t.status === 'running').length} rodando`}
          icon={BeakerIcon}
          color="violet"
        />
      </div>

      {hasSummary && (
        <>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
            <MetricCard
              title="Active Sessions"
              value={summary?.active_sessions ?? 0}
              subtitle={`${summary?.paused_sessions ?? 0} pausadas`}
              icon={PlayIcon}
              color="emerald"
            />
            <MetricCard
              title="Total Strategies"
              value={summary?.total_strategies ?? 0}
              subtitle={`${summary?.active_strategies ?? 0} ativas`}
              icon={CogIcon}
              color="accent"
            />
            <MetricCard
              title="Open Positions"
              value={summary?.open_positions ?? 0}
              subtitle="Em todas as sessoes"
              icon={ArrowTrendingUpIcon}
              color="amber"
            />
            <MetricCard
              title="Total P&L"
              value={`$${(summary?.total_pnl ?? 0).toFixed(2)}`}
              subtitle={`Capital: $${(summary?.total_capital ?? 0).toFixed(2)}`}
              icon={CurrencyDollarIcon}
              color="violet"
            />
          </div>
          {summary?.sessions && summary.sessions.length > 0 && (
            <div className="card">
              <h3 className="text-sm font-semibold text-slate-200 mb-4">Active Sessions</h3>
              <div className="space-y-2">
                {summary.sessions.map((session, idx) => (
                  <div key={idx} className="flex items-center justify-between p-3 bg-surface rounded-lg border border-border">
                    <div>
                      <p className="text-sm font-medium text-slate-200">{session.name}</p>
                      <p className="text-xs text-slate-500 mt-0.5">
                        {session.trading_mode?.toUpperCase()} | Win Rate: {(session.win_rate ?? 0).toFixed(1)}%
                      </p>
                    </div>
                    <div className="text-right">
                      <p className="text-sm font-semibold text-slate-200">${(session.current_capital ?? 0).toFixed(2)}</p>
                      <p className={`text-xs font-medium ${(session.total_pnl ?? 0) >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                        {(session.total_pnl ?? 0) >= 0 ? '+' : ''}{(session.total_pnl ?? 0).toFixed(2)}
                      </p>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </>
      )}

      {/* Evolution tasks from store */}
      {evolutionList.length > 0 && (
        <div className="card">
          <h3 className="text-sm font-semibold text-slate-200 mb-4">Evoluções recentes</h3>
          <div className="space-y-2">
            {evolutionList.slice(-5).reverse().map((t) => (
              <div
                key={t.id}
                className="flex items-center justify-between p-3 bg-surface rounded-lg border border-border cursor-pointer hover:bg-card-hover"
                onClick={() => navigate('/evolution')}
              >
                <div>
                  <p className="text-sm font-medium text-slate-200">
                    {t.config?.symbol ?? '?'} · Geração {t.current_generation ?? 0}/{t.config?.n_generations ?? '?'}
                  </p>
                  <p className="text-xs text-slate-500">{t.message || t.status}</p>
                </div>
                <span className={`badge ${t.status === 'completed' ? 'badge-success' : t.status === 'failed' ? 'badge-danger' : 'badge-warning'}`}>
                  {t.status}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Quick Actions */}
      <div className="card">
        <h3 className="text-sm font-semibold text-slate-200 mb-4">Quick Actions</h3>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <button type="button" onClick={() => navigate('/evolution')} className="btn btn-secondary flex items-center justify-center gap-2 py-3">
            <BeakerIcon className="w-4 h-4" />
            <span>Evolution Lab</span>
          </button>
          <button type="button" onClick={() => navigate('/backtest')} className="btn btn-secondary flex items-center justify-center gap-2 py-3">
            <CogIcon className="w-4 h-4" />
            <span>Backtest</span>
          </button>
          <button type="button" onClick={() => navigate('/portfolio')} className="btn btn-secondary flex items-center justify-center gap-2 py-3">
            <ChartBarIcon className="w-4 h-4" />
            <span>Portfolio</span>
          </button>
          <button type="button" onClick={() => navigate('/live')} className="btn btn-primary flex items-center justify-center gap-2 py-3">
            <PlayIcon className="w-4 h-4" />
            <span>Live Monitor</span>
          </button>
        </div>
      </div>
    </div>
  );
}
