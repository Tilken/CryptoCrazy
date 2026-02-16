import Link from "next/link";
import { Button } from "@/components/ui/button";

export default function Home() {
  return (
    <main className="min-h-[calc(100vh-4rem)]">
      {/* Hero */}
      <section className="flex flex-col items-center justify-center text-center px-6 pt-32 pb-20">
        <div className="inline-flex items-center gap-2 rounded-full border border-border/60 bg-muted/50 px-4 py-1.5 text-xs text-muted-foreground mb-8">
          <span className="w-1.5 h-1.5 rounded-full bg-green-500" />
          Live on Arbitrum One
        </div>

        <h1 className="text-5xl md:text-7xl font-bold tracking-tight max-w-4xl leading-[1.1]">
          Data-Driven{" "}
          <span className="text-indigo-500">Liquidity Provisioning</span>
        </h1>

        <p className="mt-6 text-lg md:text-xl text-muted-foreground max-w-2xl leading-relaxed">
          No custody, pure alpha. Monte Carlo simulations and Hurst exponent
          analysis to optimize your Uniswap V3 positions.
        </p>

        <div className="flex items-center gap-4 mt-10">
          <Link href="/dashboard">
            <Button
              size="lg"
              className="bg-indigo-600 hover:bg-indigo-700 text-white px-8 h-12 text-base"
            >
              Launch App
            </Button>
          </Link>
          <Button variant="outline" size="lg" className="h-12 text-base" disabled>
            Read Docs
          </Button>
        </div>

        {/* Stats */}
        <div className="grid grid-cols-3 gap-12 mt-20 text-center">
          <div>
            <p className="text-3xl font-bold tabular-nums">$0</p>
            <p className="text-sm text-muted-foreground mt-1">
              Total Value Guided
            </p>
          </div>
          <div>
            <p className="text-3xl font-bold tabular-nums">0</p>
            <p className="text-sm text-muted-foreground mt-1">
              Positions Created
            </p>
          </div>
          <div>
            <p className="text-3xl font-bold tabular-nums">--</p>
            <p className="text-sm text-muted-foreground mt-1">
              Avg. Oracle Accuracy
            </p>
          </div>
        </div>
      </section>

      {/* Features */}
      <section className="max-w-5xl mx-auto px-6 pb-24">
        <div className="grid md:grid-cols-3 gap-6">
          {[
            {
              title: "Monte Carlo Engine",
              description:
                "10,000 simulations per position to estimate profit probability across multiple scenarios.",
            },
            {
              title: "Hurst Exponent",
              description:
                "Detect market regime (trending vs. mean-reverting) to dynamically adjust LP range width.",
            },
            {
              title: "Non-Custodial",
              description:
                "We never touch your funds. Transactions are built client-side and signed by you.",
            },
          ].map((feature) => (
            <div
              key={feature.title}
              className="rounded-xl border border-border/50 bg-card p-6 space-y-3"
            >
              <h3 className="font-semibold">{feature.title}</h3>
              <p className="text-sm text-muted-foreground leading-relaxed">
                {feature.description}
              </p>
            </div>
          ))}
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-border/40 py-8 text-center text-xs text-muted-foreground">
        YieldOracle - Non-custodial DeFi analytics. Use at your own risk.
      </footer>
    </main>
  );
}
