/**
 * App principal com routing
 */

import React from 'react';
import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from 'react-query';
import { ReactQueryDevtools } from 'react-query/devtools';

// Layout
import Sidebar from './components/Layout/Sidebar';
import Header from './components/Layout/Header';

// Pages
import Dashboard from './pages/Dashboard';
import DataExplorer from './pages/DataExplorer';
import DataManager from './pages/DataManager';
import EvolutionLab from './pages/EvolutionLab';
import BacktestStudio from './pages/BacktestStudio';
import PortfolioOptimizer from './pages/PortfolioOptimizer';
import LiveMonitor from './pages/LiveMonitor';

// Store
import { useAppStore } from './store/useAppStore';

// Create QueryClient
const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: 1,
      staleTime: 5 * 60 * 1000, // 5 minutes
    },
  },
});

function App() {
  const { sidebarOpen } = useAppStore();

  return (
    <QueryClientProvider client={queryClient}>
      <Router>
        <div className="flex h-screen bg-background">
          {/* Sidebar */}
          <Sidebar />

          {/* Main content */}
          <div
            className={`flex-1 flex flex-col transition-all duration-300 ${
              sidebarOpen ? 'ml-64' : 'ml-20'
            }`}
          >
            {/* Header */}
            <Header />

            {/* Page content */}
            <main className="flex-1 overflow-y-auto p-6">
              <Routes>
                <Route path="/" element={<Navigate to="/dashboard" replace />} />
                <Route path="/dashboard" element={<Dashboard />} />
                <Route path="/data" element={<DataExplorer />} />
                <Route path="/data-manager" element={<DataManager />} />
                <Route path="/evolution" element={<EvolutionLab />} />
                <Route path="/backtest" element={<BacktestStudio />} />
                <Route path="/portfolio" element={<PortfolioOptimizer />} />
                <Route path="/live" element={<LiveMonitor />} />
              </Routes>
            </main>
          </div>
        </div>
      </Router>

      {/* React Query Devtools */}
      <ReactQueryDevtools initialIsOpen={false} />
    </QueryClientProvider>
  );
}

export default App;
