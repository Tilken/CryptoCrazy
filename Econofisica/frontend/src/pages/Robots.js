import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { getRobots, createRobot, deleteRobot, startRobot, stopRobot, pauseRobot, getSymbols, getRobotCircuitBreaker, getRobotHealth } from '../services/api';
import useStore from '../store/useStore';
import StartConfirmModal from '../components/Modals/StartConfirmModal';

const STRATEGIES = [
  { value: 'kalman_fair', label: 'Preço Justo (Kalman)' },
  { value: 'regime_filter', label: 'Filtro de Regime (Hurst + Entropia)' },
  { value: 'combined', label: 'Combinado (Regime + Kalman)' },
];

const TIMEFRAMES = ['1m', '5m', '15m', '30m', '1h', '4h', '1d'];

const S = {
  topBar: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 20 },
  title: { fontSize: 18, fontWeight: 700, color: '#e2e8f0' },
  btn: {
    padding: '9px 18px', borderRadius: 8, fontSize: 13, fontWeight: 600,
    cursor: 'pointer', border: 'none',
  },
  btnPrimary: { background: '#7c6af7', color: '#fff' },
  btnSecondary: { background: '#1e2433', color: '#94a3b8' },
  btnDanger: { background: 'rgba(245,101,101,0.15)', color: '#f56565' },
  btnSuccess: { background: 'rgba(72,187,120,0.15)', color: '#48bb78' },
  btnWarn: { background: 'rgba(236,201,75,0.15)', color: '#ecc94b' },
  grid: { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))', gap: 16 },
  card: {
    background: '#13161f', border: '1px solid #1e2433',
    borderRadius: 12, padding: '18px',
  },
  cardHeader: { display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 12 },
  cardName: { fontSize: 16, fontWeight: 700, color: '#e2e8f0' },
  badge: (status) => ({
    display: 'inline-block', padding: '3px 10px', borderRadius: 20, fontSize: 11, fontWeight: 600,
    background: status === 'active' ? 'rgba(72,187,120,0.15)'
      : status === 'paused' ? 'rgba(236,201,75,0.15)' : 'rgba(113,128,150,0.15)',
    color: status === 'active' ? '#48bb78' : status === 'paused' ? '#ecc94b' : '#718096',
  }),
  badgeEnsemble: {
    display: 'inline-block', padding: '3px 8px', borderRadius: 6, fontSize: 10, fontWeight: 800,
    background: 'rgba(124,106,247,0.2)', color: '#7c6af7',
    border: '1px solid rgba(124,106,247,0.3)',
    marginLeft: 8, verticalAlign: 'middle',
    textTransform: 'uppercase', letterSpacing: '0.5px'
  },
  row: { display: 'flex', justifyContent: 'space-between', fontSize: 12, marginBottom: 6 },
  rowLabel: { color: '#718096' },
  rowValue: { color: '#cbd5e0', fontWeight: 500 },
  actions: { display: 'flex', gap: 8, marginTop: 14, flexWrap: 'wrap' },
  modal: {
    position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.7)',
    display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000,
  },
  modalBox: {
    background: '#13161f', borderRadius: 16, border: '1px solid #1e2433',
    padding: '28px', width: '90%', maxWidth: 520, maxHeight: '90vh', overflowY: 'auto',
  },
  modalTitle: { fontSize: 18, fontWeight: 700, color: '#e2e8f0', marginBottom: 20 },
  formGroup: { marginBottom: 16 },
  label: { display: 'block', fontSize: 12, color: '#94a3b8', marginBottom: 6, fontWeight: 600 },
  input: {
    width: '100%', padding: '9px 12px', borderRadius: 8,
    background: '#0f1117', border: '1px solid #2d3748',
    color: '#e2e8f0', fontSize: 13, outline: 'none',
    boxSizing: 'border-box',
  },
  select: {
    width: '100%', padding: '9px 12px', borderRadius: 8,
    background: '#0f1117', border: '1px solid #2d3748',
    color: '#e2e8f0', fontSize: 13, outline: 'none',
    boxSizing: 'border-box',
  },
  formRow: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 },
  modalFooter: { display: 'flex', gap: 10, justifyContent: 'flex-end', marginTop: 20 },
  empty: {
    textAlign: 'center', padding: '60px', color: '#718096',
    fontSize: 15, gridColumn: '1 / -1',
  },
  cbBadge: (tier) => ({
    display: 'inline-block', padding: '2px 8px', borderRadius: 6, fontSize: 10, fontWeight: 700,
    marginLeft: 6, verticalAlign: 'middle',
    background: tier === 'TIER_1' ? 'rgba(236,201,75,0.2)'
      : tier === 'TIER_2' ? 'rgba(237,137,54,0.2)'
      : 'rgba(245,101,101,0.2)',
    color: tier === 'TIER_1' ? '#ecc94b'
      : tier === 'TIER_2' ? '#ed8936'
      : '#f56565',
    border: `1px solid ${tier === 'TIER_1' ? 'rgba(236,201,75,0.4)'
      : tier === 'TIER_2' ? 'rgba(237,137,54,0.4)'
      : 'rgba(245,101,101,0.4)'}`,
  }),
};

