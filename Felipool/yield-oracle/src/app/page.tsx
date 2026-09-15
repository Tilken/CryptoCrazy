import Link from "next/link";
import { ArrowRight } from "lucide-react";

import { HonestyBadge, HonestySeal } from "@/components/brand/Honesty";
import { Wordmark } from "@/components/brand/Wordmark";
import { Button } from "@/components/ui/button";
import { ChainDot } from "@/components/ui/chain-dot";
import { GlowLine } from "@/components/ui/glow-line";
import { SectionHeader } from "@/components/ui/section-header";
import { StatBlock } from "@/components/ui/stat-block";

/* ────────────────────────────────────────────────────────────────────
   Arte do hero — a curva de trade-off (banda p10–p90 + p50) estilizada.
   SVG estático, fiel à forma real: côncava, cruzando o zero.
   ──────────────────────────────────────────────────────────────────── */
function HeroCurve() {
  return (
    <div
      aria-hidden
      className="pointer-events-none absolute inset-0 overflow-hidden"
      style={{
        maskImage:
          "radial-gradient(130% 100% at 50% 30%, black 50%, transparent 98%)",
        WebkitMaskImage:
          "radial-gradient(130% 100% at 50% 30%, black 50%, transparent 98%)",
      }}
    >
      <svg
        viewBox="0 0 1200 520"
        preserveAspectRatio="xMidYMax slice"
        className="absolute inset-x-0 bottom-0 h-full w-full"
      >
        <defs>
          <linearGradient id="fp-band" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="oklch(0.75 0.15 165)" stopOpacity="0.16" />
            <stop offset="70%" stopColor="oklch(0.75 0.15 165)" stopOpacity="0.05" />
            <stop offset="100%" stopColor="oklch(0.75 0.15 165)" stopOpacity="0.02" />
          </linearGradient>
          <linearGradient id="fp-p50" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="oklch(0.75 0.15 165)" stopOpacity="0.25" />
            <stop offset="55%" stopColor="oklch(0.75 0.15 165)" stopOpacity="0.75" />
            <stop offset="100%" stopColor="oklch(0.75 0.15 165)" stopOpacity="0.45" />
          </linearGradient>
        </defs>

        {/* linha do zero — a honestidade em forma de eixo */}
        <line
          x1="40"
          y1="310"
          x2="1160"
          y2="310"
          stroke="oklch(1 0 0 / 10%)"
          strokeWidth="1"
          strokeDasharray="2 6"
        />
        <text
          x="40"
          y="298"
          fontFamily="var(--font-mono)"
          fontSize="11"
          fill="oklch(0.68 0.018 252 / 60%)"
        >
          0
        </text>

        {/* banda p10–p90: a distribuição como forma orgânica */}
        <path
          d="M 40 356 C 200 312, 300 248, 430 202 C 570 154, 690 126, 800 118 C 930 110, 1050 118, 1160 132 L 1160 318 C 1050 302, 930 290, 810 294 C 700 298, 570 318, 430 356 C 300 392, 200 424, 40 436 Z"
          fill="url(#fp-band)"
        />
        {/* bordas p90 / p10 */}
        <path
          d="M 40 356 C 200 312, 300 248, 430 202 C 570 154, 690 126, 800 118 C 930 110, 1050 118, 1160 132"
          fill="none"
          stroke="oklch(0.75 0.15 165 / 20%)"
          strokeWidth="1"
        />
        <path
          d="M 40 436 C 200 424, 300 392, 430 356 C 570 318, 700 298, 810 294 C 930 290, 1050 302, 1160 318"
          fill="none"
          stroke="oklch(0.75 0.15 165 / 16%)"
          strokeWidth="1"
        />
        {/* mediana p50 */}
        <path
          d="M 40 400 C 200 378, 280 322, 400 276 C 540 224, 660 200, 780 194 C 920 188, 1050 202, 1160 224"
          fill="none"
          stroke="url(#fp-p50)"
          strokeWidth="2"
        />

        {/* rótulos de instrumento */}
        {[
          { y: 136, label: "p90", o: 0.55 },
          { y: 228, label: "p50", o: 0.85 },
          { y: 322, label: "p10", o: 0.55 },
        ].map((t) => (
          <text
            key={t.label}
            x="1128"
            y={t.y}
            fontFamily="var(--font-mono)"
            fontSize="11"
            fill={`oklch(0.75 0.15 165 / ${t.o})`}
          >
            {t.label}
          </text>
        ))}
      </svg>
    </div>
  );
}

