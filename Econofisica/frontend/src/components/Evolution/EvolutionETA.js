import React, { useEffect, useRef, useState } from 'react';

/**
 * UX-04: ETA (estimated time remaining) for long-running evolution loops.
 *
 * Measures the elapsed wall time between the first observation of a running
 * evolution and the latest one, divided by generations elapsed, to compute
 * generations-per-second. Then extrapolates to the target total.
 *
 * Resets when the evolution restarts (generation drops to 0 or status leaves
 * 'running'). Needs no backend support.
 *
 * Props:
 *   generation: number — current generation
 *   total: number — target total generations
 *   running: boolean — whether the evolution is actively advancing
 */

function formatDuration(seconds) {
  if (!isFinite(seconds) || seconds <= 0) return '—';
  if (seconds < 60) return `${Math.round(seconds)}s`;
  const m = Math.floor(seconds / 60);
  const s = Math.round(seconds - m * 60);
  if (m < 60) return `${m}m ${s}s`;
  const h = Math.floor(m / 60);
  const mm = m - h * 60;
  return `${h}h ${mm}m`;
}

export default function EvolutionETA({ generation, total, running }) {
  const [, setTick] = useState(0);  // force re-render every 1s
  const startRef = useRef(null);     // { t0, gen0 }

  useEffect(() => {
    if (!running) {
      startRef.current = null;
      return;
    }
    // Reset when a new run starts (generation rolled back to 0)
    if (startRef.current && generation < startRef.current.gen0) {
      startRef.current = null;
    }
    if (!startRef.current) {
      startRef.current = { t0: Date.now(), gen0: generation };
    }
  }, [running, generation]);

  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => setTick((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, [running]);

  if (!running || !startRef.current) return null;

  const { t0, gen0 } = startRef.current;
  const elapsedSec = (Date.now() - t0) / 1000;
  const gensDone = Math.max(0, generation - gen0);
  const remaining = Math.max(0, (total || 0) - generation);

  // Need at least ~10s and 1 generation of data before showing an ETA
  if (elapsedSec < 10 || gensDone < 1) {
    return (
      <div style={{ fontSize: 11, color: '#64748b', marginTop: 4 }}>
        Medindo velocidade... ({Math.round(elapsedSec)}s)
      </div>
    );
  }

  const genPerSec = gensDone / elapsedSec;
  const etaSec = remaining / genPerSec;
  const pct = total > 0 ? Math.min(100, (generation / total) * 100) : 0;

  return (
    <div style={{ fontSize: 11, color: '#94a3b8', marginTop: 6, display: 'flex', gap: 14, flexWrap: 'wrap' }}>
      <span>
        <span style={{ color: '#64748b' }}>Decorrido:</span>{' '}
        <strong style={{ color: '#cbd5e0' }}>{formatDuration(elapsedSec)}</strong>
      </span>
      <span>
        <span style={{ color: '#64748b' }}>Restante:</span>{' '}
        <strong style={{ color: '#a78bfa' }}>≈ {formatDuration(etaSec)}</strong>
      </span>
      <span>
        <span style={{ color: '#64748b' }}>Velocidade:</span>{' '}
        <strong style={{ color: '#cbd5e0' }}>
          {genPerSec >= 0.1 ? `${genPerSec.toFixed(2)} gen/s` : `${(60 * genPerSec).toFixed(1)} gen/min`}
        </strong>
      </span>
      <span>
        <span style={{ color: '#64748b' }}>Progresso:</span>{' '}
        <strong style={{ color: '#cbd5e0' }}>{pct.toFixed(1)}%</strong>
      </span>
    </div>
  );
}
