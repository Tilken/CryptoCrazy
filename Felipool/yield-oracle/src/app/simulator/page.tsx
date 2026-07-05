"use client";

/**
 * /simulator — simulador interativo de LP concentrada + hedge.
 *
 * Ferramenta de INFORMAÇÃO: não recomenda, não toca capital. O usuário
 * ajusta as variáveis e vê os números crus — negativos em vermelho, sem
 * maquiagem. Disclaimer do backend sempre visível no rodapé.
 *
 * Fluxo: no mount, GET /api/simulate/meta → popula controles com defaults.
 * Qualquer mudança de input re-roda POST /api/simulate com debounce de
 * ~400ms; respostas obsoletas são canceladas via AbortController.
 */
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  Card, CardContent, CardDescription, CardHeader, CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Slider } from "@/components/ui/slider";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import {
  fetchSimulatorMeta, runSimulation, fetchRangeStats, isAbortError,
  type SimulatorMeta, type SimulationRequest, type SimulationCosts,
  type SimulationResponse, type SimulationResultCore, type ScenarioPoint,
  type EquityCurvePoint, type WindowComparison, type Breakeven,
  type StrategyComparison, type PairMeta, type WindowMeta,
  type RangeStatsRequest, type RangeStatsResponse, type RangeStatsSelected,
  type TradeoffPoint, type RegimeStat, type Percentiles,
} from "@/services/simulator-api";
import { formatUSD } from "@/utils/format";

// ──────────────────────────────────────────────────────────────────────
// Helpers
// ──────────────────────────────────────────────────────────────────────

const GREEN = "rgb(16, 185, 129)"; // emerald-500 — único acento
const RED = "rgb(248, 113, 113)"; // red-400 — só negativo
const BLUE = "rgb(125, 165, 208)"; // steel blue discreto (série secundária)
const GRAY = "rgb(148, 163, 184)"; // slate-400 — neutro
const AMBER = "rgba(251, 191, 36, 0.7)"; // amber-400 — só avisos/marcadores

