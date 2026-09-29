import React, { useState } from 'react';

/**
 * UX-01: Confirmation modal before starting a robot in REAL mode.
 *
 * Forces the operator to review: capital at risk, SL/TP, max drawdown, mode.
 * Requires explicit acknowledgement of three checklist items before the
 * "Iniciar Trading Real" button becomes enabled.
 *
 * For paper trading, this modal is bypassed (Robots.js starts directly).
 */

const S = {
  backdrop: {
    position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.78)',
    display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1100,
  },
  box: {
    background: '#13161f', borderRadius: 16,
    border: '1px solid #f5656544', boxShadow: '0 20px 60px rgba(245,101,101,0.15)',
    padding: '28px', width: '90%', maxWidth: 560, maxHeight: '92vh', overflowY: 'auto',
  },
  title: {
    fontSize: 18, fontWeight: 700, color: '#e2e8f0', marginBottom: 4,
    display: 'flex', alignItems: 'center', gap: 10,
  },
  titleBadge: {
    fontSize: 11, fontWeight: 800, letterSpacing: '1px',
    background: '#f5656522', color: '#f56565',
    padding: '3px 8px', borderRadius: 4, textTransform: 'uppercase',
    border: '1px solid #f5656555',
  },
  subtitle: { fontSize: 13, color: '#94a3b8', marginBottom: 22 },
  summary: {
    background: '#0f1117', border: '1px solid #1e2433',
    borderRadius: 10, padding: '16px', marginBottom: 20,
  },
  row: { display: 'flex', justifyContent: 'space-between', fontSize: 13, padding: '6px 0' },
  rowLabel: { color: '#94a3b8' },
  rowValue: { color: '#e2e8f0', fontWeight: 600, fontFamily: 'ui-monospace, monospace' },
  warn: {
    background: 'rgba(245,101,101,0.08)', border: '1px solid rgba(245,101,101,0.25)',
    borderRadius: 10, padding: '12px 14px', marginBottom: 18,
    color: '#fca5a5', fontSize: 12, lineHeight: 1.5,
  },
  checklist: { marginBottom: 20 },
  checkItem: {
    display: 'flex', gap: 10, alignItems: 'flex-start',
    padding: '10px 12px', borderRadius: 8, marginBottom: 6,
    background: '#0f1117', border: '1px solid #1e2433',
    cursor: 'pointer', transition: 'all 0.15s',
    fontSize: 12.5, color: '#cbd5e0', lineHeight: 1.45,
  },
  checkItemActive: {
    borderColor: '#48bb7855',
    background: 'rgba(72,187,120,0.06)',
  },
  checkbox: {
    marginTop: 2, width: 16, height: 16, cursor: 'pointer', flexShrink: 0,
  },
  footer: {
    display: 'flex', gap: 10, justifyContent: 'flex-end', marginTop: 10,
    borderTop: '1px solid #1e2433', paddingTop: 16,
  },
  btn: {
    padding: '10px 18px', borderRadius: 8, fontSize: 13, fontWeight: 600,
    cursor: 'pointer', border: 'none',
  },
  btnCancel: { background: '#1e2433', color: '#94a3b8' },
  btnGo: (enabled) => ({
    background: enabled ? '#f56565' : '#3a2f3f',
    color: enabled ? '#fff' : '#6b5365',
    cursor: enabled ? 'pointer' : 'not-allowed',
  }),
};

const DEFAULT_CHECKLIST = [
  {
    id: 'loss',
    text: 'Entendo que posso perder até o capital alocado nesta posição.',
  },
  {
    id: 'validated',
    text: 'A estratégia passou por validação (WFM / Monte Carlo / SPP) ou foi evoluída recentemente.',
  },
  {
    id: 'keys',
    text: 'As chaves da Bybit estão corretas e a conta tem apenas o capital que tolero arriscar.',
  },
];

