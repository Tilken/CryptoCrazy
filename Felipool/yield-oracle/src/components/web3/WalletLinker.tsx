"use client";

/**
 * Multi-wallet — fundação da Fase 2 (consolidação intra-chain).
 *
 * Nesta fase o componente só REGISTRA quais carteiras o usuário quer
 * consolidar depois. Não consulta saldo, não fala com o backend e não pede
 * assinatura: isso é a Fase 2. Endereços ficam só no navegador.
 */
import { useState, useSyncExternalStore } from "react";
import { useAccount } from "wagmi";

import { Button } from "@/components/ui/button";
import {
  Card, CardContent, CardDescription, CardHeader, CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import {
  getWalletsServerSnapshot, getWalletsSnapshot, linkWallet, shortAddress,
  subscribeWallets, unlinkWallet, type Ecosystem,
} from "@/lib/wallets/store";

export function WalletLinker() {
  const { address, isConnected, chainId } = useAccount();
  // localStorage é um store externo: useSyncExternalStore evita tanto o
  // setState-dentro-de-effect quanto o mismatch de hidratação.
  const wallets = useSyncExternalStore(
    subscribeWallets, getWalletsSnapshot, getWalletsServerSnapshot);
  const [ecosystem, setEcosystem] = useState<Ecosystem>("evm");
  const [manual, setManual] = useState("");
  const [error, setError] = useState<string | null>(null);

  const addConnected = () => {
    if (!address) return;
    setError(null);
    try {
      linkWallet({ ecosystem: "evm", address, chainId, verified: true });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const addManual = () => {
    setError(null);
    try {
      linkWallet({ ecosystem, address: manual, verified: false });
      setManual("");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Carteiras vinculadas</CardTitle>
        <CardDescription>
          Fundação da Fase 2: registre aqui as carteiras que você quer ver
          consolidadas depois (EVM e Solana). Guardamos só o endereço público,
          no seu navegador — nada vai para servidor nesta fase.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {isConnected && address && (
          <Button variant="outline" size="sm" onClick={addConnected}>
            Vincular a carteira conectada ({shortAddress(address)})
          </Button>
        )}

        <div className="flex flex-wrap items-end gap-2">
          <div className="space-y-1.5">
            <label className="text-label text-muted-foreground">Ecossistema</label>
            <Select value={ecosystem}
                    onValueChange={(v) => setEcosystem(v as Ecosystem)}>
              <SelectTrigger className="w-36"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="evm">EVM</SelectItem>
                <SelectItem value="solana">Solana</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="flex-1 min-w-[220px] space-y-1.5">
            <label className="text-label text-muted-foreground">
              Endereço (somente leitura)
            </label>
            <Input value={manual} onChange={(e) => setManual(e.target.value)}
                   placeholder={ecosystem === "evm" ? "0x…" : "endereço Solana"} />
          </div>
          <Button variant="outline" size="sm" onClick={addManual} disabled={!manual.trim()}>
            Vincular
          </Button>
        </div>

        {error && <p className="text-sm text-negative">{error}</p>}

        {wallets.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            Nenhuma carteira vinculada ainda.
          </p>
        ) : (
          <ul className="space-y-2">
            {wallets.map((w) => (
              <li key={w.id}
                  className="flex items-center justify-between gap-3 rounded-xl border border-border p-2.5">
                <div className="min-w-0">
                  <p className="text-sm font-medium">
                    {w.label}
                    <span className="ml-2 text-[11px] uppercase tracking-wide text-muted-foreground">
                      {w.ecosystem}
                    </span>
                    {w.verified && (
                      <span className="ml-2 text-[11px] text-positive">conectada</span>
                    )}
                  </p>
                  <code className="font-mono text-xs text-muted-foreground break-all">
                    {w.address}
                  </code>
                </div>
                <Button variant="ghost" size="sm"
                        onClick={() => unlinkWallet(w.id)}>
                  Remover
                </Button>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