/* Mini-visual do card Simulador: LP nua vs LP+hedge vs carry */
function SimCurves() {
  return (
    <svg viewBox="0 0 320 140" className="h-auto w-full" aria-hidden>
      <line
        x1="8"
        y1="100"
        x2="312"
        y2="100"
        stroke="oklch(1 0 0 / 8%)"
        strokeDasharray="2 5"
      />
      {/* carry (referência) */}
      <path
        d="M 8 100 L 312 80"
        fill="none"
        stroke="oklch(0.6 0.02 252 / 55%)"
        strokeWidth="1.5"
        strokeDasharray="4 4"
      />
      {/* LP nua (steel, volátil) */}
      <path
        d="M 8 100 C 50 90, 80 112, 120 106 C 165 99, 195 124, 240 112 C 268 105, 292 96, 312 92"
        fill="none"
        stroke="oklch(0.65 0.08 245 / 80%)"
        strokeWidth="1.5"
      />
      {/* LP + hedge (emerald, mais estável) */}
      <path
        d="M 8 100 C 65 92, 120 84, 170 72 C 220 60, 265 50, 312 42"
        fill="none"
        stroke="oklch(0.75 0.15 165)"
        strokeWidth="2"
      />
      <g fontFamily="var(--font-mono)" fontSize="9">
        <text x="238" y="38" fill="oklch(0.75 0.15 165)">
          LP + hedge
        </text>
        <text x="262" y="128" fill="oklch(0.65 0.08 245 / 85%)">
          LP nua
        </text>
        <text x="270" y="72" fill="oklch(0.6 0.02 252 / 70%)">
          carry
        </text>
      </g>
    </svg>
  );
}

/* Mini-visual do card Estatística de Range: leque p10/p50/p90 */
function FanChart() {
  return (
    <svg viewBox="0 0 320 140" className="h-auto w-full" aria-hidden>
      <path
        d="M 14 90 C 90 78, 180 52, 306 32 L 306 110 C 190 104, 90 96, 14 90 Z"
        fill="oklch(0.75 0.15 165 / 9%)"
      />
      <path
        d="M 14 90 C 90 78, 180 52, 306 32"
        fill="none"
        stroke="oklch(0.75 0.15 165 / 30%)"
        strokeWidth="1"
        strokeDasharray="3 4"
      />
      <path
        d="M 14 90 C 90 96, 190 102, 306 110"
        fill="none"
        stroke="oklch(0.75 0.15 165 / 25%)"
        strokeWidth="1"
        strokeDasharray="3 4"
      />
      <path
        d="M 14 90 C 100 84, 200 74, 306 64"
        fill="none"
        stroke="oklch(0.75 0.15 165)"
        strokeWidth="2"
      />
      <circle cx="14" cy="90" r="3" fill="oklch(0.75 0.15 165)" />
      <g fontFamily="var(--font-mono)" fontSize="9" fill="oklch(0.75 0.15 165 / 70%)">
        <text x="290" y="24">p90</text>
        <text x="290" y="58" fillOpacity="1">p50</text>
        <text x="290" y="126">p10</text>
      </g>
    </svg>
  );
}

/* ──────────────────────────────────────────────────────────────────── */

const PAIRS = [
  { pair: "cbBTC/USDC", chain: "base" },
  { pair: "ETH/USDC", chain: "arbitrum" },
  { pair: "SOL/USDC", chain: "solana" },
  { pair: "WBTC/USDC", chain: "arbitrum" },
] as const;

