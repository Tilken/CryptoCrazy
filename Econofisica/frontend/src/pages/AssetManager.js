import React, { useState, useEffect } from 'react';
import { getSymbols, getAllBybitSymbols, pinSymbol, unpinSymbol, dataCentralAPI } from '../services/api';
import useStore from '../store/useStore';

const S = {
  container: { padding: '24px' },
  header: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 },
  title: { fontSize: 22, fontWeight: 700, color: '#e2e8f0' },
  grid: { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))', gap: 20 },
  card: { background: '#13161f', border: '1px solid #1e2433', borderRadius: 12, padding: '20px', position: 'relative' },
  symbolName: { fontSize: 18, fontWeight: 800, color: '#e2e8f0', marginBottom: 4 },
  category: { fontSize: 11, color: '#718096', textTransform: 'uppercase', marginBottom: 12 },
  stat: { display: 'flex', justifyContent: 'space-between', marginBottom: 6, fontSize: 12 },
  label: { color: '#4a5568', fontWeight: 600 },
  value: { color: '#cbd5e0', fontWeight: 700 },
  btnDownload: { width: '100%', padding: '10px', borderRadius: 8, fontSize: 12, fontWeight: 700, cursor: 'pointer', border: 'none', background: '#7c6af7', color: '#fff', marginTop: 12 },
  btnDownloading: { width: '100%', padding: '10px', borderRadius: 8, fontSize: 12, fontWeight: 700, cursor: 'not-allowed', border: 'none', background: '#2d3748', color: '#718096', marginTop: 12 },
  btnRemove: { width: '100%', padding: '8px', borderRadius: 8, fontSize: 11, fontWeight: 600, cursor: 'pointer', border: '1px solid #f56565', background: 'transparent', color: '#f56565', marginTop: 8 },
  btnAdd: { background: '#7c6af7', border: 'none', color: '#fff', padding: '10px 20px', borderRadius: 8, fontSize: 14, fontWeight: 700, cursor: 'pointer' },
  modal: { position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.8)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 },
  modalContent: { background: '#13161f', border: '1px solid #2d3748', borderRadius: 16, padding: 32, width: 450, maxHeight: '80vh', overflowY: 'auto' },
  searchInput: { width: '100%', padding: '12px', borderRadius: 8, background: '#0f1117', border: '1px solid #2d3748', color: '#fff', marginBottom: 16, outline: 'none' },
  listItem: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '10px 0', borderBottom: '1px solid #1e2433' },
  info: { background: 'rgba(124,106,247,0.05)', border: '1px solid rgba(124,106,247,0.2)', borderRadius: 8, padding: '16px', fontSize: 13, color: '#a78bfa', marginBottom: 24, lineHeight: 1.6 },
  badge: (color) => ({ padding: '2px 8px', borderRadius: 10, fontSize: 9, fontWeight: 800, background: `${color}20`, color: color, border: `1px solid ${color}40`, textTransform: 'uppercase' })
};

