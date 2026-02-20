"""
Cliente Bybit — wrapper para a API REST/WebSocket da Bybit.

Suporta:
  - Dados históricos (OHLCV)
  - Preço atual via REST
  - Envio de ordens (market/limit)
  - Consulta de posições abertas

Usa a biblioteca pybit para conexão.
"""
import asyncio
import logging
from typing import Optional
from datetime import datetime, timezone

import pandas as pd
import httpx

logger = logging.getLogger(__name__)

# Mapeamento de timeframe da aplicação → Bybit API
TIMEFRAME_MAP = {
    "1m": "1",
    "5m": "5",
    "15m": "15",
    "30m": "30",
    "1h": "60",
    "4h": "240",
    "1d": "D",
}

BYBIT_REST_URL = "https://api.bybit.com"


class BybitClient:
    """
    Cliente assíncrono para a API Bybit.

    Para dados públicos não é necessário API key.
    Para ordens reais, forneça api_key e api_secret.
    """

    def __init__(self, api_key: str = None, api_secret: str = None, testnet: bool = False):
        self.api_key = api_key
        self.api_secret = api_secret
        self.base_url = "https://api-testnet.bybit.com" if testnet else BYBIT_REST_URL
        self._client = httpx.AsyncClient(timeout=30.0)

    async def close(self):
        await self._client.aclose()

    # ── Dados de Mercado (público) ────────────────────────────────────────────

    async def get_klines(
        self,
        symbol: str,
        interval: str,
        limit: int = 200,
        start_ms: Optional[int] = None,
        end_ms: Optional[int] = None,
    ) -> pd.DataFrame:
        """
        Obtém candles OHLCV da Bybit.

        Args:
            symbol: Par de negociação (ex: BTCUSDT)
            interval: Timeframe da aplicação (ex: "1h", "15m")
            limit: Número de candles (máx 1000)
            start_ms: Timestamp inicial em ms (opcional)
            end_ms: Timestamp final em ms (opcional)

        Returns:
            DataFrame com colunas [timestamp, open, high, low, close, volume]
        """
        bybit_interval = TIMEFRAME_MAP.get(interval, interval)
        params = {
            "category": "linear",
            "symbol": symbol,
            "interval": bybit_interval,
            "limit": min(limit, 1000),
        }
        if start_ms:
            params["start"] = start_ms
        if end_ms:
            params["end"] = end_ms

        try:
            resp = await self._client.get(f"{self.base_url}/v5/market/kline", params=params)
            resp.raise_for_status()
            data = resp.json()

            if data.get("retCode") != 0:
                logger.error(f"Bybit API erro: {data.get('retMsg')}")
                return pd.DataFrame()

            raw = data["result"]["list"]
            if not raw:
                return pd.DataFrame()

            # Bybit retorna do mais recente ao mais antigo
            rows = []
            for candle in reversed(raw):
                rows.append({
                    "timestamp": int(candle[0]),
                    "open": float(candle[1]),
                    "high": float(candle[2]),
                    "low": float(candle[3]),
                    "close": float(candle[4]),
                    "volume": float(candle[5]),
                })

            df = pd.DataFrame(rows)
            df["datetime"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
            df.set_index("datetime", inplace=True)
            return df

        except Exception as e:
            logger.error(f"Erro ao buscar klines {symbol} {interval}: {e}")
            return pd.DataFrame()

    async def get_ticker(self, symbol: str) -> Optional[dict]:
        """Obtém ticker atual (último preço, etc.)."""
        try:
            resp = await self._client.get(
                f"{self.base_url}/v5/market/tickers",
                params={"category": "linear", "symbol": symbol},
            )
            resp.raise_for_status()
            data = resp.json()
            if data.get("retCode") == 0 and data["result"]["list"]:
                t = data["result"]["list"][0]
                return {
                    "symbol": t["symbol"],
                    "last_price": float(t["lastPrice"]),
                    "bid": float(t["bid1Price"]),
                    "ask": float(t["ask1Price"]),
                    "volume_24h": float(t["volume24h"]),
                    "price_change_pct_24h": float(t.get("price24hPcnt", 0)) * 100,
                }
        except Exception as e:
            logger.error(f"Erro ao buscar ticker {symbol}: {e}")
        return None

    async def get_current_price(self, symbol: str) -> Optional[float]:
        """Retorna o último preço de um símbolo."""
        ticker = await self.get_ticker(symbol)
        return ticker["last_price"] if ticker else None

    # ── Ordens (requer autenticação) ─────────────────────────────────────────

    async def place_order(
        self,
        symbol: str,
        side: str,          # "Buy" ou "Sell"
        qty: float,
        order_type: str = "Market",
        price: Optional[float] = None,
        stop_loss: Optional[float] = None,
        take_profit: Optional[float] = None,
    ) -> Optional[dict]:
        """
        Envia uma ordem para a Bybit.

        Requer api_key e api_secret configurados.
        """
        if not self.api_key or not self.api_secret:
            logger.error("API key não configurada para envio de ordens")
            return None

        try:
            from pybit.unified_trading import HTTP
            session = HTTP(
                api_key=self.api_key,
                api_secret=self.api_secret,
            )
            params = {
                "category": "linear",
                "symbol": symbol,
                "side": side,
                "orderType": order_type,
                "qty": str(qty),
            }
            if price and order_type == "Limit":
                params["price"] = str(price)
            if stop_loss:
                params["stopLoss"] = str(stop_loss)
            if take_profit:
                params["takeProfit"] = str(take_profit)

            result = session.place_order(**params)
            if result["retCode"] == 0:
                return result["result"]
            else:
                logger.error(f"Erro ao enviar ordem: {result['retMsg']}")
                return None

        except Exception as e:
            logger.error(f"Exceção ao enviar ordem: {e}")
            return None


# Instância global pública (sem autenticação) para dados de mercado
public_client = BybitClient()
