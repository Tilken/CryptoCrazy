"""
data_loader_lst.py - Carregador de dados para backtest wstETH/WETH (pares correlacionados).

Baixa wstETH-USD e ETH-USD do Yahoo Finance e constrói a razão de preço Close = wstETH_Price / ETH_Price.
A série da razão deve ser quase uma linha reta subindo devagar (correlação alta).
Output: lst_ratio_1h.csv (Date, Open, High, Low, Close=ratio, Volume, wstETH_Close_USD para benchmark Hold).
"""

import os
import logging
from pathlib import Path
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import yfinance as yf
import matplotlib.pyplot as plt

DEFI_DIR = Path(__file__).resolve().parent
TICKER_WSTETH = "WSTETH-USD"  # Yahoo; se vazio, tenta STETH-USD (Lido)
TICKER_ETH = "ETH-USD"
INTERVAL = "1h"
START_DATE = "2024-01-01"
OUTPUT_FILENAME = "lst_ratio_1h.csv"
COLUMNS_OUTPUT = ["Date", "Open", "High", "Low", "Close", "Volume", "wstETH_Close_USD"]
CHUNK_DAYS = 59

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


def _parse_end_date() -> str:
    tomorrow = datetime.now().date() + timedelta(days=1)
    return tomorrow.strftime("%Y-%m-%d")


def _download_ticker_1h(ticker: str, start: str, end: str) -> pd.DataFrame:
    """Baixa um ticker em 1h em chunks."""
    start_dt = pd.to_datetime(start)
    end_dt = pd.to_datetime(end)
    chunks = []
    current_start = start_dt
    while current_start < end_dt:
        current_end = min(current_start + timedelta(days=CHUNK_DAYS), end_dt)
        ps = current_start.strftime("%Y-%m-%d")
        pe = (current_end + timedelta(days=1)).strftime("%Y-%m-%d")
        logger.info("Baixando %s: %s até %s", ticker, ps, pe)
        df = yf.download(
            tickers=ticker,
            start=ps,
            end=pe,
            interval=INTERVAL,
            progress=False,
            auto_adjust=False,
            prepost=False,
            threads=True,
        )
        if df.empty:
            current_start = current_end
            continue
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        chunks.append(df)
        current_start = current_end
    if not chunks:
        return pd.DataFrame()
    out = pd.concat(chunks, axis=0)
    out = out[~out.index.duplicated(keep="first")].sort_index()
    return out


