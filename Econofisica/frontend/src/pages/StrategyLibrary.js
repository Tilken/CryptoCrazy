import React, { useState, useEffect } from 'react';
import { portfolioAPI } from '../services/api';
import GenomeInspector from '../components/Modals/GenomeInspector';
import DeployModal from '../components/Modals/DeployModal';
import useStore from '../store/useStore';

const S = {
  container: { padding: '24px' },
  header: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '24px' },
  title: { fontSize: '22px', fontWeight: 800, color: '#e2e8f0' },
  grid: { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))', gap: '20px' },
  card: { background: '#13161f', border: '1px solid #1e2433', borderRadius: '16px', padding: '24px', transition: 'transform 0.2s', cursor: 'default' },
  cardHeader: { display: 'flex', justifyContent: 'space-between', marginBottom: '16px', alignItems: 'flex-start' },
  symbol: { fontSize: '15px', fontWeight: 800, color: '#7c6af7', maxWidth: '180px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' },
  fitness: { fontSize: '14px', fontWeight: 800, color: '#48bb78', background: 'rgba(72,187,120,0.1)', padding: '4px 8px', borderRadius: '6px' },
  alias: { fontSize: '13px', fontWeight: 700, color: '#e2e8f0', marginBottom: '4px', display: 'block' },
  statsRow: { display: 'flex', justifyContent: 'space-between', fontSize: '12px', color: '#718096', marginBottom: '8px' },
  statValue: { color: '#cbd5e0', fontWeight: 700 },
  btnDNA: { flex: 1, padding: '12px', background: 'rgba(124,106,247,0.1)', color: '#a78bfa', border: '1px solid rgba(124,106,247,0.3)', borderRadius: '10px', cursor: 'pointer', fontSize: '12px', fontWeight: 700 },
  btnDeploy: { flex: 2, padding: '12px', background: '#7c6af7', color: '#fff', border: 'none', borderRadius: '10px', cursor: 'pointer', fontSize: '13px', fontWeight: 800, boxShadow: '0 4px 12px rgba(124,106,247,0.2)' },
  filterBar: { display: 'flex', gap: '12px', marginBottom: '24px', flexWrap: 'wrap' },
  input: { padding: '10px 16px', borderRadius: '8px', background: '#13161f', border: '1px solid #2d3748', color: '#fff', fontSize: '13px', outline: 'none' },
  select: { padding: '10px 16px', borderRadius: '8px', background: '#13161f', border: '1px solid #2d3748', color: '#fff', fontSize: '13px', outline: 'none', cursor: 'pointer' },
  empty: { textAlign: 'center', padding: '100px', color: '#718096' }
};

