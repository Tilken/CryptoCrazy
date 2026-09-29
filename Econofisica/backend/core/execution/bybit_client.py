"""
Cliente Bybit — wrapper para a API REST/WebSocket da Bybit.

Suporta:
  - Dados históricos (OHLCV)
  - Preço atual via REST
  - Envio de ordens (market/limit)
  - Consulta de posições abertas
  - Microestrutura: Order Book, Recent Trades, Open Interest

Usa a biblioteca pybit para conexão.
"""
import asyncio
import logging
import time
from typing import Optional, Dict, Any, List
from datetime import datetime, timezone

import pandas as pd
import httpx
from .circuit_breaker import CircuitBreaker, CircuitBreakerOpenException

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
    Protegido por Circuit Breaker para resiliência.
    """

    def __init__(self, api_key: str = None, api_secret: str = None, testnet: bool = False):
        self.api_key = api_key
        self.api_secret = api_secret
        self.base_url = "https://api-testnet.bybit.com" if testnet else BYBIT_REST_URL
        self._client = httpx.AsyncClient(timeout=30.0)
        
        # Circuit Breakers separados para dados e ordens
        self.cb_data = CircuitBreaker(failure_threshold=10, recovery_timeout=30, name="Bybit-Data")
        self.cb_orders = CircuitBreaker(failure_threshold=3, recovery_timeout=60, name="Bybit-Orders")

    async def close(self):
        await self._client.aclose()

    # ── Dados de Mercado (público) ────────────────────────────────────────────

    async def _fetch_klines(self, symbol: str, interval: str, limit: int, start_ms: Optional[int], end_ms: Optional[int], category: str = "linear") -> pd.DataFrame:
        bybit_interval = TIMEFRAME_MAP.get(interval, interval)
        params = {
            "category": category,
            "symbol": symbol,
            "interval": bybit_interval,
            "limit": min(limit, 1000),
        }
        if start_ms:
            params["start"] = start_ms
        if end_ms:
            params["end"] = end_ms

        resp = await self._client.get(f"{self.base_url}/v5/market/kline", params=params)
        resp.raise_for_status()
        data = resp.json()

        if data.get("retCode") != 0:
            raise Exception(f"Bybit API erro: {data.get('retMsg')}")

        raw = data["result"]["list"]
        if not raw:
            return pd.DataFrame()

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

    async def get_klines(
        self,
        symbol: str,
        interval: str,
        limit: int = 200,
        start_ms: Optional[int] = None,
        end_ms: Optional[int] = None,
        category: str = "linear",
    ) -> pd.DataFrame:
        try:
            return await self.cb_data.call(self._fetch_klines, symbol, interval, limit, start_ms, end_ms, category)
        except CircuitBreakerOpenException as e:
            logger.error(str(e))
            return pd.DataFrame()
        except Exception as e:
            logger.error(f"Erro ao buscar klines {symbol} {interval}: {e}")
            return pd.DataFrame()

    async def _fetch_ticker(self, symbol: str, category: str = "linear") -> Optional[dict]:
        resp = await self._client.get(
            f"{self.base_url}/v5/market/tickers",
            params={"category": category, "symbol": symbol},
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
        raise Exception(f"Bybit API ticker erro: {data.get('retMsg')}")

    async def get_ticker(self, symbol: str, category: str = "linear") -> Optional[dict]:
        try:
            return await self.cb_data.call(self._fetch_ticker, symbol, category)
        except Exception as e:
            logger.error(f"Erro ao buscar ticker {symbol}: {e}")
            return None

    async def get_current_price(self, symbol: str, category: str = "linear") -> Optional[float]:
        ticker = await self.get_ticker(symbol, category=category)
        return ticker["last_price"] if ticker else None

    # ── Microestrutura (Novo Tier 0) ────────────────────────────────────────

    async def _fetch_orderbook(self, symbol: str, limit: int = 50) -> Dict[str, Any]:
        """Busca L2 Order Book snapshot."""
        resp = await self._client.get(
            f"{self.base_url}/v5/market/orderbook",
            params={"category": "linear", "symbol": symbol, "limit": limit}
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("retCode") == 0:
            return data["result"]
        raise Exception(f"Bybit API orderbook erro: {data.get('retMsg')}")

    async def get_orderbook(self, symbol: str, limit: int = 50) -> Dict[str, Any]:
        """
        Retorna {s: symbol, b: [[price, size], ...], a: [[price, size], ...], ts: timestamp}
        """
        try:
            return await self.cb_data.call(self._fetch_orderbook, symbol, limit)
        except Exception as e:
            logger.error(f"Erro Orderbook {symbol}: {e}")
            return {}

    async def _fetch_recent_trades(self, symbol: str, limit: int = 500) -> List[Dict[str, Any]]:
        """Busca trades recentes públicos."""
        resp = await self._client.get(
            f"{self.base_url}/v5/market/recent-trade",
            params={"category": "linear", "symbol": symbol, "limit": limit}
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("retCode") == 0:
            return data["result"]["list"]
        raise Exception(f"Bybit API trades erro: {data.get('retMsg')}")

    async def get_public_trade_history(self, symbol: str, limit: int = 500) -> List[Dict[str, Any]]:
        """
        Retorna lista de trades: [{execId, symbol, price, size, side, time, isBlockTrade}, ...]
        Side = Buy (Taker Buy) ou Sell (Taker Sell)
        """
        try:
            return await self.cb_data.call(self._fetch_recent_trades, symbol, limit)
        except Exception as e:
            logger.error(f"Erro Trades {symbol}: {e}")
            return []

    async def _fetch_open_interest(self, symbol: str, interval: str = "1h") -> List[Dict[str, Any]]:
        """Busca histórico de Open Interest."""
        time_map = {"5m": "5min", "15m": "15min", "30m": "30min", "1h": "1h", "4h": "4h", "1d": "1d"}
        bybit_interval = time_map.get(interval, "1h")
        
        resp = await self._client.get(
            f"{self.base_url}/v5/market/open-interest",
            params={"category": "linear", "symbol": symbol, "intervalTime": bybit_interval, "limit": 50}
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("retCode") == 0:
            return data["result"]["list"]
        raise Exception(f"Bybit API OI erro: {data.get('retMsg')}")

    async def get_open_interest(self, symbol: str, interval: str = "1h") -> List[Dict[str, Any]]:
        """
        Retorna histórico de OI: [{openInterest, timestamp}, ...]
        """
        try:
            return await self.cb_data.call(self._fetch_open_interest, symbol, interval)
        except Exception as e:
            logger.error(f"Erro OI {symbol}: {e}")
            return []

    async def get_open_interest_historical(
        self, symbol: str, interval: str = "5m", *, end_ms: int = None, limit: int = 200
    ) -> List[Dict[str, Any]]:
        """
        Busca OI histórico com paginação via endTime.

        Bybit /v5/market/open-interest retorna no máximo 200 registros por call.
        Retorna lista de dicts: [{openInterest, timestamp}, ...] ordenados do mais
        recente ao mais antigo.
        """
        time_map = {"5m": "5min", "15m": "15min", "30m": "30min", "1h": "1h", "4h": "4h", "1d": "1d"}
        bybit_interval = time_map.get(interval, "5min")
        params = {
            "category": "linear",
            "symbol": symbol,
            "intervalTime": bybit_interval,
            "limit": min(limit, 200),
        }
        if end_ms is not None:
            params["endTime"] = str(end_ms)

        try:
            resp = await self._client.get(
                f"{self.base_url}/v5/market/open-interest", params=params
            )
            resp.raise_for_status()
            data = resp.json()
            if data.get("retCode") == 0:
                return data["result"]["list"]
            logger.error(f"Bybit OI historical erro: {data.get('retMsg')}")
            return []
        except Exception as e:
            logger.error(f"Erro OI historical {symbol}: {e}")
            return []

    # ── Saldo (requer autenticação) ───────────────────────────────────────────

    async def _fetch_wallet_balance(self) -> dict:
        """Busca saldo total da conta (Unified Trading Account)."""
        def _sync_balance():
            from pybit.unified_trading import HTTP
            session = HTTP(
                api_key=self.api_key,
                api_secret=self.api_secret,
                testnet=(self.base_url == "https://api-testnet.bybit.com")
            )
            return session.get_wallet_balance(accountType="UNIFIED")
        result = await asyncio.to_thread(_sync_balance)
        if result["retCode"] == 0:
            coins = result["result"]["list"]
            if coins:
                return coins[0]  # first account entry
            return {}
        raise Exception(f"Bybit API wallet erro: {result['retMsg']}")

    async def get_wallet_balance(self) -> Optional[dict]:
        """
        Retorna info de saldo: {totalEquity, totalWalletBalance, ...}
        Returns None if no API key or on error.
        """
        if not self.api_key or not self.api_secret:
            return None
        try:
            return await self.cb_data.call(self._fetch_wallet_balance)
        except Exception as e:
            logger.error(f"Erro ao buscar saldo wallet: {e}")
            return None

    # ── Posições (requer autenticação) ────────────────────────────────────────

    async def _fetch_positions(self, symbol: str) -> List[Dict[str, Any]]:
        # E4 fix: wrap synchronous pybit calls in thread to avoid blocking event loop
        def _sync_fetch():
            from pybit.unified_trading import HTTP
            session = HTTP(
                api_key=self.api_key,
                api_secret=self.api_secret,
                testnet=(self.base_url == "https://api-testnet.bybit.com")
            )
            return session.get_positions(category="linear", symbol=symbol)
        result = await asyncio.to_thread(_sync_fetch)
        if result["retCode"] == 0:
            return result["result"]["list"]
        else:
            raise Exception(f"Erro Bybit Posicoes: {result['retMsg']}")

    async def get_positions(self, symbol: str) -> List[Dict[str, Any]]:
        """Retorna lista de posições abertas para um símbolo."""
        if not self.api_key or not self.api_secret:
            return []
        try:
            return await self.cb_data.call(self._fetch_positions, symbol)
        except Exception as e:
            logger.error(f"Erro ao buscar posições {symbol}: {e}")
            return []

    async def set_leverage(self, symbol: str, leverage: float) -> bool:
        """Configura alavancagem para o símbolo na Bybit."""
        if not self.api_key or not self.api_secret:
            return False
        
        # E4 fix: wrap synchronous pybit calls in thread
        def _sync_set():
            from pybit.unified_trading import HTTP
            session = HTTP(
                api_key=self.api_key,
                api_secret=self.api_secret,
                testnet=(self.base_url == "https://api-testnet.bybit.com")
            )
            lev_str = str(round(float(leverage), 2))
            result = session.set_leverage(
                category="linear",
                symbol=symbol,
                buyLeverage=lev_str,
                sellLeverage=lev_str,
            )
            if result["retCode"] == 0 or "already set" in result["retMsg"]:
                return True
            else:
                logger.error(f"Erro Bybit SetLeverage: {result['retMsg']}")
                return False

        async def _set():
            return await asyncio.to_thread(_sync_set)

        try:
            return await self.cb_orders.call(_set)
        except Exception as e:
            logger.error(f"Exceção ao configurar alavancagem {symbol}: {e}")
            return False

    # ── Ordens (requer autenticação) ─────────────────────────────────────────

    async def _execute_order(self, symbol: str, side: str, qty: float, order_type: str, price: Optional[float], stop_loss: Optional[float], take_profit: Optional[float]) -> Optional[dict]:
        # E4 fix: wrap synchronous pybit calls in thread to avoid blocking event loop
        def _sync_order():
            from pybit.unified_trading import HTTP
            session = HTTP(
                api_key=self.api_key,
                api_secret=self.api_secret,
                testnet=(self.base_url == "https://api-testnet.bybit.com")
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
            return session.place_order(**params)

        result = await asyncio.to_thread(_sync_order)
        if result["retCode"] == 0:
            return result["result"]
        else:
            raise Exception(f"Erro Bybit Ordem: {result['retMsg']}")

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
        if not self.api_key or not self.api_secret:
            logger.error("API key não configurada para envio de ordens")
            return None

        try:
            return await self.cb_orders.call(self._execute_order, symbol, side, qty, order_type, price, stop_loss, take_profit)
        except Exception as e:
            logger.error(f"Exceção ao enviar ordem: {e}")
            return None


# Instância global pública (sem autenticação) para dados de mercado
public_client = BybitClient()
