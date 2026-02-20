/**
 * Gráfico de Preços com Candlesticks usando lightweight-charts.
 *
 * Exibe:
 *   - Candles OHLCV
 *   - Marcações de entrada (↑ verde) e saída (↓ vermelho)
 *   - Linhas de overlay (ex: Kalman fair price, bandas)
 */
import React, { useEffect, useRef } from 'react';
import { createChart } from 'lightweight-charts';

export default function PriceChart({ candles = [], trades = [], overlays = {}, height = 400 }) {
  const containerRef = useRef(null);
  const chartRef = useRef(null);
  const candleSeriesRef = useRef(null);

  useEffect(() => {
    if (!containerRef.current) return;

    // Cria o chart
    const chart = createChart(containerRef.current, {
      layout: {
        background: { color: '#13161f' },
        textColor: '#94a3b8',
      },
      grid: {
        vertLines: { color: '#1e2433' },
        horzLines: { color: '#1e2433' },
      },
      crosshair: { mode: 1 },
      rightPriceScale: { borderColor: '#1e2433' },
      timeScale: {
        borderColor: '#1e2433',
        timeVisible: true,
        secondsVisible: false,
      },
      width: containerRef.current.clientWidth,
      height,
    });

    chartRef.current = chart;

    // Série de candlesticks
    const candleSeries = chart.addCandlestickSeries({
      upColor: '#48bb78',
      downColor: '#f56565',
      borderUpColor: '#48bb78',
      borderDownColor: '#f56565',
      wickUpColor: '#48bb78',
      wickDownColor: '#f56565',
    });
    candleSeriesRef.current = candleSeries;

    // Redimensionamento automático
    const resizeObserver = new ResizeObserver(() => {
      if (containerRef.current) {
        chart.applyOptions({ width: containerRef.current.clientWidth });
      }
    });
    resizeObserver.observe(containerRef.current);

    return () => {
      resizeObserver.disconnect();
      chart.remove();
      chartRef.current = null;
      candleSeriesRef.current = null;
    };
  }, [height]);

  // Atualiza dados dos candles (time em segundos para lightweight-charts)
  useEffect(() => {
    if (!candleSeriesRef.current || !candles.length) return;

    const valid = candles.filter((c) => c != null && typeof (c.time ?? c.timestamp) === 'number');
    const data = valid.map((c) => {
      const ts = c.time ?? (c.timestamp != null ? Math.floor(Number(c.timestamp) / 1000) : 0);
      return {
        time: ts > 1e12 ? Math.floor(ts / 1000) : ts,
        open: Number(c.open),
        high: Number(c.high),
        low: Number(c.low),
        close: Number(c.close),
      };
    });
    if (data.length) candleSeriesRef.current.setData(data);

    // Adiciona marcadores de trades (entry_time/exit_time podem vir em ms ou ISO string)
    const toSec = (v) => {
      if (v == null) return null;
      if (typeof v === 'number') return v >= 1e12 ? Math.floor(v / 1000) : v;
      const ms = new Date(v).getTime();
      return Number.isFinite(ms) ? Math.floor(ms / 1000) : null;
    };
    if (trades.length > 0) {
      const markers = [];
      for (const t of trades) {
        const entrySec = toSec(t.entry_time);
        if (entrySec != null) {
          markers.push({
            time: entrySec,
            position: t.direction === 'long' ? 'belowBar' : 'aboveBar',
            color: '#7c6af7',
            shape: t.direction === 'long' ? 'arrowUp' : 'arrowDown',
            text: `Entrada ${t.direction === 'long' ? 'Long' : 'Short'}`,
          });
        }
        const exitSec = toSec(t.exit_time);
        if (exitSec != null) {
          const exitColor = (t.pnl != null && t.pnl > 0) ? '#48bb78' : '#f56565';
          markers.push({
            time: exitSec,
            position: t.direction === 'long' ? 'aboveBar' : 'belowBar',
            color: exitColor,
            shape: t.direction === 'long' ? 'arrowDown' : 'arrowUp',
            text: `Saída ${t.pnl > 0 ? '+' : ''}${t.pnl?.toFixed(2)} USDT`,
          });
        }
      }
      markers.sort((a, b) => a.time - b.time);
      candleSeriesRef.current.setMarkers(markers);
    }

    chartRef.current?.timeScale().fitContent();
  }, [candles, trades]);

  // Adiciona/atualiza linhas de overlay (ex: Kalman)
  useEffect(() => {
    if (!chartRef.current || !candles.length) return;

    // Limpa overlays antigos seria necessário manter referências
    // Simplificado: adiciona apenas fair_price
    if (overlays.fair_price && candles.length === overlays.fair_price.length) {
      const lineSeries = chartRef.current.addLineSeries({
        color: '#7c6af7',
        lineWidth: 1,
        title: 'Fair Price',
      });
      const data = candles.map((c, i) => ({ time: c.time, value: overlays.fair_price[i] }));
      lineSeries.setData(data);
    }
  }, [overlays, candles]);

  return (
    <div
      ref={containerRef}
      style={{
        width: '100%',
        height,
        borderRadius: 12,
        overflow: 'hidden',
        background: '#13161f',
        border: '1px solid #1e2433',
      }}
    />
  );
}
