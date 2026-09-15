"""Config do fluxo de montar posição: fee de integrador e endereços.

Ver `docs/ARQUITETURA_FEE_INTEGRADOR.md` para o desenho completo.

Sobre os endereços: eles são **ponto de partida**, não verdade. Nenhum plano
de mint é emitido sem conferir no RPC da chain que o factory/pool/token
batem (`core.mint.plan.verify_pool`). Endereço errado tem que falhar alto.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, asdict
from typing import Optional

# ── fee de integrador ────────────────────────────────────────────────
INTEGRATOR_FEE_BPS = int(os.getenv("INTEGRATOR_FEE_BPS", "15"))     # 0,15%
MAX_FEE_BPS = 50                                                     # teto duro
MIN_FEE_USD = float(os.getenv("MIN_FEE_USD", "0.50"))                # piso econômico

ZERO_ADDRESS = "0x" + "0" * 40


def fee_recipient(chain_id: int) -> Optional[str]:
    """Destinatário do fee para a chain, via env. None = não configurado."""
    addr = os.getenv(f"FEE_RECIPIENT_{chain_id}", "").strip()
    return addr.lower() if addr.startswith("0x") and len(addr) == 42 else None


@dataclass
class FeeBreakdown:
    bps: int
    amount0_raw: int
    amount1_raw: int
    amount0_human: float
    amount1_human: float
    usd_estimate: float
    recipient: Optional[str]
    waived: bool
    waived_reason: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def compute_fee(
    amount0_human: float,
    amount1_human: float,
    dec0: int,
    dec1: int,
    notional_usd: float,
    chain_id: int,
    bps: int = INTEGRATOR_FEE_BPS,
) -> FeeBreakdown:
    """Fee pro-rata nas DUAS pernas, nos próprios tokens do depósito.

    Cobrar em token evita swap, rota e oráculo no momento da cobrança. Se o
    valor não paga o próprio gás do transfer, o fee é dispensado.
    """
    from core.mint.ticks import to_raw_amount

    if bps < 0 or bps > MAX_FEE_BPS:
        raise ValueError(f"fee de {bps} bps fora do teto de {MAX_FEE_BPS} bps")

    recipient = fee_recipient(chain_id)
    usd = notional_usd * bps / 10_000.0

    if recipient is None:
        return FeeBreakdown(bps, 0, 0, 0.0, 0.0, 0.0, None, True,
                            f"FEE_RECIPIENT_{chain_id} não configurado")
    if usd < MIN_FEE_USD:
        return FeeBreakdown(bps, 0, 0, 0.0, 0.0, 0.0, recipient, True,
                            f"abaixo do piso de US$ {MIN_FEE_USD:.2f} — "
                            "cobrar custaria mais gás do que o fee")

    f0 = amount0_human * bps / 10_000.0
    f1 = amount1_human * bps / 10_000.0
    return FeeBreakdown(
        bps=bps,
        amount0_raw=to_raw_amount(f0, dec0),
        amount1_raw=to_raw_amount(f1, dec1),
        amount0_human=f0,
        amount1_human=f1,
        usd_estimate=usd,
        recipient=recipient,
        waived=False,
    )


# ── endereços por chain (conferidos on-chain antes de virar plano) ───

@dataclass
class ChainContracts:
    chain_id: int
    name: str
    factory: str
    position_manager: str
    explorer: str
    is_testnet: bool


CHAINS: dict[int, ChainContracts] = {
    8453: ChainContracts(
        chain_id=8453, name="Base",
        factory="0x33128a8fC17869897dcE68Ed026d694621f6FDfD",
        position_manager="0x03a520b32C04BF3bEEf7BEb72E919cf822Ed34f1",
        explorer="https://basescan.org", is_testnet=False,
    ),
    84532: ChainContracts(
        chain_id=84532, name="Base Sepolia",
        factory="0x4752ba5DBc23f44D87826276BF6Fd6b1C372aD24",
        position_manager="0x27F971cb582BF9E50F397e4d29a5C7A34f11faA2",
        explorer="https://sepolia.basescan.org", is_testnet=True,
    ),
}


@dataclass
class TokenInfo:
    symbol: str
    address: str
    decimals: int
    is_stable: bool


# Tokens da Base mainnet. `decimals` é conferido on-chain antes do plano.
TOKENS: dict[int, dict[str, TokenInfo]] = {
    8453: {
        "WETH": TokenInfo("WETH", "0x4200000000000000000000000000000000000006", 18, False),
        "USDC": TokenInfo("USDC", "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", 6, True),
        "cbBTC": TokenInfo("cbBTC", "0xcbB7C0000aB88B473b1f5aFd9ef808440eed33Bf", 8, False),
    },
}


@dataclass
class MintablePool:
    """Pool que o fluxo sabe montar. `pair_key`/`pool_key` ligam de volta ao
    registry do simulador, para reaproveitar range recomendado e fee vs LVR."""
    key: str
    chain_id: int
    token_a: str          # símbolo do volátil
    token_b: str          # símbolo do stable
    fee_tier: int         # em unidades de 1e-6 (3000 = 0,30%)
    pair_key: str
    pool_key: str
    label: str


MINTABLE_POOLS: dict[str, MintablePool] = {
    "base_weth_usdc_005": MintablePool(
        key="base_weth_usdc_005", chain_id=8453, token_a="WETH", token_b="USDC",
        fee_tier=500, pair_key="ETH/USDC", pool_key="uniswap_v3_base",
        label="WETH/USDC 0,05% — Uniswap v3 (Base)",
    ),
    "base_cbbtc_usdc_005": MintablePool(
        key="base_cbbtc_usdc_005", chain_id=8453, token_a="cbBTC", token_b="USDC",
        fee_tier=500, pair_key="cbBTC/USDC", pool_key="uniswap_v3_base",
        label="cbBTC/USDC 0,05% — Uniswap v3 (Base)",
    ),
}


def get_pool(key: str) -> MintablePool:
    if key not in MINTABLE_POOLS:
        raise ValueError(f"pool não suportada para mint: {key}")
    return MINTABLE_POOLS[key]


def get_token(chain_id: int, symbol: str) -> TokenInfo:
    try:
        return TOKENS[chain_id][symbol]
    except KeyError:
        raise ValueError(f"token {symbol} não configurado na chain {chain_id}")
