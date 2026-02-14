"""
Bybit API Data Fetcher

Busca dados históricos de criptomoedas da API da Bybit.
Inclui validação e limpeza de dados reais via BybitDataValidator.
"""

import numpy as np
import pandas as pd
from typing import Dict, Optional, Tuple, Union
from datetime import datetime, timedelta
import requests
import time
import logging

logger = logging.getLogger(__name__)


class BybitDataValidator:
    """
    Valida qualidade de dados reais antes de usar.
    """

    @staticmethod
    def validate_ohlc_consistency(data: Dict[str, np.ndarray]) -> bool:
        """
        Verifica consistência OHLC:
        - High >= Open, Close, Low
        - Low <= Open, Close, High
        - Volume > 0
        """
        high = np.asarray(data["high"])
        low = np.asarray(data["low"])
        open_price = np.asarray(data["open"])
        close = np.asarray(data["close"])
        volume = np.asarray(data["volume"])

        issues = []

        if not np.all(high >= np.maximum(open_price, close)):
            issues.append("High menor que Open/Close")

        if not np.all(low <= np.minimum(open_price, close)):
            issues.append("Low maior que Open/Close")

        if not np.all(volume > 0):
            issues.append("Volume zero ou negativo")

        if issues:
            logger.warning("Problemas nos dados: %s", ", ".join(issues))
            return False

        return True

    @staticmethod
    def detect_outliers(
        returns: np.ndarray,
        threshold: float = 15.0,
        warn_if_above_pct: float = 0.02,
    ) -> np.ndarray:
        """
        Detecta outliers extremos (possíveis erros de dados).

        Retorna máscara booleana onde True = outlier (|return| > threshold * MAD).
        Só emite aviso se a quantidade de outliers for > warn_if_above_pct dos dados
        (evita spam em mercados com fat tails onde 10 MAD ainda é comum).
        """
        try:
            from scipy.stats import median_abs_deviation
        except ImportError:
            median = np.nanmedian(returns)
            mad = np.nanmedian(np.abs(returns - median))
            if mad <= 0:
                return np.zeros(len(returns), dtype=bool)
            z_scores = np.abs((returns - median) / mad)
            outliers = z_scores > threshold
            n_out = int(np.sum(outliers))
            if n_out > max(5, int(len(returns) * warn_if_above_pct)):
                logger.warning(
                    "%d outliers detectados (>.1f MAD) - possivel erro de dados",
                    n_out, threshold,
                )
            return outliers

        mad = median_abs_deviation(returns, nan_policy="omit")
        median = np.nanmedian(returns)
        if mad <= 0:
            mad = 1e-10
        z_scores = np.abs((returns - median) / mad)
        outliers = z_scores > threshold
        n_out = int(np.sum(outliers))
        if n_out > max(5, int(len(returns) * warn_if_above_pct)):
            logger.warning(
                "%d outliers detectados (>.1f MAD) - possivel erro de dados",
                n_out, threshold,
            )
        return outliers

    @staticmethod
    def fill_missing_data(
        data: Dict[str, np.ndarray],
        timestamps: Optional[np.ndarray] = None,
    ) -> Union[Dict[str, np.ndarray], Tuple[Dict[str, np.ndarray], np.ndarray]]:
        """
        Preenche gaps de dados (forward fill + interpolação).

        Se timestamps for fornecido, retorna (data, timestamps) alinhados
        após eventual dropna. Caso contrário retorna apenas data.
        """
        df = pd.DataFrame(data)
        if timestamps is not None:
            df["_timestamp"] = timestamps

        df = df.ffill()
        df = df.interpolate(method="linear", limit=5)
        df = df.dropna()

        result = {col: df[col].values for col in data.keys()}

        if timestamps is not None and "_timestamp" in df.columns:
            return result, df["_timestamp"].values
        if timestamps is not None:
            return result, np.arange(len(df), dtype=timestamps.dtype)
        return result