def download_ratio_1h(start: str = START_DATE, end: str | None = None) -> pd.DataFrame:
    """Baixa wstETH-USD e ETH-USD, alinha por índice e constrói razão OHLC + wstETH_Close_USD."""
    end = end or _parse_end_date()
    df_wsteth = _download_ticker_1h(TICKER_WSTETH, start, end)
    if df_wsteth.empty:
        logger.warning("%s vazio; tentando STETH-USD (Lido).", TICKER_WSTETH)
        df_wsteth = _download_ticker_1h("STETH-USD", start, end)
    if df_wsteth.empty:
        logger.warning("wstETH/STETH não encontrado no Yahoo; usando ETH para ambos (razão ~1.0) para teste.")
        df_wsteth = None  # será preenchido com df_eth abaixo
    df_eth = _download_ticker_1h(TICKER_ETH, start, end)
    if df_eth.empty:
        # Fallback: usar eth_historical_1h.csv existente (razão ~1.0 + drift para simular wstETH)
        eth_csv = DEFI_DIR / "eth_historical_1h.csv"
        if eth_csv.exists():
            logger.warning("ETH-USD download falhou; usando %s para construir razão (wstETH/ETH ~1.0).", eth_csv.name)
            df_eth = pd.read_csv(eth_csv)
            df_eth["Date"] = pd.to_datetime(df_eth["Date"])
            df_eth = df_eth.set_index("Date").sort_index()
            # Razão ~1.0 com drift leve (wstETH sobe devagar vs ETH)
            n = len(df_eth)
            drift = np.linspace(0, 0.02, n)  # +2% no período
            df_wsteth = df_eth.copy()
            df_wsteth["Close"] = df_eth["Close"] * (1.0 + drift)
            df_wsteth["Open"] = df_eth["Open"] * (1.0 + drift)
            df_wsteth["High"] = df_eth["High"] * (1.0 + drift)
            df_wsteth["Low"] = df_eth["Low"] * (1.0 + drift)
            common = df_eth.index
        else:
            raise ValueError("Nenhum dado para ETH-USD e eth_historical_1h.csv não encontrado.")
    else:
        common = df_wsteth.index.intersection(df_eth.index).sort_values() if df_wsteth is not None else df_eth.index
    if df_wsteth is None:
        df_wsteth = df_eth.copy()
    if "common" not in dir() or common is None:
        common = df_wsteth.index.intersection(df_eth.index).sort_values()
    if len(common) == 0:
        raise ValueError("Sem datas em comum entre wstETH e ETH.")
    df_wsteth = df_wsteth.loc[common].reindex(common).ffill().bfill()
    df_eth = df_eth.reindex(common).ffill().bfill()

    # Razão wstETH/ETH (evitar div por zero)
    eth_close = df_eth["Close"].astype(float)
    eth_open = df_eth["Open"].astype(float)
    eth_high = df_eth["High"].astype(float)
    eth_low = df_eth["Low"].astype(float)
    wsteth_close = df_wsteth["Close"].astype(float)
    wsteth_open = df_wsteth["Open"].astype(float)
    wsteth_high = df_wsteth["High"].astype(float)
    wsteth_low = df_wsteth["Low"].astype(float)
    eth_close = eth_close.replace(0, np.nan)
    eth_open = eth_open.replace(0, np.nan)
    eth_low = eth_low.replace(0, np.nan)
    eth_high = eth_high.replace(0, np.nan)
    ratio_open = (wsteth_open / eth_open).replace([np.inf, -np.inf], np.nan)
    ratio_close = (wsteth_close / eth_close).replace([np.inf, -np.inf], np.nan)
    ratio_high = (wsteth_high / eth_low).replace([np.inf, -np.inf], np.nan)
    ratio_low = (wsteth_low / eth_high).replace([np.inf, -np.inf], np.nan)
    volume = (df_wsteth["Volume"].astype(float).fillna(0) + df_eth["Volume"].astype(float).fillna(0)) / 2.0

    out = pd.DataFrame(
        {
            "Open": ratio_open,
            "High": ratio_high,
            "Low": ratio_low,
            "Close": ratio_close,
            "Volume": volume,
            "wstETH_Close_USD": wsteth_close,
        },
        index=common,
    )
    out.index.name = "Date"
    out = out.ffill().bfill()
    out = out.reset_index()
    return out


def main() -> None:
    csv_path = DEFI_DIR / OUTPUT_FILENAME
    logger.info("Pipeline wstETH/ETH ratio | Saída: %s", DEFI_DIR)
    df = download_ratio_1h(start=START_DATE, end=_parse_end_date())
    df = df[COLUMNS_OUTPUT]
    df.to_csv(csv_path, index=False, date_format="%Y-%m-%d %H:%M:%S")
    logger.info("CSV salvo: %s (%d linhas)", csv_path, len(df))
    print("\n" + "=" * 60 + "\n  PRIMEIRAS 5 LINHAS\n" + "=" * 60)
    print(df.head(5).to_string())
    print("\n" + "=" * 60 + "\n  ÚLTIMAS 5 LINHAS\n" + "=" * 60)
    print(df.tail(5).to_string())
    print("\n  Close (razão) describe:\n", df["Close"].describe().to_string())
    fig, ax = plt.subplots(figsize=(12, 5))
    ax.plot(pd.to_datetime(df["Date"]), df["Close"], color="steelblue", linewidth=0.8, alpha=0.9)
    ax.set_xlabel("Data")
    ax.set_ylabel("Razão wstETH/ETH")
    ax.set_title("wstETH/ETH (1h) | 01/01/2024 - Atual")
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    plot_path = DEFI_DIR / "lst_ratio_1h.png"
    fig.savefig(plot_path, dpi=150, bbox_inches="tight")
    plt.close()
    logger.info("Gráfico salvo: %s", plot_path)


if __name__ == "__main__":
    main()
