import React, { useEffect, useMemo, useState } from 'react';
import { probeBackendHealth, getRobotCircuitBreaker, getRobotHealth } from '../../services/api';

/**
 * UX-03: Aggregated risk banner shown at the top of the Dashboard.
 *
 * Folds signals from multiple places into one visible summary so the user
 * doesn't have to click into each robot to realize something is wrong:
 *   - Any robot in CB TIER_2 or TIER_3
 *   - Any robot with decay status RED
 *   - Aggregated fragility > 0.7 (avg of Ising readings passed in)
 *   - Aggregated drawdown > 10%
 *   - Auth dev-bypass active (SECRET_KEY default)
 *
 * Props:
 *   robots: list of robots with { id, status, realtime_stats, capital_initial }
 *   fragilities: optional dict { symbol: { fragility, regime } }
 */

const S = {
  wrap: (severity) => ({
    marginBottom: 16, padding: '14px 16px', borderRadius: 10,
    background:
      severity === 'critical' ? 'rgba(245,101,101,0.12)' :
      severity === 'warning' ? 'rgba(237,137,54,0.10)' :
      'rgba(72,187,120,0.08)',
    border: `1px solid ${
      severity === 'critical' ? 'rgba(245,101,101,0.35)' :
      severity === 'warning' ? 'rgba(237,137,54,0.30)' :
      'rgba(72,187,120,0.20)'
    }`,
    color: severity === 'critical' ? '#fca5a5' : severity === 'warning' ? '#fbbf77' : '#86efac',
    display: 'flex', alignItems: 'flex-start', gap: 12,
  }),
  icon: { fontSize: 20, lineHeight: 1, marginTop: 2 },
  content: { flex: 1, fontSize: 13, lineHeight: 1.5 },
  title: { fontWeight: 700, marginBottom: 4, fontSize: 13 },
  list: { margin: 0, paddingLeft: 18, fontSize: 12 },
  item: { marginBottom: 3 },
  clear: { fontSize: 12, opacity: 0.85 },
};

export default function RiskBanner({ robots = [], fragilities = {} }) {
  const [cbData, setCbData] = useState({});     // robotId -> cb tier
  const [healthData, setHealthData] = useState({}); // robotId -> health status
  const [authBypass, setAuthBypass] = useState(false);

  // Probe backend for auth_bypass once
  useEffect(() => {
    let mounted = true;
    probeBackendHealth().then((h) => {
      if (mounted && h?.ok) setAuthBypass(!!h.auth_bypass);
    });
    return () => { mounted = false; };
  }, []);

  // Poll CB + health for active robots every 30s
  useEffect(() => {
    let cancelled = false;
    const active = robots.filter((r) => r.status === 'active');
    if (active.length === 0) {
      setCbData({});
      setHealthData({});
      return;
    }

    const tick = async () => {
      const cbs = {};
      const hs = {};
      await Promise.all(active.map(async (r) => {
        try {
          const cb = await getRobotCircuitBreaker(r.id);
          cbs[r.id] = cb?.tier;
        } catch { /* ignore */ }
        try {
          const h = await getRobotHealth(r.id);
          hs[r.id] = h?.status;
        } catch { /* ignore */ }
      }));
      if (!cancelled) { setCbData(cbs); setHealthData(hs); }
    };
    tick();
    const t = setInterval(tick, 30000);
    return () => { cancelled = true; clearInterval(t); };
  }, [robots]);

  const alerts = useMemo(() => {
    const out = [];

    // 1. Circuit breaker TIER_2/3
    const cbTier23 = robots.filter((r) => ['TIER_2', 'TIER_3'].includes(cbData[r.id]));
    if (cbTier23.length) {
      out.push({
        severity: 'critical',
        text: `${cbTier23.length} robô(s) em circuit breaker grave (${cbTier23.map(r => r.name).join(', ')})`,
      });
    }

    // 2. Decay RED
    const decayRed = robots.filter((r) => healthData[r.id] === 'red');
    if (decayRed.length) {
      out.push({
        severity: 'critical',
        text: `${decayRed.length} robô(s) em decay RED (${decayRed.map(r => r.name).join(', ')}) — estratégia parou de funcionar`,
      });
    }

    // 3. Decay YELLOW
    const decayYellow = robots.filter((r) => healthData[r.id] === 'yellow');
    if (decayYellow.length && !decayRed.length) {
      out.push({
        severity: 'warning',
        text: `${decayYellow.length} robô(s) em atenção (decay YELLOW)`,
      });
    }

    // 4. Aggregated fragility
    const fragVals = Object.values(fragilities).map((f) => f?.fragility || 0);
    const avgFrag = fragVals.length ? fragVals.reduce((a, b) => a + b, 0) / fragVals.length : 0;
    if (avgFrag >= 0.7) {
      out.push({
        severity: 'critical',
        text: `Fragilidade Ising agregada ${(avgFrag * 100).toFixed(0)}% — regime crítico, reduza exposição`,
      });
    } else if (avgFrag >= 0.5) {
      out.push({
        severity: 'warning',
        text: `Fragilidade Ising ${(avgFrag * 100).toFixed(0)}% — efeito manada detectado`,
      });
    }

    // 5. Aggregated drawdown (from all robots, weighted by capital_initial)
    const totalInitial = robots.reduce((a, r) => a + (r.capital_initial || 0), 0);
    const totalCurrent = robots.reduce((a, r) => {
      const cur = r.realtime_stats?.capital_current ?? r.capital_current ?? r.capital_initial ?? 0;
      return a + cur;
    }, 0);
    if (totalInitial > 0) {
      const ddPct = ((totalInitial - totalCurrent) / totalInitial) * 100;
      if (ddPct >= 15) {
        out.push({
          severity: 'critical',
          text: `Drawdown agregado ${ddPct.toFixed(1)}% — kill-switch global próximo`,
        });
      } else if (ddPct >= 10) {
        out.push({
          severity: 'warning',
          text: `Drawdown agregado ${ddPct.toFixed(1)}% — monitore proximidade do limite global`,
        });
      }
    }

    // 6. Auth bypass
    if (authBypass) {
      out.push({
        severity: 'warning',
        text: 'Auth dev-bypass ativo — NUNCA rode em produção com SECRET_KEY padrão',
      });
    }

    return out;
  }, [robots, cbData, healthData, fragilities, authBypass]);

  if (alerts.length === 0) return null;

  const overall = alerts.some((a) => a.severity === 'critical') ? 'critical' : 'warning';
  const icon = overall === 'critical' ? '🚨' : '⚠️';

  return (
    <div style={S.wrap(overall)}>
      <div style={S.icon}>{icon}</div>
      <div style={S.content}>
        <div style={S.title}>
          {overall === 'critical' ? 'Atenção imediata requerida' : 'Alertas de risco'}
        </div>
        <ul style={S.list}>
          {alerts.map((a, i) => (
            <li key={i} style={S.item}>{a.text}</li>
          ))}
        </ul>
      </div>
    </div>
  );
}
