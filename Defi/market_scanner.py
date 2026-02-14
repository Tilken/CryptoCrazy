"""
market_scanner.py - Identificação das melhores oportunidades de LP Uniswap V3 (Arbitrum).

Engenharia de Dados Quantitativos | Renda Passiva com Risco Controlado
- GET yields.llama.fi/pools → filtros: Arbitrum, uniswap-v3, TVL >= $1M, APY > 2%
- Classificador: STABLE | CORRELATED | BLUECHIP | IGNORE
- Enriquecimento: Yahoo Tickers para backtest futuro
- Output: top_candidates.csv (TOP 10 por categoria, ordenado por TVL)
"""

from pathlib import Path
import json
import re
import urllib.request

import pandas as pd

DEFI_DIR = Path(__file__).resolve().parent
POOLS_URL = "https://yields.llama.fi/pools"
OUTPUT_CSV = DEFI_DIR / "top_candidates.csv"

MIN_TVL_USD = 1_000_000
MIN_APY = 2.0

# Stablecoins (symbol substrings)
STABLES = {"USDC", "USDT", "DAI", "FRAX"}
STABLES_ALT = {"USDC.E", "USDC.E"}  # bridged

# LSTs e pares correlacionados
LST_ETH = {"WSTETH", "STETH", "RETH", "CBETH", "SFRXETH", "WBETH", "OSETH", "SWETH"}
LST_ETH_PAIR = {"WETH", "ETH"}
WBTC_TBTC = {"WBTC", "TBTC"}

# Bluechip: BTC, ETH, LINK, UNI, ARB (e wrappers)
BLUECHIP = {"WBTC", "BTC", "WETH", "ETH", "LINK", "UNI", "ARB"}

# Mapeamento Symbol -> Yahoo Finance ticker (para backtest)
YAHOO_TICKER_MAP = {
    "WBTC": "BTC-USD",
    "BTC": "BTC-USD",
    "TBTC": "BTC-USD",
    "WETH": "ETH-USD",
    "ETH": "ETH-USD",
    "USDC": "USDC-USD",
    "USDC.E": "USDC-USD",
    "USDT": "USDT-USD",
    "DAI": "DAI-USD",
    "FRAX": "FRAX-USD",
    "WSTETH": "WSTETH-USD",
    "STETH": "STETH-USD",
    "RETH": "ETH-USD",   # fallback
    "CBETH": "ETH-USD",
    "SFRXETH": "ETH-USD",
    "LINK": "LINK-USD",
    "UNI": "UNI-USD",
    "ARB": "ARB-USD",
}


def _fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "DefiScanner/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def _normalize_apy(apy_val) -> float:
    """Converte APY da API para decimal (ex: 5 -> 5.0, 0.05 -> 5.0)."""
    if apy_val is None or (isinstance(apy_val, float) and (apy_val != apy_val)):
        return 0.0
    v = float(apy_val)
    if 0 < v <= 1.5:  # já em decimal (0.05 = 5%)
        return v * 100.0
    return v


def _token_symbols_from_string(symbol: str) -> list[str]:
    """Extrai símbolos do par a partir da string (ex: 'WBTC-WETH' -> ['WBTC','WETH'])."""
    if not symbol or not isinstance(symbol, str):
        return []
    s = symbol.upper().strip()
    for sep in ["-", "/", " ", "·"]:
        if sep in s:
            parts = [p.strip() for p in re.split(r"[-/\s·]+", s) if p.strip()]
            if len(parts) >= 2:
                return parts[:2]
    return [s] if s else []


def _is_stable(sym: str) -> bool:
    s = (sym or "").upper()
    for st in STABLES:
        if st in s or s in st:
            return True
    if "USDC" in s and ("E" in s or "BRIDGE" in s):
        return True
    return False


def _is_lst_or_wbtc(sym: str) -> bool:
    s = (sym or "").upper()
    for t in LST_ETH | WBTC_TBTC:
        if t in s or s == t:
            return True
    return False


def _is_eth_or_weth(sym: str) -> bool:
    s = (sym or "").upper()
    return s in LST_ETH_PAIR or "WETH" in s or s == "ETH"


def _is_bluechip_token(sym: str) -> bool:
    s = (sym or "").upper()
    for b in BLUECHIP:
        if b in s or s == b:
            return True
    return False


def classify_pool(symbol: str, underlying_tokens: list | None = None) -> str:
    """
    Classifica o par em: STABLE | CORRELATED | BLUECHIP | IGNORE.
    Usa symbol (e opcionalmente underlyingTokens) para decidir.
    """
    tokens = _token_symbols_from_string(symbol)
    if len(tokens) < 2:
        return "IGNORE"

    a, b = tokens[0], tokens[1]

    # STABLE: ambos estáveis
    if _is_stable(a) and _is_stable(b):
        return "STABLE"

    # CORRELATED: LST/ETH ou WBTC/tBTC
    if _is_lst_or_wbtc(a) and _is_eth_or_weth(b):
        return "CORRELATED"
    if _is_eth_or_weth(a) and _is_lst_or_wbtc(b):
        return "CORRELATED"
    if ("WBTC" in a or "TBTC" in a) and ("WBTC" in b or "TBTC" in b):
        return "CORRELATED"

    # BLUECHIP: par entre BTC, ETH, LINK, UNI, ARB
    if _is_bluechip_token(a) and _is_bluechip_token(b):
        return "BLUECHIP"

    return "IGNORE"


