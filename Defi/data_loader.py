"""
data_loader.py - Carregador de dados históricos para backtest de estratégia Delta Neutra.

Engenharia de Dados | Mercado Financeiro
Ativo: ETH-USD | Intervalo: 1h | Período: 01/01/2024 até a data atual.

Uso:
    pip install -r requirements.txt
    python data_loader.py

Para exibir o gráfico em janela ao final, defina: DEFI_SHOW_PLOT=1
"""

import os
import logging
from pathlib import Path
from datetime import datetime, timedelta

import pandas as pd
import yfinance as yf
import matplotlib.pyplot as plt

# Configuração de logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# Constantes — todos os outputs ficam na pasta Defi (onde este script está)
DEFI_DIR = Path(__file__).resolve().parent
TICKER = "ETH-USD"
INTERVAL = "1h"
START_DATE = "2024-01-01"
OUTPUT_FILENAME = "eth_historical_1h.csv"
COLUMNS_OUTPUT = ["Date", "Open", "High", "Low", "Close", "Volume"]
# yfinance limita dados intradiários (~60 dias por request); usamos chunks para período longo
CHUNK_DAYS = 59


def _parse_end_date() -> str:
    """Retorna a data de hoje no formato YYYY-MM-DD (exclusiva para yfinance)."""
    tomorrow = datetime.now().date() + timedelta(days=1)
    return tomorrow.strftime("%Y-%m-%d")


def download_eth_1h(start: str = START_DATE, end: str | None = None) -> pd.DataFrame:
    """
    Baixa dados históricos de ETH-USD em intervalo 1h, em chunks se necessário.

    yfinance restringe dados intradiários a ~60 dias por requisição.
    Concatena chunks de CHUNK_DAYS dias para cobrir [start, end).
    """
    end = end or _parse_end_date()
    start_dt = pd.to_datetime(start)
    end_dt = pd.to_datetime(end)
    chunks = []

    current_start = start_dt
    while current_start < end_dt:
        current_end = min(current_start + timedelta(days=CHUNK_DAYS), end_dt)
        period_start = current_start.strftime("%Y-%m-%d")
        period_end = (current_end + timedelta(days=1)).strftime("%Y-%m-%d")

        logger.info("Baixando chunk: %s até %s", period_start, period_end)
        df_chunk = yf.download(
            tickers=TICKER,
            start=period_start,
            end=period_end,
            interval=INTERVAL,
            progress=False,
            auto_adjust=False,
            prepost=False,
            threads=True,
        )

        if df_chunk.empty:
            logger.warning("Chunk vazio para %s - %s. Continuando.", period_start, period_end)
            current_start = current_end
            continue

        # yfinance pode retornar MultiIndex nas colunas se houver um único ticker
        if isinstance(df_chunk.columns, pd.MultiIndex):
            df_chunk.columns = df_chunk.columns.get_level_values(0)
        chunks.append(df_chunk)
        current_start = current_end

    if not chunks:
        raise ValueError(
            "Nenhum dado retornado pelo yfinance. Verifique ticker, datas e conexão."
        )

    df = pd.concat(chunks, axis=0)
    # Remove duplicatas de índice (overlap entre chunks)
    df = df[~df.index.duplicated(keep="first")]
    df = df.sort_index()
    return df


def prepare_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """
    Mantém apenas colunas OHLCV, renomeia índice para 'Date' e aplica ffill em NaN.
    """
    required = ["Open", "High", "Low", "Close", "Volume"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"Colunas esperadas não encontradas no DataFrame: {missing}")

    out = df[required].copy()
    out.index.name = "Date"
    out = out.reset_index()

    # Verificação de NaN
    nan_counts = out.isna().sum()
    if nan_counts.any():
        logger.warning("Valores NaN antes do ffill:\n%s", nan_counts[nan_counts > 0])
        out = out.ffill()
        # Se ainda houver NaN no início (nada para preencher), bfill
        if out.isna().any().any():
            out = out.bfill()
        logger.info("ffill (e bfill quando necessário) aplicado.")

    return out


def save_csv(df: pd.DataFrame, filepath: Path) -> None:
    """Salva o DataFrame no CSV com colunas explícitas: Date, Open, High, Low, Close, Volume."""
    df.to_csv(filepath, index=False, columns=COLUMNS_OUTPUT, date_format="%Y-%m-%d %H:%M:%S")
    logger.info("Arquivo salvo: %s", filepath)


def print_verification(df: pd.DataFrame) -> None:
    """Imprime head(5), tail(5) e describe() de Close e Volume."""
    print("\n" + "=" * 60 + "\n  PRIMEIRAS 5 LINHAS (head)\n" + "=" * 60)
    print(df.head(5).to_string())
    print("\n" + "=" * 60 + "\n  ÚLTIMAS 5 LINHAS (tail)\n" + "=" * 60)
    print(df.tail(5).to_string())
    print("\n" + "=" * 60 + "\n  ESTATÍSTICAS DESCRITIVAS - Close e Volume\n" + "=" * 60)
    print(df[["Close", "Volume"]].describe().to_string())


def plot_close_price(df: pd.DataFrame, output_dir: Path) -> None:
    """Gera gráfico de linha do preço de fechamento (Close) ao longo do tempo na pasta Defi."""
    fig, ax = plt.subplots(figsize=(12, 5))
    dates = pd.to_datetime(df["Date"])
    ax.plot(dates, df["Close"], color="steelblue", linewidth=0.8, alpha=0.9)
    ax.set_xlabel("Data")
    ax.set_ylabel("Preço de Fechamento (USD)")
    ax.set_title("ETH-USD | Preço de Fechamento (1h) | 01/01/2024 - Atual")
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    plot_path = output_dir / "eth_close_1h.png"
    fig.savefig(plot_path, dpi=150, bbox_inches="tight")
    logger.info("Gráfico salvo: %s", plot_path)
    if os.environ.get("DEFI_SHOW_PLOT", "").strip().lower() in ("1", "true", "yes"):
        plt.show()  # Inspeção visual em janela (feche para continuar)
    plt.close()


def main() -> None:
    """Fluxo principal: download, tratamento, salvamento e verificação. Tudo na pasta Defi."""
    csv_path = DEFI_DIR / OUTPUT_FILENAME

    logger.info("Iniciando pipeline de dados | %s | %s | Saída: %s", TICKER, INTERVAL, DEFI_DIR)
    logger.info("Período: %s até (hoje)", START_DATE)

    # 1. Download
    raw = download_eth_1h(start=START_DATE, end=_parse_end_date())
    logger.info("Total de registros baixados: %d", len(raw))

    # 2. Tratamento (colunas, Date, ffill)
    df = prepare_dataframe(raw)
    logger.info("Registros após preparação: %d", len(df))

    # 3. Output CSV (sempre na pasta Defi)
    save_csv(df, csv_path)

    # 4. Verificação no console
    print_verification(df)

    # 5. Gráfico (sempre na pasta Defi)
    plot_close_price(df, DEFI_DIR)

    logger.info("Pipeline concluído com sucesso.")


if __name__ == "__main__":
    main()
