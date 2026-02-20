import React, { useEffect } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import Sidebar from './components/Layout/Sidebar';
import Header from './components/Layout/Header';
import Dashboard from './pages/Dashboard';
import Robots from './pages/Robots';
import RobotDetail from './pages/RobotDetail';
import Backtest from './pages/Backtest';
import Settings from './pages/Settings';
import Evolution from './pages/Evolution';
import useStore from './store/useStore';

const styles = {
  app: {
    display: 'flex',
    height: '100vh',
    background: '#0f1117',
    color: '#e2e8f0',
    overflow: 'hidden',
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
  const connectWebSocket = useStore((s) => s.connectWebSocket);

  useEffect(() => {
    connectWebSocket();
  }, [connectWebSocket]);

  return (
    <BrowserRouter>
      <div style={styles.app}>
        <Sidebar />
        <div style={styles.main}>
          <Header />
          <div style={styles.content}>
            <Routes>
              <Route path="/" element={<Navigate to="/dashboard" replace />} />
              <Route path="/dashboard" element={<Dashboard />} />
              <Route path="/robots" element={<Robots />} />
              <Route path="/robots/:id" element={<RobotDetail />} />
              <Route path="/backtest" element={<Backtest />} />
              <Route path="/evolution" element={<Evolution />} />
              <Route path="/settings" element={<Settings />} />
            </Routes>
          </div>
        </div>
      </div>
    </BrowserRouter>
  );
}