function AssetCard({ symbol, onUnpin }) {
  const [status, setStatus] = useState(null);
  const [syncDays, setSyncDays] = useState(365);
  const activeDownloads = useStore(s => s.activeDownloads);
  const setDownloadStatus = useStore(s => s.setDownloadStatus);
  const clearDownload = useStore(s => s.clearDownload);
  const addToast = useStore(s => s.addToast);
  
  const isDownloading = activeDownloads[symbol]?.status === 'downloading';

  const loadStatus = async () => {
    try {
      const res = await dataCentralAPI.status(symbol);
      setStatus(res);
      
      if (isDownloading && res.days_approx >= (syncDays * 0.95)) {
        setDownloadStatus(symbol, { status: 'done' });
        setTimeout(() => clearDownload(symbol), 3000);
      }
    } catch (e) {}
  };

  useEffect(() => {
    loadStatus();
    let interval;
    if (isDownloading) {
      interval = setInterval(loadStatus, 10000); 
    }
    return () => clearInterval(interval);
  }, [symbol, isDownloading, syncDays]);

  const download = async () => {
    if (isDownloading) return;
    setDownloadStatus(symbol, { status: 'downloading' });
    try {
      await dataCentralAPI.downloadBase(symbol, syncDays);
    } catch (e) {
      setDownloadStatus(symbol, { status: 'error' });
      addToast(`Erro ao iniciar sincronização: ` + e.message, 'error');
      clearDownload(symbol);
    }
  };

  const handleClearCache = async () => {
    if (!window.confirm(`Apagar permanentemente o histórico local de ${symbol}? Isso exigirá um novo download para rodar evoluções.`)) return;
    try {
      await dataCentralAPI.clearCache(symbol);
      loadStatus();
      addToast(`Cache de ${symbol} removido.`, 'success');
    } catch (e) { addToast(e.message, 'error'); }
  };

  return (
    <div style={S.card}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
        <div>
          <div style={S.symbolName}>{symbol}</div>
          <div style={S.category}>BYBIT INSTRUMENT</div>
        </div>
        {status?.total_candles_5m > 1000 ? (
          <span style={S.badge('#48bb78')}>Sincronizado</span>
        ) : (
          <span style={S.badge('#ecc94b')}>Sem Cache</span>
        )}
      </div>
      
      <div style={{ ...S.stat, marginTop: 12 }}>
        <span style={S.label}>Cache local (5m)</span>
        <span style={S.value}>{status?.total_candles_5m || 0} candles</span>
      </div>
      <div style={S.stat}>
        <span style={S.label}>Histórico</span>
        <span style={S.value}>{status?.days_approx || 0} dias</span>
      </div>

      <div style={{ marginTop: 12 }}>
        <label style={{ ...S.label, fontSize: 10, marginBottom: 6, display: 'block' }}>SOLICITAR JANELA</label>
        <div style={{ display: 'flex', gap: 4 }}>
          {[90, 365, 730].map(d => (
            <button 
              key={d} 
              onClick={() => setSyncDays(d)}
              style={{ flex: 1, padding: '4px', fontSize: 10, borderRadius: 4, border: '1px solid #2d3748', background: syncDays === d ? '#7c6af7' : 'transparent', color: syncDays === d ? '#fff' : '#718096', cursor: 'pointer' }}
            >
              {d === 730 ? '2 Anos' : d === 365 ? '1 Ano' : '3 Meses'}
            </button>
          ))}
        </div>
      </div>

      <button 
        style={isDownloading ? S.btnDownloading : S.btnDownload} 
        onClick={download}
        disabled={isDownloading}
      >
        {isDownloading ? '📥 SINCRONIZANDO...' : `⚡ ATUALIZAR (${syncDays} DIAS)`}
      </button>

      {!isDownloading && (
        <div style={{ display: 'flex', gap: 8 }}>
          <button style={{ ...S.btnRemove, border: '1px solid #4a5568', color: '#718096' }} onClick={handleClearCache}>Limpar Dados</button>
          <button style={S.btnRemove} onClick={() => onUnpin(symbol)}>Remover Ativo</button>
        </div>
      )}
    </div>
  );
}

