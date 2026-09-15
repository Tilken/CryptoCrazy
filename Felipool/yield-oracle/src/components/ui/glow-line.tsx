import { cn } from "@/lib/utils";

/**
 * GlowLine — hairline com gradiente emerald sutil.
 * Divisor de destaque: usar com moderação (1-2 por página), onde a seção
 * merece ênfase. Para divisores comuns, use `border-t border-border`.
 *
 * Uso: <GlowLine />              → gradiente centrado
 *      <GlowLine from="left" />  → gradiente saindo da esquerda
 */
export function GlowLine({
  from = "center",
  className,
}: {
  from?: "left" | "center";
  className?: string;
}) {
  return (
    <div
      aria-hidden
      className={cn("h-px w-full", className)}
      style={{
        background:
          from === "left"
            ? "linear-gradient(90deg, oklch(0.75 0.15 165 / 45%), oklch(0.75 0.15 165 / 10%) 55%, oklch(1 0 0 / 6%))"
            : "linear-gradient(90deg, oklch(1 0 0 / 4%), oklch(0.75 0.15 165 / 40%) 50%, oklch(1 0 0 / 4%))",
      }}
    />
  );
}
