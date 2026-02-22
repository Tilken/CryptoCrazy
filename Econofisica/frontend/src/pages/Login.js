import React, { useState } from 'react';
import { login } from '../services/api';

const S = {
  container: {
    height: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center',
    background: '#0f1117', color: '#e2e8f0', fontFamily: 'Inter, system-ui, sans-serif'
  },
  card: {
    width: 400, padding: 40, background: '#13161f', borderRadius: 16,
    border: '1px solid #1e2433', textAlign: 'center', boxShadow: '0 10px 25px rgba(0,0,0,0.3)'
  },
  logo: { fontSize: 32, fontWeight: 800, color: '#a78bfa', marginBottom: 8 },
  subtitle: { fontSize: 14, color: '#718096', marginBottom: 32 },
  input: {
    width: '100%', padding: '12px 16px', background: '#0f1117', border: '1px solid #2d3748',
    borderRadius: 8, color: '#fff', fontSize: 14, marginBottom: 20, outline: 'none'
  },
  button: {
    width: '100%', padding: '12px', background: '#7c3aed', color: '#fff', border: 'none',
    borderRadius: 8, fontSize: 14, fontWeight: 600, cursor: 'pointer', transition: 'background 0.2s'
  },
  error: { color: '#f56565', fontSize: 12, marginTop: 16 }
};

export default function Login({ onLogin }) {
  const [secret, setSecret] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!secret) return;
    
    setLoading(true);
    setError('');
    
    try {
      await login(secret);
      onLogin();
    } catch (err) {
      setError('Chave mestra inválida ou erro de conexão.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={S.container}>
      <form style={S.card} onSubmit={handleSubmit}>
        <div style={S.logo}>Econofísica</div>
        <div style={S.subtitle}>Trading System - Master Access</div>
        
        <input
          type="password"
          placeholder="Chave Mestra (SECRET_KEY)"
          value={secret}
          onChange={(e) => setSecret(e.target.value)}
          style={S.input}
          autoFocus
        />
        
        <button 
          type="submit" 
          disabled={loading}
          style={{...S.button, background: loading ? '#4c1d95' : '#7c3aed'}}
        >
          {loading ? 'Autenticando...' : 'Entrar'}
        </button>
        
        {error && <div style={S.error}>{error}</div>}
      </form>
    </div>
  );
}
