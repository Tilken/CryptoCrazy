import React, { useState } from 'react';
import { createRobot } from '../../services/api';
import useStore from '../../store/useStore';

const S = {
  overlay: { position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.85)', zIndex: 2000, display: 'flex', alignItems: 'center', justifyContent: 'center' },
  modal: { background: '#13161f', border: '1px solid #2d3748', borderRadius: 16, padding: 32, width: 400 },
  title: { fontSize: 18, fontWeight: 700, color: '#e2e8f0', marginBottom: 20 },
  formGroup: { marginBottom: 16 },
  label: { display: 'block', fontSize: 11, color: '#94a3b8', marginBottom: 6, fontWeight: 600, textTransform: 'uppercase' },
  input: { width: '100%', padding: '10px 12px', borderRadius: 8, background: '#0f1117', border: '1px solid #2d3748', color: '#e2e8f0', fontSize: 13, outline: 'none', boxSizing: 'border-box' },
  select: { width: '100%', padding: '10px 12px', borderRadius: 8, background: '#0f1117', border: '1px solid #2d3748', color: '#e2e8f0', fontSize: 13, cursor: 'pointer', boxSizing: 'border-box' },
  btn: { width: '100%', padding: '12px', borderRadius: 8, fontSize: 14, fontWeight: 700, cursor: 'pointer', border: 'none', background: '#7c6af7', color: '#fff', marginTop: 10 },
  btnCancel: { width: '100%', padding: '10px', borderRadius: 8, fontSize: 13, fontWeight: 600, cursor: 'pointer', border: '1px solid #2d3748', background: 'transparent', color: '#718096', marginTop: 8 }
};

export default function DeployModal({ genome, onClose, onDeployed }) {
  const [name, setName] = useState(`Robo-${genome.symbol?.split(',')[0]}-${genome.genome_id?.slice(0, 4)}`);
  const [mode, setMode] = useState('paper');
  const [capital, setCapital] = useState(1000);
  const [loading, setLoading] = useState(false);
  const addToast = useStore(s => s.addToast);

  const handleDeploy = async () => {
    setLoading(true);
    try {
      // O genoma já tem todos os parâmetros necessários.
      // Se for multi-ativo, pegamos o primeiro para o robô ou o conjunto.
      const syms = genome.symbol.split(',');
      
      const payload = {
        name,
        symbol: syms[0], // Robô opera o par principal
        timeframe: genome.timeframe,
        strategy: 'combined', // Estratégia base para genomas evoluídos
        strategy_params: genome.genome_json,
        position_size: genome.genome_json.position_size_pct || 10,
        position_size_type: 'percent',
        stop_loss_pct: genome.genome_json.stop_loss_pct || 2,
        take_profit_pct: genome.genome_json.take_profit_pct || 4,
        max_daily_drawdown_pct: 5,
        max_drawdown_pct: 15,
        mode,
        capital_initial: Number(capital),
        // Se for ensemble, poderíamos passar múltiplos genomas aqui futuramente
        ensemble_mode: syms.length > 1,
        ensemble_genomes: syms.length > 1 ? [genome.genome_json] : []
      };

      await createRobot(payload);
      if (onDeployed) onDeployed();
      onClose();
    } catch (e) {
      addToast('Erro no deploy: ' + (e.response?.data?.detail || e.message), 'error');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={S.overlay} onClick={onClose}>
      <div style={S.modal} onClick={e => e.stopPropagation()}>
        <div style={S.title}>🚀 Deploy Institucional</div>
        
        <div style={S.formGroup}>
          <label style={S.label}>Nome da Instância</label>
          <input style={S.input} value={name} onChange={e => setName(e.target.value)} />
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <div style={S.formGroup}>
            <label style={S.label}>Modo</label>
            <select style={S.select} value={mode} onChange={e => setMode(e.target.value)}>
              <option value="paper">Paper Trading</option>
              <option value="real">Real Account</option>
            </select>
          </div>
          <div style={S.formGroup}>
            <label style={S.label}>Banca (USDT)</label>
            <input style={S.input} type="number" value={capital} onChange={e => setCapital(e.target.value)} />
          </div>
        </div>

        <div style={{ padding: '12px', background: 'rgba(124,106,247,0.05)', borderRadius: 8, fontSize: 11, color: '#718096', marginBottom: 16 }}>
          ℹ️ Esta ação criará um novo robô usando o genoma <strong>{genome.genome_id?.slice(0, 8)}</strong> com todos os pesos e thresholds otimizados.
        </div>

        <button style={S.btn} onClick={handleDeploy} disabled={loading}>
          {loading ? 'DEPLOYANDO...' : 'CRIAR ROBÔ AGORA'}
        </button>
        <button style={S.btnCancel} onClick={onClose}>Cancelar</button>
      </div>
    </div>
  );
}
