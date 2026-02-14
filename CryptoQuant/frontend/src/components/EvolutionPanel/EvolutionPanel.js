import React, { useState, useEffect } from 'react';
import { startEvolution, evolutionStatus } from '../../services/api';

export default function EvolutionPanel() {
  const [symbol, setSymbol] = useState('BTCUSDT');
  const [interval, setInterval] = useState('1h');
  const [days, setDays] = useState(180);
  const [populationSize, setPopulationSize] = useState(100);
  const [nGenerations, setNGenerations] = useState(30);
  const [loading, setLoading] = useState(false);
  const [jobId, setJobId] = useState(null);
  const [status, setStatus] = useState('');
  const [result, setResult] = useState(null);

  useEffect(() => {
    if (!jobId) return;
    const t = setInterval(async () => {
      try {
        const res = await evolutionStatus(jobId);
        setStatus(res.data?.status || '');
        if (res.data?.result) setResult(res.data.result);
        if (res.data?.status === 'completed' || res.data?.status === 'failed') clearInterval(t);
      } catch (_) {}
    }, 2000);
    return () => clearInterval(t);
  }, [jobId]);

  const handleStart = async () => {
    setLoading(true);
    setResult(null);
    setStatus('');
    try {
      const res = await startEvolution({
        symbol,
        interval,
        days,
        population_size: populationSize,
        n_generations: nGenerations,
        train_split: 0.7,
      });
      setJobId(res.data?.job_id || null);
      setStatus('pending');
    } catch (e) {
      setStatus('error: ' + (e.response?.data?.detail || e.message));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="card">
      <h2>Evolution Panel</h2>
      <p className="text-slate-400 text-sm mb-4">
        Iniciar evolução genética em background. Acompanhe o status abaixo.
      </p>
      <div className="label-row">
        <label>Symbol</label>
        <input value={symbol} onChange={(e) => setSymbol(e.target.value)} />
      </div>
      <div className="label-row">
        <label>Interval</label>
        <select value={interval} onChange={(e) => setInterval(e.target.value)}>
          <option value="1h">1h</option>
          <option value="4h">4h</option>
          <option value="1d">1d</option>
        </select>
        <label>Days</label>
        <input type="number" value={days} onChange={(e) => setDays(Number(e.target.value))} />
      </div>
      <div className="label-row">
        <label>Population</label>
        <input type="number" value={populationSize} onChange={(e) => setPopulationSize(Number(e.target.value))} />
        <label>Generations</label>
        <input type="number" value={nGenerations} onChange={(e) => setNGenerations(Number(e.target.value))} />
      </div>
      <button onClick={handleStart} disabled={loading}>
        {loading ? 'Iniciando...' : 'Iniciar evolução'}
      </button>
      {jobId && (
        <div className="mt-4 p-3 bg-slate-800 rounded">
          <p>Job ID: <strong>{jobId}</strong></p>
          <p>Status: <strong>{status}</strong></p>
          {result && (
            <pre className="text-sm mt-2 text-green-300">
              {JSON.stringify(result, null, 2)}
            </pre>
          )}
        </div>
      )}
    </div>
  );
}
