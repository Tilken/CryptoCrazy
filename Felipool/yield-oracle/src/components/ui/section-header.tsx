import { cn } from "@/lib/utils";

/**
 * SectionHeader — cabeçalho padrão de seção/página.
 * Eyebrow (label técnica emerald) + título tracking-tight + descrição.
 *
 * Uso: <SectionHeader eyebrow="Ferramentas" title="Dois instrumentos, uma decisão"
 *        description="..." align="center" />
 */
export function SectionHeader({
  eyebrow,
  title,
  description,
  align = "left",
  as: Heading = "h2",
  className,
}: {
  eyebrow?: React.ReactNode;
  title: React.ReactNode;
  description?: React.ReactNode;
  align?: "left" | "center";
  /** Elemento do título (h1/h2/h3) — default h2. */
  as?: "h1" | "h2" | "h3";
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex max-w-2xl flex-col gap-3",
        align === "center" && "mx-auto items-center text-center",
        className
      )}
    >
      {eyebrow != null && (
        <span className="text-label text-primary">{eyebrow}</span>
      )}
      <Heading
        className={cn(
          "font-semibold tracking-tight text-balance",
          Heading === "h1" ? "text-3xl" : "text-xl sm:text-2xl"
        )}
      >
        {title}
      </Heading>
      {description != null && (
        <p className="text-sm leading-relaxed text-muted-foreground sm:text-base">
          {description}
        </p>
      )}
    </div>
  );
}
