"use client";

import Link from "next/link";
import { ConnectButton } from "@/components/web3/ConnectButton";

export function Navbar() {
  return (
    <header className="sticky top-0 z-50 border-b border-border/40 bg-background/80 backdrop-blur-xl">
      <div className="max-w-7xl mx-auto flex items-center justify-between h-16 px-6">
        <Link href="/" className="flex items-center gap-2">
          <div className="w-8 h-8 rounded-lg bg-indigo-600 flex items-center justify-center">
            <span className="text-white font-bold text-sm">YO</span>
          </div>
          <span className="font-semibold text-lg tracking-tight">
            YieldOracle
          </span>
        </Link>

        <nav className="hidden md:flex items-center gap-8 text-sm text-muted-foreground">
          <Link
            href="/dashboard"
            className="hover:text-foreground transition-colors"
          >
            Dashboard
          </Link>
          <Link
            href="/portfolio"
            className="hover:text-foreground transition-colors"
          >
            Portfolio
          </Link>
          <span className="text-muted-foreground/40 cursor-default">Docs</span>
        </nav>

        <ConnectButton />
      </div>
    </header>
  );
}
