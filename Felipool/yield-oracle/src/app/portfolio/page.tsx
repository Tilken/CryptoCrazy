"use client";

/**
 * /portfolio — Personal DeFi portfolio dashboard (read-only).
 *
 * Fluxo: no mount, GET /latest (instantâneo, SQLite) + history + alerts +
 * hedge em paralelo → renderiza com badge "dados de X min atrás". Em
 * background dispara POST /snapshot (scan live, 10-30s) e refaz os fetches
 * ao completar. O botão Refresh repete o ciclo com spinner no próprio botão.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Card, CardContent, CardDescription, CardHeader, CardTitle,
} from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  fetchLatest, fetchHistory, fetchAlerts, fetchHedge, forceSnapshot,
  type Position, type PortfolioSummary, type EquityPoint,
  type PortfolioAlert, type HedgeResponse,
} from "@/services/portfolio-api";
import { formatUSD } from "@/utils/format";

const WALLET_LS_KEY = "felipool:personal_wallet";
const WALLET_RE = /^0x[a-fA-F0-9]{40}$/;

type Period = "24h" | "7d" | "30d" | "365d";
const PERIODS: Period[] = ["24h", "7d", "30d", "365d"];

const STATUS_COLOR: Record<Position["status"], string> = {
  healthy: "text-emerald-400 border-emerald-500/30",
  warning: "text-amber-400 border-amber-500/30",
  critical: "text-red-400 border-red-500/30",
  expired: "text-slate-400 border-slate-500/30",
  unknown: "text-slate-500 border-slate-600/30",
};

/** Borda do CARD: neutra por padrão; só warning/critical ganham cor
 *  (o badge de status continua carregando a semântica completa). */
const CARD_BORDER: Record<Position["status"], string> = {
  healthy: "",
  warning: "border-amber-500/40",
  critical: "border-red-500/50",
  expired: "",
  unknown: "",
};