const DEFAULT_FORM = {
  name: '',
  symbol: 'BTCUSDT',
  timeframe: '1h',
  strategy: 'kalman_fair',
  position_size: 100,
  position_size_type: 'fixed',
  stop_loss_pct: 2,
  take_profit_pct: 4,
  max_daily_drawdown_pct: 5,
  max_drawdown_pct: 15,
  mode: 'paper',
  capital_initial: 1000,
};

const CB_LABELS = {
  TIER_1: 'CB-1: 50%',
  TIER_2: 'CB-2: PAUSA',
  TIER_3: 'CB-3: EMERGENCIA',
};

function CircuitBreakerBadge({ robotId, isActive }) {
  const [tier, setTier] = useState(null);

  useEffect(() => {
    if (!isActive) { setTier(null); return; }
    let cancelled = false;
    const poll = async () => {
      try {
        const cb = await getRobotCircuitBreaker(robotId);
        if (!cancelled && cb.tier !== 'NORMAL') setTier(cb.tier);
        else if (!cancelled) setTier(null);
      } catch { /* ignore */ }
    };
    poll();
    const iv = setInterval(poll, 30000);
    return () => { cancelled = true; clearInterval(iv); };
  }, [robotId, isActive]);

  if (!tier || !CB_LABELS[tier]) return null;
  return <span style={S.cbBadge(tier)}>{CB_LABELS[tier]}</span>;
}

function HealthBadge({ robotId, status }) {
  const [health, setHealth] = useState(null);

  useEffect(() => {
    if (status !== 'active') { setHealth(null); return; }
    let cancelled = false;
    const poll = async () => {
      try {
        const data = await getRobotHealth(robotId);
        if (!cancelled) setHealth(data);
      } catch { /* robot may not have detector yet */ }
    };
    poll();
    const iv = setInterval(poll, 60000);
    return () => { cancelled = true; clearInterval(iv); };
  }, [robotId, status]);

  if (!health) return null;

  const colors = {
    green: { bg: 'rgba(72,187,120,0.15)', fg: '#48bb78' },
    yellow: { bg: 'rgba(236,201,75,0.15)', fg: '#ecc94b' },
    red: { bg: 'rgba(245,101,101,0.15)', fg: '#f56565' },
  };
  const labels = { green: 'SAUDAVEL', yellow: 'ATENCAO', red: 'DECAY' };
  const c = colors[health.status] || colors.green;
  const sortino = health.sortino?.rolling;

  return (
    <span style={{
      display: 'inline-block', padding: '3px 8px', borderRadius: 6, fontSize: 10, fontWeight: 700,
      background: c.bg, color: c.fg, marginLeft: 4,
    }}>
      {labels[health.status] || health.status}
      {health.status !== 'green' && sortino != null && ` S:${sortino.toFixed(1)}`}
    </span>
  );
}

