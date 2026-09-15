import { cn } from "@/lib/utils";

/**
 * StatBlock — a unidade de leitura do instrumento.
 * Label técnica uppercase em cima, valor em mono tabular embaixo.
 *
 * Uso: <StatBlock label="Net APR (p50)" value="+14.2%" tone="positive" />
 *      <StatBlock label="Pools" value="10" size="lg" hint="3 chains" />
 */
export function StatBlock({
  label,
  value,
  hint,
  tone = "default",
  size = "md",
  align = "left",
  className,
}: {
  label: React.ReactNode;
  value: React.ReactNode;
  /** Linha auxiliar abaixo do valor (contexto, unidade, comparação). */
  hint?: React.ReactNode;
  /** Cor semântica do valor: emerald p/ positivo, vermelho p/ negativo, âmbar p/ aviso. */
  tone?: "default" | "positive" | "negative" | "warning";
  /** md = 20px (grids densos) · lg = 30px (destaques) · xl = 36px (hero/faixas) */
  size?: "md" | "lg" | "xl";
  align?: "left" | "center" | "right";
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col gap-1",
        align === "center" && "items-center text-center",
        align === "right" && "items-end text-right",
        className
      )}
    >
      <span className="text-label text-muted-foreground">{label}</span>
      <span
        className={cn(
          "font-mono font-medium tracking-tight",
          size === "md" && "text-xl",
          size === "lg" && "text-3xl",
          size === "xl" && "text-4xl",
          tone === "positive" && "text-positive",
          tone === "negative" && "text-negative",
          tone === "warning" && "text-warning"
        )}
      >
        {value}
      </span>
      {hint != null && (
        <span className="text-xs text-muted-foreground">{hint}</span>
      )}
    </div>
  );
}
