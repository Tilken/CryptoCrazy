"""
defi_llama_lst.py - Carregador DeFi Llama para pool Uniswap V3 wstETH/WETH na Arbitrum.

Busca a pool wstETH/WETH (fee 0.01% ou 0.05%), escolhe a de maior TVL.
Baixa histórico TVL e Volume estimado.
Output: defi_llama_lst_pool_data.csv
"""

from pathlib import Path
from datetime import datetime
import json
import urllib.request

import pandas as pd
import matplotlib.pyplot as plt

DEFI_DIR = Path(__file__).resolve().parent
POOLS_URL = "https://yields.llama.fi/pools"
CHART_URL_TEMPLATE = "https://yields.llama.fi/chart/{}"
OUTPUT_CSV = DEFI_DIR / "defi_llama_lst_pool_data.csv"
DAYS_PER_YEAR = 365

# Arbitrum WETH
ARB_WETH = "0x82af49447d8a07e3bd95bd0d56f35241523fab1"
# wstETH (Lido) - endereço comum em Arbitrum / L2
WSTETH_PREFIX = "0x5979d7b226e97a1a0a6e9de3b4e9e"


def _fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "DefiLoader/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def _symbol_has_wsteth_and_weth(symbol: str) -> bool:
    s = (symbol or "").upper()
    return ("WSTETH" in s or "STETH" in s) and ("WETH" in s or "ETH" in s)


def _underlying_has_weth_and_steth(tokens: list | None) -> bool:
    if not tokens or len(tokens) < 2:
        return False
    low = [str(t).lower().strip() for t in tokens if t is not None]
    has_weth = any("82af49447d8a07e3bd95bd0d56f35241523fab1" in t for t in low)
    has_steth = any("5979" in t or "wsteth" in t or "steth" in t for t in low)
    return has_weth and (has_steth or len(low) >= 2)


def find_wsteth_weth_arbitrum_pool() -> str:
    """Retorna o UUID da pool Uniswap V3 wstETH/WETH na Arbitrum com maior TVL (0.01% ou 0.05%)."""
    data = _fetch_json(POOLS_URL)
    if data.get("status") != "success":
        raise RuntimeError("yields.llama.fi/pools retornou status != success")
    pools = data.get("data") or []
    candidates = []
    for p in pools:
        if p.get("chain") != "Arbitrum" or p.get("project") != "uniswap-v3":
            continue
        sym = p.get("symbol") or ""
        if not _symbol_has_wsteth_and_weth(sym) and "WSTETH" not in sym.upper() and "STETH" not in sym.upper():
            continue
        meta = (p.get("poolMeta") or "") or ""
        if "0.01" not in meta and "0.05" not in meta:
            continue
        if not _underlying_has_weth_and_steth(p.get("underlyingTokens")):
            if len((p.get("underlyingTokens") or [])) < 2:
                continue
        pool_id = p.get("pool")
        tvl = float(p.get("tvlUsd") or 0)
        if pool_id:
            candidates.append((tvl, pool_id, sym, meta))
    if not candidates:
        # Fallback: qualquer pool Arbitrum uniswap-v3 com WSTETH no symbol
        for p in pools:
            if p.get("chain") != "Arbitrum" or p.get("project") != "uniswap-v3":
                continue
            if "WSTETH" not in (p.get("symbol") or "").upper() and "STETH" not in (p.get("symbol") or "").upper():
                continue
            pool_id = p.get("pool")
            tvl = float(p.get("tvlUsd") or 0)
            if pool_id:
                candidates.append((tvl, pool_id, p.get("symbol"), p.get("poolMeta")))
    if not candidates:
        raise ValueError("Pool Uniswap V3 wstETH/WETH Arbitrum não encontrada em yields.llama.fi/pools")
    candidates.sort(key=lambda x: -x[0])
    return candidates[0][1]


def fetch_chart_data(pool_uuid: str) -> list:
    url = CHART_URL_TEMPLATE.format(pool_uuid)
    data = _fetch_json(url)
    return data.get("data") or []


def apy_to_decimal(apy_val) -> float:
    if apy_val is None or (isinstance(apy_val, float) and (apy_val != apy_val)):
        return 0.0
    v = float(apy_val)
    return v / 100.0 if v > 1.5 else v


def derive_volume_usd(tvl_usd: float, apy_decimal: float, fee_tier: float) -> float:
    if tvl_usd <= 0 or fee_tier <= 0:
        return 0.0
    return (apy_decimal * tvl_usd / fee_tier) / DAYS_PER_YEAR


def build_dataframe(chart_data: list, fee_tier: float = 0.0001) -> pd.DataFrame:
    rows = []
    for point in chart_data:
        ts = point.get("timestamp")
        tvl = point.get("tvlUsd")
        apy_raw = point.get("apyBase") if point.get("apyBase") is not None else point.get("apy")
        if ts is None:
            continue
        try:
            if isinstance(ts, str) and ("T" in ts or "-" in ts):
                date = pd.to_datetime(ts).strftime("%Y-%m-%d")
            else:
                ts_int = int(ts)
                if ts_int < 1e12:
                    ts_int *= 1000
                date = datetime.utcfromtimestamp(ts_int / 1000.0).strftime("%Y-%m-%d")
        except Exception:
            date = str(ts)[:10] if isinstance(ts, str) else str(ts)
        tvl_f = float(tvl) if tvl is not None else 0.0
        apy_dec = apy_to_decimal(apy_raw)
        vol = derive_volume_usd(tvl_f, apy_dec, fee_tier)
        rows.append({"Date": date, "TVL_USD": tvl_f, "Estimated_Volume_USD": vol, "APY": apy_dec * 100.0})
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.sort_values("Date").drop_duplicates(subset=["Date"], keep="last").reset_index(drop=True)


def main() -> None:
    print("DeFi Llama Loader | Uniswap V3 wstETH/WETH Arbitrum\n")
    print("1. Buscando pool wstETH/WETH em yields.llama.fi/pools ...")
    pool_uuid = find_wsteth_weth_arbitrum_pool()
    print(f"   Pool UUID: {pool_uuid}")
    print("2. Baixando histórico (chart)...")
    chart_data = fetch_chart_data(pool_uuid)
    print(f"   Pontos: {len(chart_data)}")
    if not chart_data:
        print("Nenhum dado no chart.")
        return
    fee_tier = 0.0001  # 0.01%; ou 0.0005 para 0.05%
    df = build_dataframe(chart_data, fee_tier=fee_tier)
    df.to_csv(OUTPUT_CSV, index=False)
    print(f"3. CSV salvo: {OUTPUT_CSV} ({len(df)} linhas)")
    fig, ax1 = plt.subplots(figsize=(12, 5))
    ax1.plot(pd.to_datetime(df["Date"]), df["TVL_USD"], color="blue", alpha=0.9, label="TVL (USD)")
    ax1.set_ylabel("TVL (USD)")
    ax1.legend(loc="upper left")
    ax2 = ax1.twinx()
    ax2.plot(pd.to_datetime(df["Date"]), df["Estimated_Volume_USD"], color="orange", alpha=0.9, label="Volume est. (USD/dia)")
    ax2.set_ylabel("Volume (USD/dia)")
    ax2.legend(loc="upper right")
    plt.title("Uniswap V3 wstETH/WETH Arbitrum | TVL e Volume")
    fig.tight_layout()
    fig.savefig(DEFI_DIR / "defi_llama_lst_tvl_volume.png", dpi=150, bbox_inches="tight")
    plt.close()
    print("4. Gráfico salvo: defi_llama_lst_tvl_volume.png\nConcluído.")


if __name__ == "__main__":
    main()
