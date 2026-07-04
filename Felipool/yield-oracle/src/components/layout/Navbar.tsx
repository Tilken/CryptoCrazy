import Link from "next/link";

export function Navbar() {
  return (
    <header className="sticky top-0 z-50 border-b border-border/40 bg-background/80 backdrop-blur-xl">
      <div className="max-w-7xl mx-auto flex items-center justify-between h-16 px-6">
        <Link href="/portfolio" className="flex items-center gap-2">
          <div className="w-8 h-8 rounded-lg bg-emerald-600 flex items-center justify-center">
            <span className="text-white font-bold text-sm">F</span>
          </div>
          <span className="font-semibold text-lg tracking-tight">Felipool</span>
        </Link>

        <nav className="flex items-center gap-8 text-sm text-muted-foreground">
          <Link
            href="/portfolio"
            className="hover:text-foreground transition-colors"
          >
            Portfolio
          </Link>
          <Link
            href="/simulator"
            className="hover:text-foreground transition-colors"
          >
            Simulator
          </Link>
        </nav>
      </div>
    </header>
  );
}
