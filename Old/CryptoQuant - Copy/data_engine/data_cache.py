"""
Data Cache - Sistema de Cache para Dados de Mercado

Permite salvar e carregar dados da Bybit localmente para evitar
buscas repetidas e acelerar o desenvolvimento.
"""

import numpy as np
import json
import os
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, Tuple, List
import logging

logger = logging.getLogger(__name__)


class DataCache:
    """
    Cache de dados de mercado em disco.
    
    Salva dados em formato NPZ (NumPy) para carregamento rápido.
    """
    
    def __init__(self, cache_dir: str = "data/cache"):
        """
        Inicializa o cache.
        
        Args:
            cache_dir: Diretório para armazenar os arquivos de cache
        """
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.metadata_file = self.cache_dir / "metadata.json"
        self.metadata = self._load_metadata()
    
    def _load_metadata(self) -> Dict[str, Any]:
        """Carrega metadados do cache."""
        if self.metadata_file.exists():
            try:
                with open(self.metadata_file, 'r') as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"Erro ao carregar metadata: {e}")
        return {}
    
    def _save_metadata(self):
        """Salva metadados do cache."""
        try:
            with open(self.metadata_file, 'w') as f:
                json.dump(self.metadata, f, indent=2, default=str)
        except Exception as e:
            logger.error(f"Erro ao salvar metadata: {e}")
    
    def _get_cache_key(self, symbol: str, interval: str, days: int) -> str:
        """Gera chave única para o cache."""
        return f"{symbol}_{interval}_{days}d"
    
    def _get_cache_path(self, cache_key: str) -> Path:
        """Retorna o caminho do arquivo de cache."""
        return self.cache_dir / f"{cache_key}.npz"
    
    def has_cached(self, symbol: str, interval: str, days: int, max_age_hours: int = 24) -> bool:
        """
        Verifica se há dados em cache válidos.
        
        Args:
            symbol: Símbolo do par
            interval: Intervalo (1h, 4h, etc)
            days: Número de dias
            max_age_hours: Idade máxima do cache em horas
            
        Returns:
            True se há cache válido
        """
        cache_key = self._get_cache_key(symbol, interval, days)
        cache_path = self._get_cache_path(cache_key)
        
        if not cache_path.exists():
            return False
        
        # Verifica idade do cache
        if cache_key in self.metadata:
            cached_at = datetime.fromisoformat(self.metadata[cache_key].get('cached_at', '2000-01-01'))
            age = datetime.now() - cached_at
            if age.total_seconds() > max_age_hours * 3600:
                logger.info(f"Cache expirado para {cache_key} (idade: {age})")
                return False
        
        return True
    
    def save(
        self,
        symbol: str,
        interval: str,
        days: int,
        data: Dict[str, np.ndarray],
        prices: np.ndarray,
        timestamps: np.ndarray
    ) -> bool:
        """
        Salva dados no cache.
        
        Args:
            symbol: Símbolo do par
            interval: Intervalo
            days: Número de dias
            data: Dicionário com dados OHLCV
            prices: Array de preços
            timestamps: Array de timestamps
            
        Returns:
            True se salvou com sucesso
        """
        cache_key = self._get_cache_key(symbol, interval, days)
        cache_path = self._get_cache_path(cache_key)
        
        try:
            # Converte timestamps para formato serializável
            if hasattr(timestamps[0], 'timestamp'):
                # É datetime
                ts_numeric = np.array([t.timestamp() for t in timestamps])
            else:
                ts_numeric = timestamps.astype(float)
            
            # Salva em formato NPZ
            np.savez_compressed(
                cache_path,
                prices=prices,
                timestamps=ts_numeric,
                **data
            )
            
            # Atualiza metadata
            self.metadata[cache_key] = {
                'symbol': symbol,
                'interval': interval,
                'days': days,
                'n_points': len(prices),
                'cached_at': datetime.now().isoformat(),
                'file': str(cache_path.name)
            }
            self._save_metadata()
            
            logger.info(f"Dados salvos em cache: {cache_key} ({len(prices)} pontos)")
            return True
            
        except Exception as e:
            logger.error(f"Erro ao salvar cache: {e}")
            return False
    
    def load(
        self,
        symbol: str,
        interval: str,
        days: int
    ) -> Optional[Tuple[Dict[str, np.ndarray], np.ndarray, np.ndarray]]:
        """
        Carrega dados do cache.
        
        Args:
            symbol: Símbolo do par
            interval: Intervalo
            days: Número de dias
            
        Returns:
            Tupla (data, prices, timestamps) ou None se não encontrado
        """
        cache_key = self._get_cache_key(symbol, interval, days)
        cache_path = self._get_cache_path(cache_key)
        
        if not cache_path.exists():
            return None
        
        try:
            # Carrega do NPZ
            loaded = np.load(cache_path)
            
            # Reconstrói data dict
            data = {}
            for key in ['open', 'high', 'low', 'close', 'volume']:
                if key in loaded:
                    data[key] = loaded[key]
            
            prices = loaded['prices']
            
            # Reconstrói timestamps
            ts_numeric = loaded['timestamps']
            timestamps = np.array([datetime.fromtimestamp(t) for t in ts_numeric])
            
            logger.info(f"Dados carregados do cache: {cache_key} ({len(prices)} pontos)")
            return data, prices, timestamps
            
        except Exception as e:
            logger.error(f"Erro ao carregar cache: {e}")
            return None
    
    def list_cached(self) -> List[Dict[str, Any]]:
        """Lista todos os dados em cache."""
        return list(self.metadata.values())
    
    def clear(self, symbol: str = None, interval: str = None):
        """
        Limpa o cache.
        
        Args:
            symbol: Se especificado, limpa apenas este símbolo
            interval: Se especificado, limpa apenas este intervalo
        """
        keys_to_remove = []
        
        for cache_key, info in self.metadata.items():
            should_remove = True
            if symbol and info.get('symbol') != symbol:
                should_remove = False
            if interval and info.get('interval') != interval:
                should_remove = False
            
            if should_remove:
                keys_to_remove.append(cache_key)
        
        for cache_key in keys_to_remove:
            cache_path = self._get_cache_path(cache_key)
            try:
                if cache_path.exists():
                    cache_path.unlink()
                del self.metadata[cache_key]
                logger.info(f"Cache removido: {cache_key}")
            except Exception as e:
                logger.error(f"Erro ao remover cache {cache_key}: {e}")
        
        self._save_metadata()
    
    def get_cache_size_mb(self) -> float:
        """Retorna o tamanho total do cache em MB."""
        total_size = 0
        for cache_key in self.metadata:
            cache_path = self._get_cache_path(cache_key)
            if cache_path.exists():
                total_size += cache_path.stat().st_size
        return total_size / (1024 * 1024)


# Instância global do cache
_global_cache: Optional[DataCache] = None


def get_data_cache() -> DataCache:
    """Retorna a instância global do cache."""
    global _global_cache
    if _global_cache is None:
        _global_cache = DataCache()
    return _global_cache
