"""Canonical instrument registry for Phase 1 Crypto (Perp + Spot) and extensible for Phase 2 B3."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import yaml

from ..domain.market_data import (
    CRYPTO_24X7_SESSION,
    AssetClass,
    InstrumentSpec,
    MarketType,
)

DEFAULT_UNIVERSE_PATH = (
    Path(__file__).resolve().parents[3] / "configs" / "universe_crypto_phase1.yaml"
)

# Canonical Phase 1 liquid crypto base symbols (35 pairs)
PHASE1_CRYPTO_BASES: tuple[str, ...] = (
    "BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "DOGE", "AVAX", "LINK", "DOT",
    "SUI", "NEAR", "ARB", "OP", "LTC", "TRX", "BCH", "ETC", "UNI", "AAVE",
    "FIL", "XLM", "ALGO", "CRV", "ZEC", "HBAR", "ICP", "INJ", "FET", "APT",
    "TIA", "WLD", "APE", "QNT", "CKB",
)


def normalize_base_symbol(symbol: str) -> str:
    """Normalize user/vendor symbols like 'BTCUSDT', 'btc-usdt', 'BTC/USDT' -> 'BTC'."""
    s = symbol.strip().upper().replace("/", "").replace("-", "").replace("_", "")
    if ":" in s:
        s = s.split(":", 1)[0]
    for quote in ("USDT", "USDC", "USD", "BUSD"):
        if s.endswith(quote) and len(s) > len(quote):
            return s[: -len(quote)]
    return s


def make_crypto_instrument(
    symbol: str,
    market_type: MarketType | str = MarketType.PERP,
    *,
    quote_currency: str = "USDT",
    funding_interval_hours: float | None = None,
) -> InstrumentSpec:
    """Construct a canonical Crypto InstrumentSpec (perp or spot)."""
    base = normalize_base_symbol(symbol)
    mtype = MarketType(market_type) if isinstance(market_type, str) else market_type
    pair = f"{base}{quote_currency.upper()}"

    if mtype == MarketType.PERP:
        return InstrumentSpec(
            symbol=base,
            market_type=MarketType.PERP,
            asset_class=AssetClass.CRYPTO_PERP,
            quote_currency=quote_currency.upper(),
            exchange="multi",
            funding_interval_hours=8.0 if funding_interval_hours is None else funding_interval_hours,
            session=CRYPTO_24X7_SESSION,
            vendor_symbols={"binance": pair, "bybit": pair},
        )
    if mtype == MarketType.SPOT:
        return InstrumentSpec(
            symbol=base,
            market_type=MarketType.SPOT,
            asset_class=AssetClass.CRYPTO_SPOT,
            quote_currency=quote_currency.upper(),
            exchange="multi",
            funding_interval_hours=None,
            session=CRYPTO_24X7_SESSION,
            vendor_symbols={"binance": pair, "bybit": pair},
        )
    raise ValueError(f"Unsupported crypto market_type: {mtype}")


def load_phase1_universe(config_path: Path | str | None = None) -> list[str]:
    """Load canonical Phase 1 base symbols from universe_crypto_phase1.yaml."""
    path = Path(config_path) if config_path else DEFAULT_UNIVERSE_PATH
    if not path.exists():
        return list(PHASE1_CRYPTO_BASES)
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    syms = raw.get("symbols") or PHASE1_CRYPTO_BASES
    return [normalize_base_symbol(s) for s in syms]


def get_instruments(
    symbols: Iterable[str] | None = None,
    market_type: MarketType | str = MarketType.PERP,
) -> list[InstrumentSpec]:
    bases = [normalize_base_symbol(s) for s in symbols] if symbols is not None else load_phase1_universe()
    return [make_crypto_instrument(b, market_type=market_type) for b in bases]
