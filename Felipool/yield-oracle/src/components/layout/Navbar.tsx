import Link from "next/link";

export function Navbar() {
  return (
    <header className="sticky top-0 z-50 border-b border-border bg-background/80 backdrop-blur-xl">
      <div className="max-w-7xl mx-auto flex items-center justify-between h-14 px-6">
        <Link
          href="/portfolio"
          className="flex items-center gap-2.5 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40"
        >
          <div className="w-7 h-7 rounded-lg bg-emerald-500 flex items-center justify-center">
            <span className="text-emerald-950 font-semibold text-sm leading-none">
              F
            </span>
          </div>
          <span className="font-semibold text-[15px] tracking-tight">
            Felipool
          </span>
        </Link>

        <nav className="flex items-center gap-7 text-sm text-muted-foreground">
          <Link
            href="/portfolio"
            className="rounded-md transition-colors duration-150 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40"
          >
            Portfolio
          </Link>
          <Link
            href="/simulator"
            className="rounded-md transition-colors duration-150 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40"
          >
            Simulator
          </Link>
        </nav>
      </div>
    </header>
  );
}
