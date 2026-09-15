/**
 * Encoding do calldata a partir do plano do backend.
 *
 * O backend decide O QUE assinar (já verificado on-chain); aqui só viramos
 * isso em calldata. Nada é enviado deste arquivo — quem envia é a carteira,
 * depois que o usuário assina.
 */
import { encodeFunctionData, type Address, type Hex } from "viem";

export const ERC20_ABI = [
  {
    type: "function", name: "transfer", stateMutability: "nonpayable",
    inputs: [{ name: "to", type: "address" }, { name: "amount", type: "uint256" }],
    outputs: [{ name: "", type: "bool" }],
  },
  {
    type: "function", name: "approve", stateMutability: "nonpayable",
    inputs: [{ name: "spender", type: "address" }, { name: "amount", type: "uint256" }],
    outputs: [{ name: "", type: "bool" }],
  },
  {
    type: "function", name: "allowance", stateMutability: "view",
    inputs: [{ name: "owner", type: "address" }, { name: "spender", type: "address" }],
    outputs: [{ name: "", type: "uint256" }],
  },
  {
    type: "function", name: "balanceOf", stateMutability: "view",
    inputs: [{ name: "account", type: "address" }],
    outputs: [{ name: "", type: "uint256" }],
  },
] as const;

export const POSITION_MANAGER_ABI = [
  {
    type: "function", name: "mint", stateMutability: "payable",
    inputs: [{
      name: "params", type: "tuple",
      components: [
        { name: "token0", type: "address" },
        { name: "token1", type: "address" },
        { name: "fee", type: "uint24" },
        { name: "tickLower", type: "int24" },
        { name: "tickUpper", type: "int24" },
        { name: "amount0Desired", type: "uint256" },
        { name: "amount1Desired", type: "uint256" },
        { name: "amount0Min", type: "uint256" },
        { name: "amount1Min", type: "uint256" },
        { name: "recipient", type: "address" },
        { name: "deadline", type: "uint256" },
      ],
    }],
    outputs: [
      { name: "tokenId", type: "uint256" },
      { name: "liquidity", type: "uint128" },
      { name: "amount0", type: "uint256" },
      { name: "amount1", type: "uint256" },
    ],
  },
] as const;

/** Uma chamada pronta para a carteira: para onde, com que dados. */
export interface EncodedCall {
  kind: string;
  to: Address;
  data: Hex;
  value: bigint;
  label: string;
  detail: string;
}

export interface PlanCall {
  kind: string;
  token?: string;
  to?: string;
  spender?: string;
  amount_raw?: string;
  human?: number;
  why: string;
  params?: Record<string, unknown>;
}

function mintDeadline(seconds: number): bigint {
  return BigInt(Math.floor(Date.now() / 1000) + seconds);
}

/**
 * Traduz as calls do plano em calldata.
 *
 * A ordem vem do backend e importa: quando a carteira não suporta batch
 * atômico (EIP-5792), ela vira N assinaturas sequenciais.
 */
export function encodePlanCalls(calls: PlanCall[]): EncodedCall[] {
  return calls.map((c) => {
    if (c.kind === "fee_transfer") {
      return {
        kind: c.kind,
        to: c.token as Address,
        data: encodeFunctionData({
          abi: ERC20_ABI, functionName: "transfer",
          args: [c.to as Address, BigInt(c.amount_raw ?? "0")],
        }),
        value: 0n,
        label: "Fee de integrador",
        detail: c.why,
      };
    }
    if (c.kind === "approve") {
      return {
        kind: c.kind,
        to: c.token as Address,
        data: encodeFunctionData({
          abi: ERC20_ABI, functionName: "approve",
          args: [c.spender as Address, BigInt(c.amount_raw ?? "0")],
        }),
        value: 0n,
        label: "Autorização",
        detail: c.why,
      };
    }
    if (c.kind === "mint") {
      const p = c.params as Record<string, string | number>;
      return {
        kind: c.kind,
        to: c.to as Address,
        data: encodeFunctionData({
          abi: POSITION_MANAGER_ABI, functionName: "mint",
          args: [{
            token0: p.token0 as Address,
            token1: p.token1 as Address,
            fee: Number(p.fee),
            tickLower: Number(p.tickLower),
            tickUpper: Number(p.tickUpper),
            amount0Desired: BigInt(p.amount0Desired as string),
            amount1Desired: BigInt(p.amount1Desired as string),
            amount0Min: BigInt(p.amount0Min as string),
            amount1Min: BigInt(p.amount1Min as string),
            recipient: p.recipient as Address,
            deadline: mintDeadline(Number(p.deadline_seconds ?? 1800)),
          }],
        }),
        value: 0n,
        label: "Criar posição",
        detail: c.why,
      };
    }
    throw new Error(`tipo de call desconhecido no plano: ${c.kind}`);
  });
}
