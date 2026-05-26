"use client";

/**
 * /portfolio — Personal portfolio tracker (Felipe pivot 2026-05-25).
 *
 * Read-only. Wallet address salvo em localStorage. Lê /api/portfolio/* e
 * renderiza cards por posição + sidebar agregado + equity curve + heatmap
 * chain × protocol.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  fetchPositions, fetchSummary, fetchHistory, fetchAlerts, forceSnapshot,
  type Position, type PortfolioSummary, type EquityPoint, type PortfolioAlert,
} from "@/services/portfolio-api";

const WALLET_LS_KEY = "felipool:personal_wallet";

type Period = "24h" | "7d" | "30d" | "365d";
const STATUS_COLOR: Record<Position["status"], string> = {
  healthy: "text-emerald-400 border-emerald-500/30",
  warning: "text-amber-400 border-amber-500/30",
  critical: "text-red-400 border-red-500/30",
  expired: "text-slate-400 border-slate-500/30",
  unknown: "text-slate-500 border-slate-600/30",
};

export default function PortfolioPage() {
  const [walletInput, setWalletInput] = useState("");
  const [wallet, setWallet] = useState("");
  const [positions, setPositions] = useState<Position[]>([]);
  const [summary, setSummary] = useState<PortfolioSummary | null>(null);
  const [history, setHistory] = useState<EquityPoint[]>([]);
  const [alerts, setAlerts] = useState<PortfolioAlert[]>([]);
  const [period, setPeriod] = useState<Period>("30d");
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    const saved = typeof window !== "undefined" ? localStorage.getItem(WALLET_LS_KEY) : null;
    if (saved) {
      setWallet(saved);
      setWalletInput(saved);
    }
  }, []);

  const refresh = useCallback(async (w: string) => {
    if (!w || !/^0x[a-fA-F0-9]{40}$/.test(w)) {
      setErr("wallet inválido (0x + 40 hex)");
      return;
    }
    setLoading(true);
    setErr(null);
    try {
      const [p, s, h, a] = await Promise.all([
        fetchPositions(w),
        fetchSummary(w),
        fetchHistory(w, period),
        fetchAlerts(w, 24),
      ]);
      setPositions(p.positions);
      setSummary(s);
      setHistory(h.points);
      setAlerts(a.alerts);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [period]);

  useEffect(() => {
    if (wallet) refresh(wallet);
  }, [wallet, refresh]);

  const saveWallet = () => {
    const w = walletInput.trim();
    if (!w) return;
    localStorage.setItem(WALLET_LS_KEY, w);
    setWallet(w);
  };

  const handleSnapshot = async () => {
    if (!wallet) return;
    setLoading(true);
    try {
      await forceSnapshot(wallet);
      await refresh(wallet);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="container mx-auto max-w-7xl py-8 px-4 space-y-6">
      <header>
        <h1 className="text-3xl font-bold tracking-tight">Personal Portfolio</h1>
        <p className="text-muted-foreground">
          Read-only. Wallet salvo em localStorage. 9 posições monitoradas:
          Pendle PTs/YTs, Morpho vault, sUSDe, HLP, USDY, Gamma LP, Revert Lend.
        </p>
      </header>

      <Card>
        <CardHeader>
          <CardTitle>Wallet</CardTitle>
          <CardDescription>0x... — apenas leitura. Não conectamos sua wallet.</CardDescription>
        </CardHeader>
        <CardContent className="flex gap-2">
          <Input value={walletInput} onChange={(e) => setWalletInput(e.target.value)}
                 placeholder="0x..." className="font-mono text-xs" />
          <Button onClick={saveWallet}>Salvar + atualizar</Button>
          {wallet && (
            <Button variant="outline" onClick={handleSnapshot} disabled={loading}>
              {loading ? "Snapshot…" : "Force snapshot"}
            </Button>
          )}
        </CardContent>
      </Card>

      {err && (
        <Card>
          <CardContent><p className="text-red-500 text-sm">ERRO: {err}</p></CardContent>
        </Card>
      )}

      {summary && <SummaryHeader summary={summary} alerts={alerts} />}

      {history.length > 0 && (
        <EquityCurve points={history} period={period} onPeriod={setPeriod} />
      )}

      {positions.length > 0 && (
        <>
          <PositionsGrid positions={positions} />
          <ChainProtocolHeatmap positions={positions} />
        </>
      )}

      {alerts.length > 0 && <AlertsCard alerts={alerts} />}
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────────
// Components
// ──────────────────────────────────────────────────────────────────────

function SummaryHeader({ summary, alerts }: { summary: PortfolioSummary; alerts: PortfolioAlert[] }) {
  const critical = alerts.filter((a) => a.severity === "critical").length;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Total</CardTitle>
        <CardDescription>Atualizado {new Date(summary.timestamp).toLocaleString()}</CardDescription>
      </CardHeader>
      <CardContent className="grid grid-cols-2 md:grid-cols-5 gap-4">
        <Metric label="Capital investido" value={`$${summary.capital_invested_usd.toFixed(2)}`} />
        <Metric label="Valor atual" value={`$${summary.current_value_usd.toFixed(2)}`} accent />
        <Metric label="P&L" value={`$${summary.total_pnl_usd.toFixed(2)}`}
                accent={summary.total_pnl_usd >= 0 ? "emerald" : "red"} />
        <Metric label="P&L %" value={`${summary.total_pnl_pct.toFixed(2)}%`}
                accent={summary.total_pnl_pct >= 0 ? "emerald" : "red"} />
        <Metric label="APR ponderado" value={`${(summary.net_apr_weighted * 100).toFixed(2)}%`} />
      </CardContent>
      <CardContent className="grid grid-cols-2 md:grid-cols-5 gap-4 border-t border-muted pt-4">
        <Metric label="Positions" value={`${summary.position_count}`} small />
        <Metric label="Healthy" value={`${summary.healthy_count}`} small accent="emerald" />
        <Metric label="Warning" value={`${summary.warning_count}`} small accent="amber" />
        <Metric label="Critical (24h)" value={`${critical}`} small accent="red" />
        <Metric label="Unknown" value={`${summary.unknown_count}`} small />
      </CardContent>
    </Card>
  );
}

function Metric({ label, value, accent, small }: {
  label: string; value: string; accent?: boolean | "emerald" | "red" | "amber"; small?: boolean;
}) {
  const colorClass =
    accent === "red" ? "text-red-400" :
    accent === "emerald" ? "text-emerald-400" :
    accent === "amber" ? "text-amber-400" :
    accent ? "text-emerald-400" : "";
  return (
    <div>
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className={`${small ? "text-lg" : "text-2xl"} font-bold ${colorClass}`}>{value}</p>
    </div>
  );
}

function EquityCurve({ points, period, onPeriod }: {
  points: EquityPoint[]; period: Period; onPeriod: (p: Period) => void;
}) {
  const periods: Period[] = ["24h", "7d", "30d", "365d"];
  const values = points.map((p) => p.total_current_value_usd);
  const min = Math.min(...values, 0);
  const max = Math.max(...values, 1);
  const range = max - min || 1;

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between">
        <div>
          <CardTitle>Equity curve</CardTitle>
          <CardDescription>{points.length} pontos, agregação horária</CardDescription>
        </div>
        <div className="flex gap-1">
          {periods.map((p) => (
            <button key={p}
                    className={`px-2 py-1 text-xs rounded ${p === period ? "bg-emerald-500 text-black" : "bg-muted"}`}
                    onClick={() => onPeriod(p)}>{p}</button>
          ))}
        </div>
      </CardHeader>
      <CardContent>
        <svg viewBox="0 0 800 200" className="w-full h-48">
          {points.length > 1 && (
            <polyline
              fill="none" stroke="rgb(16, 185, 129)" strokeWidth="2"
              points={points.map((p, i) => {
                const x = (i / (points.length - 1)) * 800;
                const y = 200 - ((p.total_current_value_usd - min) / range) * 200;
                return `${x},${y}`;
              }).join(" ")}
            />
          )}
        </svg>
        <div className="flex justify-between text-xs text-muted-foreground mt-2">
          <span>{points[0] && new Date(points[0].timestamp).toLocaleDateString()}</span>
          <span>min ${min.toFixed(2)} · max ${max.toFixed(2)}</span>
          <span>{points[points.length - 1] && new Date(points[points.length - 1].timestamp).toLocaleDateString()}</span>
        </div>
      </CardContent>
    </Card>
  );
}

function PositionsGrid({ positions }: { positions: Position[] }) {
  const sorted = useMemo(() => [...positions].sort((a, b) => b.current_value_usd - a.current_value_usd), [positions]);
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
      {sorted.map((p) => <PositionCard key={p.position_id} pos={p} />)}
    </div>
  );
}

function PositionCard({ pos }: { pos: Position }) {
  const pnlPositive = pos.unrealized_pnl_usd >= 0;
  return (
    <Card className={`border ${STATUS_COLOR[pos.status] || ""}`}>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm">{pos.label}</CardTitle>
        <CardDescription className="text-xs">
          {pos.protocol} · {pos.chain} · {pos.asset_symbol}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-2 text-xs">
        <div className="flex justify-between">
          <span className="text-muted-foreground">Capital → Atual</span>
          <span className="font-mono">
            ${pos.principal_usd.toFixed(2)} → ${pos.current_value_usd.toFixed(2)}
          </span>
        </div>
        <div className="flex justify-between">
          <span className="text-muted-foreground">P&amp;L</span>
          <span className={`font-mono font-semibold ${pnlPositive ? "text-emerald-400" : "text-red-400"}`}>
            ${pos.unrealized_pnl_usd.toFixed(2)} ({pos.unrealized_pnl_pct.toFixed(2)}%)
          </span>
        </div>
        <div className="flex justify-between">
          <span className="text-muted-foreground">APR</span>
          <span className="font-mono">{(pos.apy_current * 100).toFixed(2)}%</span>
        </div>
        <div className="flex justify-between items-center pt-2 border-t border-muted/30">
          <span className={`text-xs px-2 py-0.5 rounded border ${STATUS_COLOR[pos.status]}`}>
            {pos.status}
          </span>
          <span className="text-[10px] text-muted-foreground">
            {new Date(pos.last_updated).toLocaleTimeString()}
          </span>
        </div>
      </CardContent>
    </Card>
  );
}

function ChainProtocolHeatmap({ positions }: { positions: Position[] }) {
  const chains = useMemo(() => Array.from(new Set(positions.map((p) => p.chain))), [positions]);
  const protocols = useMemo(() => Array.from(new Set(positions.map((p) => p.protocol))), [positions]);
  const total = positions.reduce((acc, p) => acc + p.current_value_usd, 0);
  const cellValue = (chain: string, proto: string) =>
    positions.filter((p) => p.chain === chain && p.protocol === proto).reduce((acc, p) => acc + p.current_value_usd, 0);
  const maxCell = Math.max(...chains.flatMap((c) => protocols.map((p) => cellValue(c, p))), 1);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Concentração chain × protocol</CardTitle>
        <CardDescription>Valor atual em USD; intensidade = fração do total</CardDescription>
      </CardHeader>
      <CardContent className="overflow-x-auto">
        <table className="text-xs">
          <thead>
            <tr>
              <th className="px-2 py-1"></th>
              {protocols.map((p) => <th key={p} className="px-3 py-1 text-left">{p}</th>)}
            </tr>
          </thead>
          <tbody>
            {chains.map((c) => (
              <tr key={c}>
                <td className="pr-3 py-1 font-medium">{c}</td>
                {protocols.map((p) => {
                  const v = cellValue(c, p);
                  const opacity = v > 0 ? 0.25 + 0.7 * (v / maxCell) : 0;
                  return (
                    <td key={p} className="px-3 py-1 text-center border border-muted/30"
                        style={{ backgroundColor: v > 0 ? `rgba(16,185,129,${opacity})` : "transparent" }}>
                      {v > 0 ? `$${v.toFixed(0)}` : "—"}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
        <p className="text-xs text-muted-foreground mt-3">Total: ${total.toFixed(2)}</p>
      </CardContent>
    </Card>
  );
}

function AlertsCard({ alerts }: { alerts: PortfolioAlert[] }) {
  return (
    <Card>
      <CardHeader><CardTitle>Alertas (últimas 24h)</CardTitle></CardHeader>
      <CardContent>
        <ul className="text-xs space-y-2">
          {alerts.map((a, i) => (
            <li key={i} className={`p-2 rounded border ${
              a.severity === "critical"
                ? "border-red-500/40 bg-red-500/10 text-red-200"
                : "border-amber-500/40 bg-amber-500/10 text-amber-200"
            }`}>
              <div className="flex justify-between">
                <strong>{a.kind}</strong>
                <span className="text-[10px] opacity-70">
                  {new Date(a.triggered_at).toLocaleString()}
                </span>
              </div>
              <p>{a.message}</p>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
