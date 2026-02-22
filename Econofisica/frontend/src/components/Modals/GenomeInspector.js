import React from 'react';

const S = {
  overlay: { position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.85)', zIndex: 2000, display: 'flex', alignItems: 'center', justifyContent: 'center' },
  modal: { background: '#13161f', border: '1px solid #2d3748', borderRadius: 20, width: 700, maxHeight: '90vh', overflowY: 'auto', padding: 32, position: 'relative' },
  header: { display: 'flex', justifyContent: 'space-between', marginBottom: 24, borderBottom: '1px solid #1e2433', paddingBottom: 16 },
  title: { fontSize: 20, fontWeight: 800, color: '#e2e8f0' },
  closeBtn: { background: 'none', border: 'none', color: '#718096', fontSize: 24, cursor: 'pointer' },
  grid: { display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 16 },
  card: { background: '#0f1117', border: '1px solid #1e2433', borderRadius: 12, padding: '16px' },
  label: { fontSize: 10, color: '#718096', fontWeight: 700, textTransform: 'uppercase', marginBottom: 6 },
  value: { fontSize: 15, color: '#a78bfa', fontWeight: 700 },
  desc: { fontSize: 11, color: '#4a5568', marginTop: 4, lineHeight: 1.4 },
  sectionTitle: { fontSize: 12, fontWeight: 700, color: '#7c6af7', textTransform: 'uppercase', marginTop: 24, marginBottom: 12, letterSpacing: 1 }
};

const PARAM_INFO = {
  process_noise: { name: "Kalman Q (Process Noise)", desc: "Velocidade de adaptação. Maior = segue preço mais perto, menor = mais suave." },
  measurement_noise: { name: "Kalman R (Measure Noise)", desc: "Confiança no dado observado. Maior = ignora ruído de ticks rápidos." },
  k_threshold: { name: "Z-Score Threshold", desc: "Múltiplo do desvio padrão para disparar a reversão à média." },
  hurst_window: { name: "Janela de Hurst", desc: "Quantidade de candles para detectar se o mercado é trending ou mean-reverting." },
  entropy_window: { name: "Janela de Entropia", desc: "Tamanho da amostra para calcular a aleatoriedade (Shannon) do mercado." },
  hurst_trend_threshold: { name: "Threshold de Tendência", desc: "Acima disso, o genoma assume que o mercado está em 'Trending Regime'." },
  hurst_meanrev_threshold: { name: "Threshold de Reversão", desc: "Abaixo disso, assume 'Mean Reverting Regime'." },
  leverage_confidence_floor: { name: "Piso de Confiança", desc: "P_win mínimo necessário para começar a escalar a alavancagem." },
  max_leverage: { name: "Alavancagem Máxima", desc: "Cap rígido de leverage que este genoma pode solicitar (máx 10x)." },
  stop_loss_pct: { name: "Stop Loss Fixo (%)", desc: "Proteção rígida de capital por operação." },
  take_profit_pct: { name: "Take Profit Fixo (%)", desc: "Saída técnica por lucro alvo." },
  p_min_threshold: { name: "P_win Mínimo", desc: "Corte de probabilidade do Scorer para autorizar a entrada do sinal." },
  // MTF
  use_mtf: { name: "Filtro MTF Ativo", desc: "Se ativado, o robô consulta o gráfico de 4h antes de operar em 15m." },
  mtf_hurst_min: { name: "Hurst Macro Mínimo", desc: "Tendência macro mínima exigida no gráfico de 4h para autorizar o trade." },
  mtf_kalman_confirm: { name: "Confirmação Kalman Macro", desc: "Exige que o preço esteja do lado correto da tendência macro." },
  // Microestrutura
  w_obi: { name: "Peso OBI", desc: "Importância do desequilíbrio do Order Book na decisão final." },
  w_tfi: { name: "Peso TFI", desc: "Importância da agressão do fluxo de trades (Order Flow)." },
  w_vpin: { name: "Peso VPIN", desc: "Sensibilidade à toxicidade do fluxo. Reduz a confiança em picos de volume informado." },
  w_oi: { name: "Peso Open Interest", desc: "Importância da entrada de novos contratos para validar a tendência." }
};

export default function GenomeInspector({ genome, onClose }) {
  if (!genome) return null;
  const dna = genome.genome_json || genome;

  return (
    <div style={S.overlay} onClick={onClose}>
      <div style={S.modal} onClick={e => e.stopPropagation()}>
        <div style={S.header}>
          <div>
            <div style={S.title}>🧬 DNA Inspector: Genoma {genome.genome_id?.slice(0, 8)}</div>
            <div style={{ color: '#718096', fontSize: 12, marginTop: 4 }}>Auditabilidade total dos parâmetros econofísicos.</div>
          </div>
          <button style={S.closeBtn} onClick={onClose}>✕</button>
        </div>

        <div style={S.sectionTitle}>🔍 Filtro Multi-Timeframe (MTF)</div>
        <div style={S.grid}>
          <ParamCard id="use_mtf" val={dna.use_mtf >= 0.5 ? 'ATIVADO' : 'DESATIVADO'} />
          <ParamCard id="mtf_hurst_min" val={dna.mtf_hurst_min?.toFixed(2)} />
          <ParamCard id="mtf_kalman_confirm" val={dna.mtf_kalman_confirm >= 0.5 ? 'SIM' : 'NÃO'} />
        </div>

        <div style={S.sectionTitle}>🌊 Microestrutura & Flow (Tier 0)</div>
        <div style={S.grid}>
          <ParamCard id="w_obi" val={dna.w_obi?.toFixed(2)} />
          <ParamCard id="w_tfi" val={dna.w_tfi?.toFixed(2)} />
          <ParamCard id="w_vpin" val={dna.w_vpin?.toFixed(2)} />
          <ParamCard id="w_oi" val={dna.w_oi?.toFixed(2)} />
        </div>

        <div style={S.sectionTitle}>⚖️ Risco & Alavancagem</div>
        <div style={S.grid}>
          <ParamCard id="max_leverage" val={dna.max_leverage?.toFixed(1) + 'x'} />
          <ParamCard id="p_min_threshold" val={(dna.p_min_threshold * 100)?.toFixed(1) + '%'} />
          <ParamCard id="stop_loss_pct" val={dna.stop_loss_pct?.toFixed(2) + '%'} />
          <ParamCard id="take_profit_pct" val={dna.take_profit_pct?.toFixed(2) + '%'} />
        </div>

        <div style={S.sectionTitle}>🏛️ Macro-Física (Kalman, Hurst, Entropy)</div>
        <div style={S.grid}>
          <ParamCard id="process_noise" val={dna.process_noise?.toExponential(2)} />
          <ParamCard id="measurement_noise" val={dna.measurement_noise?.toFixed(2)} />
          <ParamCard id="hurst_window" val={dna.hurst_window} />
          <ParamCard id="entropy_window" val={dna.entropy_window} />
        </div>
        
        <div style={{ marginTop: 32, padding: 16, background: 'rgba(124,106,247,0.05)', borderRadius: 12, border: '1px solid rgba(124,106,247,0.2)', fontSize: 12, color: '#94a3b8' }}>
          📌 Este genoma integra análise fractal em múltiplas escalas temporais e métricas de microestrutura de fluxo de ordens (L2).
        </div>
      </div>
    </div>
  );
}

function ParamCard({ id, val }) {
  const info = PARAM_INFO[id] || { name: id, desc: "" };
  return (
    <div style={S.card}>
      <div style={S.label}>{info.name}</div>
      <div style={S.value}>{val}</div>
      <div style={S.desc}>{info.desc}</div>
    </div>
  );
}