function RobotCard({ robot, onRefresh, onView }) {
  const [loading, setLoading] = useState(false);
  const [showStartConfirm, setShowStartConfirm] = useState(false);
  const addToast = useStore(s => s.addToast);

  const action = async (fn) => {
    setLoading(true);
    try { await fn(); await onRefresh(); } catch (e) { addToast(e.message, 'error'); } finally { setLoading(false); }
  };

  // Prefere dados em tempo real (via WebSocket) sobre dados estáticos do banco
  const stats = robot.realtime_stats;
  const capital = stats?.capital_current ?? robot.capital_current ?? robot.capital_initial;
  const pnl = stats?.total_pnl ?? (capital - robot.capital_initial);
  const lastPrice = stats?.last_price;

  return (
    <div style={S.card}>
      <div style={S.cardHeader}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center' }}>
            <div style={S.cardName}>{robot.name}</div>
            {robot.ensemble_mode && <span style={S.badgeEnsemble}>Consenso</span>}
          </div>
          <div style={{ fontSize: 12, color: '#718096', marginTop: 3 }}>{robot.symbol} · {robot.timeframe}</div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
          <span style={S.badge(robot.status)}>{robot.status}</span>
          <CircuitBreakerBadge robotId={robot.id} isActive={robot.status === 'active'} />
          <HealthBadge robotId={robot.id} status={robot.status} />
        </div>
      </div>

      <div style={S.row}>
        <span style={S.rowLabel}>Estratégia</span>
        <span style={S.rowValue}>
          {robot.ensemble_mode ? `Ensemble (${robot.ensemble_genomes?.length || 0} agentes)` : robot.strategy}
        </span>
      </div>
      <div style={S.row}><span style={S.rowLabel}>Modo</span><span style={S.rowValue}>{robot.mode}</span></div>
      <div style={S.row}><span style={S.rowLabel}>Capital</span><span style={S.rowValue}>${capital?.toFixed(2)}</span></div>
      <div style={S.row}>
        <span style={S.rowLabel}>P&L</span>
        <span style={{ ...S.rowValue, color: pnl >= 0 ? '#48bb78' : '#f56565' }}>
          {pnl >= 0 ? '+' : ''}${pnl.toFixed(2)}
          {stats?.unrealized_pnl ? ` (${stats.unrealized_pnl >= 0 ? '+' : ''}${stats.unrealized_pnl.toFixed(2)} aberto)` : ''}
        </span>
      </div>
      {lastPrice && <div style={S.row}><span style={S.rowLabel}>Último Preço</span><span style={S.rowValue}>${lastPrice.toLocaleString()}</span></div>}
      {stats?.total_fees != null && stats.total_fees > 0 && (
        <div style={S.row}>
          <span style={S.rowLabel}>Fees Pagas</span>
          <span style={{...S.rowValue, color: '#f6ad55'}}>${stats.total_fees.toFixed(2)}</span>
        </div>
      )}
      <div style={S.row}><span style={S.rowLabel}>SL / TP</span><span style={S.rowValue}>{robot.stop_loss_pct}% / {robot.take_profit_pct}%</span></div>

      <div style={S.actions}>
        <button style={{ ...S.btn, ...S.btnSecondary, fontSize: 12 }} onClick={() => onView(robot.id)}>Ver →</button>
        {robot.status !== 'active' && (
          <button style={{ ...S.btn, ...S.btnSuccess, fontSize: 12 }} disabled={loading}
            onClick={() => setShowStartConfirm(true)}>▶ Iniciar</button>
        )}
        {robot.status === 'active' && (
          <>
            <button style={{ ...S.btn, ...S.btnWarn, fontSize: 12 }} disabled={loading}
              onClick={() => action(() => pauseRobot(robot.id))}>⏸ Pausar</button>
            <button style={{ ...S.btn, ...S.btnDanger, fontSize: 12 }} disabled={loading}
              onClick={() => action(() => stopRobot(robot.id))}>⏹ Parar</button>
          </>
        )}
        {robot.status === 'stopped' && (
          <button style={{ ...S.btn, ...S.btnDanger, fontSize: 12 }} disabled={loading}
            onClick={() => { if (window.confirm('Excluir robô?')) action(() => deleteRobot(robot.id)); }}>
            🗑 Excluir
          </button>
        )}
      </div>

      {showStartConfirm && (
        <StartConfirmModal
          robot={robot}
          loading={loading}
          onClose={() => setShowStartConfirm(false)}
          onConfirm={async () => {
            await action(() => startRobot(robot.id));
            setShowStartConfirm(false);
          }}
        />
      )}
    </div>
  );
}