export default function StrategyLibrary() {
  const [genomes, setGenomes] = useState([]);
  const [loading, setLoading] = useState(true);
  const [inspecting, setInspecting] = useState(null);
  const [deployTarget, setDeployTarget] = useState(null);
  const [aliases, setAliases] = useState(JSON.parse(localStorage.getItem('genome_aliases') || '{}'));
  const addToast = useStore(s => s.addToast);
  
  // Filtros
  const [search, setSearch] = useState('');
  const [filterSymbol, setFilterSymbol] = useState('all');
  const [minFitness, setMinFitness] = useState(0);

  const load = async () => {
    setLoading(true);
    try {
      const res = await portfolioAPI.listAvailableGenomes();
      setGenomes(res);
    } catch (e) { console.error(e); }
    finally { setLoading(false); }
  };

  useEffect(() => { load(); }, []);

  const saveAlias = (id, newAlias) => {
    const updated = { ...aliases, [id]: newAlias };
    setAliases(updated);
    localStorage.setItem('genome_aliases', JSON.stringify(updated));
  };

  const deleteGenome = async (id) => {
    if (!window.confirm("Deseja deletar este patrimônio intelectual permanentemente?")) return;
    try {
      await portfolioAPI.deleteGenome(id);
      setGenomes(genomes.filter(g => g.genome_id !== id));
    } catch (e) { addToast(e.message, 'error'); }
  };

  const handleClearAll = async () => {
    if (!window.confirm("ATENÇÃO: Isso apagará TODOS os genomas e o histórico de evolução. Esta ação é irreversível. Prosseguir?")) return;
    try {
      await portfolioAPI.clearAllGenomes();
      setGenomes([]);
    } catch (e) { addToast(e.message, 'error'); }
  };

  // Limpa e extrai lista única de todos os símbolos individuais presentes
  const allAvailableSymbols = ['all', ...new Set(genomes.flatMap(g => g.symbol.split(',').map(s => s.trim())))];

  const filtered = genomes.filter(g => {
    const alias = aliases[g.genome_id] || '';
    const symbolList = g.symbol.split(',').map(s => s.trim());
    
    const matchesSearch = g.genome_id.includes(search) || alias.toLowerCase().includes(search.toLowerCase());
    const matchesSymbol = filterSymbol === 'all' || symbolList.includes(filterSymbol);
    const matchesFitness = g.fitness >= minFitness;
    
    return matchesSearch && matchesSymbol && matchesFitness;
  });

  if (loading) return <div style={S.empty}>Descriptografando Biblioteca de Estratégias...</div>;

  return (
    <div style={S.container}>
      <div style={S.header}>
        <div>
          <div style={S.title}>📚 Biblioteca de Estratégias</div>
          <p style={{ color: '#718096', fontSize: '14px', marginTop: '4px' }}>Gestão de patrimônio intelectual e genomas de alta performance.</p>
        </div>
        <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
          <button 
            style={{ background: 'transparent', border: '1px solid #2d3748', color: '#718096', padding: '8px 12px', borderRadius: 8, cursor: 'pointer', fontSize: 12 }}
            onClick={load}
          >
            🔄 Atualizar
          </button>
          <button 
            style={{ background: 'transparent', border: '1px solid #f5656540', color: '#f56565', padding: '8px 12px', borderRadius: 8, cursor: 'pointer', fontSize: 12 }}
            onClick={handleClearAll}
          >
            🗑️ Limpar Biblioteca
          </button>
          <div style={{ textAlign: 'right', marginLeft: 8 }}>
            <div style={{ fontSize: '20px', fontWeight: 800, color: '#7c6af7' }}>{genomes.length}</div>
            <div style={{ fontSize: '10px', color: '#718096', textTransform: 'uppercase', fontWeight: 700 }}>Genomas Salvos</div>
          </div>
        </div>
      </div>

      <div style={S.filterBar}>
        <input style={{ ...S.input, width: '250px' }} placeholder="Pesquisar ID ou Apelido..." value={search} onChange={e => setSearch(e.target.value)} />
        <select style={S.select} value={filterSymbol} onChange={e => setFilterSymbol(e.target.value)}>
          {allAvailableSymbols.sort().map(s => (
            <option key={s} value={s}>{s === 'all' ? 'Todos os Ativos' : s.replace('USDT', '')}</option>
          ))}
        </select>
        <select style={S.select} value={minFitness} onChange={e => setMinFitness(Number(e.target.value))}>
          <option value="0">Qualquer Fitness</option>
          <option value="0.2">Fitness &gt; 0.20</option>
          <option value="0.4">Fitness &gt; 0.40</option>
          <option value="0.6">Fitness &gt; 0.60</option>
        </select>
      </div>

      {filtered.length === 0 ? <div style={S.empty}>Nenhuma estratégia encontrada com os filtros atuais.</div> : (
        <div style={S.grid}>
          {filtered.map(g => {
            const syms = g.symbol.split(',').map(s => s.trim());
            // Lógica: se o usuário filtrou por um ativo, esse ativo deve aparecer como principal no card
            const primarySymbol = (filterSymbol !== 'all' && syms.includes(filterSymbol)) ? filterSymbol : syms[0];
            const otherCount = syms.length - 1;
            
            return (
              <div key={g.genome_id} style={S.card}>
                <div style={S.cardHeader}>
                  <div style={{ flex: 1 }}>
                    <input 
                      style={{ ...S.input, background: 'transparent', border: 'none', padding: 0, fontSize: '14px', fontWeight: 800, color: '#e2e8f0', width: '100%' }}
                      placeholder="Dar um nome..."
                      value={aliases[g.genome_id] || ''}
                      onChange={e => saveAlias(g.genome_id, e.target.value)}
                    />
                    <div style={S.symbol}>
                      {primarySymbol} 
                      {otherCount > 0 && <span style={{ marginLeft: 6, color: '#718096', fontSize: 10, fontWeight: 400 }}>+{otherCount} ativos</span>}
                      <span style={{ marginLeft: 8, color: '#4a5568', fontWeight: 400 }}>{g.timeframe}</span>
                    </div>
                  </div>
                  <div style={S.fitness}>{g.fitness?.toFixed(3)}</div>
                </div>
                
                <div style={S.statsRow}><span>Sharpe Ratio</span><span style={S.statValue}>{g.sharpe?.toFixed(2)}</span></div>
                <div style={S.statsRow}><span>Total Trades</span><span style={S.statValue}>{g.n_trades}</span></div>
                <div style={S.statsRow}><span>Data de Criação</span><span style={S.statValue}>{new Date(g.created_at).toLocaleDateString()}</span></div>
                
              <div style={{ display: 'flex', gap: '8px', marginTop: '16px' }}>
                <button style={S.btnDeploy} onClick={() => setDeployTarget(g)}>🚀 DEPLOY</button>
                <button style={S.btnDNA} onClick={() => setInspecting(g)}>DNA</button>
                <button 
                  style={{ padding: '12px', background: 'rgba(245,101,101,0.1)', color: '#f56565', border: 'none', borderRadius: '10px', cursor: 'pointer' }}
                  onClick={() => deleteGenome(g.genome_id)}
                >
                  🗑️
                </button>
              </div>
              </div>
            );
          })}
        </div>
      )}

      {inspecting && <GenomeInspector genome={inspecting} onClose={() => setInspecting(null)} />}
      {deployTarget && <DeployModal genome={deployTarget} onClose={() => setDeployTarget(null)} onDeployed={() => addToast('Robô criado com sucesso! Vá para a aba Robôs para iniciar.', 'success')} />}
    </div>
  );
}