export default function AssetManager() {
  const [pinned, setPinned] = useState([]);
  const [allSymbols, setAllSymbols] = useState([]);
  const [showAdd, setShowAdd] = useState(false);
  const [search, setSearch] = useState('');
  const [loadingAll, setLoadingAll] = useState(false);
  const [filterType, setFilterType] = useState('all');
  const addToast = useStore(s => s.addToast);

  const loadPinned = async () => {
    try {
      const res = await getSymbols();
      setPinned(res);
    } catch (e) {}
  };

  useEffect(() => { loadPinned(); }, []);

  const handlePin = async (sym, cat, type) => {
    try {
      await pinSymbol(sym, cat, type);
      loadPinned();
      setShowAdd(false);
    } catch (e) { addToast(e.message, 'error'); }
  };

  const handleUnpin = async (sym) => {
    if (!window.confirm(`Remover ${sym} da lista de ativos e dados?`)) return;
    try {
      await unpinSymbol(sym);
      loadPinned();
    } catch (e) { addToast(e.message, 'error'); }
  };

  const loadAll = async () => {
    setLoadingAll(true);
    try {
      const res = await getAllBybitSymbols();
      setAllSymbols(res);
    } catch (e) {}
    setLoadingAll(false);
  };

  const filtered = allSymbols.filter(s => 
    s.name.toLowerCase().includes(search.toLowerCase()) && 
    !pinned.includes(s.name) &&
    (filterType === 'all' || s.asset_type === filterType)
  );

  return (
    <div style={S.container}>
      <div style={S.header}>
        <div>
          <h1 style={S.title}>Gerenciador de Ativos & Dados</h1>
          <p style={{ color: '#718096', fontSize: 13 }}>Gerencie instrumentos (Perpétuos, Inversos, Opções e Spot) e sincronize o cache.</p>
        </div>
        <button style={S.btnAdd} onClick={() => { setShowAdd(true); loadAll(); }}>+ Novo Ativo</button>
      </div>

      <div style={S.info}>
        Gestão unificada de ativos e infraestrutura de dados. Aqui você define quais instrumentos o sistema monitora e garante que haja 
        histórico suficiente (Cache 5m) para o motor de evolução.
      </div>

      <div style={S.grid}>
        {pinned.map(s => (
          <AssetCard key={s} symbol={s} onUnpin={handleUnpin} />
        ))}
      </div>

      {showAdd && (
        <div style={S.modal}>
          <div style={S.modalContent}>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 20 }}>
              <div style={{ fontSize: 18, fontWeight: 700, color: '#e2e8f0' }}>Adicionar Ativo</div>
              <button onClick={() => setShowAdd(false)} style={{ background: 'none', border: 'none', color: '#718096', cursor: 'pointer', fontSize: 20 }}>✕</button>
            </div>
            
            <div style={{ display: 'flex', gap: 4, marginBottom: 16, overflowX: 'auto', paddingBottom: 8 }}>
              {['all', 'crypto', 'commodity', 'index', 'forex', 'option'].map(t => (
                <button 
                  key={t}
                  onClick={() => setFilterType(t)}
                  style={{ padding: '6px 12px', borderRadius: 6, fontSize: 10, fontWeight: 700, border: '1px solid #2d3748', background: filterType === t ? '#7c6af7' : '#0f1117', color: filterType === t ? '#fff' : '#718096', cursor: 'pointer', textTransform: 'uppercase' }}
                >
                  {t}
                </button>
              ))}
            </div>

            <input 
              style={S.searchInput} 
              placeholder="Pesquisar (ex: XAG, BTC, SPX, XAUT)..." 
              value={search}
              onChange={e => setSearch(e.target.value)}
              autoFocus
            />
            {loadingAll ? <div style={{ textAlign: 'center', padding: 20, color: '#7c6af7' }}>Buscando lista na exchange...</div> : (
              <div>
                {filtered.slice(0, 100).map(s => (
                  <div key={s.name} style={S.listItem}>
                    <div>
                      <div style={{ fontWeight: 600 }}>{s.name}</div>
                      <div style={{ fontSize: 10, color: '#718096', textTransform: 'uppercase' }}>{s.asset_type} ({s.category})</div>
                    </div>
                    <button 
                      style={{ background: '#7c6af7', border: 'none', color: '#fff', padding: '6px 14px', borderRadius: 8, fontSize: 11, fontWeight: 700, cursor: 'pointer' }}
                      onClick={() => handlePin(s.name, s.category, s.asset_type)}
                    >
                      Fixar
                    </button>
                  </div>
                ))}
                {filtered.length === 0 && <div style={{ textAlign: 'center', padding: 20, color: '#718096' }}>Nenhum ativo encontrado.</div>}
                {filtered.length > 100 && <div style={{ textAlign: 'center', fontSize: 10, color: '#718096', marginTop: 10 }}>Refine sua busca para ver mais instrumentos...</div>}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