function errMsg(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

/** Verde >0, vermelho <0, neutro em 0 — sem maquiagem. */
function signColor(v: number): string {
  if (v > 0) return "text-emerald-400";
  if (v < 0) return "text-red-400";
  return "text-foreground";
}

function fmtSignedUSD(v: number): string {
  return v >= 0 ? `+${formatUSD(v)}` : formatUSD(v);
}

function fmtSignedPct(v: number, digits = 2): string {
  return `${v >= 0 ? "+" : ""}${v.toFixed(digits)}%`;
}

/** Símbolo do ativo volátil do par (ex.: "cbBTC/USDC" → "cbBTC"). */
function assetOf(pair: string): string {
  return pair.includes("/") ? pair.split("/")[0] : pair;
}

function Spinner() {
  return (
    <span className="inline-block w-3.5 h-3.5 border-2 border-current border-t-transparent rounded-full animate-spin" />
  );
}

/** Resultado de uma simulação junto ao request que a produziu. */
interface SimState {
  req: SimulationRequest;
  resp: SimulationResponse;
}

// ──────────────────────────────────────────────────────────────────────
// Página
// ──────────────────────────────────────────────────────────────────────

export default function SimulatorPage() {
  const [meta, setMeta] = useState<SimulatorMeta | null>(null);
  const [metaError, setMetaError] = useState<string | null>(null);
  const [retryKey, setRetryKey] = useState(0);

  const [req, setReq] = useState<SimulationRequest | null>(null);
  const [sim, setSim] = useState<SimState | null>(null);
  const [simError, setSimError] = useState<string | null>(null);
  const [simulating, setSimulating] = useState(false);

  // Meta: uma vez no mount (ou retry).
  useEffect(() => {
    let cancelled = false;
    fetchSimulatorMeta()
      .then((m) => {
        if (cancelled) return;
        setMeta(m);
        setReq(m.defaults);
      })
      .catch((e) => {
        if (!cancelled) setMetaError(errMsg(e));
      });
    return () => {
      cancelled = true;
    };
  }, [retryKey]);

  // Simulação automática com debounce ~400ms + cancelamento de obsoletas.
  useEffect(() => {
    if (!req) return;
    const ctrl = new AbortController();
    const timer = setTimeout(() => {
      setSimulating(true);
      runSimulation(req, ctrl.signal)
        .then((resp) => {
          setSim({ req, resp });
          setSimError(null);
        })
        .catch((e) => {
          if (!isAbortError(e)) setSimError(errMsg(e));
        })
        .finally(() => {
          if (!ctrl.signal.aborted) setSimulating(false);
        });
    }, 400);
    return () => {
      clearTimeout(timer);
      ctrl.abort();
    };
  }, [req]);

  const pairMeta: PairMeta | null = useMemo(() => {
    if (!meta || !req) return null;
    return meta.pairs.find((p) => p.key === req.pair) ?? null;
  }, [meta, req]);

  const update = (patch: Partial<SimulationRequest>): void => {
    setReq((r) => (r ? { ...r, ...patch } : r));
  };
  const updateCosts = (patch: Partial<SimulationCosts>): void => {
    setReq((r) => (r ? { ...r, costs: { ...r.costs, ...patch } } : r));
  };
  /** Trocar de par: valida pool e janela contra o novo par. */
  const setPair = (key: string): void => {
    if (!meta) return;
    const p = meta.pairs.find((x) => x.key === key);
    if (!p) return;
    setReq((r) => {
      if (!r) return r;
      const pool = p.pools.some((pl) => pl.key === r.pool)
        ? r.pool
        : (p.pools[0]?.key ?? r.pool);
      const window = p.windows.some((w) => w.key === r.window)
        ? r.window
        : (p.windows[0]?.key ?? r.window);
      return { ...r, pair: key, pool, window };
    });
  };

  return (
    <div className="container mx-auto max-w-7xl py-10 px-4 space-y-8">
      <header className="space-y-1.5">
        <h1 className="text-2xl md:text-3xl font-semibold tracking-tight">
          Simulador LP + Hedge
        </h1>
        <p className="text-sm text-muted-foreground max-w-2xl">
          LP concentrada com hedge em perp, replay sobre dados históricos
          reais. Ferramenta de informação — não é recomendação e não toca seu
          capital.
        </p>
      </header>

      {metaError && (
        <Card className="border-red-500/40">
          <CardContent className="flex items-center justify-between gap-4">
            <p className="text-red-400 text-sm">ERRO: {metaError}</p>
            <button
              className="px-3 py-1.5 text-xs rounded-lg bg-muted hover:bg-muted/70 transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40"
              onClick={() => {
                setMetaError(null);
                setRetryKey((k) => k + 1);
              }}
            >
              Tentar de novo
            </button>
          </CardContent>
        </Card>
      )}

      {!meta && !metaError && <SimulatorSkeleton />}

      {meta && req && (
        <div className="grid grid-cols-1 lg:grid-cols-[340px_minmax(0,1fr)] gap-6 items-start">
          <div className="lg:sticky lg:top-20">
            <ControlsPanel
              meta={meta}
              req={req}
              pairMeta={pairMeta}
              simulating={simulating}
              onPair={setPair}
              onUpdate={update}
              onUpdateCosts={updateCosts}
            />
          </div>

          <div
            className={`space-y-8 min-w-0 transition-opacity duration-200 ease-out ${
              simulating ? "opacity-60" : "opacity-100"
            }`}
          >
            {simError && (
              <Card className="border-red-500/40">
                <CardContent>
                  <p className="text-red-400 text-sm">ERRO: {simError}</p>
                </CardContent>
              </Card>
            )}

            {!sim && !simError && (
              <Card>
                <CardContent className="py-10 text-center text-sm text-muted-foreground">
                  <span className="flex items-center justify-center gap-2">
                    <Spinner /> Rodando primeira simulação…
                  </span>
                </CardContent>
              </Card>
            )}

            {sim && (
              <>
                <HeadlineCard sim={sim} simulating={simulating} />
                <DecompositionCard result={sim.resp.result} capital={sim.req.capital_usd} />
                <EquityCurveCard
                  curve={sim.resp.result.equity_curve}
                  asset={assetOf(sim.req.pair)}
                />
                <ScenariosCard
                  scenarios={sim.resp.scenarios}
                  rangeWidthPct={sim.req.range_width_pct}
                  asset={assetOf(sim.req.pair)}
                />
                <RegimesCard
                  windows={sim.resp.windows}
                  selectedKey={sim.req.window}
                  asset={assetOf(sim.req.pair)}
                />
                <BreakevenCard breakeven={sim.resp.breakeven} />
                <ComparisonCard comparison={sim.resp.comparison} capital={sim.req.capital_usd} />
                <RangeStatsCard req={req} asset={assetOf(req.pair)} />
                <FooterCard resp={sim.resp} />
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────────
// Skeleton (primeiro load do meta)
// ──────────────────────────────────────────────────────────────────────

function SimulatorSkeleton() {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-[340px_minmax(0,1fr)] gap-6 items-start">
      <Card>
        <CardHeader>
          <Skeleton className="h-5 w-28" />
        </CardHeader>
        <CardContent className="space-y-4">
          {Array.from({ length: 6 }, (_, i) => (
            <div key={i} className="space-y-2">
              <Skeleton className="h-3 w-24" />
              <Skeleton className="h-9 w-full" />
            </div>
          ))}
        </CardContent>
      </Card>
      <div className="space-y-8">
        <Card>
          <CardHeader>
            <Skeleton className="h-5 w-40" />
          </CardHeader>
          <CardContent className="space-y-3">
            <Skeleton className="h-12 w-48" />
            <Skeleton className="h-4 w-64" />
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
        <Card>
          <CardHeader>
            <Skeleton className="h-5 w-32" />
          </CardHeader>
          <CardContent>
            <Skeleton className="h-48 w-full" />
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────────
// Painel de controles (coluna esquerda, sticky)
// ──────────────────────────────────────────────────────────────────────

const CAPITAL_PRESETS = [100, 500, 1000, 5000];
const RANGE_PRESETS: { label: string; value: number }[] = [
  { label: "Estreito ±5%", value: 5 },
  { label: "Médio ±10%", value: 10 },
  { label: "Largo ±20%", value: 20 },
];

function ControlsPanel({ meta, req, pairMeta, simulating, onPair, onUpdate, onUpdateCosts }: {
  meta: SimulatorMeta;
  req: SimulationRequest;
  pairMeta: PairMeta | null;
  simulating: boolean;
  onPair: (key: string) => void;
  onUpdate: (patch: Partial<SimulationRequest>) => void;
  onUpdateCosts: (patch: Partial<SimulationCosts>) => void;
}) {
  const [showAdvanced, setShowAdvanced] = useState(false);
  const pools = pairMeta?.pools ?? [];
  const selectedPool = pools.find((p) => p.key === req.pool);
  // Janelas são POR POOL (fee history varia: DeFiLlama ~12-18m, Meteora 90d)
  const windows = selectedPool?.windows ?? pairMeta?.windows ?? [];
  const selectedWindow: WindowMeta | undefined = windows.find(
    (w) => w.key === req.window,
  );
  const asset = assetOf(req.pair);

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between">
        <div>
          <CardTitle>Parâmetros</CardTitle>
          <CardDescription>A simulação roda sozinha ao ajustar</CardDescription>
        </div>
        {simulating && (
          <span className="text-muted-foreground" title="Simulando…">
            <Spinner />
          </span>
        )}
      </CardHeader>
      <CardContent className="space-y-6">
        {/* Par + Pool */}
        <div className="grid grid-cols-1 gap-3">
          <Field label="Par">
            <Select value={req.pair} onValueChange={onPair}>
              <SelectTrigger className="w-full">
                <SelectValue placeholder="Par" />
              </SelectTrigger>
              <SelectContent>
                {meta.pairs.map((p) => (
                  <SelectItem key={p.key} value={p.key}>{p.key}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          <Field label="Pool">
            <Select
              value={req.pool}
              onValueChange={(v) => {
                // trocar de pool revalida a janela (Meteora só tem 90d)
                const pw = pools.find((p) => p.key === v)?.windows ?? [];
                const windowOk = pw.some((w) => w.key === req.window);
                onUpdate({
                  pool: v,
                  ...(pw.length > 0 && !windowOk ? { window: pw[0].key } : {}),
                });
              }}
            >
              <SelectTrigger className="w-full">
                <SelectValue placeholder="Pool" />
              </SelectTrigger>
              <SelectContent>
                {pools.map((p) => (
                  <SelectItem key={p.key} value={p.key}>{p.label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
            {(selectedPool?.data_notes ?? []).map((n) => (
              <p key={n} className="text-[11px] text-amber-400/90 mt-1">⚠ {n}</p>
            ))}
          </Field>
        </div>

        {/* Capital */}
        <Field label="Capital inicial (USD)">
          <div className="flex gap-2">
            <NumField
              value={req.capital_usd}
              min={1}
              onCommit={(v) => onUpdate({ capital_usd: v })}
            />
          </div>
          <div className="flex gap-1 mt-2">
            {CAPITAL_PRESETS.map((c) => (
              <PresetButton
                key={c}
                active={req.capital_usd === c}
                onClick={() => onUpdate({ capital_usd: c })}
              >
                ${c >= 1000 ? `${c / 1000}k` : c}
              </PresetButton>
            ))}
          </div>
        </Field>

        {/* Range width */}
        <Field
          label="Largura do range"
          right={<span className="font-mono text-xs">±{req.range_width_pct}%</span>}
        >
          <Slider
            value={[req.range_width_pct]}
            min={1}
            max={50}
            step={1}
            onValueChange={(vals) => {
              const v = vals[0];
              if (v !== undefined) onUpdate({ range_width_pct: v });
            }}
          />
          <div className="flex gap-1 mt-2">
            {RANGE_PRESETS.map((p) => (
              <PresetButton
                key={p.value}
                active={req.range_width_pct === p.value}
                onClick={() => onUpdate({ range_width_pct: p.value })}
              >
                {p.label}
              </PresetButton>
            ))}
          </div>
        </Field>

        {/* Hedge */}
        <Field
          label="Hedge (short perp)"
          right={
            <ToggleSwitch
              checked={req.hedge_enabled}
              onChange={(v) => onUpdate({ hedge_enabled: v })}
            />
          }
        >
          <div className={req.hedge_enabled ? "" : "opacity-40 pointer-events-none"}>
            <div className="flex items-center justify-between text-xs text-muted-foreground mb-1.5">
              <span>Hedge ratio</span>
              <span className="font-mono">{req.hedge_ratio_pct}%</span>
            </div>
            <Slider
              value={[req.hedge_ratio_pct]}
              min={0}
              max={100}
              step={5}
              disabled={!req.hedge_enabled}
              onValueChange={(vals) => {
                const v = vals[0];
                if (v !== undefined) onUpdate({ hedge_ratio_pct: v });
              }}
            />
          </div>
        </Field>

        {/* Janela histórica */}
        <Field label="Janela histórica">
          <Select value={req.window} onValueChange={(v) => onUpdate({ window: v })}>
            <SelectTrigger className="w-full">
              <SelectValue placeholder="Janela" />
            </SelectTrigger>
            <SelectContent>
              {windows.map((w) => (
                <SelectItem key={w.key} value={w.key}>
                  {w.label} · {asset} {fmtSignedPct(w.asset_move_pct, 1)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {selectedWindow && (
            <p className="text-[11px] text-muted-foreground mt-1.5">
              {selectedWindow.start} → {selectedWindow.end} ({selectedWindow.days}d) ·{" "}
              <span className={signColor(selectedWindow.asset_move_pct)}>
                {asset} {fmtSignedPct(selectedWindow.asset_move_pct, 1)}
              </span>{" "}
              · fees ~{selectedWindow.fee_apr_mean_pct.toFixed(1)}% a.a. · funding{" "}
              {fmtSignedPct(selectedWindow.funding_ann_pct, 1)} a.a.
            </p>
          )}
        </Field>

        {/* Avançado */}
        <div className="border-t border-border/70 pt-3">
          <button
            className="flex items-center justify-between w-full text-xs text-muted-foreground hover:text-foreground transition-colors duration-150 rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40"
            onClick={() => setShowAdvanced((s) => !s)}
          >
            <span>Avançado (haircut + custos)</span>
            <span>{showAdvanced ? "▴" : "▾"}</span>
          </button>

          {showAdvanced && (
            <div className="space-y-4 mt-4">
              <Field
                label={
                  <span title="Corte conservador nas fees do pool — 100% = fees históricas cheias, 50% = metade">
                    Fee haircut <span className="text-muted-foreground/60">ⓘ</span>
                  </span>
                }
                right={<span className="font-mono text-xs">{req.fee_haircut_pct}%</span>}
              >
                <Slider
                  value={[req.fee_haircut_pct]}
                  min={10}
                  max={100}
                  step={5}
                  onValueChange={(vals) => {
                    const v = vals[0];
                    if (v !== undefined) onUpdate({ fee_haircut_pct: v });
                  }}
                />
              </Field>

              <div className="grid grid-cols-2 gap-3">
                <CostField label="Gas / tx (USD)" value={req.costs.gas_per_tx_usd}
                           onCommit={(v) => onUpdateCosts({ gas_per_tx_usd: v })} />
                <CostField label="Ordem mínima (USD)" value={req.costs.min_order_usd}
                           onCommit={(v) => onUpdateCosts({ min_order_usd: v })} />
                <CostField label="Perp fee (%)" value={req.costs.perp_fee_pct}
                           onCommit={(v) => onUpdateCosts({ perp_fee_pct: v })} />
                <CostField label="Pool fee (%)" value={req.costs.pool_fee_pct}
                           onCommit={(v) => onUpdateCosts({ pool_fee_pct: v })} />
                <CostField label="Rebalance cost (%)" value={req.costs.rebalance_cost_pct}
                           onCommit={(v) => onUpdateCosts({ rebalance_cost_pct: v })} />
                <CostField label="Margin frac" value={req.costs.margin_frac}
                           onCommit={(v) => onUpdateCosts({ margin_frac: v })} />
                <CostField label="Slippage (%)" value={req.costs.slippage_pct}
                           onCommit={(v) => onUpdateCosts({ slippage_pct: v })} />
                <CostField label="Delta drift max (%)" value={req.costs.delta_drift_max_pct}
                           onCommit={(v) => onUpdateCosts({ delta_drift_max_pct: v })} />
              </div>
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

function Field({ label, right, children }: {
  label: ReactNode;
  right?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div>
      <div className="flex items-center justify-between mb-1.5">
        <span className="text-xs font-medium">{label}</span>
        {right}
      </div>
      {children}
    </div>
  );
}

function PresetButton({ active, onClick, children }: {
  active: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      className={`px-2.5 py-1 text-xs rounded-md transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40 ${
        active
          ? "bg-emerald-500 text-emerald-950 font-medium"
          : "bg-muted/60 text-muted-foreground hover:bg-muted hover:text-foreground"
      }`}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

function ToggleSwitch({ checked, onChange }: {
  checked: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <button
      role="switch"
      aria-checked={checked}
      onClick={() => onChange(!checked)}
      className={`relative h-5 w-9 rounded-full transition-colors duration-200 ease-out focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40 ${
        checked ? "bg-emerald-500" : "bg-muted"
      }`}
    >
      <span
        className={`absolute top-0.5 left-0.5 h-4 w-4 rounded-full bg-white shadow-sm transition-transform duration-200 ease-out ${
          checked ? "translate-x-4" : ""
        }`}
      />
    </button>
  );
}

/**
 * Input numérico com estado local de texto — permite digitar "0." sem o
 * valor pular; só comita números finitos >= min.
 */
function NumField({ value, onCommit, min = 0 }: {
  value: number;
  onCommit: (v: number) => void;
  min?: number;
}) {
  const [text, setText] = useState(String(value));
  // Sincroniza quando o valor muda por fora (presets) — padrão "adjust
  // state during render" (https://react.dev/learn/you-might-not-need-an-effect).
  const [lastValue, setLastValue] = useState(value);
  if (value !== lastValue) {
    setLastValue(value);
    if (parseFloat(text) !== value) setText(String(value));
  }
  return (
    <Input
      type="number"
      inputMode="decimal"
      value={text}
      min={min}
      className="font-mono text-xs"
      onChange={(e) => {
        const raw = e.target.value;
        setText(raw);
        const n = parseFloat(raw);
        if (Number.isFinite(n) && n >= min) onCommit(n);
      }}
    />
  );
}

function CostField({ label, value, onCommit }: {
  label: string;
  value: number;
  onCommit: (v: number) => void;
}) {
  return (
    <div>
      <p className="text-[11px] text-muted-foreground mb-1">{label}</p>
      <NumField value={value} onCommit={onCommit} />
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────────
// 1. Headline honesto
// ──────────────────────────────────────────────────────────────────────

function HeadlineCard({ sim, simulating }: { sim: SimState; simulating: boolean }) {
  const r = sim.resp.result;
  const w = sim.resp.market.window;
  const minOrder = sim.req.costs.min_order_usd;
  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between pb-2">
        <div>
          <CardTitle className="text-xs font-medium tracking-wide text-muted-foreground">
            Retorno líquido anualizado · {sim.resp.market.pool_label} · {w.label}
          </CardTitle>
        </div>
        {simulating && (
          <span className="text-muted-foreground">
            <Spinner />
          </span>
        )}
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="flex flex-wrap items-baseline gap-x-6 gap-y-2">
          <span className={`text-5xl md:text-6xl font-semibold tracking-tight ${signColor(r.annualized_pct)}`}>
            {fmtSignedPct(r.annualized_pct)}
            <span className="text-lg font-medium text-muted-foreground ml-1.5 tracking-normal">a.a.</span>
          </span>
          <span className="text-sm text-muted-foreground">
            {formatUSD(sim.req.capital_usd)} →{" "}
            <span className={`font-mono font-semibold ${signColor(r.net_pnl_usd)}`}>
              {formatUSD(r.final_usd)}
            </span>{" "}
            ({fmtSignedUSD(r.net_pnl_usd)} · {fmtSignedPct(r.net_return_pct)}) em {r.days} dias
          </span>
        </div>

        {r.liquidated && (
          <div className="rounded-lg border border-red-500/50 bg-red-500/10 p-3.5 text-sm text-red-300 font-semibold">
            ⚠ O short foi liquidado nesta simulação. O resultado inclui a perda
            da margem — este setup não sobreviveu à janela escolhida.
          </div>
        )}

        {r.n_skipped_min_order > 0 && (
          <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3.5 text-xs text-amber-300">
            {r.n_skipped_min_order} ajustes de hedge abaixo da ordem mínima de{" "}
            {formatUSD(minOrder)} foram pulados — hedge degradado neste capital.
          </div>
        )}

        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-xs border-t border-border/70 pt-4">
          <MiniStat label="Re-ranges" value={`${r.n_rebalances}`} />
          <MiniStat label="Ajustes de hedge" value={`${r.n_hedge_adjusts}`} />
          <MiniStat label="Top-ups de margem" value={`${r.n_margin_topups}`} />
          <MiniStat
            label="Margem mínima"
            value={r.min_margin_ratio_pct !== null ? `${r.min_margin_ratio_pct.toFixed(1)}%` : "—"}
            className={r.min_margin_ratio_pct !== null && r.min_margin_ratio_pct < 10 ? "text-red-400" : ""}
          />
        </div>
      </CardContent>
    </Card>
  );
}

function MiniStat({ label, value, className = "" }: {
  label: string;
  value: string;
  className?: string;
}) {
  return (
    <div className="space-y-1">
      <p className="text-[11px] uppercase tracking-wider text-muted-foreground">{label}</p>
      <p className={`font-mono text-sm font-semibold ${className}`}>{value}</p>
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────────
// 2. Decomposição (barras divergentes)
// ──────────────────────────────────────────────────────────────────────

function DecompositionCard({ result, capital }: {
  result: SimulationResultCore;
  capital: number;
}) {
  const items: { label: string; v: number }[] = [
    { label: "Fees LP", v: result.lp_fees_usd },
    { label: "Funding", v: result.funding_usd },
    { label: "IL / gamma", v: result.il_gamma_usd },
    { label: "Custos perp", v: result.perp_fees_usd },
    { label: "Re-range", v: result.rebalance_costs_usd },
    { label: "Gas + entrada", v: result.gas_usd + result.entry_costs_usd },
  ];
  const maxAbs = Math.max(...items.map((i) => Math.abs(i.v)), 1e-9);
  const cap = capital || 1;

  return (
    <Card>
      <CardHeader>
        <CardTitle>De onde veio o resultado</CardTitle>
        <CardDescription>
          Cada componente em USD e % do capital — negativos para a esquerda
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-2">
        {items.map((it) => {
          const frac = Math.abs(it.v) / maxAbs;
          const width = frac * 48; // metade do viewBox menos margem
          const positive = it.v >= 0;
          return (
            <div key={it.label} className="flex items-center gap-3">
              <span className="w-28 shrink-0 text-xs text-muted-foreground">
                {it.label}
              </span>
              <svg
                viewBox="0 0 100 12"
                className="flex-1 h-5"
                preserveAspectRatio="none"
                role="img"
                aria-label={`${it.label}: ${fmtSignedUSD(it.v)}`}
              >
                <line x1="50" y1="0" x2="50" y2="12"
                      stroke="rgba(148,163,184,0.35)" strokeWidth="0.5"
                      vectorEffect="non-scaling-stroke" />
                {Math.abs(it.v) > 1e-12 && (
                  <rect
                    x={positive ? 50 : 50 - width}
                    y="2"
                    width={Math.max(width, 0.5)}
                    height="8"
                    rx="1"
                    fill={positive ? GREEN : RED}
                    fillOpacity="0.85"
                  />
                )}
              </svg>
              <span className={`w-44 shrink-0 text-right font-mono text-xs ${signColor(it.v)}`}>
                {fmtSignedUSD(it.v)}{" "}
                <span className="text-muted-foreground">
                  ({fmtSignedPct((it.v / cap) * 100)})
                </span>
              </span>
            </div>
          );
        })}
        <div className="flex items-center gap-3 border-t border-border/70 pt-3 mt-3">
          <span className="w-28 shrink-0 text-xs font-semibold">Líquido</span>
          <span className="flex-1" />
          <span className={`w-44 shrink-0 text-right font-mono text-xs font-semibold ${signColor(result.net_pnl_usd)}`}>
            {fmtSignedUSD(result.net_pnl_usd)}{" "}
            <span className="text-muted-foreground">
              ({fmtSignedPct((result.net_pnl_usd / cap) * 100)})
            </span>
          </span>
        </div>
      </CardContent>
    </Card>
  );
}

// ──────────────────────────────────────────────────────────────────────
// 3. Equity curve
// ──────────────────────────────────────────────────────────────────────

function EquityCurveCard({ curve, asset }: {
  curve: EquityCurvePoint[];
  asset: string;
}) {
  const chart = useMemo(() => {
    if (curve.length < 2) return null;
    const times = curve.map((p) => Date.parse(p.date));
    const t0 = times[0];
    const tN = times[times.length - 1];
    const span = tN - t0 || 1;

    const eqs = curve.map((p) => p.equity);
    const eqMin = Math.min(...eqs);
    const eqMax = Math.max(...eqs);
    const pad = Math.max((eqMax - eqMin) * 0.05, eqMax * 0.002, 0.01);
    const lo = eqMin - pad;
    const hi = eqMax + pad;
    const range = hi - lo || 1;

    const prices = curve.map((p) => p.price);
    const pMin = Math.min(...prices);
    const pMax = Math.max(...prices);
    const pRange = pMax - pMin || 1;

    const H = 200;
    const W = 800;
    const x = (i: number): number => ((times[i] - t0) / span) * W;
    const yEq = (v: number): number => H - ((v - lo) / range) * H;
    // Preço normalizado no mesmo canvas (só a forma importa).
    const yPx = (v: number): number => H - ((v - pMin) / pRange) * H;

    const eqPts = curve.map((p, i) => `${x(i)},${yEq(p.equity)}`).join(" ");
    const pxPts = curve.map((p, i) => `${x(i)},${yPx(p.price)}`).join(" ");
    return { eqPts, pxPts, eqMin, eqMax };
  }, [curve]);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Equity curve</CardTitle>
        <CardDescription>
          <span className="inline-flex items-center gap-1.5 mr-4">
            <span className="inline-block w-4 h-0.5" style={{ backgroundColor: GREEN }} />
            equity (USD)
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block w-4 border-t border-dashed"
                  style={{ borderColor: GRAY }} />
            preço do {asset} (normalizado)
          </span>
        </CardDescription>
      </CardHeader>
      <CardContent>
        {!chart ? (
          <p className="text-sm text-muted-foreground py-8 text-center">
            Curva insuficiente para desenhar (menos de 2 pontos).
          </p>
        ) : (
          <>
            <svg viewBox="0 0 800 200" className="w-full h-52" preserveAspectRatio="none">
              <polyline
                fill="none" stroke={GRAY} strokeWidth="1.5"
                strokeDasharray="6 4" opacity="0.55"
                vectorEffect="non-scaling-stroke"
                points={chart.pxPts}
              />
              <polyline
                fill="none" stroke={GREEN} strokeWidth="2"
                vectorEffect="non-scaling-stroke"
                points={chart.eqPts}
              />
            </svg>
            <div className="flex justify-between text-xs text-muted-foreground mt-2">
              <span>{curve[0].date}</span>
              <span>
                min {formatUSD(chart.eqMin)} · max {formatUSD(chart.eqMax)}
              </span>
              <span>{curve[curve.length - 1].date}</span>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}

// ──────────────────────────────────────────────────────────────────────
// 4. Cenários de preço
// ──────────────────────────────────────────────────────────────────────

function ScenariosCard({ scenarios, rangeWidthPct, asset }: {
  scenarios: ScenarioPoint[];
  rangeWidthPct: number;
  asset: string;
}) {
  const chart = useMemo(() => {
    if (scenarios.length < 2) return null;
    const moves = scenarios.map((s) => s.price_move_pct);
    const mMin = Math.min(...moves);
    const mMax = Math.max(...moves);
    const mSpan = mMax - mMin || 1;

    const all = scenarios.flatMap((s) => [s.lp_pnl_usd, s.combined_pnl_usd]);
    const lo = Math.min(0, ...all);
    const hi = Math.max(0, ...all);
    const pad = Math.max((hi - lo) * 0.08, 0.01);
    const yLo = lo - pad;
    const yHi = hi + pad;
    const yRange = yHi - yLo || 1;

    const W = 800;
    const H = 220;
    const x = (m: number): number => ((m - mMin) / mSpan) * W;
    const y = (v: number): number => H - ((v - yLo) / yRange) * H;

    const lpPts = scenarios.map((s) => `${x(s.price_move_pct)},${y(s.lp_pnl_usd)}`).join(" ");
    const combPts = scenarios.map((s) => `${x(s.price_move_pct)},${y(s.combined_pnl_usd)}`).join(" ");
    const zeroY = y(0);
    const rangeLines: number[] = [];
    if (-rangeWidthPct >= mMin) rangeLines.push(x(-rangeWidthPct));
    if (rangeWidthPct <= mMax) rangeLines.push(x(rangeWidthPct));
    return { lpPts, combPts, zeroY, rangeLines, mMin, mMax };
  }, [scenarios, rangeWidthPct]);

  return (
    <Card>
      <CardHeader>
        <CardTitle>E se o preço se mover agora?</CardTitle>
        <CardDescription>
          P&amp;L instantâneo por movimento do {asset} —{" "}
          <span className="inline-flex items-center gap-1.5 mr-3">
            <span className="inline-block w-4 h-0.5" style={{ backgroundColor: BLUE }} />
            LP nua
          </span>
          <span className="inline-flex items-center gap-1.5 mr-3">
            <span className="inline-block w-4 h-0.5" style={{ backgroundColor: GREEN }} />
            LP + hedge
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block w-4 border-t border-dashed"
                  style={{ borderColor: AMBER }} />
            bordas do range (±{rangeWidthPct}%)
          </span>
        </CardDescription>
      </CardHeader>
      <CardContent>
        {!chart ? (
          <p className="text-sm text-muted-foreground py-8 text-center">
            Sem cenários para desenhar.
          </p>
        ) : (
          <>
            <svg viewBox="0 0 800 220" className="w-full h-56" preserveAspectRatio="none">
              <line x1="0" y1={chart.zeroY} x2="800" y2={chart.zeroY}
                    stroke="rgba(148,163,184,0.35)" strokeWidth="1"
                    vectorEffect="non-scaling-stroke" />
              {chart.rangeLines.map((rx) => (
                <line key={rx} x1={rx} y1="0" x2={rx} y2="220"
                      stroke={AMBER} strokeWidth="1" strokeDasharray="5 4"
                      vectorEffect="non-scaling-stroke" />
              ))}
              <polyline fill="none" stroke={BLUE} strokeWidth="2"
                        vectorEffect="non-scaling-stroke" points={chart.lpPts} />
              <polyline fill="none" stroke={GREEN} strokeWidth="2"
                        vectorEffect="non-scaling-stroke" points={chart.combPts} />
            </svg>
            <div className="flex justify-between text-xs text-muted-foreground mt-1">
              <span>{chart.mMin}%</span>
              <span>0%</span>
              <span>+{chart.mMax}%</span>
            </div>

            <div className="overflow-x-auto mt-4">
              <table className="text-xs w-full">
                <thead>
                  <tr className="text-muted-foreground border-b border-border/70">
                    <th className="px-2 py-1 text-left font-medium">Move</th>
                    <th className="px-2 py-1 text-right font-medium">Preço</th>
                    <th className="px-2 py-1 text-right font-medium">LP nua</th>
                    <th className="px-2 py-1 text-right font-medium">Hedge</th>
                    <th className="px-2 py-1 text-right font-medium">Combinado</th>
                    <th className="px-2 py-1 text-right font-medium">Delta residual</th>
                  </tr>
                </thead>
                <tbody className="font-mono">
                  {scenarios.map((s) => (
                    <tr key={s.price_move_pct}
                        className={`border-b border-border/50 transition-colors duration-150 hover:bg-muted/20 ${s.price_move_pct === 0 ? "bg-muted/30" : ""}`}>
                      <td className="px-2 py-1">{fmtSignedPct(s.price_move_pct, 0)}</td>
                      <td className="px-2 py-1 text-right">{formatUSD(s.price)}</td>
                      <td className={`px-2 py-1 text-right ${signColor(s.lp_pnl_usd)}`}>
                        {fmtSignedUSD(s.lp_pnl_usd)}
                      </td>
                      <td className={`px-2 py-1 text-right ${signColor(s.hedge_pnl_usd)}`}>
                        {fmtSignedUSD(s.hedge_pnl_usd)}
                      </td>
                      <td className={`px-2 py-1 text-right font-semibold ${signColor(s.combined_pnl_usd)}`}>
                        {fmtSignedUSD(s.combined_pnl_usd)}
                      </td>
                      <td className="px-2 py-1 text-right text-muted-foreground">
                        {formatUSD(s.residual_delta_usd)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}

// ──────────────────────────────────────────────────────────────────────
// 5. Regimes (todas as janelas)
// ──────────────────────────────────────────────────────────────────────

function RegimesCard({ windows, selectedKey, asset }: {
  windows: WindowComparison[];
  selectedKey: string;
  asset: string;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>O regime muda tudo</CardTitle>
        <CardDescription>
          As mesmas 3 estratégias em cada janela histórica — % anualizado, com
          o movimento do {asset} ao lado
        </CardDescription>
      </CardHeader>
      <CardContent className="overflow-x-auto">
        <table className="text-xs w-full">
          <thead>
            <tr className="text-muted-foreground border-b border-border/70">
              <th className="px-2 py-1 text-left font-medium">Janela</th>
              <th className="px-2 py-1 text-right font-medium">{asset}</th>
              <th className="px-2 py-1 text-right font-medium">LP nua</th>
              <th className="px-2 py-1 text-right font-medium">LP + hedge</th>
              <th className="px-2 py-1 text-right font-medium">Cash-and-carry</th>
            </tr>
          </thead>
          <tbody className="font-mono">
            {windows.map((w) => {
              const selected = w.key === selectedKey;
              return (
                <tr key={w.key}
                    className={`border-b border-border/50 transition-colors duration-150 ${selected ? "bg-emerald-500/10" : "hover:bg-muted/20"}`}>
                  <td className="px-2 py-1.5">
                    <span className="font-sans">
                      {w.label}
                      {selected && (
                        <span className="ml-2 text-[10px] text-emerald-400 border border-emerald-500/30 rounded-full px-1.5 py-0.5">
                          selecionada
                        </span>
                      )}
                    </span>
                    <span className="block text-[10px] text-muted-foreground">
                      {w.start} → {w.end} · {w.days}d
                    </span>
                  </td>
                  <td className={`px-2 py-1.5 text-right ${signColor(w.asset_move_pct)}`}>
                    {fmtSignedPct(w.asset_move_pct, 1)}
                  </td>
                  <td className={`px-2 py-1.5 text-right ${signColor(w.lp_only_ann_pct)}`}>
                    {fmtSignedPct(w.lp_only_ann_pct, 1)}
                  </td>
                  <td className={`px-2 py-1.5 text-right ${signColor(w.lp_hedge_ann_pct)}`}>
                    {fmtSignedPct(w.lp_hedge_ann_pct, 1)}
                  </td>
                  <td className={`px-2 py-1.5 text-right ${signColor(w.carry_ann_pct)}`}>
                    {fmtSignedPct(w.carry_ann_pct, 1)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </CardContent>
    </Card>
  );
}

// ──────────────────────────────────────────────────────────────────────
// 6. Breakeven de capital
// ──────────────────────────────────────────────────────────────────────

function BreakevenCard({ breakeven }: { breakeven: Breakeven }) {
  const pts = breakeven.points;
  const maxAbs = Math.max(...pts.map((p) => Math.abs(p.annualized_pct)), 1e-9);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Com quanto capital isso para de perder?</CardTitle>
        <CardDescription>
          Retorno anualizado da mesma estratégia por capital inicial — custos
          fixos (gas, ordem mínima) pesam mais em capital pequeno
        </CardDescription>
      </CardHeader>
      <CardContent>
        {pts.length === 0 ? (
          <p className="text-sm text-muted-foreground py-4 text-center">
            Sem pontos de breakeven.
          </p>
        ) : (
          <div className="flex items-stretch gap-2">
            {pts.map((p) => {
              const frac = Math.abs(p.annualized_pct) / maxAbs;
              const positive = p.annualized_pct >= 0;
              const isBreakeven = breakeven.breakeven_capital !== null &&
                p.capital === breakeven.breakeven_capital;
              return (
                <div key={p.capital} className="flex-1 flex flex-col items-center gap-1 min-w-0">
                  <span className={`text-[10px] font-mono ${signColor(p.annualized_pct)}`}>
                    {fmtSignedPct(p.annualized_pct, 1)}
                  </span>
                  <div className="relative w-full h-24">
                    {/* linha de zero no meio */}
                    <div className="absolute left-0 right-0 top-1/2 border-t border-border/70" />
                    <div
                      className={`absolute left-1/2 -translate-x-1/2 w-3/5 max-w-8 rounded-sm ${
                        isBreakeven ? "ring-1 ring-amber-400" : ""
                      }`}
                      style={{
                        backgroundColor: positive ? GREEN : RED,
                        opacity: 0.85,
                        height: `${Math.max(frac * 48, 2)}%`,
                        ...(positive
                          ? { bottom: "50%" }
                          : { top: "50%" }),
                      }}
                    />
                  </div>
                  <span className={`text-[10px] font-mono ${isBreakeven ? "text-amber-400 font-semibold" : "text-muted-foreground"}`}>
                    ${p.capital >= 1000 ? `${p.capital / 1000}k` : p.capital}
                  </span>
                </div>
              );
            })}
          </div>
        )}
        <p className="text-xs text-muted-foreground mt-3">
          {breakeven.breakeven_capital !== null && (
            <span className="text-amber-400 font-medium">
              Breakeven ≈ {formatUSD(breakeven.breakeven_capital)}.{" "}
            </span>
          )}
          {breakeven.note}
        </p>
      </CardContent>
    </Card>
  );
}

// ──────────────────────────────────────────────────────────────────────
// 7. Comparação detalhada (3 estratégias)
// ──────────────────────────────────────────────────────────────────────

function ComparisonCard({ comparison, capital }: {
  comparison: StrategyComparison;
  capital: number;
}) {
  const cols: { key: string; title: string; desc: string; r: SimulationResultCore }[] = [
    { key: "lp_only", title: "LP nua", desc: "só a posição concentrada", r: comparison.lp_only },
    { key: "lp_hedge", title: "LP + hedge", desc: "LP com short perp", r: comparison.lp_hedge },
    { key: "carry", title: "Cash-and-carry", desc: "spot + short, sem LP", r: comparison.carry },
  ];
  return (
    <Card>
      <CardHeader>
        <CardTitle>Comparação detalhada</CardTitle>
        <CardDescription>
          As 3 estratégias na janela escolhida, com {formatUSD(capital)} iniciais
        </CardDescription>
      </CardHeader>
      <CardContent>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {cols.map((c) => (
            <div key={c.key} className="rounded-lg border border-border/70 p-5 space-y-4">
              <div>
                <p className="text-sm font-semibold">{c.title}</p>
                <p className="text-[11px] text-muted-foreground">{c.desc}</p>
              </div>
              <p className={`text-2xl font-semibold tracking-tight ${signColor(c.r.annualized_pct)}`}>
                {fmtSignedPct(c.r.annualized_pct)}
                <span className="text-xs font-medium text-muted-foreground ml-1">a.a.</span>
              </p>
              {c.r.liquidated && (
                <p className="text-[11px] text-red-400 font-semibold border border-red-500/40 rounded-md px-2 py-1 bg-red-500/10">
                  ⚠ liquidado
                </p>
              )}
              <div className="space-y-1 text-xs">
                <CompRow label="Retorno líquido" value={fmtSignedPct(c.r.net_return_pct)}
                         color={signColor(c.r.net_return_pct)} />
                <CompRow label="Valor final" value={formatUSD(c.r.final_usd)} />
                <CompRow label="P&L" value={fmtSignedUSD(c.r.net_pnl_usd)}
                         color={signColor(c.r.net_pnl_usd)} />
              </div>
              <div className="space-y-1 text-xs border-t border-border/70 pt-2">
                <CompRow label="Fees LP" value={fmtSignedUSD(c.r.lp_fees_usd)}
                         color={signColor(c.r.lp_fees_usd)} />
                <CompRow label="Funding" value={fmtSignedUSD(c.r.funding_usd)}
                         color={signColor(c.r.funding_usd)} />
                <CompRow label="IL / gamma" value={fmtSignedUSD(c.r.il_gamma_usd)}
                         color={signColor(c.r.il_gamma_usd)} />
                <CompRow label="Custos perp" value={fmtSignedUSD(c.r.perp_fees_usd)}
                         color={signColor(c.r.perp_fees_usd)} />
                <CompRow label="Re-range" value={fmtSignedUSD(c.r.rebalance_costs_usd)}
                         color={signColor(c.r.rebalance_costs_usd)} />
                <CompRow label="Gas + entrada"
                         value={fmtSignedUSD(c.r.gas_usd + c.r.entry_costs_usd)}
                         color={signColor(c.r.gas_usd + c.r.entry_costs_usd)} />
              </div>
              <div className="space-y-1 text-xs border-t border-border/70 pt-2 text-muted-foreground">
                <CompRow label="Re-ranges" value={`${c.r.n_rebalances}`} />
                <CompRow label="Ajustes de hedge" value={`${c.r.n_hedge_adjusts}`} />
                <CompRow label="Ordens puladas" value={`${c.r.n_skipped_min_order}`} />
                <CompRow label="Top-ups margem" value={`${c.r.n_margin_topups}`} />
                <CompRow label="Margem mínima"
                         value={c.r.min_margin_ratio_pct !== null ? `${c.r.min_margin_ratio_pct.toFixed(1)}%` : "—"} />
              </div>
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

function CompRow({ label, value, color = "" }: {
  label: string;
  value: string;
  color?: string;
}) {
  return (
    <div className="flex justify-between gap-2">
      <span className="text-muted-foreground">{label}</span>
      <span className={`font-mono ${color}`}>{value}</span>
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────────
// 8. Estatística de Range (block bootstrap — POST /api/range-stats)
// ──────────────────────────────────────────────────────────────────────

const HORIZON_OPTIONS = [30, 60, 90, 180] as const;
const N_PATHS_OPTIONS = [100, 200, 500] as const;

/** Resultado do range-stats junto ao request exato que o produziu. */
interface RangeStatsState {
  req: RangeStatsRequest;
  resp: RangeStatsResponse;
}

/** Monta o request do bootstrap a partir do config atual do painel. */
function buildRangeStatsRequest(
  req: SimulationRequest,
  horizonDays: number,
  nPaths: number,
): RangeStatsRequest {
  return {
    pair: req.pair,
    pool: req.pool,
    window: req.window,
    capital_usd: req.capital_usd,
    range_width_pct: req.range_width_pct,
    hedge_enabled: req.hedge_enabled,
    hedge_ratio_pct: req.hedge_ratio_pct,
    fee_haircut_pct: req.fee_haircut_pct,
    horizon_days: horizonDays,
    n_paths: nPaths,
    costs: { ...req.costs },
  };
}

function RangeStatsCard({ req, asset }: {
  req: SimulationRequest;
  asset: string;
}) {
  const [horizonDays, setHorizonDays] = useState<number>(90);
  const [nPaths, setNPaths] = useState<number>(200);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stats, setStats] = useState<RangeStatsState | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  // Cancela chamada em voo ao desmontar.
  useEffect(() => () => abortRef.current?.abort(), []);

  const candidate = buildRangeStatsRequest(req, horizonDays, nPaths);
  // Config mudou depois do cálculo? (comparação estrutural do request)
  const stale =
    stats !== null && JSON.stringify(candidate) !== JSON.stringify(stats.req);

  const run = (): void => {
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    const body = buildRangeStatsRequest(req, horizonDays, nPaths);
    setLoading(true);
    setError(null);
    fetchRangeStats(body, ctrl.signal)
      .then((resp) => {
        setStats({ req: body, resp });
      })
      .catch((e) => {
        if (!isAbortError(e)) setError(errMsg(e));
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoading(false);
      });
  };

  const resp = stats?.resp ?? null;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Estatística de Range</CardTitle>
        <CardDescription>
          Distribuição de resultados por largura de range via block bootstrap
          sobre os dados históricos reais — bandas p10–p90, não um número
          único. Nada aqui é recomendação: você vê a curva e decide.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        {/* Controles próprios + botão explícito (cálculo caro, sem debounce) */}
        <div className="flex flex-wrap items-end gap-3">
          <div>
            <p className="text-[11px] text-muted-foreground mb-1">Horizonte</p>
            <Select
              value={String(horizonDays)}
              onValueChange={(v) => setHorizonDays(Number(v))}
            >
              <SelectTrigger className="w-28">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {HORIZON_OPTIONS.map((d) => (
                  <SelectItem key={d} value={String(d)}>{d} dias</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div>
            <p className="text-[11px] text-muted-foreground mb-1">Caminhos</p>
            <Select
              value={String(nPaths)}
              onValueChange={(v) => setNPaths(Number(v))}
            >
              <SelectTrigger className="w-24">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {N_PATHS_OPTIONS.map((n) => (
                  <SelectItem key={n} value={String(n)}>{n}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <button
            className="px-3.5 py-2 text-xs font-medium rounded-lg bg-emerald-500 text-emerald-950 hover:bg-emerald-400 disabled:opacity-50 disabled:cursor-not-allowed inline-flex items-center gap-2 transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40"
            disabled={loading}
            onClick={run}
          >
            {loading ? (
              <>
                <Spinner /> Calculando…
              </>
            ) : (
              "Calcular estatísticas (~5s)"
            )}
          </button>
          {stale && !loading && (
            <span className="text-[11px] text-amber-400/90">
              ⚠ config mudou — recalcule
            </span>
          )}
        </div>

        {error && (
          <p className="text-red-400 text-sm">ERRO: {error}</p>
        )}

        {!resp && !error && !loading && (
          <p className="text-xs text-muted-foreground">
            Usa o config atual do painel (par, pool, janela, capital, range,
            hedge e custos). O cálculo re-simula {nPaths} caminhos
            bootstrapped pela engine completa — por isso é sob demanda.
          </p>
        )}

        {resp && (
          <div className={`space-y-5 ${stale ? "opacity-70" : ""}`}>
            {resp.market.low_sample_warning !== null && (
              <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3.5 text-xs text-amber-300">
                ⚠ {resp.market.low_sample_warning}
              </div>
            )}
            {resp.market.window_fallback && (
              <p className="text-[11px] text-amber-400/90">
                ⚠ Janela pedida indisponível para este pool — estatísticas
                calculadas sobre &quot;{resp.market.window.label}&quot;.
              </p>
            )}

            <TradeoffChart
              tradeoff={resp.tradeoff}
              selectedWidth={stats !== null ? stats.req.range_width_pct : 0}
            />

            <SelectedRangeStats
              selected={resp.selected}
              horizonDays={resp.method.horizon_days}
            />

            <RegimeStatsTable
              regimes={resp.regimes}
              selectedKey={stats !== null ? stats.req.window : ""}
              asset={asset}
            />

            <MethodBox resp={resp} />
          </div>
        )}
      </CardContent>
    </Card>
  );
}

// ── 8a. Curva de trade-off (gráfico central) ──────────────────────────

function TradeoffChart({ tradeoff, selectedWidth }: {
  tradeoff: TradeoffPoint[];
  selectedWidth: number;
}) {
  const chart = useMemo(() => {
    if (tradeoff.length < 2) return null;
    const pts = [...tradeoff].sort((a, b) => a.width_pct - b.width_pct);
    const wMin = pts[0].width_pct;
    const wMax = pts[pts.length - 1].width_pct;
    const wSpan = wMax - wMin || 1;

    const ys = pts.flatMap((p) => [
      p.net_return_ann_pct.p10,
      p.net_return_ann_pct.p90,
      p.fee_apr_captured_p50_pct,
      p.il_ann_p50_pct,
    ]);
    const lo = Math.min(0, ...ys);
    const hi = Math.max(0, ...ys);
    const pad = Math.max((hi - lo) * 0.08, 1);
    const yLo = lo - pad;
    const yHi = hi + pad;
    const yRange = yHi - yLo || 1;

    const W = 800;
    const H = 260;
    const x = (w: number): number => ((w - wMin) / wSpan) * W;
    const y = (v: number): number => H - ((v - yLo) / yRange) * H;

    // Banda p10–p90 do retorno líquido (polígono fechado).
    const bandPts = [
      ...pts.map((p) => `${x(p.width_pct)},${y(p.net_return_ann_pct.p90)}`),
      ...[...pts].reverse().map(
        (p) => `${x(p.width_pct)},${y(p.net_return_ann_pct.p10)}`,
      ),
    ].join(" ");
    const p50Pts = pts
      .map((p) => `${x(p.width_pct)},${y(p.net_return_ann_pct.p50)}`)
      .join(" ");
    const feePts = pts
      .map((p) => `${x(p.width_pct)},${y(p.fee_apr_captured_p50_pct)}`)
      .join(" ");
    const ilPts = pts
      .map((p) => `${x(p.width_pct)},${y(p.il_ann_p50_pct)}`)
      .join(" ");

    const zeroY = y(0);
    const selX =
      selectedWidth >= wMin && selectedWidth <= wMax ? x(selectedWidth) : null;
    const xLabels = pts.map((p) => ({
      w: p.width_pct,
      leftPct: (x(p.width_pct) / W) * 100,
    }));
    return {
      bandPts, p50Pts, feePts, ilPts, zeroY, selX, xLabels,
      yLo, yHi, zeroTopPct: (zeroY / H) * 100, W, H,
    };
  }, [tradeoff, selectedWidth]);

  return (
    <div>
      <p className="text-sm font-semibold mb-0.5">
        Trade-off: largura do range × resultado
      </p>
      <p className="text-xs text-muted-foreground mb-3">
        <span className="inline-flex items-center gap-1.5 mr-3">
          <span
            className="inline-block w-4 h-2 rounded-sm"
            style={{ backgroundColor: "rgba(16, 185, 129, 0.18)" }}
          />
          retorno líq. p10–p90
        </span>
        <span className="inline-flex items-center gap-1.5 mr-3">
          <span className="inline-block w-4 h-0.5" style={{ backgroundColor: GREEN }} />
          retorno líq. p50 (verde &gt;0, vermelho &lt;0)
        </span>
        <span className="inline-flex items-center gap-1.5 mr-3">
          <span className="inline-block w-4 h-0.5" style={{ backgroundColor: BLUE }} />
          fee capture p50
        </span>
        <span className="inline-flex items-center gap-1.5 mr-3">
          <span className="inline-block w-4 border-t border-dashed" style={{ borderColor: RED }} />
          IL p50
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block w-0.5 h-3" style={{ backgroundColor: AMBER }} />
          largura selecionada (±{selectedWidth}%)
        </span>
      </p>

      {!chart ? (
        <p className="text-sm text-muted-foreground py-6 text-center">
          Curva de trade-off insuficiente para desenhar (menos de 2 larguras).
        </p>
      ) : (
        <>
          <div className="relative">
            <svg
              viewBox={`0 0 ${chart.W} ${chart.H}`}
              className="w-full h-64"
              preserveAspectRatio="none"
            >
              <defs>
                {/* p50 verde acima de zero, vermelho abaixo — sem maquiagem */}
                <clipPath id="rs-above-zero">
                  <rect x="0" y="0" width={chart.W} height={Math.max(chart.zeroY, 0)} />
                </clipPath>
                <clipPath id="rs-below-zero">
                  <rect
                    x="0"
                    y={chart.zeroY}
                    width={chart.W}
                    height={Math.max(chart.H - chart.zeroY, 0)}
                  />
                </clipPath>
              </defs>

              {/* linha de zero */}
              <line
                x1="0" y1={chart.zeroY} x2={chart.W} y2={chart.zeroY}
                stroke="rgba(148,163,184,0.35)" strokeWidth="1"
                vectorEffect="non-scaling-stroke"
              />

              {/* banda p10–p90 do retorno líquido */}
              <polygon points={chart.bandPts} fill={GREEN} fillOpacity="0.12" />

              {/* IL p50 (vermelha tracejada) */}
              <polyline
                fill="none" stroke={RED} strokeWidth="1.5"
                strokeDasharray="6 4" opacity="0.8"
                vectorEffect="non-scaling-stroke"
                points={chart.ilPts}
              />

              {/* fee capture p50 (azul) */}
              <polyline
                fill="none" stroke={BLUE} strokeWidth="1.5"
                vectorEffect="non-scaling-stroke"
                points={chart.feePts}
              />

              {/* retorno líquido p50, colorido por sinal via clip */}
              <polyline
                fill="none" stroke={GREEN} strokeWidth="2.5"
                vectorEffect="non-scaling-stroke"
                clipPath="url(#rs-above-zero)"
                points={chart.p50Pts}
              />
              <polyline
                fill="none" stroke={RED} strokeWidth="2.5"
                vectorEffect="non-scaling-stroke"
                clipPath="url(#rs-below-zero)"
                points={chart.p50Pts}
              />

              {/* marcador da largura selecionada no painel */}
              {chart.selX !== null && (
                <line
                  x1={chart.selX} y1="0" x2={chart.selX} y2={chart.H}
                  stroke={AMBER} strokeWidth="1.5"
                  vectorEffect="non-scaling-stroke"
                />
              )}
            </svg>

            {/* labels do eixo Y (fora do SVG — preserveAspectRatio=none distorce texto) */}
            <span className="absolute left-1 top-0 text-[10px] font-mono text-muted-foreground bg-background/60 px-0.5 rounded">
              {chart.yHi.toFixed(0)}%
            </span>
            <span
              className="absolute left-1 text-[10px] font-mono text-muted-foreground bg-background/60 px-0.5 rounded"
              style={{ top: `${chart.zeroTopPct}%`, transform: "translateY(-50%)" }}
            >
              0%
            </span>
            <span className="absolute left-1 bottom-0 text-[10px] font-mono text-muted-foreground bg-background/60 px-0.5 rounded">
              {chart.yLo.toFixed(0)}%
            </span>
          </div>

          {/* eixo X: larguras testadas (espaçamento real, não uniforme) */}
          <div className="relative h-4 mt-1">
            {chart.xLabels.map((l) => (
              <span
                key={l.w}
                className="absolute text-[10px] font-mono text-muted-foreground"
                style={{ left: `${l.leftPct}%`, transform: "translateX(-50%)" }}
              >
                ±{l.w}%
              </span>
            ))}
          </div>
          <p className="text-[11px] text-muted-foreground mt-1">
            Eixo X: largura do range · eixo Y: % a.a. Ranges estreitos capturam
            mais fee, mas saem do range e pagam mais rebalanceamento; largos
            capturam menos. O joelho é seu para achar.
          </p>
        </>
      )}
    </div>
  );
}

// ── 8b. Percentis do range selecionado ────────────────────────────────

function PctCells({ p, signed = true }: { p: Percentiles; signed?: boolean }) {
  const fmt = (v: number): string =>
    signed ? fmtSignedPct(v, 1) : `${v.toFixed(1)}%`;
  const color = (v: number): string => (signed ? signColor(v) : "");
  return (
    <>
      <td className={`px-2 py-1.5 text-right ${color(p.p10)}`}>{fmt(p.p10)}</td>
      <td className={`px-2 py-1.5 text-right font-semibold ${color(p.p50)}`}>{fmt(p.p50)}</td>
      <td className={`px-2 py-1.5 text-right ${color(p.p90)}`}>{fmt(p.p90)}</td>
    </>
  );
}

function SelectedRangeStats({ selected, horizonDays }: {
  selected: RangeStatsSelected;
  horizonDays: number;
}) {
  return (
    <div>
      <p className="text-sm font-semibold mb-0.5">
        Range selecionado (±{selected.width_pct}%): distribuição em {horizonDays} dias
      </p>
      <p className="text-xs text-muted-foreground mb-2">
        p10 = cenário ruim, p50 = mediana, p90 = cenário bom — todos saíram do
        mesmo bootstrap, nenhum é previsão
      </p>
      <div className="overflow-x-auto">
        <table className="text-xs w-full">
          <thead>
            <tr className="text-muted-foreground border-b border-border/70">
              <th className="px-2 py-1 text-left font-medium">Métrica</th>
              <th className="px-2 py-1 text-right font-medium">p10</th>
              <th className="px-2 py-1 text-right font-medium">p50</th>
              <th className="px-2 py-1 text-right font-medium">p90</th>
            </tr>
          </thead>
          <tbody className="font-mono">
            <tr className="border-b border-border/50 transition-colors duration-150 hover:bg-muted/20">
              <td className="px-2 py-1.5 font-sans">Retorno líq. anualizado</td>
              <PctCells p={selected.net_return_ann_pct} />
            </tr>
            <tr className="border-b border-border/50 transition-colors duration-150 hover:bg-muted/20">
              <td className="px-2 py-1.5 font-sans">Fee APR capturado</td>
              <PctCells p={selected.fee_apr_captured_pct} />
            </tr>
            <tr className="border-b border-border/50 transition-colors duration-150 hover:bg-muted/20">
              <td className="px-2 py-1.5 font-sans">IL anualizado</td>
              <PctCells p={selected.il_ann_pct} />
            </tr>
            <tr className="border-b border-border/50 transition-colors duration-150 hover:bg-muted/20">
              <td className="px-2 py-1.5 font-sans">Tempo no range</td>
              <PctCells p={selected.time_in_range_pct} signed={false} />
            </tr>
          </tbody>
        </table>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-3 gap-3 text-xs border-t border-border/70 pt-3 mt-3">
        <MiniStat
          label={`Prob. de sair do range em ${horizonDays}d`}
          value={`${selected.prob_exit_horizon_pct.toFixed(1)}%`}
        />
        <MiniStat
          label="Rebalanceamentos (média · p90)"
          value={`${selected.rebalances.mean.toFixed(1)} · ${selected.rebalances.p90.toFixed(1)}`}
        />
        <MiniStat
          label="Custo de rebalancear (média · p90)"
          value={`${formatUSD(selected.rebalance_cost_usd.mean)} · ${formatUSD(selected.rebalance_cost_usd.p90)}`}
        />
      </div>

      {selected.skipped_min_order_mean > 0 && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3.5 text-xs text-amber-300 mt-3">
          Em média {selected.skipped_min_order_mean.toFixed(1)} ajustes de
          hedge por caminho ficaram abaixo da ordem mínima e foram pulados —
          hedge degradado neste capital.
        </div>
      )}
    </div>
  );
}

// ── 8c. Regimes históricos ────────────────────────────────────────────

function RegimeStatsTable({ regimes, selectedKey, asset }: {
  regimes: RegimeStat[];
  selectedKey: string;
  asset: string;
}) {
  if (regimes.length === 0) return null;
  return (
    <div>
      <p className="text-sm font-semibold mb-0.5">Mesmo range, outros regimes</p>
      <p className="text-xs text-muted-foreground mb-2">
        Os números-chave re-calculados em cada janela histórica disponível
      </p>
      <div className="overflow-x-auto">
        <table className="text-xs w-full">
          <thead>
            <tr className="text-muted-foreground border-b border-border/70">
              <th className="px-2 py-1 text-left font-medium">Janela</th>
              <th className="px-2 py-1 text-right font-medium">{asset}</th>
              <th className="px-2 py-1 text-right font-medium">Retorno p50 (a.a.)</th>
              <th className="px-2 py-1 text-right font-medium">Tempo no range p50</th>
              <th className="px-2 py-1 text-right font-medium">Prob. sair</th>
            </tr>
          </thead>
          <tbody className="font-mono">
            {regimes.map((r) => {
              const isSelected = r.key === selectedKey;
              return (
                <tr
                  key={r.key}
                  className={`border-b border-border/50 transition-colors duration-150 ${isSelected ? "bg-emerald-500/10" : "hover:bg-muted/20"}`}
                >
                  <td className="px-2 py-1.5">
                    <span className="font-sans">
                      {r.label}
                      {isSelected && (
                        <span className="ml-2 text-[10px] text-emerald-400 border border-emerald-500/30 rounded-full px-1.5 py-0.5">
                          selecionada
                        </span>
                      )}
                    </span>
                    <span className="block text-[10px] text-muted-foreground">
                      {r.days}d
                    </span>
                  </td>
                  <td className={`px-2 py-1.5 text-right ${signColor(r.asset_move_pct)}`}>
                    {fmtSignedPct(r.asset_move_pct, 1)}
                  </td>
                  <td className={`px-2 py-1.5 text-right ${signColor(r.net_return_ann_p50_pct)}`}>
                    {fmtSignedPct(r.net_return_ann_p50_pct, 1)}
                  </td>
                  <td className="px-2 py-1.5 text-right">
                    {r.time_in_range_p50_pct.toFixed(1)}%
                  </td>
                  <td className="px-2 py-1.5 text-right">
                    {r.prob_exit_horizon_pct.toFixed(1)}%
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ── 8d. Box de método (honestidade metodológica) ──────────────────────

function MethodBox({ resp }: { resp: RangeStatsResponse }) {
  const m = resp.method;
  const fetchedAt = new Date(resp.market.data_fetched_at);
  return (
    <div className="rounded-lg border border-border/70 bg-muted/20 p-4 text-[11px] text-muted-foreground space-y-1.5">
      <p className="font-medium text-foreground/80">Método</p>
      <p>{m.note}</p>
      <p className="font-mono">
        {m.kind} · {m.n_paths} caminhos · blocos de {m.block_len_days}d ·
        horizonte {m.horizon_days}d · seed {m.seed} · amostra{" "}
        {resp.market.sample_days}d
        {Number.isFinite(fetchedAt.getTime()) && (
          <> · dados de {fetchedAt.toLocaleString()}</>
        )}
      </p>
      {resp.market.data_notes.map((n) => (
        <p key={n}>⚠ {n}</p>
      ))}
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────────
// 9. Rodapé — disclaimer + fontes
// ──────────────────────────────────────────────────────────────────────

function FooterCard({ resp }: { resp: SimulationResponse }) {
  const fetchedAt = new Date(resp.market.data_fetched_at);
  return (
    <Card>
      <CardContent className="space-y-2 text-xs text-muted-foreground leading-relaxed">
        <p>{resp.disclaimer}</p>
        <p>
          Dados: Bybit (preço) · Hyperliquid (funding) · DeFiLlama (fees de
          pool)
          {Number.isFinite(fetchedAt.getTime()) && (
            <> · coletados em {fetchedAt.toLocaleString()}</>
          )}
        </p>
      </CardContent>
    </Card>
  );
}
