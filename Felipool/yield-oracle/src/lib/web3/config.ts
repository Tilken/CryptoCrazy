/**
 * Config wagmi — conexão de carteira para o fluxo de montar posição.
 *
 * O Felipool é não-custodial: a carteira conecta, assina e transmite. Este
 * arquivo NÃO tem chave, NÃO tem signer nosso e NÃO envia transação sozinho.
 */
import { createConfig, http } from "wagmi";
import { base, baseSepolia } from "wagmi/chains";
import { injected } from "wagmi/connectors";

export const SUPPORTED_CHAINS = [base, baseSepolia] as const;

export const wagmiConfig = createConfig({
  chains: SUPPORTED_CHAINS,
  connectors: [injected()],
  transports: {
    [base.id]: http(),
    [baseSepolia.id]: http(),
  },
  ssr: true,
});

export const CHAIN_LABEL: Record<number, string> = {
  [base.id]: "Base",
  [baseSepolia.id]: "Base Sepolia",
};

declare module "wagmi" {
  interface Register {
    config: typeof wagmiConfig;
  }
}
