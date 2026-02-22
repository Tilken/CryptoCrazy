import React, { useState, useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import { getTicker } from '../../services/api';

const PAGE_TITLES = {
  '/dashboard': 'Dashboard',
  '/robots': 'Gerenciar Robôs',
  '/backtest': 'Backtest de Estratégias',
  '/evolution': 'Evolution Engine',
  '/assets': 'Asset Manager',
  '/data': 'Biblioteca de Estratégias',
  '/settings': 'Configurações',
};

const S = {
  header: {
    height: 56,
    background: '#13161f',
    borderBottom: '1px solid #1e2433',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'space-between',
    padding: '0 24px',
    flexShrink: 0,
  },
  title: { fontSize: 17, fontWeight: 600, color: '#e2e8f0' },
  right: { display: 'flex', alignItems: 'center', gap: 20 },
  ticker: {
    display: 'flex',
    flexDirection: 'column',
    alignItems: 'flex-end',
    fontSize: 12,
  },
  tickerSymbol: { color: '#718096', marginBottom: 2 },
  tickerPrice: { color: '#e2e8f0', fontWeight: 600, fontSize: 14 },
  tickerChange: (positive) => ({
    color: positive ? '#48bb78' : '#f56565',
    fontSize: 11,
  }),
};

export default function Header() {
  const location = useLocation();
  const [btcTicker, setBtcTicker] = useState(null);

  // Determina título da página
  const path = location.pathname;
  const title = PAGE_TITLES[path] || (path.startsWith('/robots/') ? 'Detalhe do Robô' : 'Econofísica');

  // BTC como referência de mercado
  useEffect(() => {
    const load = async () => {
      try {
        const t = await getTicker('BTCUSDT');
        setBtcTicker(t);
      } catch (e) { /* silencia */ }
    };
    load();
    const interval = setInterval(load, 30000);
    return () => clearInterval(interval);
  }, []);

  const changePositive = btcTicker ? btcTicker.price_change_pct_24h >= 0 : true;

  return (
    <header style={S.header}>
      <div style={S.title}>{title}</div>
      <div style={S.right}>
        {btcTicker && (
          <div style={S.ticker}>
            <span style={S.tickerSymbol}>BTC/USDT</span>
            <span style={S.tickerPrice}>${btcTicker.last_price.toLocaleString()}</span>
            <span style={S.tickerChange(changePositive)}>
              {changePositive ? '▲' : '▼'} {Math.abs(btcTicker.price_change_pct_24h).toFixed(2)}%
            </span>
          </div>
        )}
        <div style={{ fontSize: 13, color: '#718096' }}>
          {new Date().toLocaleDateString('pt-BR', { weekday: 'short', day: '2-digit', month: 'short' })}
        </div>
      </div>
    </header>
  );
}
