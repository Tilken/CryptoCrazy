/**
 * Multi-wallet — FUNDAÇÃO da Fase 2 (consolidação intra-chain).
 *
 * Escopo desta fase: só o registro local de quais carteiras o usuário quer
 * consolidar depois. Nada aqui assina, consulta saldo ou fala com backend —
 * isso é a Fase 2.
 *
 * Decisões que já ficam fixadas:
 * - Guardamos **endereço público e rótulo**, nunca chave ou assinatura.
 * - O armazenamento é local (localStorage). Endereço é dado pessoal: enquanto
 *   não houver contas no servidor, ele não sai do navegador.
 * - A estrutura já nasce multi-ecossistema (`evm` | `solana`) para a Fase 2
 *   não precisar migrar formato.
 */
export type Ecosystem = "evm" | "solana";

export interface LinkedWallet {
  id: string;
  ecosystem: Ecosystem;
  address: string;
  label: string;
  /** chainId EVM de onde foi vinculada; ausente em Solana. */
  chainId?: number;
  addedAt: string;
  /** Vinculada pela conexão da carteira (true) ou digitada à mão (false). */
  verified: boolean;
}

const STORAGE_KEY = "felipool.wallets.v1";

const EVM_RE = /^0x[0-9a-fA-F]{40}$/;
// Base58 sem 0/O/I/l, 32–44 chars — formato de endereço Solana.
const SOLANA_RE = /^[1-9A-HJ-NP-Za-km-z]{32,44}$/;

export function isValidAddress(ecosystem: Ecosystem, address: string): boolean {
  const a = address.trim();
  return ecosystem === "evm" ? EVM_RE.test(a) : SOLANA_RE.test(a);
}

/** Chave de identidade: mesmo endereço no mesmo ecossistema = mesma carteira. */
function walletId(ecosystem: Ecosystem, address: string): string {
  const norm = ecosystem === "evm" ? address.toLowerCase() : address;
  return `${ecosystem}:${norm}`;
}

function readStorage(): LinkedWallet[] {
  if (typeof window === "undefined") return EMPTY;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return EMPTY;
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return EMPTY;
    return parsed.filter(
      (w): w is LinkedWallet =>
        typeof w === "object" && w !== null &&
        typeof (w as LinkedWallet).address === "string" &&
        ((w as LinkedWallet).ecosystem === "evm" ||
          (w as LinkedWallet).ecosystem === "solana"),
    );
  } catch {
    return EMPTY;
  }
}

// ── camada de store externo ───────────────────────────────────────────
// `useSyncExternalStore` exige um snapshot com referência ESTÁVEL: devolver
// um array novo a cada leitura faz o React entrar em loop. Por isso o cache.
const EMPTY: LinkedWallet[] = [];
let cache: LinkedWallet[] | null = null;
const listeners = new Set<() => void>();

export function subscribeWallets(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function getWalletsSnapshot(): LinkedWallet[] {
  if (cache === null) cache = readStorage();
  return cache;
}

/** No servidor não existe localStorage — snapshot constante evita mismatch. */
export function getWalletsServerSnapshot(): LinkedWallet[] {
  return EMPTY;
}

export function loadWallets(): LinkedWallet[] {
  return getWalletsSnapshot();
}

function persist(wallets: LinkedWallet[]): LinkedWallet[] {
  cache = wallets;
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(wallets));
    } catch {
      // cota cheia ou storage bloqueado: a sessão segue, só não persiste
    }
  }
  listeners.forEach((l) => l());
  return wallets;
}

export function linkWallet(input: {
  ecosystem: Ecosystem;
  address: string;
  label?: string;
  chainId?: number;
  verified?: boolean;
}): LinkedWallet[] {
  const address = input.address.trim();
  if (!isValidAddress(input.ecosystem, address)) {
    throw new Error(`endereço ${input.ecosystem.toUpperCase()} inválido`);
  }
  const id = walletId(input.ecosystem, address);
  const existing = loadWallets();
  const without = existing.filter((w) => w.id !== id);
  const previous = existing.find((w) => w.id === id);
  const wallet: LinkedWallet = {
    id,
    ecosystem: input.ecosystem,
    address,
    label: input.label?.trim() || previous?.label || defaultLabel(input.ecosystem, without.length),
    chainId: input.chainId ?? previous?.chainId,
    addedAt: previous?.addedAt ?? new Date().toISOString(),
    // reconectar promove para verificada; nunca rebaixa
    verified: input.verified || previous?.verified || false,
  };
  return persist([...without, wallet]);
}

export function unlinkWallet(id: string): LinkedWallet[] {
  return persist(loadWallets().filter((w) => w.id !== id));
}

export function renameWallet(id: string, label: string): LinkedWallet[] {
  return persist(
    loadWallets().map((w) => (w.id === id ? { ...w, label: label.trim() || w.label } : w)),
  );
}

function defaultLabel(ecosystem: Ecosystem, index: number): string {
  return `${ecosystem === "evm" ? "EVM" : "Solana"} ${index + 1}`;
}

export function shortAddress(address: string): string {
  return address.length <= 12
    ? address
    : `${address.slice(0, 6)}…${address.slice(-4)}`;
}
