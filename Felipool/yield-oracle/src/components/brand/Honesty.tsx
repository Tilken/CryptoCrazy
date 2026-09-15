import { cn } from "@/lib/utils";

/**
 * Selo de honestidade — o posicionamento do Felipool em 3 princípios.
 * Duas formas:
 *   <HonestyBadge />  — pill inline compacta (navbar, rodapés de card, hero)
 *   <HonestySeal />   — 3 pilares em cards hairline (seção da landing)
 */

export const HONESTY_PRINCIPLES = [
  {
    title: "Informação, não recomendação",
    description:
      "O Felipool mede. Distribuições, percentis e custos — nunca “entre agora”. A leitura do instrumento é sua.",
  },
  {
    title: "Dados reais e verificáveis",
    description:
      "Preços e funding da Bybit e Hyperliquid, fees da DeFiLlama, estado dos pools on-chain. Nada sintético, nada editado.",
  },
  {
    title: "Sem custódia. Você decide.",
    description:
      "Nenhum fundo passa por aqui. O Felipool não executa nada por você — ele só deixa a decisão mais nítida.",
  },
] as const;

export function HonestyBadge({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-2 rounded-full border border-border bg-card/60 px-3 py-1.5",
        "text-xs text-muted-foreground",
        className
      )}
    >
      <span
        aria-hidden
        className="size-1.5 shrink-0 rounded-full bg-primary shadow-[0_0_8px] shadow-primary/60"
      />
      Informação, não recomendação · Dados reais verificáveis · Você decide
    </span>
  );
}

export function HonestySeal({ className }: { className?: string }) {
  return (
    <div className={cn("grid gap-4 sm:grid-cols-3", className)}>
      {HONESTY_PRINCIPLES.map((p, i) => (
        <div
          key={p.title}
          className="rounded-xl border border-border bg-card/40 p-6 transition-colors duration-200 hover:border-primary/25"
        >
          <div className="mb-4 flex items-center gap-2.5">
            <span className="font-mono text-label text-primary/80">
              0{i + 1}
            </span>
            <span aria-hidden className="h-px flex-1 bg-border" />
          </div>
          <h3 className="text-sm font-semibold tracking-tight">{p.title}</h3>
          <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
            {p.description}
          </p>
        </div>
      ))}
    </div>
  );
}
