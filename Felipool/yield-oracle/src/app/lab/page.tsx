"use client";

/**
 * /lab — Strategy Lab: varredura de range × hedge ratio com testes de robustez.
 *
 * Diferença para /simulator: o simulador roda UM config; aqui varremos o
 * espaço inteiro e mostramos, junto com o vencedor, as medidas de o quanto
 * ele é frágil (DSR, PBO, dispersão entre regimes, banda do ótimo).
 *
 * A bateria é pesada (centenas de configs + bootstrap), então roda sob
 * demanda no botão — não a cada tecla.
 */
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  Card, CardContent, CardDescription, CardHeader, CardTitle,
} from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import {
  fetchLabMeta, runLab, isAbortError,
  type LabMeta, type LabRequest, type LabResponse, type Cell, type LvrCurvePoint,
  type BootstrapPoint, type Segment, type Scenario,
} from "@/services/lab-api";
import {
  fetchSimulatorMeta, type SimulatorMeta, type PairMeta,
} from "@/services/simulator-api";

const GREEN = "rgb(16, 185, 129)";
const BLUE = "rgb(125, 165, 208)";
const AMBER = "rgba(251, 191, 36, 0.8)";

function errMsg(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

function signColor(v: number): string {
  if (v > 0) return "text-emerald-400";
  if (v < 0) return "text-red-400";
  return "text-foreground";
}

function pct(v: number, d = 2): string {
  return `${v >= 0 ? "+" : ""}${v.toFixed(d)}%`;
}

export default function LabPage() {
  const [meta, setMeta] = useState<LabMeta | null>(null);
  const [simMeta, setSimMeta] = useState<SimulatorMeta | null>(null);
  const [req, setReq] = useState<LabRequest | null>(null);
  const [resp, setResp] = useState<LabResponse | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const ac = new AbortController();
    void (async () => {
      try {
        const [m, sm] = await Promise.all([
          fetchLabMeta(ac.signal),
          fetchSimulatorMeta(ac.signal),
        ]);
        setMeta(m);
        setSimMeta(sm);
        setReq(m.defaults);
      } catch (e) {
        if (!isAbortError(e)) setError(errMsg(e));
      }
    })();
    return () => ac.abort();
  }, []);

  const pairMeta: PairMeta | null = useMemo(() => {
    if (!simMeta || !req) return null;
    return simMeta.pairs.find((p) => p.key === req.pair) ?? null;
  }, [simMeta, req]);

  const run = useCallback(async () => {
    if (!req) return;
    abortRef.current?.abort();
    const ac = new AbortController();
    abortRef.current = ac;
    setRunning(true);
    setError(null);
    try {
      setResp(await runLab(req, ac.signal));
    } catch (e) {
      if (!isAbortError(e)) setError(errMsg(e));
    } finally {
      if (!ac.signal.aborted) setRunning(false);
    }
  }, [req]);

  const update = (patch: Partial<LabRequest>) =>
    setReq((r) => (r ? { ...r, ...patch } : r));

  if (!meta || !req) {
    return (
      <main className="mx-auto max-w-7xl px-6 py-10 space-y-4">
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-64 w-full" />
        {error && <p className="text-sm text-red-400">{error}</p>}
      </main>
    );
  }

  return (
    <main className="mx-auto max-w-7xl px-6 py-10 space-y-6">
      <header className="space-y-2">
        <h1 className="text-3xl font-semibold tracking-tight">Strategy Lab</h1>
        <p className="text-sm text-muted-foreground max-w-3xl">
          Varredura de <strong>todos os ranges</strong> (simétricos e assimétricos)
          × <strong>hedge ratio de 0% a 100%</strong>, sobre os dados reais do pool.
          Cada resultado vem acompanhado do quanto ele é frágil: bandas de bootstrap,
          estabilidade entre regimes, DSR e PBO. Ferramenta de medição — não recomenda
          nada e não toca capital.
        </p>
      </header>

      <Controls
        meta={meta} req={req} pairMeta={pairMeta} running={running}
        pairs={simMeta?.pairs.map((p) => p.key) ?? []}
        onUpdate={update} onRun={run}
      />

      {error && (
        <Card className="border-red-500/40">
          <CardContent className="py-4 text-sm text-red-400">{error}</CardContent>
        </Card>
      )}

      {running && !resp && <Skeleton className="h-96 w-full" />}

      {resp && (
        <div className="space-y-6">
          <VerdictCard resp={resp} />
          <LvrCard resp={resp} />
          <HedgeCurveCard resp={resp} />
          <ComparisonCard resp={resp} />
          <DynamicHedgeCard resp={resp} />
          <SurfaceCard resp={resp} />
          <AsymmetricCard resp={resp} />
          <ScenariosCard resp={resp} />
          <RegimesCard resp={resp} />
          <RobustnessCard resp={resp} />
          <p className="text-xs text-muted-foreground border-t border-border pt-4">
            {resp.disclaimer}
          </p>
        </div>
      )}
    </main>
  );
}

// ───────────────────────── controles ─────────────────────────