function CreateModal({ onClose, onCreated }) {
  const [form, setForm] = useState(DEFAULT_FORM);
  const [symbols, setSymbols] = useState([]);
  const [loading, setLoading] = useState(false);
  const addToast = useStore(s => s.addToast);

  useEffect(() => {
    getSymbols().then(setSymbols).catch(() => setSymbols(['BTCUSDT', 'ETHUSDT']));
  }, []);

  const set = (field, value) => setForm((f) => ({ ...f, [field]: value }));

  const submit = async () => {
    if (!form.name) return addToast('Nome obrigatório', 'error');
    setLoading(true);
    try {
      await createRobot({ ...form, position_size: Number(form.position_size), capital_initial: Number(form.capital_initial) });
      onCreated();
    } catch (e) { addToast('Erro ao criar: ' + (e.response?.data?.detail || e.message), 'error'); }
    finally { setLoading(false); }
  };

  return (
    <div style={S.modal} onClick={onClose}>
      <div style={S.modalBox} onClick={(e) => e.stopPropagation()}>
        <div style={S.modalTitle}>🤖 Criar Novo Robô</div>

        <div style={S.formGroup}>
          <label style={S.label}>Nome</label>
          <input style={S.input} value={form.name} onChange={(e) => set('name', e.target.value)} placeholder="Ex: BTC Kalman 1h" />
        </div>

        <div style={S.formRow}>
          <div style={S.formGroup}>
            <label style={S.label}>Símbolo</label>
            <select style={S.select} value={form.symbol} onChange={(e) => set('symbol', e.target.value)}>
              {symbols.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </div>
          <div style={S.formGroup}>
            <label style={S.label}>Timeframe</label>
            <select style={S.select} value={form.timeframe} onChange={(e) => set('timeframe', e.target.value)}>
              {TIMEFRAMES.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          </div>
        </div>

        <div style={S.formGroup}>
          <label style={S.label}>Estratégia</label>
          <select style={S.select} value={form.strategy} onChange={(e) => set('strategy', e.target.value)}>
            {STRATEGIES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
        </div>

        <div style={S.formRow}>
          <div style={S.formGroup}>
            <label style={S.label}>Modo</label>
            <select style={S.select} value={form.mode} onChange={(e) => set('mode', e.target.value)}>
              <option value="paper">📄 Paper Trade</option>
              <option value="real">💰 Real</option>
            </select>
          </div>
          <div style={S.formGroup}>
            <label style={S.label}>Capital Inicial (USDT)</label>
            <input style={S.input} type="number" value={form.capital_initial} onChange={(e) => set('capital_initial', e.target.value)} />
          </div>
        </div>

        <div style={S.formRow}>
          <div style={S.formGroup}>
            <label style={S.label}>Stop Loss (%)</label>
            <input style={S.input} type="number" step="0.1" value={form.stop_loss_pct} onChange={(e) => set('stop_loss_pct', e.target.value)} />
          </div>
          <div style={S.formGroup}>
            <label style={S.label}>Take Profit (%)</label>
            <input style={S.input} type="number" step="0.1" value={form.take_profit_pct} onChange={(e) => set('take_profit_pct', e.target.value)} />
          </div>
        </div>

        <div style={S.formRow}>
          <div style={S.formGroup}>
            <label style={S.label}>Tamanho da Posição (USDT)</label>
            <input style={S.input} type="number" value={form.position_size} onChange={(e) => set('position_size', e.target.value)} />
          </div>
          <div style={S.formGroup}>
            <label style={S.label}>Drawdown Máx. (%)</label>
            <input style={S.input} type="number" step="0.5" value={form.max_drawdown_pct} onChange={(e) => set('max_drawdown_pct', e.target.value)} />
          </div>
        </div>

        <div style={S.modalFooter}>
          <button style={{ ...S.btn, ...S.btnSecondary }} onClick={onClose}>Cancelar</button>
          <button style={{ ...S.btn, ...S.btnPrimary }} onClick={submit} disabled={loading}>
            {loading ? 'Criando...' : 'Criar Robô'}
          </button>
        </div>
      </div>
    </div>
  );
}

export default function Robots() {
  const [robots, setRobots] = useState([]);
  const [showCreate, setShowCreate] = useState(false);
  const navigate = useNavigate();

  const load = useCallback(async () => {
    try { setRobots(await getRobots()); } catch (e) { console.error(e); }
  }, []);

  useEffect(() => { load(); }, [load]);

  return (
    <div>
      <div style={S.topBar}>
        <div style={S.title}>🤖 Robôs de Trading</div>
        <button style={{ ...S.btn, ...S.btnPrimary }} onClick={() => setShowCreate(true)}>+ Novo Robô</button>
      </div>

      <div style={S.grid}>
        {robots.length === 0 && <div style={S.empty}>Nenhum robô criado. Clique em "+ Novo Robô" para começar.</div>}
        {robots.map((r) => (
          <RobotCard key={r.id} robot={r} onRefresh={load} onView={(id) => navigate(`/robots/${id}`)} />
        ))}
      </div>

      {showCreate && (
        <CreateModal onClose={() => setShowCreate(false)} onCreated={() => { setShowCreate(false); load(); }} />
      )}
    </div>
  );
}
