import { cn } from "@/lib/utils";

/**
 * Wordmark — logotipo tipográfico do Felipool.
 * "F" num quadrado emerald arredondado + nome em semibold tracking-tight.
 *
 * Uso: <Wordmark />  |  <Wordmark size="lg" />  |  <Wordmark hideName />
 */
const SIZES = {
  sm: { box: "size-6 rounded-[6px] text-[12px]", name: "text-sm" },
  md: { box: "size-7 rounded-lg text-sm", name: "text-[15px]" },
  lg: { box: "size-9 rounded-[10px] text-lg", name: "text-xl" },
} as const;

export function Wordmark({
  size = "md",
  hideName = false,
  className,
}: {
  size?: keyof typeof SIZES;
  hideName?: boolean;
  className?: string;
}) {
  const s = SIZES[size];
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <span
        aria-hidden
        className={cn(
          "flex items-center justify-center bg-primary font-semibold leading-none text-primary-foreground",
          "shadow-[0_0_16px_-4px] shadow-primary/40",
          s.box
        )}
      >
        F
      </span>
      {hideName ? (
        <span className="sr-only">Felipool</span>
      ) : (
        <span className={cn("font-semibold tracking-tight", s.name)}>
          Felipool
        </span>
      )}
    </span>
  );
}