class BybitDataFetcher:
    """
    Classe para buscar dados históricos da Bybit.
    
    Usa a API pública da Bybit (não requer autenticação para dados históricos).
    """
    
    BASE_URL = "https://api.bybit.com"
    
    # Lista de símbolos populares
    POPULAR_SYMBOLS = [
        "BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT",
        "ADAUSDT", "DOGEUSDT", "AVAXUSDT", "DOTUSDT", "LINKUSDT",
        "MATICUSDT", "LTCUSDT", "UNIUSDT", "ATOMUSDT", "ETCUSDT"
    ]
    
    def __init__(self):
        """Inicializa o fetcher."""
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'QuantFactory/1.0'
        })
    
    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 1000,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None
    ) -> pd.DataFrame:
        """
        Busca dados de candlestick (OHLCV) da Bybit.
        
        Args:
            symbol: Símbolo do par (ex: "BTCUSDT")
            interval: Intervalo ("1", "3", "5", "15", "30", "60", "120", "240", "360", "720", "D", "M", "W")
            limit: Número máximo de candles (máx 200 por requisição)
            start_time: Data inicial
            end_time: Data final
            
        Returns:
            DataFrame com colunas: timestamp, open, high, low, close, volume
        """
        # Mapeia intervalos para formato Bybit
        interval_map = {
            "1m": "1", "3m": "3", "5m": "5", "15m": "15", "30m": "30",
            "1h": "60", "2h": "120", "4h": "240", "6h": "360", "12h": "720",
            "1d": "D", "1w": "W", "1M": "M"
        }
        
        bybit_interval = interval_map.get(interval, "60")
        
        # Converte timestamps
        start_ms = None
        end_ms = None
        
        if start_time:
            start_ms = int(start_time.timestamp() * 1000)
        if end_time:
            end_ms = int(end_time.timestamp() * 1000)
        
        # Se limit > 200, precisa fazer múltiplas requisições
        all_data = []
        current_limit = min(limit, 200)  # Bybit permite até 200 por requisição
        current_end = end_ms
        max_iterations = (limit // 200) + 10  # Limite de segurança para evitar loops infinitos
        iteration = 0
        
        while len(all_data) < limit and iteration < max_iterations:
            iteration += 1
            params = {
                "category": "spot",  # ou "linear" para futuros
                "symbol": symbol,
                "interval": bybit_interval,
                "limit": current_limit
            }
            
            if current_end:
                params["end"] = current_end
            
            try:
                response = self.session.get(
                    f"{self.BASE_URL}/v5/market/kline",
                    params=params,
                    timeout=10
                )
                response.raise_for_status()
                data = response.json()
                
                if data.get("retCode") != 0:
                    raise Exception(f"Bybit API error: {data.get('retMsg', 'Unknown error')}")
                
                klines = data.get("result", {}).get("list", [])
                
                if not klines:
                    break
                
                # Bybit retorna em ordem reversa (mais recente primeiro)
                klines.reverse()
                all_data.extend(klines)
                
                # Se não pediu start_time, para após primeira requisição
                if not start_time:
                    break
                
                # Atualiza end_time para próxima requisição
                if len(klines) > 0:
                    try:
                        # Converte timestamp para int64 de forma segura
                        first_timestamp = int(klines[0][0])
                        current_end = first_timestamp - 1  # Timestamp do primeiro candle - 1ms
                    except (ValueError, OverflowError):
                        # Se houver erro na conversão, para o loop
                        break
                
                # Se já temos dados suficientes
                if len(all_data) >= limit:
                    break
                
                # Rate limiting (aumentado para evitar bloqueio da API)
                time.sleep(0.2)
                
            except requests.exceptions.RequestException as e:
                raise Exception(f"Erro ao buscar dados da Bybit: {e}")
        
        # Limita ao número solicitado
        all_data = all_data[:limit]
        
        if not all_data:
            raise Exception(f"Nenhum dado encontrado para {symbol}")
        
        # Converte para DataFrame
        df = pd.DataFrame(all_data, columns=[
            "timestamp", "open", "high", "low", "close", "volume", "turnover"
        ])
        
        # Converte tipos - evita overflow usando conversão segura
        # Converte timestamp de string para int64 primeiro, depois para datetime
        # Usa pd.to_numeric com downcast=None para manter int64 (evita overflow)
        timestamp_numeric = pd.to_numeric(df["timestamp"], errors='coerce', downcast=None)
        df["timestamp"] = pd.to_datetime(timestamp_numeric, unit="ms", errors='coerce')
        
        # Remove linhas com timestamps inválidos
        df = df.dropna(subset=['timestamp'])
        
        for col in ["open", "high", "low", "close", "volume"]:
            df[col] = pd.to_numeric(df[col], errors='coerce')
        
        # Remove colunas extras e linhas com NaN
        df = df[["timestamp", "open", "high", "low", "close", "volume"]].dropna()
        
        # Ordena por timestamp (mais antigo primeiro)
        df = df.sort_values("timestamp").reset_index(drop=True)
        
        if len(df) == 0:
            raise Exception(f"Nenhum dado válido encontrado para {symbol} após conversão")
        
        return df
    
    def get_symbols_list(self) -> list:
        """
        Retorna lista de símbolos disponíveis.
        
        Returns:
            Lista de símbolos
        """
        try:
            response = self.session.get(
                f"{self.BASE_URL}/v5/market/instruments-info",
                params={"category": "spot"},
                timeout=10
            )
            response.raise_for_status()
            data = response.json()
            
            if data.get("retCode") == 0:
                instruments = data.get("result", {}).get("list", [])
                symbols = [inst["symbol"] for inst in instruments if inst.get("status") == "Trading"]
                return sorted(symbols)
            else:
                # Fallback para lista popular
                return self.POPULAR_SYMBOLS
        except:
            # Fallback para lista popular
            return self.POPULAR_SYMBOLS
    
    def fetch_data_for_mining(
        self,
        symbol: str,
        interval: str = "1h",
        days: int = 1095  # 3 anos por padrão
    ) -> Tuple[Dict[str, np.ndarray], np.ndarray, np.ndarray]:
        """
        Busca dados formatados para mineração.
        
        Args:
            symbol: Símbolo (ex: "BTCUSDT")
            interval: Intervalo (ex: "1h")
            days: Número de dias de histórico (padrão: 1095 = 3 anos)
            
        Returns:
            Tupla (data_dict, prices, timestamps)
        """
        # Calcula datas
        end_time = datetime.now()
        start_time = end_time - timedelta(days=days)
        
        # Calcula limit baseado no intervalo
        # Para intervalos menores, precisa de mais candles
        interval_multiplier = {
            "1m": 1440,   # 24h * 60min
            "5m": 288,    # 24h * 12 (5min intervals)
            "15m": 96,    # 24h * 4 (15min intervals)
            "30m": 48,    # 24h * 2 (30min intervals)
            "1h": 24,     # 24 candles por dia
            "4h": 6,      # 6 candles por dia
            "1d": 1       # 1 candle por dia
        }
        
        candles_per_day = interval_multiplier.get(interval, 24)
        total_limit = days * candles_per_day
        
        # Para grandes períodos, o código faz múltiplas requisições automaticamente
        # Não limitamos aqui, deixamos o get_klines fazer o trabalho
        # Busca dados
        df = self.get_klines(symbol, interval, limit=total_limit, start_time=start_time)

        # Converte para formato esperado
        data = {
            "open": df["open"].values,
            "high": df["high"].values,
            "low": df["low"].values,
            "close": df["close"].values,
            "volume": df["volume"].values,
        }

        # Convert timestamps to Unix timestamps (integers) for compatibility
        # Convert from datetime64 to Unix timestamp
        timestamps = (df["timestamp"].astype('int64') / 1e9).astype(int)

        # Validação e limpeza de dados reais
        validator = BybitDataValidator()
        data, timestamps = validator.fill_missing_data(data, timestamps)
        if not validator.validate_ohlc_consistency(data):
            raise ValueError("Dados OHLC inconsistentes após validação.")
        returns = np.diff(np.log(data["close"].astype(float) + 1e-12))
        if len(returns) > 0:
            validator.detect_outliers(returns, threshold=15.0, warn_if_above_pct=0.02)

        prices = data["close"]

        # Ensure we return numpy arrays in the correct format
        # data is already a dict of numpy arrays
        # prices is a numpy array
        # timestamps should be numpy array of integers
        timestamps = np.array(timestamps, dtype=np.int64)

        return data, prices, timestamps