export default function StartConfirmModal({ robot, onClose, onConfirm, loading = false }) {
  const [checked, setChecked] = useState({});
  const allChecked = DEFAULT_CHECKLIST.every((c) => checked[c.id]);

  const capAtRisk = Number(robot?.capital_current ?? robot?.capital_initial ?? 0);
  const maxLossPct = Number(robot?.max_drawdown_pct ?? 0);
  const maxLossUsdt = (capAtRisk * maxLossPct) / 100;

  const toggle = (id) => setChecked((s) => ({ ...s, [id]: !s[id] }));

  return (
    <div style={S.backdrop} onClick={onClose}>
      <div style={S.box} onClick={(e) => e.stopPropagation()}>
        <div style={S.title}>
          ⚠️ Confirmar Início
          <span style={S.titleBadge}>{robot?.mode === 'real' ? 'REAL' : 'PAPER'}</span>
        </div>
        <div style={S.subtitle}>
          Revise os parâmetros antes de iniciar. Em modo REAL, este robô enviará ordens reais para a Bybit.
        </div>

        <div style={S.summary}>
          <div style={S.row}>
            <span style={S.rowLabel}>Robô</span>
            <span style={S.rowValue}>{robot?.name}</span>
          </div>
          <div style={S.row}>
            <span style={S.rowLabel}>Ativo</span>
            <span style={S.rowValue}>{robot?.symbol} · {robot?.timeframe}</span>
          </div>
          <div style={S.row}>
            <span style={S.rowLabel}>Estratégia</span>
            <span style={S.rowValue}>
              {robot?.ensemble_mode ? `Ensemble (${robot?.ensemble_genomes?.length || 0})` : robot?.strategy}
            </span>
          </div>
          <div style={S.row}>
            <span style={S.rowLabel}>Capital atual</span>
            <span style={S.rowValue}>${capAtRisk.toFixed(2)}</span>
          </div>
          <div style={S.row}>
            <span style={S.rowLabel}>Stop Loss / Take Profit</span>
            <span style={S.rowValue}>{robot?.stop_loss_pct}% / {robot?.take_profit_pct}%</span>
          </div>
          <div style={S.row}>
            <span style={S.rowLabel}>Drawdown máximo</span>
            <span style={{ ...S.rowValue, color: '#f6ad55' }}>
              {maxLossPct}% (~${maxLossUsdt.toFixed(2)})
            </span>
          </div>
          <div style={S.row}>
            <span style={S.rowLabel}>Drawdown diário máximo</span>
            <span style={S.rowValue}>{robot?.max_daily_drawdown_pct}%</span>
          </div>
        </div>

        {robot?.mode === 'real' && (
          <div style={S.warn}>
            <strong>Modo REAL:</strong> as ordens serão enviadas à Bybit. Em caso de divergência entre executor
            local e exchange, o robô tenta se ressincronizar, mas posições órfãs são possíveis em eventos raros.
            O kill-switch global está ativo e ficará disponível na página de Robôs.
          </div>
        )}

        <div style={S.checklist}>
          {DEFAULT_CHECKLIST.map((c) => (
            <label
              key={c.id}
              style={{ ...S.checkItem, ...(checked[c.id] ? S.checkItemActive : {}) }}
            >
              <input
                type="checkbox"
                style={S.checkbox}
                checked={!!checked[c.id]}
                onChange={() => toggle(c.id)}
              />
              <span>{c.text}</span>
            </label>
          ))}
        </div>

        <div style={S.footer}>
          <button style={{ ...S.btn, ...S.btnCancel }} onClick={onClose} disabled={loading}>
            Cancelar
          </button>
          <button
            style={{ ...S.btn, ...S.btnGo(allChecked && !loading) }}
            disabled={!allChecked || loading}
            onClick={() => allChecked && onConfirm()}
          >
            {loading ? 'Iniciando...' : (robot?.mode === 'real' ? 'Iniciar Trading Real' : 'Iniciar')}
          </button>
        </div>
      </div>
    </div>
  );
}