const PROTOCOLS = [
  "Uniswap v3",
  "Uniswap v4",
  "Aerodrome",
  "Orca",
  "Meteora DLMM",
] as const;

export default function Home() {
  return (
    <main>
      {/* ── 1 · HERO ─────────────────────────────────────────────── */}
      <section className="bg-blueprint relative border-b border-border">
        <HeroCurve />
        <div className="relative mx-auto flex min-h-[560px] max-w-7xl flex-col items-center justify-center px-6 py-24 text-center sm:py-32">
          <div className="animate-rise">
            <HonestyBadge />
          </div>
          <h1 className="animate-rise mt-8 max-w-3xl text-5xl font-semibold tracking-tight text-balance sm:text-6xl lg:text-7xl [animation-delay:80ms]">
            Meça antes de entrar.
          </h1>
          <p className="animate-rise mt-6 max-w-xl text-base leading-relaxed text-muted-foreground sm:text-lg [animation-delay:160ms]">
            Simulação estatística de LP concentrada + hedge sobre dados
            on-chain reais. Bootstrap de caminhos históricos, percentis
            honestos, custos incluídos.
          </p>
          <div className="animate-rise mt-10 flex flex-wrap items-center justify-center gap-3 [animation-delay:240ms]">
            <Button asChild size="lg" className="shadow-[0_0_32px_-8px] shadow-primary/50">
              <Link href="/simulator">
                Abrir o simulador
                <ArrowRight />
              </Link>
            </Button>
            <Button asChild size="lg" variant="outline">
              <Link href="/portfolio">Ver portfolio</Link>
            </Button>
          </div>
        </div>
      </section>

      {/* ── 2 · SELO DE HONESTIDADE ──────────────────────────────── */}
      <section className="mx-auto max-w-7xl px-6 py-20 sm:py-24">
        <SectionHeader
          eyebrow="O contrato com você"
          title="Três princípios, sem letra miúda"
          description="Um instrumento só serve se você confia na leitura. Estes princípios não são disclaimer — são o produto."
          align="center"
          className="animate-rise"
        />
        <HonestySeal className="animate-rise mt-12 [animation-delay:100ms]" />
      </section>

      <div className="mx-auto max-w-7xl px-6">
        <GlowLine />
      </div>

      {/* ── 3 · FERRAMENTAS ──────────────────────────────────────── */}
      <section className="mx-auto max-w-7xl px-6 py-20 sm:py-24">
        <SectionHeader
          eyebrow="Ferramentas"
          title="Dois instrumentos, uma decisão"
          description="Antes de travar capital num range, veja o que a história dos dados diz sobre ele — em distribuição, não em promessa."
          align="center"
          className="animate-rise"
        />

        <div className="animate-rise mt-12 grid gap-6 lg:grid-cols-2 [animation-delay:100ms]">
          {/* Card Simulador */}
          <Link
            href="/simulator"
            className="group flex flex-col rounded-xl border border-border bg-card/40 p-8 transition-all duration-200 hover:border-primary/30 hover:bg-card focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40"
          >
            <div className="flex items-center justify-between">
              <span className="text-label text-primary">Simulador</span>
              <ArrowRight className="size-4 text-muted-foreground transition-transform duration-200 group-hover:translate-x-1 group-hover:text-primary" />
            </div>
            <h3 className="mt-3 text-xl font-semibold tracking-tight">
              LP + hedge, com os custos na conta
            </h3>
            <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
              Monte a posição, escolha o hedge e compare LP nua vs LP com
              hedge vs carry puro sobre janelas históricas reais. Cenários de
              preço, breakeven de fees e cada custo — funding, gas, slippage —
              explícito na tela.
            </p>
            <div className="mt-8 rounded-lg border border-border/60 bg-background/40 p-4">
              <SimCurves />
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              {["Cenários de preço", "Breakeven", "LP vs hedge vs carry"].map(
                (t) => (
                  <span
                    key={t}
                    className="rounded-full border border-border px-2.5 py-1 text-xs text-muted-foreground"
                  >
                    {t}
                  </span>
                )
              )}
            </div>
          </Link>

          {/* Card Estatística de Range */}
          <Link
            href="/simulator"
            className="group flex flex-col rounded-xl border border-border bg-card/40 p-8 transition-all duration-200 hover:border-primary/30 hover:bg-card focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40"
          >
            <div className="flex items-center justify-between">
              <span className="text-label text-primary">
                Estatística de range
              </span>
              <ArrowRight className="size-4 text-muted-foreground transition-transform duration-200 group-hover:translate-x-1 group-hover:text-primary" />
            </div>
            <h3 className="mt-3 text-xl font-semibold tracking-tight">
              Não um número único — a distribuição
            </h3>
            <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
              Block bootstrap sobre caminhos históricos gera a curva de
              trade-off do seu range: p10, p50 e p90 do resultado. Você vê o
              cenário mediano e o pessimista antes de decidir — não a média
              que esconde os dois.
            </p>
            <div className="mt-8 rounded-lg border border-border/60 bg-background/40 p-4">
              <FanChart />
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              {["Block bootstrap", "Curva de trade-off", "p10 / p50 / p90"].map(
                (t) => (
                  <span
                    key={t}
                    className="rounded-full border border-border px-2.5 py-1 text-xs text-muted-foreground"
                  >
                    {t}
                  </span>
                )
              )}
            </div>
          </Link>
        </div>
      </section>

      {/* ── 4 · FAIXA MULTI-CHAIN ────────────────────────────────── */}
      <section className="border-y border-border bg-card/30">
        <div className="mx-auto max-w-7xl px-6 py-14">
          <div className="flex flex-col gap-10 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex gap-10 sm:gap-14">
              <StatBlock label="Pares" value="4" size="lg" />
              <StatBlock label="Pools" value="10" size="lg" />
              <StatBlock label="Chains" value="3" size="lg" />
            </div>
            <div className="flex flex-col gap-3">
              <div className="flex flex-wrap gap-2">
                {PAIRS.map((p) => (
                  <span
                    key={p.pair}
                    className="inline-flex items-center gap-2 rounded-full border border-border bg-background/50 px-3 py-1.5 font-mono text-xs"
                  >
                    <ChainDot chain={p.chain} hideName size="sm" />
                    {p.pair}
                  </span>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                <span className="flex flex-wrap gap-x-4 gap-y-1">
                  <ChainDot chain="base" />
                  <ChainDot chain="arbitrum" />
                  <ChainDot chain="solana" />
                </span>
                <span aria-hidden className="hidden h-3 w-px bg-border sm:block" />
                <span className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
                  {PROTOCOLS.map((p) => (
                    <span key={p}>{p}</span>
                  ))}
                </span>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ── 5 · RODAPÉ ───────────────────────────────────────────── */}
      <footer className="mx-auto max-w-7xl px-6 py-16">
        <div className="flex flex-col gap-10 md:flex-row md:items-start md:justify-between">
          <div className="flex flex-col gap-4">
            <Wordmark size="sm" />
            <p className="max-w-xs text-sm leading-relaxed text-muted-foreground">
              Construído para decidir com dados — não para decidir por você.
            </p>
          </div>
          <div className="flex flex-col gap-3">
            <span className="text-label text-muted-foreground">
              Fontes de dados
            </span>
            <p className="max-w-sm font-mono text-xs leading-relaxed text-muted-foreground">
              Bybit · Hyperliquid · DeFiLlama · pools on-chain
              (Uniswap, Aerodrome, Orca, Meteora)
            </p>
          </div>
        </div>
        <div className="mt-12 border-t border-border pt-8">
          <p className="max-w-3xl text-sm leading-relaxed text-muted-foreground">
            O Felipool é um instrumento de medição, não uma consultoria.
            Simulações usam dados históricos reais — e o futuro não assinou
            contrato com o passado. Percentis descrevem o que aconteceu, não
            o que vai acontecer. Nenhum resultado aqui é recomendação de
            investimento; a decisão, e o risco dela, são seus.
          </p>
        </div>
      </footer>
    </main>
  );
}
