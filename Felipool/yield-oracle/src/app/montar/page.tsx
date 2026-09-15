"use client";

/**
 * /montar — Fase 1: montar posição LP não-custodial.
 *
 * O que acontece aqui: o backend verifica a pool on-chain, calcula ticks e
 * amounts, e devolve as chamadas. A página mostra tudo (inclusive o fee) e
 * entrega para a carteira assinar. A página NÃO envia transação sozinha —
 * cada envio parte de um clique explícito do usuário.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { useAccount, useChainId, useConnect, useDisconnect, useSwitchChain } from "wagmi";
import { base, baseSepolia } from "wagmi/chains";

import { Web3Provider } from "@/components/web3/Web3Provider";
import { Button } from "@/components/ui/button";
import {
  Card, CardContent, CardDescription, CardHeader, CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { SectionHeader } from "@/components/ui/section-header";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { StatBlock } from "@/components/ui/stat-block";
import { WalletLinker } from "@/components/web3/WalletLinker";
import {
  fetchMintPlan, fetchMintPools,
  type MintPlanResponse, type MintPoolsResponse,
} from "@/services/mint-api";
import { encodePlanCalls, type EncodedCall } from "@/lib/web3/encode";

function errMsg(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

type SupportedChainId = (typeof SUPPORTED_CHAIN_IDS)[number];
const SUPPORTED_CHAIN_IDS = [base.id, baseSepolia.id] as const;

/** Estreita o chainId vindo do backend para o que a wagmi aceita. */
function isSupportedChain(id: number): id is SupportedChainId {
  return (SUPPORTED_CHAIN_IDS as readonly number[]).includes(id);
}

const fmtUsd = (v: number) =>
  v.toLocaleString("en-US", { style: "currency", currency: "USD" });

export default function MontarPage() {
  return (
    <Web3Provider>
      <MontarInner />
    </Web3Provider>
  );
}

