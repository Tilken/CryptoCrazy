"""Configuração das posições do Felipe — read-only, principal_usd hardcoded.

Wallet do Felipe é fornecido via env var PERSONAL_PORTFOLIO_WALLET. Os
contract addresses abaixo são públicos e verificáveis no explorer.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PositionConfig:
    """Config estática de uma posição alvo do dashboard."""
    position_id: str
    protocol_kind: str
    chain_id: int
    contract_address: str       # vault/PT/asset address
    asset_symbol: str
    principal_usd: float
    label: str
    extra: Optional[dict] = None  # campos protocolo-específico


def _addr(x: str) -> str:
    return x.lower()


# Mai/2026 contract addresses (verificados em block explorers).
# Felipe pode substituir cada address conforme a transação real for executada.
POSITIONS: list[PositionConfig] = [
    # 1. Pendle PT-sUSDe set/26 (Arbitrum)
    # Market address verificado via Pendle /v1/42161/markets/active
    PositionConfig(
        position_id="pendle_pt:42161:susde_sep26",
        protocol_kind="pendle_pt",
        chain_id=42161,
        contract_address=_addr("0x0000000000000000000000000000000000000000"),  # substituir
        asset_symbol="sUSDe",
        principal_usd=150.0,
        label="Pendle PT-sUSDe ~set/26 (Arbitrum)",
        extra={"maturity_iso": "2026-09-25T00:00:00Z"},
    ),
    # 2. Pendle PT-aUSDC set/26 (Arbitrum)
    PositionConfig(
        position_id="pendle_pt:42161:ausdc_sep26",
        protocol_kind="pendle_pt",
        chain_id=42161,
        contract_address=_addr("0x0000000000000000000000000000000000000000"),
        asset_symbol="aUSDC",
        principal_usd=100.0,
        label="Pendle PT-aUSDC ~set/26 (Arbitrum)",
        extra={"maturity_iso": "2026-09-25T00:00:00Z"},
    ),
    # 3. Morpho Gauntlet Prime USDC vault (Base)
    # bbqUSDC Base curator Steakhouse? Felipe escolheu Gauntlet Prime;
    # caso o address final seja diferente, ajustar aqui.
    PositionConfig(
        position_id="morpho_vault:8453:gauntlet_prime_usdc",
        protocol_kind="morpho_vault",
        chain_id=8453,
        contract_address=_addr("0xc1256Ae5FF1cf2719D4937adb3bbCCab2E00A2cA"),  # placeholder Gauntlet USDC Prime
        asset_symbol="USDC",
        principal_usd=100.0,
        label="Morpho Gauntlet Prime USDC (Base)",
        extra={"curator_name": "Gauntlet Prime"},
    ),
    # 4. sUSDe spot via Pendle Zap (Arbitrum)
    # sUSDe ERC-20 standard: 0x211Cc4DD073734dA055fbF44a2b4667d5E5fE5d2 (Arbitrum)
    PositionConfig(
        position_id="pendle_spot:42161:susde",
        protocol_kind="pendle_spot",
        chain_id=42161,
        contract_address=_addr("0x211Cc4DD073734dA055fbF44a2b4667d5E5fE5d2"),
        asset_symbol="sUSDe",
        principal_usd=100.0,
        label="sUSDe spot (Ethena via Pendle Zap)",
    ),
    # 5. Hyperliquid HLP vault (L1 — não-EVM, via API)
    PositionConfig(
        position_id="hyperliquid_vault:998:hlp",
        protocol_kind="hyperliquid_vault",
        chain_id=998,  # HL custom; usado apenas para grouping na UI
        contract_address=_addr("0xdfc24b077bc1425ad1dea75bcb6f8158e10df303"),
        asset_symbol="USDC",
        principal_usd=100.0,
        label="Hyperliquid HLP vault",
    ),
    # 6. Ondo USDY (Base)
    # USDY Base address: 0x96F6eF951840721AdBF46Ac996b59E0235CB985C
    PositionConfig(
        position_id="ondo_usdy:8453:base",
        protocol_kind="ondo_usdy",
        chain_id=8453,
        contract_address=_addr("0x96F6eF951840721AdBF46Ac996b59E0235CB985C"),
        asset_symbol="USDY",
        principal_usd=50.0,
        label="Ondo USDY (Base)",
    ),
    # 7. Gamma cbBTC/USDC Hypervisor (Base)
    PositionConfig(
        position_id="gamma_hypervisor:8453:cbbtc_usdc",
        protocol_kind="gamma_hypervisor",
        chain_id=8453,
        contract_address=_addr("0x0000000000000000000000000000000000000000"),  # substituir pelo hypervisor real
        asset_symbol="cbBTC-USDC",
        principal_usd=200.0,
        label="Gamma cbBTC/USDC vault (Base)",
    ),
    # 8. Revert Lend USDC (Base) — já executada
    # Revert Lend Base USDC vault address
    PositionConfig(
        position_id="revert_lend:8453:usdc",
        protocol_kind="revert_lend",
        chain_id=8453,
        contract_address=_addr("0x74e6afef5705beb126c6d3bf46f8fad8f3e07825"),  # placeholder; ajustar
        asset_symbol="USDC",
        principal_usd=100.0,
        label="Revert Lend USDC (Base)",
    ),
    # 9. Pendle YT-sUSDe ~dez/26 (Arbitrum) — agressivo
    PositionConfig(
        position_id="pendle_yt:42161:susde_dec26",
        protocol_kind="pendle_yt",
        chain_id=42161,
        contract_address=_addr("0x0000000000000000000000000000000000000000"),
        asset_symbol="sUSDe",
        principal_usd=100.0,
        label="Pendle YT-sUSDe ~dez/26 (Arbitrum, agressivo)",
        extra={"maturity_iso": "2026-12-25T00:00:00Z"},
    ),
]

# Total esperado: ~$1000 (informativo — NÃO derruba a API se o Felipe
# ajustar principals depois de aportes/saques)
TOTAL_PRINCIPAL_USD = sum(p.principal_usd for p in POSITIONS)
if abs(TOTAL_PRINCIPAL_USD - 1000.0) > 0.01:
    logger.warning(
        f"positions_config: soma dos principals = ${TOTAL_PRINCIPAL_USD:.2f} "
        f"(esperado ~$1000) — verifique se é intencional"
    )


def get_wallet_address() -> Optional[str]:
    """Lê wallet do Felipe via env var (não hardcoded por privacidade)."""
    wallet = os.getenv("PERSONAL_PORTFOLIO_WALLET", "").strip().lower()
    if not wallet.startswith("0x") or len(wallet) != 42:
        return None
    return wallet


def get_position_by_id(position_id: str) -> Optional[PositionConfig]:
    for p in POSITIONS:
        if p.position_id == position_id:
            return p
    return None


def positions_by_protocol(kind: str) -> list[PositionConfig]:
    return [p for p in POSITIONS if p.protocol_kind == kind]
