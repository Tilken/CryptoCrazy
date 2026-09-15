import { cn } from "@/lib/utils";

/**
 * ChainDot — identidade de chain como dot discreto de 6-8px.
 * Nunca logos grandes: a chain é metadado, não protagonista.
 *
 * Uso: <ChainDot chain="base" />            → dot + "Base"
 *      <ChainDot chain="solana" hideName /> → só o dot (tooltip via title)
 *      <ChainDot chain="arbitrum" size="sm" className="text-muted-foreground" />
 */

export type ChainId = "base" | "arbitrum" | "ethereum" | "solana";

export const CHAINS: Record<
  ChainId,
  { name: string; style: React.CSSProperties }
> = {
  base: { name: "Base", style: { background: "var(--chain-base)" } },
  arbitrum: {
    name: "Arbitrum",
    style: { background: "var(--chain-arbitrum)" },
  },
  ethereum: {
    name: "Ethereum",
    style: { background: "var(--chain-ethereum)" },
  },
  solana: {
    name: "Solana",
    style: {
      background:
        "linear-gradient(135deg, var(--chain-solana-a), var(--chain-solana-b))",
    },
  },
};

export function ChainDot({
  chain,
  hideName = false,
  size = "md",
  className,
}: {
  chain: ChainId;
  hideName?: boolean;
  /** md = 8px (padrão), sm = 6px (tabelas densas) */
  size?: "sm" | "md";
  className?: string;
}) {
  const c = CHAINS[chain];
  return (
    <span
      title={hideName ? c.name : undefined}
      className={cn(
        "inline-flex items-center gap-1.5 text-xs text-muted-foreground",
        className
      )}
    >
      <span
        aria-hidden
        className={cn(
          "shrink-0 rounded-full",
          size === "sm" ? "size-1.5" : "size-2"
        )}
        style={c.style}
      />
      {hideName ? <span className="sr-only">{c.name}</span> : c.name}
    </span>
  );
}
