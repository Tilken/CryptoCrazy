import React, { useEffect, useState } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import Sidebar from './components/Layout/Sidebar';
import Header from './components/Layout/Header';
import Dashboard from './pages/Dashboard';
import Robots from './pages/Robots';
import RobotDetail from './pages/RobotDetail';
import Backtest from './pages/Backtest';
import Settings from './pages/Settings';
import Evolution from './pages/Evolution';
import AssetManager from './pages/AssetManager';
import StrategyLibrary from './pages/StrategyLibrary';
import Portfolio from './pages/Portfolio';
import Econophysics from './pages/Econophysics';
import AlphaFactory from './pages/AlphaFactory';
import Login from './pages/Login';
import ToastContainer from './components/Toast/Toast';
import ErrorBoundary from './components/ErrorBoundary';
import useStore from './store/useStore';
import { verifyToken } from './services/api';

const styles = {
  app: {
    display: 'flex',
    height: '100vh',
    background: '#0f1117',
    color: '#e2e8f0',
    overflow: 'hidden',
    fontFamily: 'Inter, system-ui, sans-serif',
  },
  main: {
    flex: 1,
    display: 'flex',
    flexDirection: 'column',
    overflow: 'hidden',
  },
  content: {
    flex: 1,
    overflowY: 'auto',
    padding: '24px',
  },
};

export default function App() {
  const [isAuthenticated, setIsAuthenticated] = useState(!!localStorage.getItem('econofisica_token'));
  const [isVerifying, setIsVerifying] = useState(true);
  const connectWebSocket = useStore((s) => s.connectWebSocket);
  const startFactoryPolling = useStore((s) => s.startFactoryPolling);
  const factoryTaskId = useStore((s) => s.factoryTaskId);
  const startEvoPolling = useStore((s) => s.startEvoPolling);
  const startPortfolioPolling = useStore((s) => s.startPortfolioPolling);

  useEffect(() => {
    const checkAuth = async () => {
      const token = localStorage.getItem('econofisica_token');
      if (token) {
        try {
          await verifyToken();
          setIsAuthenticated(true);
          connectWebSocket();
          // Resume any background task polling from localStorage
          const savedFactory = localStorage.getItem('factory_task_id');
          if (savedFactory) startFactoryPolling(savedFactory);
          const savedEvo = localStorage.getItem('evo_task_id');
          if (savedEvo) startEvoPolling(savedEvo);
          const savedPortfolio = localStorage.getItem('portfolio_task_id');
          if (savedPortfolio) startPortfolioPolling(savedPortfolio);
        } catch (e) {
          localStorage.removeItem('econofisica_token');
          setIsAuthenticated(false);
        }
      }
      setIsVerifying(false);
    };
    checkAuth();
  }, [connectWebSocket]); // eslint-disable-line react-hooks/exhaustive-deps

  if (isVerifying) {
    return (
      <div style={{...styles.app, justifyContent: 'center', alignItems: 'center'}}>
        <div style={{color: '#718096', fontSize: 14}}>Iniciando Econofísica...</div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Login onLogin={() => setIsAuthenticated(true)} />;
  }

  return (
    <BrowserRouter>
      <div style={styles.app}>
        <Sidebar />
        <div style={styles.main}>
          <Header />
          <div style={styles.content}>
            <ErrorBoundary>
              <Routes>
                <Route path="/" element={<Navigate to="/dashboard" replace />} />
                <Route path="/dashboard" element={<Dashboard />} />
                <Route path="/robots" element={<Robots />} />
                <Route path="/robots/:id" element={<RobotDetail />} />
                <Route path="/backtest" element={<Backtest />} />
                <Route path="/evolution" element={<Evolution />} />
                <Route path="/library" element={<StrategyLibrary />} />
                <Route path="/portfolio" element={<Portfolio />} />
                <Route path="/econophysics" element={<Econophysics />} />
                <Route path="/alpha-factory" element={<AlphaFactory />} />
                <Route path="/assets" element={<AssetManager />} />
                <Route path="/settings" element={<Settings />} />
                <Route path="*" element={<Navigate to="/dashboard" replace />} />
              </Routes>
            </ErrorBoundary>
          </div>
        </div>
        <ToastContainer />
      </div>
    </BrowserRouter>
  );
}