function MontarInner() {
  const { address, isConnected } = useAccount();
  const chainId = useChainId();
  const { connect, connectors, isPending: connecting } = useConnect();
  const { disconnect } = useDisconnect();
  const { switchChain } = useSwitchChain();

  const [pools, setPools] = useState<MintPoolsResponse | null>(null);
  const [poolKey, setPoolKey] = useState("");
  const [capital, setCapital] = useState(1000);
  const [down, setDown] = useState(10);
  const [up, setUp] = useState(10);

  const [plan, setPlan] = useState<MintPlanResponse | null>(null);
  const [planning, setPlanning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const ac = new AbortController();
    void (async () => {
      try {
        const p = await fetchMintPools(ac.signal);
        setPools(p);
        setPoolKey((k) => k || p.pools[0]?.key || "");
      } catch (e) {
        setError(errMsg(e));
      }
    })();
    return () => ac.abort();
  }, []);

  const selectedPool = useMemo(
    () => pools?.pools.find((p) => p.key === poolKey) ?? null,
    [pools, poolKey],
  );

  const wrongChain = Boolean(selectedPool && isConnected && chainId !== selectedPool.chain_id);
  // narrowing preservado numa const: dentro do onClick o TS já perdeu o guard
  const targetChainId =
    selectedPool && isSupportedChain(selectedPool.chain_id) ? selectedPool.chain_id : null;

  const buildPlan = useCallback(async () => {
    if (!address || !poolKey) return;
    setPlanning(true);
    setError(null);
    setPlan(null);
    try {
      setPlan(await fetchMintPlan({
        pool_key: poolKey, capital_usd: capital,
        range_down_pct: down, range_up_pct: up, recipient: address,
      }));
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setPlanning(false);
    }
  }, [address, poolKey, capital, down, up]);

  return (
    <main className="mx-auto max-w-5xl px-6 py-10 space-y-6">
      <SectionHeader
        as="h1"
        eyebrow="Fase 1 · montar posição"
        title="Montar posição de liquidez"
        description="O Felipool monta a transação e você assina na sua carteira. O principal nunca passa por nós."
      />

      <NonCustodialBanner />

      <Card>
        <CardHeader>
          <CardTitle className="text-base">1 · Carteira</CardTitle>
          <CardDescription>
            A posição é mintada diretamente para o endereço conectado.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {!isConnected ? (
            <div className="flex flex-wrap gap-2">
              {connectors.length === 0 && (
                <p className="text-sm text-muted-foreground">
                  Nenhuma carteira detectada no navegador.
                </p>
              )}
              {connectors.map((c) => (
                <Button key={c.uid} onClick={() => connect({ connector: c })}
                        disabled={connecting}>
                  {connecting ? "Conectando…" : `Conectar ${c.name}`}
                </Button>
              ))}
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-3">
              <code className="rounded-lg border border-border bg-muted/40 px-2 py-1 font-mono text-sm">
                {address}
              </code>
              <Button variant="outline" size="sm" onClick={() => disconnect()}>
                Desconectar
              </Button>
              {wrongChain && selectedPool && targetChainId !== null && (
                <Button size="sm"
                        onClick={() => switchChain({ chainId: targetChainId })}>
                  Mudar para {selectedPool.chain}
                </Button>
              )}
            </div>
          )}
          {wrongChain && selectedPool && (
            <p className="text-sm text-warning">
              Sua carteira está em outra rede. Esta pool é na {selectedPool.chain}.
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">2 · Posição</CardTitle>
          <CardDescription>
            O range pode vir do que você mediu no simulador ou no lab.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Field label="Pool">
              <Select value={poolKey} onValueChange={setPoolKey}>
                <SelectTrigger><SelectValue placeholder="Escolha" /></SelectTrigger>
                <SelectContent>
                  {pools?.pools.map((p) => (
                    <SelectItem key={p.key} value={p.key}>{p.label}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            <Field label="Capital (USD)">
              <Input type="number" min={10} value={capital}
                     onChange={(e) => setCapital(Number(e.target.value) || 0)} />
            </Field>
            <Field label="Range abaixo (%)">
              <Input type="number" min={0.5} max={90} step={0.5} value={down}
                     onChange={(e) => setDown(Number(e.target.value) || 0)} />
            </Field>
            <Field label="Range acima (%)">
              <Input type="number" min={0.5} max={500} step={0.5} value={up}
                     onChange={(e) => setUp(Number(e.target.value) || 0)} />
            </Field>
          </div>
          <Button onClick={buildPlan} disabled={!isConnected || planning || !poolKey}>
            {planning ? "Verificando on-chain…" : "Montar prévia da transação"}
          </Button>
          {!isConnected && (
            <p className="text-xs text-muted-foreground">
              Conecte a carteira para gerar a prévia — a posição precisa de um
              endereço de destino.
            </p>
          )}
        </CardContent>
      </Card>

      {error && (
        <Card className="border-negative/40">
          <CardContent className="py-4 text-sm text-negative">{error}</CardContent>
        </Card>
      )}

      {planning && <Skeleton className="h-72 w-full" />}
      {plan && <PlanPreview plan={plan} />}

      <WalletLinker />
    </main>
  );
}

function NonCustodialBanner() {
  return (
    <Card className="border-primary/30 bg-primary/5">
      <CardContent className="py-4 space-y-1.5">
        <p className="text-sm font-semibold">Você assina. Nós não custodiamos.</p>
        <ul className="text-sm text-muted-foreground space-y-1">
          <li>· A posição é criada com <strong>você</strong> como destinatário — nunca o Felipool.</li>
          <li>· O fee de integrador é uma transferência explícita, visível antes de assinar.</li>
          <li>· Não temos permissão para mover, resgatar ou bloquear seus fundos.</li>
          <li>· Os endereços da pool são conferidos on-chain antes da prévia aparecer.</li>
        </ul>
      </CardContent>
    </Card>
  );
}

function PlanPreview({ plan }: { plan: MintPlanResponse }) {
  // derivação pura do plano — memo, não estado
  const { encoded, encodeError } = useMemo((): {
    encoded: EncodedCall[] | null; encodeError: string | null;
  } => {
    try {
      return { encoded: encodePlanCalls(plan.calls), encodeError: null };
    } catch (e) {
      return { encoded: null, encodeError: errMsg(e) };
    }
  }, [plan]);

  const volatileFirst = plan.range.volatile_is_token0;
  const sym0 = volatileFirst ? "volátil" : "stable";

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">3 · Prévia da transação</CardTitle>
          <CardDescription>
            {plan.pool.label} · preço on-chain {fmtUsd(plan.range.usd_price_onchain)}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatBlock label="Capital" value={fmtUsd(plan.amounts.capital_usd)} />
            <StatBlock label="Range (USD)"
                       value={`${fmtUsd(plan.range.usd_lower)} – ${fmtUsd(plan.range.usd_upper)}`}
                       size="md" />
            <StatBlock label="Ticks"
                       value={`${plan.range.tick_lower} … ${plan.range.tick_upper}`}
                       hint={`spacing ${plan.range.tick_spacing}`} />
            <StatBlock
              label="Fee de integrador"
              value={plan.fee.waived ? "dispensado" : fmtUsd(plan.fee.usd_estimate)}
              hint={plan.fee.waived ? plan.fee.waived_reason : `${plan.fee.bps} bps do depósito`}
              tone={plan.fee.waived ? "default" : "warning"}
            />
          </div>

          <div className="rounded-xl border border-border p-3 space-y-2">
            <p className="text-label text-muted-foreground">Depósito</p>
            <div className="grid gap-2 sm:grid-cols-2 font-mono text-sm">
              <div className="flex justify-between gap-4">
                <span className="text-muted-foreground">token0 ({sym0})</span>
                <span>{plan.amounts.amount0_human.toFixed(8)}</span>
              </div>
              <div className="flex justify-between gap-4">
                <span className="text-muted-foreground">
                  token1 ({volatileFirst ? "stable" : "volátil"})
                </span>
                <span>{plan.amounts.amount1_human.toFixed(8)}</span>
              </div>
            </div>
            <p className="text-xs text-muted-foreground">
              Slippage tolerado: {plan.amounts.slippage_bps / 100}% (amount*Min na transação).
            </p>
          </div>

          {plan.notes.length > 0 && (
            <ul className="space-y-1">
              {plan.notes.map((n, i) => (
                <li key={i} className="text-xs text-muted-foreground">· {n}</li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Verificação on-chain</CardTitle>
          <CardDescription>
            Nenhum endereço entra por memória — tudo conferido no RPC da {plan.pool.chain}.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-2">
          {plan.verification.checks.map((c, i) => (
            <div key={i} className="flex items-start gap-2 text-sm">
              <span className={c.ok ? "text-positive" : "text-negative"}>
                {c.ok ? "✓" : "✕"}
              </span>
              <span className="text-muted-foreground">
                {c.check}
                {c.got !== undefined && (
                  <code className="ml-2 font-mono text-xs">{String(c.got)}</code>
                )}
              </span>
            </div>
          ))}
          <p className="text-xs text-muted-foreground pt-1">
            Pool:{" "}
            <a className="underline hover:text-foreground"
               href={`${plan.pool.explorer}/address/${plan.verification.pool_address}`}
               target="_blank" rel="noopener noreferrer">
              {plan.verification.pool_address}
            </a>
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            4 · O que você vai assinar ({plan.calls.length} chamada
            {plan.calls.length > 1 ? "s" : ""})
          </CardTitle>
          <CardDescription>
            Em carteira com batch atômico (EIP-5792) vira uma assinatura só. Sem
            batch, são assinaturas sequenciais — e o mint vem antes do fee, para
            desistir no meio nunca cobrar sem entregar a posição.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {encodeError && <p className="text-sm text-negative">{encodeError}</p>}
          {encoded?.map((c, i) => (
            <div key={i} className="rounded-xl border border-border p-3 space-y-1">
              <div className="flex items-center justify-between gap-3">
                <span className="text-sm font-semibold">
                  {i + 1}. {c.label}
                </span>
                <code className="text-xs text-muted-foreground font-mono">
                  {c.kind}
                </code>
              </div>
              <p className="text-xs text-muted-foreground">{c.detail}</p>
              <p className="text-xs font-mono text-muted-foreground break-all">
                to: {c.to}
              </p>
              <details>
                <summary className="text-xs text-muted-foreground cursor-pointer hover:text-foreground">
                  ver calldata
                </summary>
                <p className="mt-1 text-[11px] font-mono break-all text-muted-foreground">
                  {c.data}
                </p>
              </details>
            </div>
          ))}

          <div className="rounded-xl border border-warning/40 bg-warning/5 p-3 text-sm">
            <p className="font-semibold text-warning">Assinatura ainda não habilitada</p>
            <p className="text-muted-foreground mt-1">
              O calldata acima é real e já está pronto, mas o botão de enviar só
              é liberado depois do teste em testnet (Base Sepolia). Enquanto isso
              esta tela é uma prévia auditável — nada é transmitido.
            </p>
          </div>
        </CardContent>
      </Card>

      <p className="text-xs text-muted-foreground border-t border-border pt-4">
        {plan.disclaimer}
      </p>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1.5">
      <label className="text-label text-muted-foreground">{label}</label>
      {children}
    </div>
  );
}