function Controls({ meta, req, pairMeta, pairs, running, onUpdate, onRun }: {
  meta: LabMeta;
  req: LabRequest;
  pairMeta: PairMeta | null;
  pairs: string[];
  running: boolean;
  onUpdate: (patch: Partial<LabRequest>) => void;
  onRun: () => void;
}) {
  const pools = pairMeta?.pools ?? [];
  const windows = pools.find((p) => p.key === req.pool)?.windows ?? [];

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Parâmetros da bateria</CardTitle>
        <CardDescription>
          {meta.widths_pct.length} larguras simétricas × {meta.hedge_ratios.length} hedge
          ratios (+ grade assimétrica) = centenas de configs por rodada.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Par">
            <Select value={req.pair} onValueChange={(v) => onUpdate({ pair: v })}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                {pairs.map((p) => (
                  <SelectItem key={p} value={p}>{p}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          <Field label="Pool">
            <Select value={req.pool} onValueChange={(v) => onUpdate({ pool: v })}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                {pools.map((p) => (
                  <SelectItem key={p.key} value={p.key}>{p.label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          <Field label="Janela">
            <Select value={req.window} onValueChange={(v) => onUpdate({ window: v })}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                {windows.map((w) => (
                  <SelectItem key={w.key} value={w.key}>
                    {w.label} ({w.days}d, {pct(w.asset_move_pct, 1)})
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          <Field label="Capital (USD)">
            <Input
              type="number" value={req.capital_usd} min={10}
              onChange={(e) => onUpdate({ capital_usd: Number(e.target.value) || 10 })}
            />
          </Field>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field
            label="LP médio do pool (±%)"
            hint="Base do apyBase. Define quanto cada range captura de fee."
          >
            <Input
              type="number" value={req.concentration_ref_pct} min={0} max={100} step={0.5}
              onChange={(e) =>
                onUpdate({ concentration_ref_pct: Number(e.target.value) || 0 })}
            />
          </Field>
          <Field label="Caminhos bootstrap">
            <Input
              type="number" value={req.n_paths} min={50} max={400} step={50}
              onChange={(e) => onUpdate({ n_paths: Number(e.target.value) || 150 })}
            />
          </Field>
          <Field label="Horizonte (dias)">
            <Input
              type="number" value={req.horizon_days} min={30} max={365} step={30}
              onChange={(e) => onUpdate({ horizon_days: Number(e.target.value) || 180 })}
            />
          </Field>
          <Field label="Segmento de regime (dias)">
            <Input
              type="number" value={req.segment_days} min={45} max={180} step={15}
              onChange={(e) => onUpdate({ segment_days: Number(e.target.value) || 90 })}
            />
          </Field>
        </div>

        <div className="flex items-center gap-3 flex-wrap">
          <Button onClick={onRun} disabled={running}>
            {running ? "Rodando bateria…" : "Rodar bateria"}
          </Button>
          <label className="flex items-center gap-2 text-sm text-muted-foreground">
            <input
              type="checkbox" checked={req.include_asymmetric}
              onChange={(e) => onUpdate({ include_asymmetric: e.target.checked })}
            />
            incluir ranges assimétricos
          </label>
        </div>
      </CardContent>
    </Card>
  );
}

function Field({ label, hint, children }: {
  label: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <div className="space-y-1.5">
      <label className="text-xs font-medium text-muted-foreground">{label}</label>
      {children}
      {hint && <p className="text-[11px] text-muted-foreground/70">{hint}</p>}
    </div>
  );
}

// ───────────────────────── veredito ─────────────────────────

function VerdictCard({ resp }: { resp: LabResponse }) {
  const { best, comparison, robustness, regimes } = resp;
  const partialWins = comparison.partial_beats_naked && comparison.partial_beats_full;
  const dsr = robustness.dsr.dsr;
  const pbo = robustness.pbo.pbo;
  const survives = dsr !== null && dsr > 0.95 && pbo !== null && pbo < 0.5;

  return (
    <Card className={survives ? "border-emerald-500/40" : "border-amber-500/40"}>
      <CardHeader>
        <CardTitle className="text-base">
          Veredito — {resp.n_configs_tested} configs testados em {resp.window_days} dias
        </CardTitle>
        <CardDescription>
          {resp.market.pool_label} · {resp.market.window.label} · ativo{" "}
          {pct(resp.market.window.asset_move_pct, 1)} no período
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Stat
            label="Melhor config (Sharpe)"
            value={`${best.by_sharpe.range.label} · h=${(best.by_sharpe.hedge_ratio * 100).toFixed(0)}%`}
            sub={pct(best.by_sharpe.annualized_pct)}
            subClass={signColor(best.by_sharpe.annualized_pct)}
          />
          <Stat
            label="Hedge parcial bate os dois extremos?"
            value={partialWins ? "Sim" : "Não"}
            subClass={partialWins ? "text-emerald-400" : "text-red-400"}
            sub={partialWins ? "há ótimo interior" : "o ótimo está num extremo (0% ou 100%)"}
          />
          <Stat
            label="DSR"
            value={dsr === null ? "—" : dsr.toFixed(3)}
            sub={dsr !== null && dsr > 0.95 ? "sobrevive ao multiple testing" : "não sobrevive"}
            subClass={dsr !== null && dsr > 0.95 ? "text-emerald-400" : "text-red-400"}
          />
          <Stat
            label="PBO"
            value={pbo === null ? "—" : pbo.toFixed(2)}
            sub={pbo !== null && pbo < 0.5 ? "seleção com sinal OOS" : "seleção sem informação"}
            subClass={pbo !== null && pbo < 0.5 ? "text-emerald-400" : "text-red-400"}
          />
        </div>

        {regimes.available && regimes.note && (
          <p className="text-sm text-muted-foreground">
            <strong className="text-foreground">Regimes:</strong> {regimes.note}
          </p>
        )}

        {resp.warnings.length > 0 && (
          <ul className="space-y-1.5 border-t border-border pt-3">
            {resp.warnings.map((w, i) => (
              <li key={i} className="text-sm text-amber-300/90 flex gap-2">
                <span aria-hidden>!</span>
                <span>{w}</span>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

function Stat({ label, value, sub, subClass = "" }: {
  label: string;
  value: string;
  sub?: string;
  subClass?: string;
}) {
  return (
    <div>
      <p className="text-[11px] uppercase tracking-wide text-muted-foreground">{label}</p>
      <p className="text-lg font-semibold tabular-nums mt-0.5">{value}</p>
      {sub && <p className={`text-xs mt-0.5 ${subClass}`}>{sub}</p>}
    </div>
  );
}

// ───────────────────── fees vs LVR ─────────────────────

function LvrCard({ resp }: { resp: LabResponse }) {
  const l = resp.lvr;

  const chart = useMemo(() => {
    const pts = [...(l?.curve ?? [])].sort((a, b) => a.width_pct - b.width_pct);
    if (pts.length < 2) return null;
    const W = 760, H = 200;
    const xs = pts.map((p) => p.width_pct);
    const xMin = Math.min(...xs), xMax = Math.max(...xs);
    const span = xMax - xMin || 1;
    const ys = pts.flatMap((p) => [p.fee_apr_pct, p.lvr_ann_pct, p.net_pct]);
    const lo = Math.min(0, ...ys), hi = Math.max(0, ...ys);
    const pad = Math.max((hi - lo) * 0.08, 1);
    const yLo = lo - pad, yHi = hi + pad, range = yHi - yLo || 1;
    const x = (w: number) => ((w - xMin) / span) * W;
    const y = (v: number) => H - ((v - yLo) / range) * H;
    const line = (f: (p: LvrCurvePoint) => number) =>
      pts.map((p) => `${x(p.width_pct)},${y(f(p))}`).join(" ");
    return {
      W, H, zeroY: y(0), pts,
      fee: line((p) => p.fee_apr_pct),
      lvr: line((p) => p.lvr_ann_pct),
      net: line((p) => p.net_pct),
    };
  }, [l?.curve]);

  if (!l) return null;
  const ok = l.profitable_by_construction;

  return (
    <Card className={ok ? "border-emerald-500/40" : "border-red-500/40"}>
      <CardHeader>
        <CardTitle className="text-base">Fees vs LVR — o pool paga o que sangra?</CardTitle>
        <CardDescription>
          <strong>LVR (loss-versus-rebalancing)</strong> é o que o LP perde para o
          arbitrador <em>depois</em> de tirar a direção — a diferença entre manter
          a mesma carteira negociando no mercado e deixá-la no pool. É custo{" "}
          <strong>estrutural</strong>: hedge NÃO remove, porque não é exposição
          direcional. Na prática o LP vende a perna flutuante de um variance swap.
          Teoria: Milionis, Moallemi, Roughgarden &amp; Zhang (2022), arXiv:2208.06046.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Stat label="Volatilidade realizada (σ)"
                value={`${l.sigma_ann_pct.toFixed(0)}%`}
                sub={`${l.n_days} dias · LVR full-range = σ²/8 = ${l.lvr_full_range_pct.toFixed(2)}%`} />
          <Stat label="Fee APR do pool"
                value={`${l.fee_apr_pct.toFixed(1)}%`}
                subClass="text-emerald-400"
                sub="apyBase do LP médio" />
          <Stat label="LVR na mesma concentração"
                value={`${l.lvr_at_ref_pct.toFixed(1)}%`}
                subClass="text-red-400"
                sub={`(σ²/8)·E, E=${l.concentration_ref.toFixed(1)} em ±${(l.concentration_ref_half_width * 100).toFixed(1)}%`} />
          <Stat label="NET (fee − LVR)"
                value={pct(l.net_at_ref_pct, 1)}
                subClass={ok ? "text-emerald-400" : "text-red-400"}
                sub={ok ? "LP lucra por construção" : "LP sangra por construção"} />
        </div>

        <div className={`rounded-lg border p-3 text-sm ${
          ok ? "border-emerald-500/30 bg-emerald-500/5"
             : "border-red-500/30 bg-red-500/5"}`}>
          {ok ? (
            <p>
              As fees deste pool cobrem o LVR:{" "}
              <strong>{l.fee_apr_pct.toFixed(1)}%</strong> contra{" "}
              <strong>{l.lvr_at_ref_pct.toFixed(1)}%</strong> — razão fee/LVR ={" "}
              <strong>{l.fee_over_lvr?.toFixed(2)}</strong>. O empate seria com o LP
              médio em <strong>±{l.breakeven_half_width_pct?.toFixed(1)}%</strong>:
              se o LP médio do pool for mais estreito que isso, o net vira negativo.
            </p>
          ) : (
            <p>
              As fees <strong>não</strong> cobrem o LVR:{" "}
              {l.fee_apr_pct.toFixed(1)}% contra {l.lvr_at_ref_pct.toFixed(1)}% —
              razão fee/LVR = <strong>{l.fee_over_lvr?.toFixed(2)}</strong>. Para
              empatar, o LP médio precisaria estar em{" "}
              <strong>±{l.breakeven_half_width_pct?.toFixed(1)}%</strong> (mais largo
              que os ±{(l.concentration_ref_half_width * 100).toFixed(1)}% assumidos).
              Nenhum ajuste de range conserta: concentração multiplica fee e LVR
              na mesma proporção.
            </p>
          )}
        </div>

        {chart && (
          <div>
            <p className="text-sm font-semibold mb-0.5">
              Fee, LVR e net × largura do range
            </p>
            <p className="text-xs text-muted-foreground mb-2 flex flex-wrap gap-x-4">
              <span className="inline-flex items-center gap-1.5">
                <span className="inline-block w-4 h-0.5" style={{ backgroundColor: GREEN }} />
                fee APR captado
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="inline-block w-4 h-0.5" style={{ backgroundColor: "rgb(248,113,113)" }} />
                LVR
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="inline-block w-4 h-0.5" style={{ backgroundColor: BLUE }} />
                net (fee − LVR)
              </span>
              <span>· já descontado o tempo fora de range</span>
            </p>
            <svg viewBox={`0 0 ${chart.W} ${chart.H}`} className="w-full h-auto"
                 preserveAspectRatio="none" style={{ maxHeight: 220 }}>
              <line x1={0} x2={chart.W} y1={chart.zeroY} y2={chart.zeroY}
                    stroke="rgba(148,163,184,0.45)" strokeWidth={1} strokeDasharray="4 4" />
              <polyline points={chart.fee} fill="none" stroke={GREEN} strokeWidth={2} />
              <polyline points={chart.lvr} fill="none" stroke="rgb(248,113,113)" strokeWidth={2} />
              <polyline points={chart.net} fill="none" stroke={BLUE} strokeWidth={2.5} />
            </svg>
            <div className="flex justify-between text-[11px] text-muted-foreground mt-1">
              {chart.pts.map((p) => (
                <span key={p.width_pct}>±{p.width_pct}%</span>
              ))}
            </div>
          </div>
        )}

        <div className="overflow-x-auto">
          <table className="w-full text-sm tabular-nums min-w-[620px]">
            <thead className="text-xs uppercase text-muted-foreground">
              <tr className="border-b border-border">
                <th className="text-left py-2">range</th>
                <th className="text-right">concentração</th>
                <th className="text-right">tempo em range</th>
                <th className="text-right">fee APR</th>
                <th className="text-right">LVR</th>
                <th className="text-right">net</th>
              </tr>
            </thead>
            <tbody>
              {l.curve.map((p) => (
                <tr key={p.width_pct} className="border-b border-border/50">
                  <td className="py-1.5">±{p.width_pct}%</td>
                  <td className="text-right text-muted-foreground">
                    {p.concentration.toFixed(1)}x
                  </td>
                  <td className="text-right text-muted-foreground">
                    {(p.time_in_range * 100).toFixed(0)}%
                  </td>
                  <td className="text-right text-emerald-400/80">
                    {p.fee_apr_pct.toFixed(1)}%
                  </td>
                  <td className="text-right text-red-400/80">
                    −{p.lvr_ann_pct.toFixed(1)}%
                  </td>
                  <td className={`text-right font-semibold ${signColor(p.net_pct)}`}>
                    {pct(p.net_pct, 1)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <ul className="space-y-1 border-t border-border pt-3">
          {l.notes.map((n, i) => (
            <li key={i} className="text-xs text-muted-foreground">· {n}</li>
          ))}
          <li className="text-xs text-muted-foreground">
            · Este net é <strong>antes</strong> dos custos de re-range e gás (que o
            backtest acima inclui): por isso o net sozinho sempre premia range
            estreito, e o backtest completo não.
          </li>
        </ul>
      </CardContent>
    </Card>
  );
}

// ───────────────────── curva de hedge ratio ─────────────────────

function HedgeCurveCard({ resp }: { resp: LabResponse }) {
  const boot = resp.hedge_curve.bootstrap;
  const win = resp.hedge_curve.window;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">
          Curva do hedge ratio — range {resp.focus_range.label}
        </CardTitle>
        <CardDescription>
          Retorno e Sharpe em função da fração de capital hedgeada. A banda é
          p10–p90 do bootstrap ({boot.n_paths ?? 0} caminhos × {boot.horizon_days ?? 0}d);
          a linha cheia é a janela real.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        {boot.available && boot.points.length > 1 ? (
          <HedgeChart points={boot.points} windowCurve={win} />
        ) : (
          <p className="text-sm text-muted-foreground">
            bootstrap indisponível: {boot.reason ?? "amostra insuficiente"}
          </p>
        )}

        {boot.optimal_hedge_ratio && (
          <div className="rounded-lg border border-border bg-muted/30 p-3 text-sm space-y-1">
            <p>
              <strong>Ótimo por Sharpe:</strong>{" "}
              {(boot.optimal_hedge_ratio.by_sharpe_p50 * 100).toFixed(0)}% — banda p10–p90{" "}
              {(boot.optimal_hedge_ratio.by_sharpe_band_p10_p90[0] * 100).toFixed(0)}% a{" "}
              {(boot.optimal_hedge_ratio.by_sharpe_band_p10_p90[1] * 100).toFixed(0)}%
            </p>
            <p className="text-muted-foreground">{boot.optimal_hedge_ratio.stability_note}</p>
          </div>
        )}

        <div className="overflow-x-auto">
          <table className="w-full text-sm tabular-nums min-w-[720px]">
            <thead className="text-xs uppercase text-muted-foreground">
              <tr className="border-b border-border">
                <th className="text-left py-2">hedge</th>
                <th className="text-right">ret. anual</th>
                <th className="text-right">Sharpe</th>
                <th className="text-right">max DD</th>
                <th className="text-right">fees</th>
                <th className="text-right">funding</th>
                <th className="text-right">IL/gamma</th>
                <th className="text-right">custos</th>
                <th className="text-right">P(&gt;0) boot</th>
              </tr>
            </thead>
            <tbody>
              {win.map((c, i) => (
                <tr key={c.hedge_ratio} className="border-b border-border/50">
                  <td className="py-1.5">{(c.hedge_ratio * 100).toFixed(0)}%</td>
                  <td className={`text-right ${signColor(c.annualized_pct)}`}>
                    {pct(c.annualized_pct)}
                  </td>
                  <td className="text-right">{c.sharpe.toFixed(2)}</td>
                  <td className="text-right text-muted-foreground">
                    {c.max_dd_pct.toFixed(1)}%
                  </td>
                  <td className="text-right text-emerald-400/80">
                    {pct(c.lp_fees_ann_pct)}
                  </td>
                  <td className="text-right text-emerald-400/80">
                    {pct(c.funding_ann_pct)}
                  </td>
                  <td className="text-right text-red-400/80">{pct(c.il_gamma_ann_pct)}</td>
                  <td className="text-right text-red-400/80">-{c.costs_ann_pct.toFixed(2)}%</td>
                  <td className="text-right text-muted-foreground">
                    {boot.points[i] ? `${boot.points[i].prob_positive_pct.toFixed(0)}%` : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </CardContent>
    </Card>
  );
}

function HedgeChart({ points, windowCurve }: {
  points: BootstrapPoint[];
  windowCurve: Cell[];
}) {
  const chart = useMemo(() => {
    const W = 800;
    const H = 260;
    const xs = points.map((p) => p.hedge_ratio);
    const xMin = Math.min(...xs);
    const xMax = Math.max(...xs);
    const span = xMax - xMin || 1;
    const ys = [
      ...points.flatMap((p) => [p.return_ann_pct.p10, p.return_ann_pct.p90, p.return_ann_pct.p50]),
      ...windowCurve.map((c) => c.annualized_pct),
    ];
    const lo = Math.min(0, ...ys);
    const hi = Math.max(0, ...ys);
    const pad = Math.max((hi - lo) * 0.08, 1);
    const yLo = lo - pad;
    const yHi = hi + pad;
    const yRange = yHi - yLo || 1;
    const x = (h: number) => ((h - xMin) / span) * W;
    const y = (v: number) => H - ((v - yLo) / yRange) * H;

    const band = [
      ...points.map((p) => `${x(p.hedge_ratio)},${y(p.return_ann_pct.p90)}`),
      ...[...points].reverse().map((p) => `${x(p.hedge_ratio)},${y(p.return_ann_pct.p10)}`),
    ].join(" ");
    const p50 = points.map((p) => `${x(p.hedge_ratio)},${y(p.return_ann_pct.p50)}`).join(" ");
    const real = windowCurve
      .map((c) => `${x(c.hedge_ratio)},${y(c.annualized_pct)}`)
      .join(" ");

    // Sharpe em eixo próprio (escala relativa) — só a forma importa.
    const shs = points.map((p) => p.sharpe.p50);
    const sLo = Math.min(...shs);
    const sHi = Math.max(...shs);
    const sRange = sHi - sLo || 1;
    const sharpeLine = points
      .map((p) => `${x(p.hedge_ratio)},${H - ((p.sharpe.p50 - sLo) / sRange) * H * 0.9 - 10}`)
      .join(" ");

    return { W, H, band, p50, real, sharpeLine, zeroY: y(0), yLo, yHi, x, points };
  }, [points, windowCurve]);

  return (
    <div>
      <p className="text-xs text-muted-foreground mb-2 flex flex-wrap gap-x-4 gap-y-1">
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block w-4 h-2 rounded-sm"
                style={{ backgroundColor: "rgba(16,185,129,0.18)" }} />
          retorno p10–p90 (bootstrap)
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block w-4 h-0.5" style={{ backgroundColor: GREEN }} />
          retorno p50
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block w-4 h-0.5" style={{ backgroundColor: BLUE }} />
          janela real
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block w-4 border-t border-dashed" style={{ borderColor: AMBER }} />
          Sharpe p50 (escala própria)
        </span>
      </p>
      <svg viewBox={`0 0 ${chart.W} ${chart.H}`} className="w-full h-auto"
           preserveAspectRatio="none" style={{ maxHeight: 280 }}>
        <polygon points={chart.band} fill="rgba(16,185,129,0.18)" />
        <line x1={0} x2={chart.W} y1={chart.zeroY} y2={chart.zeroY}
              stroke="rgba(148,163,184,0.45)" strokeWidth={1} strokeDasharray="4 4" />
        <polyline points={chart.p50} fill="none" stroke={GREEN} strokeWidth={2} />
        <polyline points={chart.real} fill="none" stroke={BLUE} strokeWidth={2} />
        <polyline points={chart.sharpeLine} fill="none" stroke={AMBER}
                  strokeWidth={1.5} strokeDasharray="5 4" />
      </svg>
      <div className="flex justify-between text-[11px] text-muted-foreground mt-1">
        {points.map((p) => (
          <span key={p.hedge_ratio}>{(p.hedge_ratio * 100).toFixed(0)}%</span>
        ))}
      </div>
      <p className="text-[11px] text-muted-foreground text-center mt-1">
        fração de capital hedgeada (short perp)
      </p>
    </div>
  );
}

// ───────────────────────── comparação ─────────────────────────

function ComparisonCard({ resp }: { resp: LabResponse }) {
  const c = resp.comparison;
  const rows: { label: string; ret: number; sharpe: number; dd: number; note: string }[] = [
    {
      label: "LP nua (hedge 0%)", ret: c.lp_naked.annualized_pct,
      sharpe: c.lp_naked.sharpe, dd: c.lp_naked.max_dd_pct,
      note: "exposição direcional cheia",
    },
    {
      label: `LP + hedge parcial (${(c.lp_partial_hedge.hedge_ratio * 100).toFixed(0)}%)`,
      ret: c.lp_partial_hedge.annualized_pct, sharpe: c.lp_partial_hedge.sharpe,
      dd: c.lp_partial_hedge.max_dd_pct, note: "melhor parcial por Sharpe",
    },
    {
      label: "LP + full hedge (100%)", ret: c.lp_full_hedge.annualized_pct,
      sharpe: c.lp_full_hedge.sharpe, dd: c.lp_full_hedge.max_dd_pct,
      note: "delta-neutro no entry",
    },
    {
      label: "Cash & carry (sem LP)", ret: c.cash_and_carry.annualized_pct,
      sharpe: c.cash_and_carry.sharpe, dd: c.cash_and_carry.max_dd_pct,
      note: "baseline sem gamma",
    },
  ];
  if (c.lp_dynamic_hedge) {
    rows.push({
      label: "LP + hedge DINÂMICO (regime)",
      ret: c.lp_dynamic_hedge.annualized_pct,
      sharpe: c.lp_dynamic_hedge.sharpe,
      dd: c.lp_dynamic_hedge.max_dd_pct,
      note: "state machine portada da v2",
    });
  }
  const best = Math.max(...rows.map((r) => r.ret));

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Crua vs parcial vs full vs carry</CardTitle>
        <CardDescription>
          Mesma janela, mesmo capital, mesmos custos — range {resp.focus_range.label}.
        </CardDescription>
      </CardHeader>
      <CardContent className="overflow-x-auto">
        <table className="w-full text-sm tabular-nums min-w-[560px]">
          <thead className="text-xs uppercase text-muted-foreground">
            <tr className="border-b border-border">
              <th className="text-left py-2">estratégia</th>
              <th className="text-right">retorno anual</th>
              <th className="text-right">Sharpe</th>
              <th className="text-right">max DD</th>
              <th className="text-left pl-4">nota</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.label}
                  className={`border-b border-border/50 ${r.ret === best ? "bg-emerald-500/5" : ""}`}>
                <td className="py-2">{r.label}</td>
                <td className={`text-right font-semibold ${signColor(r.ret)}`}>
                  {pct(r.ret)}
                </td>
                <td className="text-right">{r.sharpe.toFixed(2)}</td>
                <td className="text-right text-muted-foreground">{r.dd.toFixed(1)}%</td>
                <td className="pl-4 text-xs text-muted-foreground">{r.note}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </CardContent>
    </Card>
  );
}

// ───────────────────── hedge dinâmico ─────────────────────

function DynamicHedgeCard({ resp }: { resp: LabResponse }) {
  const d = resp.dynamic_hedge;
  if (!d) return null;
  if (!d.available) {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Hedge dinâmico (regime)</CardTitle>
          <CardDescription>indisponível: {d.reason}</CardDescription>
        </CardHeader>
      </Card>
    );
  }

  const c = d.comparison;
  const s = d.schedule;
  const v = d.variants;
  const b = d.bootstrap;
  const robust =
    d.regimes.positive_in_multiple_regimes &&
    (d.dsr.dsr ?? 0) > 0.95 &&
    (v.pbo_across_variants.pbo ?? 1) < 0.5;

  return (
    <Card className={robust ? "border-emerald-500/40" : "border-amber-500/40"}>
      <CardHeader>
        <CardTitle className="text-base">
          Hedge dinâmico — state machine de regime
        </CardTitle>
        <CardDescription>
          Porte do <code>hedge_monitor.py</code> da branch v2: 5 estados
          (FULL_SHORT → … → FULL_LONG), reavaliação periódica por 4 sinais
          (EMA, funding, momentum, Hurst), anti-whipsaw com cooldown +
          threshold de confiança. Mesma régua dos estáticos.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Stat
            label="Dinâmico (janela real)"
            value={pct(c.dynamic_ann_pct)}
            subClass={signColor(c.dynamic_ann_pct)}
            sub={`Sharpe ${d.window.sharpe.toFixed(2)} · DD ${d.window.max_dd_pct.toFixed(1)}%`}
          />
          <Stat
            label="Bate o melhor estático?"
            value={c.beats_best_static ? "Sim" : "Não"}
            subClass={c.beats_best_static ? "text-emerald-400" : "text-red-400"}
            sub={c.best_static_ann_pct !== null
              ? `melhor estático ${pct(c.best_static_ann_pct)} (h=${((c.best_static_hedge_ratio ?? 0) * 100).toFixed(0)}%)`
              : ""}
          />
          <Stat
            label="Positivo em múltiplos regimes?"
            value={d.regimes.positive_in_multiple_regimes ? "Sim" : "Não"}
            subClass={d.regimes.positive_in_multiple_regimes
              ? "text-emerald-400" : "text-red-400"}
            sub={`${d.regimes.n_regimes_positive}/${d.regimes.n_regimes} regimes · ${d.regimes.n_segments_positive}/${d.regimes.n_segments} segmentos`}
          />
          <Stat
            label="DSR / PBO (variantes)"
            value={`${d.dsr.dsr === null ? "—" : d.dsr.dsr.toFixed(3)} / ${
              v.pbo_across_variants.pbo?.toFixed(2) ?? "—"}`}
            subClass={robust ? "text-emerald-400" : "text-red-400"}
            sub={robust ? "sobrevive" : "não sobrevive"}
          />
        </div>

        <div className="rounded-lg border border-border bg-muted/30 p-3 text-sm space-y-1">
          <p className="font-semibold">O que a máquina realmente fez</p>
          <p className="text-muted-foreground">
            <strong className="text-foreground">{s.n_state_changes} trocas de
            estado</strong> em {s.n_days} dias · hedge médio{" "}
            {s.mean_hedge_ratio >= 0 ? "+" : ""}{s.mean_hedge_ratio.toFixed(2)} ·{" "}
            {s.pct_days_short.toFixed(0)}% dos dias short,{" "}
            {s.pct_days_long.toFixed(0)}% long, {s.pct_days_flat.toFixed(0)}% flat
          </p>
          <p className="text-muted-foreground">
            Bloqueios: {s.blocked_by_confidence} dias por confiança,{" "}
            {s.blocked_by_cooldown} por cooldown. Permanência:{" "}
            {Object.entries(s.dwell_pct)
              .map(([k, val]) => `${k} ${val.toFixed(0)}%`)
              .join(" · ")}
          </p>
          {s.n_state_changes <= 5 && (
            <p className="text-amber-300/90">
              Com {s.n_state_changes} decisões no período inteiro não existe
              amostra estatística — o resultado é anedota, não evidência,
              por melhor que pareça.
            </p>
          )}
        </div>

        {d.readings_sample.length > 0 && (
          <div className="overflow-x-auto">
            <p className="text-sm font-semibold mb-2">Trocas de estado</p>
            <table className="w-full text-sm tabular-nums min-w-[560px]">
              <thead className="text-xs uppercase text-muted-foreground">
                <tr className="border-b border-border">
                  <th className="text-left py-2">data</th>
                  <th className="text-left">novo estado</th>
                  <th className="text-right">score</th>
                  <th className="text-right">confiança</th>
                  <th className="text-right">hedge</th>
                </tr>
              </thead>
              <tbody>
                {d.readings_sample.map((r) => (
                  <tr key={r.date} className="border-b border-border/50">
                    <td className="py-1.5 text-muted-foreground">{r.date}</td>
                    <td className="font-medium">{r.state}</td>
                    <td className={`text-right ${signColor(r.score)}`}>
                      {r.score.toFixed(3)}
                    </td>
                    <td className="text-right">{(r.confidence * 100).toFixed(0)}%</td>
                    <td className="text-right">
                      {r.hedge_ratio >= 0 ? "+" : ""}{(r.hedge_ratio * 100).toFixed(0)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {b.available && (
          <div className="overflow-x-auto">
            <p className="text-sm font-semibold mb-1">
              Bootstrap — dinâmico vs estáticos nos mesmos caminhos
            </p>
            <p className="text-xs text-muted-foreground mb-2">
              {b.n_paths} caminhos × {b.horizon_days}d (mais {b.warmup_days}d de
              aquecimento dos sinais, descartados do resultado).
            </p>
            <table className="w-full text-sm tabular-nums min-w-[560px]">
              <thead className="text-xs uppercase text-muted-foreground">
                <tr className="border-b border-border">
                  <th className="text-left py-2">estratégia</th>
                  <th className="text-right">p10</th>
                  <th className="text-right">p50</th>
                  <th className="text-right">p90</th>
                  <th className="text-right">P(&gt;0)</th>
                </tr>
              </thead>
              <tbody>
                <tr className="border-b border-border/50 bg-emerald-500/5">
                  <td className="py-1.5 font-medium">Dinâmico</td>
                  <td className={`text-right ${signColor(b.dynamic.p10)}`}>
                    {pct(b.dynamic.p10)}
                  </td>
                  <td className={`text-right ${signColor(b.dynamic.p50)}`}>
                    {pct(b.dynamic.p50)}
                  </td>
                  <td className={`text-right ${signColor(b.dynamic.p90)}`}>
                    {pct(b.dynamic.p90)}
                  </td>
                  <td className="text-right">
                    {b.dynamic.prob_positive_pct.toFixed(0)}%
                  </td>
                </tr>
                {Object.entries(b.static).map(([k, val]) => (
                  <tr key={k} className="border-b border-border/50">
                    <td className="py-1.5 text-muted-foreground">
                      Estático {k}
                    </td>
                    <td className={`text-right ${signColor(val.p10)}`}>{pct(val.p10)}</td>
                    <td className={`text-right ${signColor(val.p50)}`}>{pct(val.p50)}</td>
                    <td className={`text-right ${signColor(val.p90)}`}>{pct(val.p90)}</td>
                    <td className="text-right">{val.prob_positive_pct.toFixed(0)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="text-xs text-muted-foreground mt-2">
              O dinâmico bate a LP nua em {b.beats_naked_pct.toFixed(0)}% dos
              caminhos e o full hedge em {b.beats_full_pct.toFixed(0)}%.
            </p>
          </div>
        )}

        {d.regimes.available && (
          <div className="overflow-x-auto">
            <p className="text-sm font-semibold mb-2">Por regime</p>
            <table className="w-full text-sm tabular-nums min-w-[680px]">
              <thead className="text-xs uppercase text-muted-foreground">
                <tr className="border-b border-border">
                  <th className="text-left py-2">período</th>
                  <th className="text-left">regime</th>
                  <th className="text-right">ativo</th>
                  <th className="text-right">dinâmico</th>
                  <th className="text-right">LP nua</th>
                  <th className="text-right">full hedge</th>
                  <th className="text-right">trocas</th>
                </tr>
              </thead>
              <tbody>
                {d.regimes.segments.map((seg) => (
                  <tr key={seg.key} className="border-b border-border/50">
                    <td className="py-1.5 text-xs text-muted-foreground">
                      {seg.start} → {seg.end}
                    </td>
                    <td><RegimeBadge regime={seg.regime} label={seg.regime_label} /></td>
                    <td className={`text-right ${signColor(seg.move_pct)}`}>
                      {pct(seg.move_pct, 1)}
                    </td>
                    <td className={`text-right font-semibold ${signColor(seg.dynamic.annualized_pct)}`}>
                      {pct(seg.dynamic.annualized_pct, 1)}
                    </td>
                    <td className={`text-right ${signColor(seg.naked_ann_pct)}`}>
                      {pct(seg.naked_ann_pct, 1)}
                    </td>
                    <td className={`text-right ${signColor(seg.full_hedge_ann_pct)}`}>
                      {pct(seg.full_hedge_ann_pct, 1)}
                    </td>
                    <td className="text-right text-muted-foreground">
                      {seg.schedule.n_state_changes}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="overflow-x-auto">
          <p className="text-sm font-semibold mb-1">
            Sensibilidade a parâmetro (anti-overfitting)
          </p>
          <p className="text-xs text-muted-foreground mb-2">
            As variantes existem para MEDIR se o resultado depende de acertar o
            parâmetro — não para escolher a melhor. O default é sempre o porte
            mecânico dos valores originais.
          </p>
          <table className="w-full text-sm tabular-nums min-w-[560px]">
            <thead className="text-xs uppercase text-muted-foreground">
              <tr className="border-b border-border">
                <th className="text-left py-2">variante</th>
                <th className="text-right">retorno anual</th>
                <th className="text-right">Sharpe</th>
                <th className="text-right">trocas</th>
              </tr>
            </thead>
            <tbody>
              {[...v.variants]
                .sort((a, b2) => b2.annualized_pct - a.annualized_pct)
                .map((row) => (
                  <tr key={row.variant}
                      className={`border-b border-border/50 ${row.is_default ? "bg-muted/40" : ""}`}>
                    <td className="py-1.5">
                      {row.variant}
                      {row.is_default && (
                        <span className="ml-2 text-[10px] uppercase text-muted-foreground">
                          default
                        </span>
                      )}
                    </td>
                    <td className={`text-right font-semibold ${signColor(row.annualized_pct)}`}>
                      {pct(row.annualized_pct)}
                    </td>
                    <td className="text-right">{row.sharpe.toFixed(2)}</td>
                    <td className="text-right text-muted-foreground">
                      {row.schedule.n_state_changes}
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
          <p className="text-xs text-muted-foreground mt-2">
            {v.tuning_sensitivity_note}
          </p>
        </div>

        {d.warnings.length > 0 && (
          <ul className="space-y-1.5 border-t border-border pt-3">
            {d.warnings.map((w, i) => (
              <li key={i} className="text-sm text-amber-300/90 flex gap-2">
                <span aria-hidden>!</span>
                <span>{w}</span>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

// ───────────────────── superfície range × hedge ─────────────────────

function SurfaceCard({ resp }: { resp: LabResponse }) {
  const cells = resp.surface_symmetric;
  const { ranges, ratios, get, lo, hi } = useMemo(() => {
    const ranges: string[] = [];
    const ratios: number[] = [];
    const map = new Map<string, Cell>();
    for (const c of cells) {
      if (!ranges.includes(c.range.label)) ranges.push(c.range.label);
      if (!ratios.includes(c.hedge_ratio)) ratios.push(c.hedge_ratio);
      map.set(`${c.range.label}|${c.hedge_ratio}`, c);
    }
    ratios.sort((a, b) => a - b);
    const vals = cells.map((c) => c.annualized_pct);
    return {
      ranges, ratios,
      get: (r: string, h: number) => map.get(`${r}|${h}`),
      lo: Math.min(...vals), hi: Math.max(...vals),
    };
  }, [cells]);

  const color = (v: number): string => {
    if (v >= 0) {
      const t = hi > 0 ? Math.min(v / hi, 1) : 0;
      return `rgba(16,185,129,${0.08 + t * 0.45})`;
    }
    const t = lo < 0 ? Math.min(v / lo, 1) : 0;
    return `rgba(248,113,113,${0.08 + t * 0.45})`;
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Superfície: largura do range × hedge ratio</CardTitle>
        <CardDescription>
          Retorno anualizado (%) na janela real. Verde &gt; 0, vermelho &lt; 0.
        </CardDescription>
      </CardHeader>
      <CardContent className="overflow-x-auto">
        <table className="text-xs tabular-nums w-full min-w-[640px]">
          <thead>
            <tr>
              <th className="text-left py-1.5 pr-3 text-muted-foreground font-medium">range</th>
              {ratios.map((h) => (
                <th key={h} className="text-center px-1 text-muted-foreground font-medium">
                  {(h * 100).toFixed(0)}%
                </th>
              ))}
              <th className="text-right pl-3 text-muted-foreground font-medium">t. em range</th>
            </tr>
          </thead>
          <tbody>
            {ranges.map((r) => {
              const ref = get(r, 1);
              return (
                <tr key={r}>
                  <td className="py-1 pr-3 whitespace-nowrap">{r}</td>
                  {ratios.map((h) => {
                    const c = get(r, h);
                    return (
                      <td key={h} className="text-center px-1 py-1"
                          style={{ backgroundColor: c ? color(c.annualized_pct) : undefined }}>
                        {c ? c.annualized_pct.toFixed(1) : "—"}
                      </td>
                    );
                  })}
                  <td className="text-right pl-3 text-muted-foreground">
                    {ref ? `${ref.time_in_range_pct.toFixed(0)}%` : "—"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <p className="text-[11px] text-muted-foreground mt-3">
          Colunas = fração hedgeada. {resp.fee_model.note}
        </p>
      </CardContent>
    </Card>
  );
}

// ───────────────────── assimétricos ─────────────────────

function AsymmetricCard({ resp }: { resp: LabResponse }) {
  const asym = useMemo(() => {
    const best = new Map<string, Cell>();
    for (const c of resp.matrix) {
      if (c.range.kind === "sym") continue;
      const cur = best.get(c.range.label);
      if (!cur || c.annualized_pct > cur.annualized_pct) best.set(c.range.label, c);
    }
    return [...best.values()].sort((a, b) => b.annualized_pct - a.annualized_pct).slice(0, 8);
  }, [resp.matrix]);

  if (asym.length === 0) {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Ranges assimétricos</CardTitle>
          <CardDescription>desligados nesta rodada</CardDescription>
        </CardHeader>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Ranges assimétricos</CardTitle>
        <CardDescription>
          Grade independente (down × up) + heurístico de estrutura.
          {resp.best.asymmetric_beats_symmetric
            ? " Nesta janela o melhor assimétrico BATE o melhor simétrico."
            : " Nesta janela o melhor assimétrico NÃO bate o melhor simétrico."}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 overflow-x-auto">
        {resp.asym_heuristic && (
          <p className="text-sm text-muted-foreground">
            <strong className="text-foreground">Heurístico:</strong>{" "}
            −{(resp.asym_heuristic.down * 100).toFixed(1)}% / +
            {(resp.asym_heuristic.up * 100).toFixed(1)}% (skew{" "}
            {resp.asym_heuristic.skew.toFixed(2)}) — fontes:{" "}
            {resp.asym_heuristic.down_source} / {resp.asym_heuristic.up_source}
          </p>
        )}
        <table className="w-full text-sm tabular-nums min-w-[560px]">
          <thead className="text-xs uppercase text-muted-foreground">
            <tr className="border-b border-border">
              <th className="text-left py-2">range</th>
              <th className="text-right">skew (up/down)</th>
              <th className="text-right">melhor hedge</th>
              <th className="text-right">retorno anual</th>
              <th className="text-right">Sharpe</th>
            </tr>
          </thead>
          <tbody>
            {asym.map((c) => (
              <tr key={c.range.label} className="border-b border-border/50">
                <td className="py-1.5">
                  {c.range.label}
                  {c.range.kind === "asym_heuristic" && (
                    <span className="ml-2 text-[10px] uppercase text-muted-foreground">
                      heurístico
                    </span>
                  )}
                </td>
                <td className="text-right text-muted-foreground">{c.range.skew.toFixed(2)}</td>
                <td className="text-right">{(c.hedge_ratio * 100).toFixed(0)}%</td>
                <td className={`text-right font-semibold ${signColor(c.annualized_pct)}`}>
                  {pct(c.annualized_pct)}
                </td>
                <td className="text-right">{c.sharpe.toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </CardContent>
    </Card>
  );
}

// ───────────────────── cenários ─────────────────────

function ScenariosCard({ resp }: { resp: LabResponse }) {
  const s = resp.scenarios;
  if (!s.available) {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Cenários</CardTitle>
          <CardDescription>indisponível: {s.reason}</CardDescription>
        </CardHeader>
      </Card>
    );
  }
  const items: { name: string; label: string; s: Scenario }[] = [
    { name: "pessimista", label: "Pessimista (p10)", s: s.pessimista },
    { name: "realista", label: "Realista (p50)", s: s.realista },
    { name: "otimista", label: "Otimista (p90)", s: s.otimista },
  ];

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Cenários pessimista / realista / otimista</CardTitle>
        <CardDescription>
          Percentis dos caminhos reamostrados — não são hipóteses de preço inventadas.
          P(retorno &gt; 0) = {s.prob_positive_pct.toFixed(1)}%
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-3">
          {items.map((it) => (
            <div key={it.name} className="rounded-lg border border-border p-3 space-y-1">
              <p className="text-xs uppercase tracking-wide text-muted-foreground">
                {it.label}
              </p>
              <p className={`text-2xl font-semibold tabular-nums ${signColor(it.s.annualized_pct)}`}>
                {pct(it.s.annualized_pct)}
              </p>
              <p className="text-xs text-muted-foreground">
                ativo {pct(it.s.asset_move_pct, 1)} no caminho · DD {it.s.max_dd_pct.toFixed(1)}%
              </p>
              <p className="text-xs text-muted-foreground">
                {it.s.time_in_range_pct.toFixed(0)}% do tempo em range ·{" "}
                {it.s.n_rebalances} re-ranges
              </p>
            </div>
          ))}
        </div>
        <p className="text-[11px] text-muted-foreground">{s.method}</p>
      </CardContent>
    </Card>
  );
}

// ───────────────────── regimes ─────────────────────

function RegimesCard({ resp }: { resp: LabResponse }) {
  const r = resp.regimes;
  if (!r.available) {
    return (
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Regimes</CardTitle>
          <CardDescription>indisponível: {r.reason}</CardDescription>
        </CardHeader>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Por regime — o ótimo se mantém?</CardTitle>
        <CardDescription>
          Segmentos contíguos classificados por drift/difusão (|t| ≥ 1 = tendência).
          Cada segmento é uma amostra independente.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="overflow-x-auto">
          <table className="w-full text-sm tabular-nums min-w-[720px]">
            <thead className="text-xs uppercase text-muted-foreground">
              <tr className="border-b border-border">
                <th className="text-left py-2">período</th>
                <th className="text-left">regime</th>
                <th className="text-right">ativo</th>
                <th className="text-right">vol</th>
                <th className="text-right">t</th>
                <th className="text-right">melhor h*</th>
                <th className="text-right">LP nua</th>
                <th className="text-right">full hedge</th>
                <th className="text-right">melhor</th>
              </tr>
            </thead>
            <tbody>
              {r.segments.map((s: Segment) => (
                <tr key={s.key} className="border-b border-border/50">
                  <td className="py-1.5 text-xs text-muted-foreground">
                    {s.start} → {s.end}
                  </td>
                  <td>
                    <RegimeBadge regime={s.regime} label={s.regime_label} />
                  </td>
                  <td className={`text-right ${signColor(s.move_pct)}`}>
                    {pct(s.move_pct, 1)}
                  </td>
                  <td className="text-right text-muted-foreground">
                    {s.vol_ann_pct.toFixed(0)}%
                  </td>
                  <td className="text-right text-muted-foreground">
                    {s.drift_t_stat.toFixed(2)}
                  </td>
                  <td className="text-right font-semibold">
                    {(s.best_hedge_ratio_by_return * 100).toFixed(0)}%
                  </td>
                  <td className={`text-right ${signColor(s.naked_ann_pct)}`}>
                    {pct(s.naked_ann_pct, 1)}
                  </td>
                  <td className={`text-right ${signColor(s.full_hedge_ann_pct)}`}>
                    {pct(s.full_hedge_ann_pct, 1)}
                  </td>
                  <td className={`text-right ${signColor(s.best_return_ann_pct)}`}>
                    {pct(s.best_return_ann_pct, 1)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="grid gap-3 sm:grid-cols-3">
          {(["bull", "range", "bear"] as const).map((k) => {
            const agg = r.by_regime[k];
            if (!agg) return null;
            return (
              <div key={k} className="rounded-lg border border-border p-3 text-sm space-y-1">
                <RegimeBadge regime={k} label={
                  k === "bull" ? "Alta" : k === "bear" ? "Baixa" : "Lateral"} />
                <p className="text-xs text-muted-foreground">
                  {agg.n_segments} segmento(s) · h* mediano{" "}
                  <strong className="text-foreground">
                    {(agg.median_best_hedge_ratio * 100).toFixed(0)}%
                  </strong>
                </p>
                <p className="text-xs text-muted-foreground">
                  nua {pct(agg.median_naked_ann_pct, 1)} · full{" "}
                  {pct(agg.median_full_hedge_ann_pct, 1)}
                </p>
                <p className="text-xs text-muted-foreground">
                  parcial bateu os dois extremos em {agg.n_partial_beats_both}/{agg.n_segments}
                </p>
              </div>
            );
          })}
        </div>

        {r.note && <p className="text-sm text-amber-300/90">{r.note}</p>}
      </CardContent>
    </Card>
  );
}

function RegimeBadge({ regime, label }: { regime: string; label: string }) {
  const cls = regime === "bull"
    ? "bg-emerald-500/15 text-emerald-300"
    : regime === "bear"
      ? "bg-red-500/15 text-red-300"
      : "bg-slate-500/15 text-slate-300";
  return (
    <span className={`inline-block rounded px-1.5 py-0.5 text-[11px] font-medium ${cls}`}>
      {label}
    </span>
  );
}

// ───────────────────── robustez ─────────────────────

function RobustnessCard({ resp }: { resp: LabResponse }) {
  const { dsr, pbo, n_trials, sharpe_std_across_trials_ann } = resp.robustness;
  const fm = resp.fee_model;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Robustez estatística e premissas</CardTitle>
        <CardDescription>
          O vencedor de uma varredura é, por construção, o mais contaminado por sorte.
          Estes dois testes medem o quanto.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="rounded-lg border border-border p-3 space-y-1">
            <p className="font-semibold">DSR — Deflated Sharpe Ratio</p>
            <p className="text-2xl tabular-nums">
              {dsr.dsr === null ? "—" : dsr.dsr.toFixed(3)}
            </p>
            <p className="text-xs text-muted-foreground">
              Corrigido por {n_trials} configs testados (dispersão de Sharpe entre eles:{" "}
              {sharpe_std_across_trials_ann.toFixed(2)} anualizado). O Sharpe esperado do
              melhor de {n_trials} sorteios aleatórios é{" "}
              {dsr.expected_max_sharpe_ann?.toFixed(2) ?? "—"}.
            </p>
            <p className="text-xs text-muted-foreground">
              Corte usual: &gt; 0.95. {dsr.note}
            </p>
          </div>
          <div className="rounded-lg border border-border p-3 space-y-1">
            <p className="font-semibold">PBO — Prob. of Backtest Overfitting</p>
            <p className="text-2xl tabular-nums">
              {pbo.pbo === null ? "—" : pbo.pbo.toFixed(2)}
            </p>
            <p className="text-xs text-muted-foreground">
              CSCV com {pbo.n_combinations} combinações de {pbo.n_blocks ?? 0} blocos.
              Degradação média IS→OOS do vencedor:{" "}
              {pbo.degradation_ann?.toFixed(2) ?? "—"} de Sharpe.
            </p>
            <p className="text-xs text-muted-foreground">
              &gt; 0.5 = o vencedor in-sample cai abaixo da mediana fora da amostra. {pbo.note}
            </p>
          </div>
        </div>

        <div className="rounded-lg border border-border bg-muted/30 p-3 space-y-1">
          <p className="font-semibold">Premissa de concentração de fees</p>
          <p className="text-xs text-muted-foreground">{fm.note}</p>
          {fm.without_adjustment && (
            <p className="text-xs text-muted-foreground">
              Sem o ajuste, o melhor seria{" "}
              <strong className="text-foreground">{fm.without_adjustment.best_range}</strong> com
              hedge {(fm.without_adjustment.best_hedge_ratio * 100).toFixed(0)}% (
              {pct(fm.without_adjustment.annualized_pct)}) —{" "}
              {fm.ranking_is_assumption_sensitive
                ? "o ranking MUDA com a premissa."
                : "o ranking não muda com a premissa."}
            </p>
          )}
        </div>

        <p className="text-xs text-muted-foreground">
          Dados: {resp.market.sources?.klines} · {resp.market.sources?.funding} ·{" "}
          {resp.market.sources?.fees} — coletados em{" "}
          {new Date(resp.market.data_fetched_at).toLocaleString("pt-BR")}.
        </p>
      </CardContent>
    </Card>
  );
}