def infer_yahoo_tickers(symbol: str) -> tuple[str, str]:
    """
    Infere Yahoo Ticker para os dois tokens do par.
    Retorna (Yahoo_Ticker_A, Yahoo_Ticker_B); usa 'UNKNOWN-USD' se não mapeado.
    """
    tokens = _token_symbols_from_string(symbol)
    if len(tokens) < 2:
        return "UNKNOWN-USD", "UNKNOWN-USD"

    def ticker_for(t: str) -> str:
        t = t.upper()
        # Ordenar por len(key) desc para que WSTETH bata antes de WETH
        for key in sorted(YAHOO_TICKER_MAP.keys(), key=len, reverse=True):
            yahoo = YAHOO_TICKER_MAP[key]
            if key in t or t == key:
                return yahoo
        if _is_stable(t):
            if "USDT" in t:
                return "USDT-USD"
            if "DAI" in t:
                return "DAI-USD"
            if "FRAX" in t:
                return "FRAX-USD"
            return "USDC-USD"
        return f"{t}-USD"  # fallback genérico

    return ticker_for(tokens[0]), ticker_for(tokens[1])


def fetch_and_filter_pools() -> list[dict]:
    """Baixa pools, aplica filtros iniciais e retorna lista de dicts."""
    data = _fetch_json(POOLS_URL)
    if data.get("status") != "success":
        raise RuntimeError("yields.llama.fi/pools retornou status != success")

    pools = data.get("data") or []
    out = []
    for p in pools:
        if p.get("chain") != "Arbitrum":
            continue
        if p.get("project") != "uniswap-v3":
            continue
        tvl = float(p.get("tvlUsd") or 0)
        if tvl < MIN_TVL_USD:
            continue
        apy_raw = p.get("apy") or p.get("apyBase") or 0
        apy = _normalize_apy(apy_raw)
        if apy <= MIN_APY:
            continue
        out.append({
            "pool": p.get("pool"),
            "symbol": p.get("symbol") or "",
            "tvlUsd": tvl,
            "apy": apy,
            "underlyingTokens": p.get("underlyingTokens") or [],
        })
    return out


def build_candidates(pools: list[dict]) -> pd.DataFrame:
    """Classifica, enriquece com Yahoo tickers e monta DataFrame."""
    rows = []
    for p in pools:
        pool_id = p.get("pool")
        symbol = p.get("symbol") or ""
        category = classify_pool(symbol, p.get("underlyingTokens"))
        if category == "IGNORE":
            continue
        ticker_a, ticker_b = infer_yahoo_tickers(symbol)
        rows.append({
            "PoolID": pool_id,
            "Symbol": symbol,
            "Category": category,
            "TVL": round(p["tvlUsd"], 2),
            "APY": round(p["apy"], 2),
            "Yahoo_Ticker_A": ticker_a,
            "Yahoo_Ticker_B": ticker_b,
        })

    df = pd.DataFrame(rows)
    if df.empty:
        return df

    # Top 10 por categoria, ordenado por TVL decrescente dentro de cada categoria
    categories = ["STABLE", "CORRELATED", "BLUECHIP"]
    parts = []
    for cat in categories:
        sub = df[df["Category"] == cat].sort_values("TVL", ascending=False).head(10)
        parts.append(sub)
    return pd.concat(parts, ignore_index=True)


def save_csv(df: pd.DataFrame) -> None:
    df.to_csv(OUTPUT_CSV, index=False)
    print(f"CSV salvo: {OUTPUT_CSV} ({len(df)} linhas)")


def print_summary(df: pd.DataFrame) -> None:
    """Imprime resumo das oportunidades no console."""
    print("\n" + "=" * 70)
    print("  MARKET SCANNER — Melhores oportunidades LP Uniswap V3 (Arbitrum)")
    print("  Tese: Renda Passiva com Risco Controlado")
    print("=" * 70)

    if df.empty:
        print("  Nenhuma pool elegível encontrada (TVL >= $1M, APY > 2%, categoria != IGNORE).")
        print("=" * 70 + "\n")
        return

    for cat in ["STABLE", "CORRELATED", "BLUECHIP"]:
        sub = df[df["Category"] == cat]
        if sub.empty:
            continue
        print(f"\n  --- {cat} (Top {len(sub)}) ---")
        print(f"  {'Symbol':<30} {'TVL (USD)':>18} {'APY %':>10}  Tickers")
        print("  " + "-" * 72)
        for _, row in sub.iterrows():
            tickers = f"{row['Yahoo_Ticker_A']} / {row['Yahoo_Ticker_B']}"
            print(f"  {row['Symbol']:<30} {row['TVL']:>18,.0f} {row['APY']:>9.2f}%  {tickers}")

    print("\n" + "=" * 70)
    print(f"  Total de pools no relatório: {len(df)}")
    print(f"  Arquivo: {OUTPUT_CSV}")
    print("=" * 70 + "\n")


def main() -> None:
    print("Market Scanner | Uniswap V3 Arbitrum | DeFi Llama\n")
    print("1. Baixando pools (yields.llama.fi/pools)...")
    pools = fetch_and_filter_pools()
    print(f"   Pools após filtros (TVL >= ${MIN_TVL_USD:,}, APY > {MIN_APY}%): {len(pools)}")

    print("2. Classificando e enriquecendo (STABLE / CORRELATED / BLUECHIP)...")
    df = build_candidates(pools)
    print(f"   Pools elegíveis (excl. IGNORE): {len(df)}")

    print("3. Selecionando TOP 10 por categoria (ordenado por TVL)...")
    save_csv(df)

    print("4. Resumo:")
    print_summary(df)


if __name__ == "__main__":
    main()
