import React, { useState } from 'react';

const S = {
  maxWidth: { maxWidth: 600 },
  section: { marginBottom: 28 },
  sectionTitle: { fontSize: 14, fontWeight: 700, color: '#94a3b8', marginBottom: 16, paddingBottom: 8, borderBottom: '1px solid #1e2433' },
  card: { background: '#13161f', border: '1px solid #1e2433', borderRadius: 12, padding: '20px' },
  formGroup: { marginBottom: 14 },
  label: { display: 'block', fontSize: 12, color: '#94a3b8', marginBottom: 6, fontWeight: 600 },
  input: {
    width: '100%', padding: '9px 12px', borderRadius: 8,
    background: '#0f1117', border: '1px solid #2d3748',
    color: '#e2e8f0', fontSize: 13, outline: 'none', boxSizing: 'border-box',
  },
  hint: { fontSize: 11, color: '#718096', marginTop: 4 },
  btn: { padding: '9px 20px', borderRadius: 8, fontSize: 13, fontWeight: 600, cursor: 'pointer', border: 'none', background: '#7c6af7', color: '#fff' },
  infoBox: { background: 'rgba(124,106,247,0.1)', border: '1px solid rgba(124,106,247,0.3)', borderRadius: 8, padding: '12px 16px', fontSize: 12, color: '#a78bfa', marginBottom: 16 },
  strategyCard: { background: '#0f1117', borderRadius: 10, padding: '16px', border: '1px solid #1e2433', marginBottom: 12 },
  strategyName: { fontSize: 14, fontWeight: 700, color: '#e2e8f0', marginBottom: 4 },
  strategyDesc: { fontSize: 12, color: '#718096', lineHeight: 1.5 },
  paramTag: { display: 'inline-block', background: '#1e2433', borderRadius: 4, padding: '2px 8px', fontSize: 11, color: '#94a3b8', margin: '2px 2px 0 0' },
};

function StrategyInfo({ name, description, params }) {
  return (
    <div style={S.strategyCard}>
      <div style={S.strategyName}>{name}</div>
      <div style={S.strategyDesc}>{description}</div>
      <div style={{ marginTop: 8 }}>
        {params.map((p) => <span key={p} style={S.paramTag}>{p}</span>)}
      </div>
    </div>
  );
}

export default function Settings() {
  const [apiKey, setApiKey] = useState('');
  const [apiSecret, setApiSecret] = useState('');
  const [saved, setSaved] = useState(false);

  const save = () => {
    if (apiKey) localStorage.setItem('bybit_api_key', apiKey);
    if (apiSecret) localStorage.setItem('bybit_api_secret', apiSecret);
    setSaved(true);
    setTimeout(() => setSaved(false), 3000);
  };

  return (
    <div style={S.maxWidth}>
      {/* API Bybit */}
      <div style={S.section}>
        <div style={S.sectionTitle}>🔑 API Bybit (Modo Real)</div>
        <div style={S.card}>
          <div style={S.infoBox}>
            As API keys são armazenadas localmente no navegador e são usadas apenas ao criar/editar robôs no modo "real".
            Para paper trade, não são necessárias.
          </div>
          <div style={S.formGroup}>
            <label style={S.label}>API Key</label>
            <input style={S.input} type="text" value={apiKey}
              onChange={(e) => setApiKey(e.target.value)} placeholder="Sua Bybit API Key" />
          </div>
          <div style={S.formGroup}>
            <label style={S.label}>API Secret</label>
            <input style={S.input} type="password" value={apiSecret}
              onChange={(e) => setApiSecret(e.target.value)} placeholder="Sua Bybit API Secret" />
            <div style={S.hint}>Nunca compartilhe sua API Secret com ninguém.</div>
          </div>
          <button style={S.btn} onClick={save}>
            {saved ? '✓ Salvo!' : 'Salvar Credenciais'}
          </button>
        </div>
      </div>

      {/* Guia de Estratégias */}
      <div style={S.section}>
        <div style={S.sectionTitle}>📚 Guia de Estratégias</div>

        <StrategyInfo
          name="🌊 Preço Justo por Filtro de Kalman"
          description="Estima o 'preço justo' usando um filtro de Kalman 1D. Opera reversões à média quando o preço de mercado se desvia significativamente da estimativa bayesiana. Ideal para mercados laterais ou com baixa tendência."
          params={['process_noise (Q)', 'measurement_noise (R)', 'k_threshold', 'warmup']}
        />

        <StrategyInfo
          name="🔭 Filtro de Regime (Hurst + Entropia)"
          description="Classifica o mercado em 3 regimes usando o expoente de Hurst (análise R/S) e a entropia de Shannon: Trending (H>0.6), Mean-Reverting (H<0.4) e Aleatório. Aplica regras distintas por regime."
          params={['hurst_window', 'entropy_window', 'hurst_trend_threshold', 'hurst_meanrev_threshold', 'entropy_threshold']}
        />

        <StrategyInfo
          name="⚡ Combinada (Regime + Kalman)"
          description="Combina as duas estratégias: usa o Filtro de Regime como contexto e o Kalman Fair Price para precisão de entrada em regime mean-reverting. Em tendência, segue via cruzamento de MAs. Fica flat em regime aleatório."
          params={['Todos os parâmetros do Kalman e do Regime Filter']}
        />
      </div>

      {/* Sobre */}
      <div style={S.section}>
        <div style={S.sectionTitle}>ℹ️ Sobre o Sistema</div>
        <div style={S.card}>
          <div style={{ fontSize: 13, color: '#94a3b8', lineHeight: 1.8 }}>
            <strong style={{ color: '#e2e8f0' }}>Econofísica Trading System</strong> v1.0<br />
            Sistema de robôs de trading baseados em modelos da econofísica.<br /><br />
            <strong style={{ color: '#e2e8f0' }}>Backend:</strong> Python 3.11 + FastAPI + SQLAlchemy + aiosqlite<br />
            <strong style={{ color: '#e2e8f0' }}>Frontend:</strong> React 18 + Recharts + Lightweight Charts + Zustand<br />
            <strong style={{ color: '#e2e8f0' }}>Exchange:</strong> Bybit (linear perpetuals)<br />
            <strong style={{ color: '#e2e8f0' }}>Banco:</strong> SQLite (local)<br /><br />
            <strong style={{ color: '#e2e8f0' }}>Iniciar Backend:</strong><br />
            <code style={{ background: '#0f1117', padding: '2px 8px', borderRadius: 4, fontSize: 12 }}>
              uvicorn backend.api.app:app --port 8001 --reload
            </code>
          </div>
        </div>
      </div>
    </div>
  );
}
