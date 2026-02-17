/**
 * Sidebar com navegacao - Dark theme institucional
 */

import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  HomeIcon,
  ChartBarIcon,
  ServerIcon,
  BeakerIcon,
  PlayIcon,
  BriefcaseIcon,
  EyeIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
} from '@heroicons/react/24/outline';
import { useAppStore } from '../../store/useAppStore';

const navigation = [
  { name: 'Dashboard', href: '/dashboard', icon: HomeIcon },
  { name: 'Data Explorer', href: '/data', icon: ChartBarIcon },
  { name: 'Data Manager', href: '/data-manager', icon: ServerIcon },
  { name: 'Evolution Lab', href: '/evolution', icon: BeakerIcon },
  { name: 'Backtest Studio', href: '/backtest', icon: PlayIcon },
  { name: 'Portfolio', href: '/portfolio', icon: BriefcaseIcon },
  { name: 'Live Monitor', href: '/live', icon: EyeIcon },
];

export default function Sidebar() {
  const location = useLocation();
  const { sidebarOpen, toggleSidebar } = useAppStore();

  return (
    <div
      className={`fixed inset-y-0 left-0 z-30 bg-surface border-r border-border transition-all duration-300 ${
        sidebarOpen ? 'w-64' : 'w-20'
      }`}
    >
      {/* Logo */}
      <div className="flex items-center justify-between h-16 px-4 border-b border-border">
        {sidebarOpen && (
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 bg-gradient-to-br from-accent-400 to-accent-600 rounded-lg flex items-center justify-center shadow-lg shadow-accent-600/20">
              <span className="text-white font-bold text-sm">CQ</span>
            </div>
            <div>
              <span className="text-base font-semibold text-slate-100 tracking-tight">CryptoQuant</span>
              <span className="block text-[10px] text-slate-500 -mt-0.5">Quant Factory</span>
            </div>
          </div>
        )}

        {!sidebarOpen && (
          <div className="w-8 h-8 mx-auto bg-gradient-to-br from-accent-400 to-accent-600 rounded-lg flex items-center justify-center shadow-lg shadow-accent-600/20">
            <span className="text-white font-bold text-sm">CQ</span>
          </div>
        )}
      </div>

      {/* Toggle button */}
      <button
        onClick={toggleSidebar}
        className="absolute -right-3 top-20 w-6 h-6 bg-surface border border-border rounded-full flex items-center justify-center hover:bg-card transition-colors z-40"
      >
        {sidebarOpen ? (
          <ChevronLeftIcon className="w-3.5 h-3.5 text-slate-400" />
        ) : (
          <ChevronRightIcon className="w-3.5 h-3.5 text-slate-400" />
        )}
      </button>

      {/* Navigation */}
      <nav className="mt-6 px-3 space-y-1">
        {navigation.map((item) => {
          const isActive = location.pathname === item.href;
          const Icon = item.icon;

          return (
            <Link
              key={item.name}
              to={item.href}
              className={`flex items-center px-3 py-2.5 rounded-lg transition-all duration-200 group ${
                isActive
                  ? 'bg-accent-600/10 text-accent-400 border border-accent-500/20'
                  : 'text-slate-400 hover:bg-card hover:text-slate-200 border border-transparent'
              }`}
              title={!sidebarOpen ? item.name : undefined}
            >
              <Icon className={`w-5 h-5 flex-shrink-0 ${isActive ? 'text-accent-400' : 'text-slate-500 group-hover:text-slate-300'}`} />

              {sidebarOpen && (
                <span className={`ml-3 text-sm font-medium ${isActive ? 'text-accent-300' : ''}`}>
                  {item.name}
                </span>
              )}

              {isActive && sidebarOpen && (
                <div className="ml-auto w-1.5 h-1.5 rounded-full bg-accent-400" />
              )}
            </Link>
          );
        })}
      </nav>

      {/* Version info */}
      {sidebarOpen && (
        <div className="absolute bottom-0 left-0 right-0 p-4 border-t border-border">
          <div className="text-[11px] text-slate-600">
            <div className="flex items-center justify-between">
              <span>v0.2.0</span>
              <span className="text-accent-500/60">GP Engine</span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