function errMsg(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

function formatAge(iso: string): string {
  const ms = Date.now() - new Date(iso).getTime();
  const min = Math.max(0, Math.round(ms / 60000));
  if (min < 1) return "agora mesmo";
  if (min < 60) return `${min} min atrás`;
  const h = Math.floor(min / 60);
  if (h < 48) return `${h}h atrás`;
  return `${Math.floor(h / 24)}d atrás`;
}

function formatQty(v: number): string {
  if (v === 0) return "0";
  if (Math.abs(v) < 0.01) return v.toFixed(6);
  if (Math.abs(v) < 1) return v.toFixed(4);
  return v.toFixed(2);
}

export default function PortfolioPage() {
  const [walletInput, setWalletInput] = useState("");
  const [wallet, setWallet] = useState("");

  const [positions, setPositions] = useState<Position[]>([]);
  const [summary, setSummary] = useState<PortfolioSummary | null>(null);
  const [snapshotTs, setSnapshotTs] = useState<string | null>(null);
  const [history, setHistory] = useState<EquityPoint[]>([]);
  const [alerts, setAlerts] = useState<PortfolioAlert[]>([]);
  const [hedge, setHedge] = useState<HedgeResponse | null>(null);

  const [period, setPeriod] = useState<Period>("30d");
  const [initialLoading, setInitialLoading] = useState(false);
  const [snapshotting, setSnapshotting] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const periodRef = useRef<Period>(period);
  periodRef.current = period;

  useEffect(() => {
    const saved =
      typeof window !== "undefined" ? localStorage.getItem(WALLET_LS_KEY) : null;
    if (saved) {
      setWallet(saved);
      setWalletInput(saved);
    }
  }, []);

  /** Fetch rápido: latest + history + alerts + hedge em paralelo. */
  const loadAll = useCallback(async (w: string): Promise<void> => {
    const [latestR, histR, alertsR, hedgeR] = await Promise.allSettled([
      fetchLatest(w),
      fetchHistory(w, periodRef.current),
      fetchAlerts(w, 24),
      fetchHedge(w),
    ]);
    if (latestR.status === "fulfilled") {
      setPositions(latestR.value.positions);
      setSummary(latestR.value.summary);
      setSnapshotTs(latestR.value.timestamp);
      setErr(null);
    } else {
      setErr(errMsg(latestR.reason));
    }
    if (histR.status === "fulfilled") setHistory(histR.value.points);
    if (alertsR.status === "fulfilled") setAlerts(alertsR.value.alerts);
    if (hedgeR.status === "fulfilled") setHedge(hedgeR.value);
  }, []);

  /** Scan live em background + reload de tudo ao completar. */
  const runSnapshot = useCallback(
    async (w: string): Promise<void> => {
      setSnapshotting(true);
      try {
        await forceSnapshot(w);
        await loadAll(w);
      } catch (e) {
        setErr(errMsg(e));
      } finally {
        setSnapshotting(false);
      }
    },
    [loadAll],
  );

  // Mount / troca de wallet: latest instantâneo, depois snapshot em background.
  useEffect(() => {
    if (!wallet) return;
    if (!WALLET_RE.test(wallet)) {
      setErr("wallet inválido (0x + 40 hex)");
      return;
    }
    let cancelled = false;
    void (async () => {
      setInitialLoading(true);
      await loadAll(wallet);
      if (cancelled) return;
      setInitialLoading(false);
      await runSnapshot(wallet);
    })();
    return () => {
      cancelled = true;
    };
  }, [wallet, loadAll, runSnapshot]);

  // Period selector: refetch APENAS history.
  const handlePeriod = useCallback(
    async (p: Period): Promise<void> => {
      setPeriod(p);
      if (!wallet || !WALLET_RE.test(wallet)) return;
      setHistoryLoading(true);
      try {
        const h = await fetchHistory(wallet, p);
        setHistory(h.points);
      } catch (e) {
        setErr(errMsg(e));
      } finally {
        setHistoryLoading(false);
      }
    },
    [wallet],
  );

  const saveWallet = (): void => {
    const w = walletInput.trim();
    if (!w) return;
    if (!WALLET_RE.test(w)) {
      setErr("wallet inválido (0x + 40 hex)");
      return;
    }
    localStorage.setItem(WALLET_LS_KEY, w);
    setErr(null);
    setWallet(w);
  };

  const hasData = snapshotTs !== null && positions.length > 0;

  return (
    <div className="container mx-auto max-w-7xl py-10 px-4 space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1.5">
          <h1 className="text-2xl md:text-3xl font-semibold tracking-tight">
            Personal Portfolio
          </h1>
          <p className="text-sm text-muted-foreground max-w-2xl">
            Read-only. 9 posições DeFi monitoradas: Pendle PTs/YTs, Morpho
            vault, sUSDe, HLP, USDY, Gamma LP, Revert Lend.
          </p>
        </div>
        {wallet && (
          <div className="flex items-center gap-3">
            {snapshotTs && (
              <span className="text-[11px] text-muted-foreground border border-border rounded-full px-3 py-1">
                dados de {formatAge(snapshotTs)}
              </span>
            )}
            <Button variant="outline" onClick={() => void runSnapshot(wallet)}
                    disabled={snapshotting}>
              {snapshotting ? (
                <span className="flex items-center gap-2">
                  <Spinner /> Escaneando…
                </span>
              ) : (
                "Refresh"
              )}
            </Button>
          </div>
        )}
      </header>

      <Card>
        <CardHeader>
          <CardTitle>Wallet</CardTitle>
          <CardDescription>
            0x… — apenas leitura on-chain. Não conectamos sua wallet.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex gap-2">
          <Input value={walletInput}
                 onChange={(e) => setWalletInput(e.target.value)}
                 placeholder="0x..." className="font-mono text-xs" />
          <Button onClick={saveWallet}>Salvar + atualizar</Button>
        </CardContent>
      </Card>

      {err && (
        <Card className="border-red-500/40">
          <CardContent>
            <p className="text-red-400 text-sm">ERRO: {err}</p>
          </CardContent>
        </Card>
      )}

      {initialLoading && <PortfolioSkeleton />}

      {!initialLoading && wallet && !hasData && !err && (
        <Card>
          <CardContent className="py-8 text-center text-sm text-muted-foreground">
            {snapshotting ? (
              <span className="flex items-center justify-center gap-2">
                <Spinner /> Nenhum snapshot ainda — rodando o primeiro scan
                (10-30s)…
              </span>
            ) : (
              "Nenhum snapshot ainda para essa wallet."
            )}
          </CardContent>
        </Card>
      )}

      {!initialLoading && summary && (
        <SummaryHeader summary={summary} alerts={alerts} />
      )}

      {!initialLoading && wallet && hasData && (
        <EquityCurve points={history} period={period}
                     onPeriod={(p) => void handlePeriod(p)}
                     loading={historyLoading} />
      )}

      {!initialLoading && positions.length > 0 && (
        <>
          <PositionsGrid positions={positions} />
          {hedge && <HedgePanel hedge={hedge} />}
          <ChainProtocolHeatmap positions={positions} />
        </>
      )}

      {!initialLoading && alerts.length > 0 && <AlertsCard alerts={alerts} />}
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────────
// Loading
// ──────────────────────────────────────────────────────────────────────

function Spinner() {
  return (
    <span className="inline-block w-3.5 h-3.5 border-2 border-current border-t-transparent rounded-full animate-spin" />
  );
}

function PortfolioSkeleton() {
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <Skeleton className="h-5 w-24" />
        </CardHeader>
        <CardContent className="grid grid-cols-2 md:grid-cols-5 gap-4">
          {Array.from({ length: 5 }, (_, i) => (
            <div key={i} className="space-y-2">
              <Skeleton className="h-3 w-20" />
              <Skeleton className="h-7 w-24" />
            </div>
          ))}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <Skeleton className="h-5 w-32" />
        </CardHeader>
        <CardContent>
          <Skeleton className="h-48 w-full" />
        </CardContent>
      </Card>
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
        {Array.from({ length: 6 }, (_, i) => (
          <Card key={i}>
            <CardHeader className="pb-2">
              <Skeleton className="h-4 w-40" />
              <Skeleton className="h-3 w-28" />
            </CardHeader>
            <CardContent className="space-y-2">
              <Skeleton className="h-3 w-full" />
              <Skeleton className="h-3 w-full" />
              <Skeleton className="h-3 w-2/3" />
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────────
// Summary
// ──────────────────────────────────────────────────────────────────────

function SummaryHeader({ summary, alerts }: {
  summary: PortfolioSummary; alerts: PortfolioAlert[];
}) {
  const critical = alerts.filter((a) => a.severity === "critical").length;
  const untracked = summary.untracked_capital_usd ?? 0;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Total</CardTitle>
        <CardDescription>
          {summary.tracked_count !== undefined
            ? `${summary.tracked_count} de ${summary.position_count} posições com leitura`
            : `${summary.position_count} posições`}
          {untracked > 0 && (
            <span className="text-amber-400">
              {" "}· {formatUSD(untracked)} sem leitura (fora dos totais)
            </span>
          )}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-wrap items-end justify-between gap-x-12 gap-y-6">
        <div>
          <p className="text-[11px] uppercase tracking-wider text-muted-foreground mb-1.5">
            Valor atual
          </p>
          <p className="text-5xl font-semibold tracking-tight">
            {formatUSD(summary.current_value_usd)}
          </p>
        </div>
        <div className="grid grid-cols-2 md:grid-cols-3 gap-x-10 gap-y-5">
          <Metric label="Capital investido" value={formatUSD(summary.capital_invested_usd)} />
          <Metric label="P&L" value={formatUSD(summary.total_pnl_usd)}
                  accent={summary.total_pnl_usd >= 0 ? "emerald" : "red"} />
          <Metric label="P&L %" value={`${summary.total_pnl_pct.toFixed(2)}%`}
                  accent={summary.total_pnl_pct >= 0 ? "emerald" : "red"} />
        </div>
      </CardContent>
      <CardContent className="grid grid-cols-2 md:grid-cols-6 gap-5 border-t border-border/70 pt-6">
        <Metric label="APR ponderado" value={`${(summary.net_apr_weighted * 100).toFixed(2)}%`} small />
        <Metric label="Positions" value={`${summary.position_count}`} small />
        <Metric label="Healthy" value={`${summary.healthy_count}`} small accent="emerald" />
        <Metric label="Warning" value={`${summary.warning_count}`} small accent="amber" />
        <Metric label="Critical (24h)" value={`${critical}`} small accent="red" />
        <Metric label="Sem leitura" value={`${summary.unknown_count}`} small />
      </CardContent>
    </Card>
  );
}

function Metric({ label, value, accent, small }: {
  label: string; value: string;
  accent?: boolean | "emerald" | "red" | "amber"; small?: boolean;
}) {
  const colorClass =
    accent === "red" ? "text-red-400" :
    accent === "emerald" ? "text-emerald-400" :
    accent === "amber" ? "text-amber-400" :
    accent ? "text-emerald-400" : "";
  return (
    <div className="space-y-1">
      <p className="text-[11px] uppercase tracking-wider text-muted-foreground">{label}</p>
      <p className={`${small ? "text-base" : "text-xl"} font-semibold tracking-tight ${colorClass}`}>{value}</p>
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────────
// Equity curve
// ──────────────────────────────────────────────────────────────────────

function EquityCurve({ points, period, onPeriod, loading }: {
  points: EquityPoint[]; period: Period;
  onPeriod: (p: Period) => void; loading: boolean;
}) {
  const values = points.map((p) => p.total_current_value_usd);
  const rawMin = values.length > 0 ? Math.min(...values) : 0;
  const rawMax = values.length > 0 ? Math.max(...values) : 0;
  // Baseline = min real com ~2% de padding (não zero).
  const pad = Math.max((rawMax - rawMin) * 0.02, rawMax * 0.002, 0.01);
  const lo = rawMin - pad;
  const hi = rawMax + pad;
  const range = hi - lo || 1;

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between">
        <div>
          <CardTitle className="flex items-center gap-2">
            Equity curve {loading && <Spinner />}
          </CardTitle>
          <CardDescription>{points.length} pontos, agregação horária</CardDescription>
        </div>
        <div className="flex gap-1">
          {PERIODS.map((p) => (
            <button key={p}
                    className={`px-2.5 py-1 text-xs rounded-md transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40 ${
                      p === period
                        ? "bg-emerald-500 text-emerald-950 font-medium"
                        : "bg-muted/60 text-muted-foreground hover:bg-muted hover:text-foreground"
                    }`}
                    onClick={() => onPeriod(p)}>{p}</button>
          ))}
        </div>
      </CardHeader>
      <CardContent>
        {points.length === 0 ? (
          <p className="text-sm text-muted-foreground py-10 text-center">
            Sem histórico ainda para esse período — snapshots vão aparecendo aqui.
          </p>
        ) : points.length === 1 ? (
          <div className="py-10 text-center">
            <p className="text-2xl font-semibold tracking-tight">
              {formatUSD(points[0].total_current_value_usd)}
            </p>
            <p className="text-xs text-muted-foreground mt-1">
              1 snapshot em {new Date(points[0].timestamp).toLocaleString()} — a
              curva aparece com 2+ pontos.
            </p>
          </div>
        ) : (
          <>
            <svg viewBox="0 0 800 200" className="w-full h-48" preserveAspectRatio="none">
              <polyline
                fill="none" stroke="rgb(16, 185, 129)" strokeWidth="2"
                vectorEffect="non-scaling-stroke"
                points={(() => {
                  // X proporcional ao TEMPO real — horas sem snapshot são
                  // buracos que espaçamento por índice comprimiria em pixels.
                  const t0 = new Date(points[0].timestamp).getTime();
                  const tN = new Date(points[points.length - 1].timestamp).getTime();
                  const span = tN - t0 || 1;
                  return points.map((p, i) => {
                    const t = new Date(p.timestamp).getTime();
                    const x = Number.isFinite(t) ? ((t - t0) / span) * 800 : (i / (points.length - 1)) * 800;
                    const y = 200 - ((p.total_current_value_usd - lo) / range) * 200;
                    return `${x},${y}`;
                  }).join(" ");
                })()}
              />
            </svg>
            <div className="flex justify-between text-xs text-muted-foreground mt-2">
              <span>{new Date(points[0].timestamp).toLocaleDateString()}</span>
              <span>
                min {formatUSD(rawMin)} · max {formatUSD(rawMax)}
              </span>
              <span>{new Date(points[points.length - 1].timestamp).toLocaleDateString()}</span>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}

// ──────────────────────────────────────────────────────────────────────
// Positions
// ──────────────────────────────────────────────────────────────────────

function PositionsGrid({ positions }: { positions: Position[] }) {
  const sorted = useMemo(
    () => [...positions].sort((a, b) => b.current_value_usd - a.current_value_usd),
    [positions],
  );
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
      {sorted.map((p) => <PositionCard key={p.position_id} pos={p} />)}
    </div>
  );
}

function PositionCard({ pos }: { pos: Position }) {
  const raw = pos.raw_data;
  const isUnknown = pos.status === "unknown";
  const pnlPositive = pos.unrealized_pnl_usd >= 0;
  const aprIsFallback = raw.apy_source === "fallback";
  // Composição Gamma (cbBTC + USDC) quando o detector expõe as quantidades.
  const composition =
    typeof raw.user_amt0 === "number" && typeof raw.user_amt1 === "number"
      ? { amt0: raw.user_amt0, amt1: raw.user_amt1 }
      : null;
  const [token0Sym, token1Sym] = pos.asset_symbol.includes("/")
    ? pos.asset_symbol.split("/")
    : ["token0", "token1"];

  return (
    <Card className={CARD_BORDER[pos.status] || ""}>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm">{pos.label}</CardTitle>
        <CardDescription className="text-xs">
          {pos.protocol} · {pos.chain} · {pos.asset_symbol}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-2.5 text-xs">
        <div className="flex justify-between">
          <span className="text-muted-foreground">Capital → Atual</span>
          <span className="font-mono">
            {formatUSD(pos.principal_usd)} →{" "}
            {isUnknown ? "—" : formatUSD(pos.current_value_usd)}
          </span>
        </div>

        {isUnknown ? (
          <div className="flex justify-between items-start gap-2">
            <span className="text-muted-foreground">P&amp;L</span>
            <span className="text-right">
              <span className="text-amber-400 font-semibold">⚠ sem leitura</span>
              {typeof raw.reason === "string" && raw.reason && (
                <span className="block text-[10px] text-muted-foreground">
                  {raw.reason}
                </span>
              )}
            </span>
          </div>
        ) : (
          <div className="flex justify-between">
            <span className="text-muted-foreground">P&amp;L</span>
            <span className={`font-mono font-semibold ${pnlPositive ? "text-emerald-400" : "text-red-400"}`}>
              {formatUSD(pos.unrealized_pnl_usd)} ({pos.unrealized_pnl_pct.toFixed(2)}%)
            </span>
          </div>
        )}

        <div className="flex justify-between items-center">
          <span className="text-muted-foreground">APR</span>
          <span className="font-mono" title={aprIsFallback ? "Valor estimado (fallback) — sem leitura live de APY" : undefined}>
            {aprIsFallback && "~"}
            {(pos.apy_current * 100).toFixed(2)}%
            {aprIsFallback && (
              <span className="text-[10px] text-muted-foreground ml-1">estimado</span>
            )}
          </span>
        </div>

        {composition && (
          <div className="flex justify-between items-center">
            <span className="text-muted-foreground">Composição</span>
            <span className="font-mono">
              {formatQty(composition.amt0)} {token0Sym} +{" "}
              {formatQty(composition.amt1)} {token1Sym}
            </span>
          </div>
        )}

        <div className="flex justify-between items-center pt-3 border-t border-border/70">
          <span className="flex items-center gap-1.5">
            <span className={`text-[11px] px-2 py-0.5 rounded-full border ${STATUS_COLOR[pos.status]}`}>
              {isUnknown ? "sem leitura" : pos.status}
            </span>
            {typeof raw.in_range === "boolean" && (
              <span className={`text-[10px] px-2 py-0.5 rounded-full border ${
                raw.in_range
                  ? "text-emerald-400 border-emerald-500/30"
                  : "text-red-400 border-red-500/30"
              }`}>
                {raw.in_range ? "in range" : "out of range"}
              </span>
            )}
          </span>
          <span className="text-[10px] text-muted-foreground">
            {new Date(pos.last_updated).toLocaleTimeString()}
          </span>
        </div>
      </CardContent>
    </Card>
  );
}

// ──────────────────────────────────────────────────────────────────────
// Hedge & IL
// ──────────────────────────────────────────────────────────────────────

function HedgePanel({ hedge }: { hedge: HedgeResponse }) {
  if (!hedge.available) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Hedge &amp; IL — {hedge.label}</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-xs text-muted-foreground">
            {hedge.note ?? "Sem dados de range para essa posição ainda."}
          </p>
        </CardContent>
      </Card>
    );
  }

  const lower = hedge.base_lower_price ?? null;
  const upper = hedge.base_upper_price ?? null;
  const current = hedge.current_price_usd ?? null;
  const inRange = hedge.in_range ?? null;
  const h = hedge.hedge ?? null;
  const il = hedge.il_projection ?? [];
  const [token0Sym, token1Sym] = hedge.label.includes("cbBTC")
    ? ["cbBTC", "USDC"]
    : ["token0", "token1"];

  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between">
        <div>
          <CardTitle>Hedge &amp; IL</CardTitle>
          <CardDescription>{hedge.label}</CardDescription>
        </div>
        {inRange !== null && (
          <span className={`text-[11px] px-2 py-0.5 rounded-full border ${
            inRange
              ? "text-emerald-400 border-emerald-500/30"
              : "text-red-400 border-red-500/30"
          }`}>
            {inRange ? "in range" : "out of range"}
          </span>
        )}
      </CardHeader>
      <CardContent className="space-y-6">
        {lower !== null && upper !== null && current !== null && (
          <RangeBar lower={lower} upper={upper} current={current} />
        )}

        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-xs">
          <Metric label="Valor da LP" small
                  value={hedge.lp_value_usd !== null && hedge.lp_value_usd !== undefined
                    ? formatUSD(hedge.lp_value_usd) : "—"} />
          <Metric label="Composição" small
                  value={hedge.token0_qty !== null && hedge.token0_qty !== undefined &&
                         hedge.token1_qty !== null && hedge.token1_qty !== undefined
                    ? `${formatQty(hedge.token0_qty)} ${token0Sym} + ${formatQty(hedge.token1_qty)} ${token1Sym}`
                    : "—"} />
          <Metric label={`Delta (${token0Sym})`} small
                  value={h ? `${formatQty(h.delta_qty_token0)} (${formatUSD(h.delta_notional_usd)})` : "—"} />
          <Metric label="Hedge ratio" small accent="amber"
                  value={h ? `${h.hedge_ratio_pct.toFixed(1)}%` : "—"} />
        </div>

        {h && (
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3.5 text-xs">
            <span className="text-muted-foreground">Short perp sugerido p/ delta-neutro: </span>
            <span className="font-mono font-semibold text-amber-300">
              {formatQty(h.suggested_short_qty)} {token0Sym}
            </span>
            <span className="text-muted-foreground">
              {" "}(≈ {formatUSD(h.delta_notional_usd)} notional)
            </span>
          </div>
        )}

        {il.length > 0 && (
          <div className="overflow-x-auto">
            <p className="text-xs text-muted-foreground mb-2">
              Projeção de impermanent loss (move de preço do {token0Sym}):
            </p>
            <table className="text-xs w-full">
              <thead>
                <tr className="text-muted-foreground border-b border-border/70">
                  <th className="px-2 py-1 text-left font-medium">Move</th>
                  <th className="px-2 py-1 text-right font-medium">Preço</th>
                  <th className="px-2 py-1 text-right font-medium">Valor LP</th>
                  <th className="px-2 py-1 text-right font-medium">Valor hold</th>
                  <th className="px-2 py-1 text-right font-medium">IL %</th>
                </tr>
              </thead>
              <tbody className="font-mono">
                {il.map((row) => (
                  <tr key={row.price_move_pct}
                      className={`border-b border-border/50 transition-colors duration-150 hover:bg-muted/20 ${row.price_move_pct === 0 ? "bg-muted/30" : ""}`}>
                    <td className="px-2 py-1">
                      {row.price_move_pct > 0 ? "+" : ""}{row.price_move_pct}%
                    </td>
                    <td className="px-2 py-1 text-right">{formatUSD(row.price_usd)}</td>
                    <td className="px-2 py-1 text-right">{formatUSD(row.lp_value_usd)}</td>
                    <td className="px-2 py-1 text-right">{formatUSD(row.hold_value_usd)}</td>
                    {/* il_pct em pontos percentuais: vermelho a partir de -2% */}
                    <td className={`px-2 py-1 text-right ${row.il_pct < -2 ? "text-red-400" : "text-emerald-400"}`}>
                      {row.il_pct.toFixed(2)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function RangeBar({ lower, upper, current }: {
  lower: number; upper: number; current: number;
}) {
  const span = upper - lower || 1;
  const pct = Math.min(100, Math.max(0, ((current - lower) / span) * 100));
  const inRange = current >= lower && current <= upper;
  return (
    <div>
      <div className="relative h-2 rounded-full bg-muted">
        <div className="absolute inset-y-0 left-0 right-0 rounded-full bg-emerald-500/20" />
        <div
          className={`absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3 h-3 rounded-full border-2 border-background ${
            inRange ? "bg-emerald-400" : "bg-red-400"
          }`}
          style={{ left: `${pct}%` }}
          title={`Preço atual: ${formatUSD(current)}`}
        />
      </div>
      <div className="flex justify-between text-[11px] text-muted-foreground mt-1.5 font-mono">
        <span>{formatUSD(lower)}</span>
        <span className={inRange ? "text-emerald-400" : "text-red-400"}>
          {formatUSD(current)}
        </span>
        <span>{formatUSD(upper)}</span>
      </div>
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────────
// Heatmap + Alerts
// ──────────────────────────────────────────────────────────────────────

function ChainProtocolHeatmap({ positions }: { positions: Position[] }) {
  const chains = useMemo(
    () => Array.from(new Set(positions.map((p) => p.chain))), [positions]);
  const protocols = useMemo(
    () => Array.from(new Set(positions.map((p) => p.protocol))), [positions]);
  const total = positions.reduce((acc, p) => acc + p.current_value_usd, 0);
  const cellValue = (chain: string, proto: string): number =>
    positions
      .filter((p) => p.chain === chain && p.protocol === proto)
      .reduce((acc, p) => acc + p.current_value_usd, 0);
  const maxCell = Math.max(
    ...chains.flatMap((c) => protocols.map((p) => cellValue(c, p))), 1);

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
                    <td key={p} className="px-3 py-1 text-center border border-border/70"
                        style={{ backgroundColor: v > 0 ? `rgba(16,185,129,${opacity})` : "transparent" }}>
                      {v > 0 ? formatUSD(v) : "—"}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
        <p className="text-xs text-muted-foreground mt-3">Total: {formatUSD(total)}</p>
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
          {alerts.map((a) => (
            <li key={`${a.triggered_at}-${a.kind}-${a.position_id}`}
                className={`p-3 rounded-lg border ${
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
