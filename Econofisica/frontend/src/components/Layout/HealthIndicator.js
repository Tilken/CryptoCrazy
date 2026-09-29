import React, { useEffect, useState } from 'react';
import useStore from '../../store/useStore';
import { probeBackendHealth } from '../../services/api';

/**
 * UX-02: Backend + WS health widget shown in the Sidebar footer.
 *
 * Polls GET /api/health every 15s. Surfaces:
 *   - Backend reachability + latency
 *   - WebSocket connection state
 *   - Auth bypass warning (when SECRET_KEY is the default dev value)
 *   - Active robots counter (from health payload)
 *
 * Silent failures of the backend (crash, network, container restart) were
 * invisible before this widget — the WS dot alone didn't reflect the REST API.
 */

const S = {
  wrap: {
    marginTop: 10, padding: '10px 12px',
    background: '#0f1117', border: '1px solid #1e2433',
    borderRadius: 8, fontSize: 11,
  },
  row: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4 },
  label: { color: '#64748b', fontSize: 10, letterSpacing: '0.04em', textTransform: 'uppercase' },
  value: (color) => ({ color, fontWeight: 600, fontSize: 11 }),
  dot: (color) => ({
    width: 7, height: 7, borderRadius: '50%',
    background: color, boxShadow: `0 0 6px ${color}66`, display: 'inline-block', marginRight: 6,
  }),
  warn: {
    marginTop: 6, padding: '6px 8px', borderRadius: 6,
    background: 'rgba(245,101,101,0.08)', border: '1px solid rgba(245,101,101,0.25)',
    color: '#fca5a5', fontSize: 10, lineHeight: 1.4,
  },
};

function latencyColor(ms) {
  if (ms == null) return '#718096';
  if (ms < 150) return '#48bb78';
  if (ms < 500) return '#ecc94b';
  return '#f56565';
}

export default function HealthIndicator() {
  const wsConnected = useStore((s) => s.wsConnected);
  const [health, setHealth] = useState(null);
  const [lastProbeAt, setLastProbeAt] = useState(null);

  useEffect(() => {
    let cancelled = false;
    let timer;

    const tick = async () => {
      const h = await probeBackendHealth();
      if (!cancelled) {
        setHealth(h);
        setLastProbeAt(Date.now());
      }
    };

    tick();
    timer = setInterval(tick, 15000);
    return () => { cancelled = true; clearInterval(timer); };
  }, []);

  const backendOk = health?.ok === true;
  const backendColor = backendOk ? '#48bb78' : '#f56565';
  const wsColor = wsConnected ? '#48bb78' : '#f56565';
  const latMs = health?.latency_ms ? Math.round(health.latency_ms) : null;
  const age = lastProbeAt ? Math.round((Date.now() - lastProbeAt) / 1000) : null;
  const authBypass = health?.auth_bypass === true;

  return (
    <div style={S.wrap}>
      <div style={S.row}>
        <span style={S.label}>Backend</span>
        <span style={S.value(backendColor)}>
          <span style={S.dot(backendColor)} />
          {backendOk ? `${latMs}ms` : 'offline'}
        </span>
      </div>
      <div style={S.row}>
        <span style={S.label}>WebSocket</span>
        <span style={S.value(wsColor)}>
          <span style={S.dot(wsColor)} />
          {wsConnected ? 'ativo' : 'queda'}
        </span>
      </div>
      {health?.active_robots != null && (
        <div style={S.row}>
          <span style={S.label}>Robôs ativos</span>
          <span style={S.value(health.active_robots > 0 ? '#7c6af7' : '#4a5568')}>
            {health.active_robots}
          </span>
        </div>
      )}
      {age != null && age > 30 && (
        <div style={S.row}>
          <span style={S.label}>Última checagem</span>
          <span style={S.value('#ecc94b')}>{age}s atrás</span>
        </div>
      )}
      {authBypass && (
        <div style={S.warn}>
          <strong>Auth bypass:</strong> SECRET_KEY padrão — nunca use assim em produção.
        </div>
      )}
    </div>
  );
}
