"""
Strategy Databank - Armazenamento de Estratégias Aprovadas

Gerencia o armazenamento e recuperação de estratégias validadas.
"""

import json
import pickle
import numpy as np
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, asdict
from datetime import datetime
import pandas as pd
import polars as pl


@dataclass
class StrategyRecord:
    """
    Registro de uma estratégia aprovada.
    
    Attributes:
        strategy_id: ID único da estratégia
        timestamp: Timestamp de criação
        tree_repr: Representação textual da árvore GP
        metrics: Métricas de performance
        validation_results: Resultados da validação
        monte_carlo_results: Resultados do Monte Carlo
        filter_results: Resultados dos filtros
        config: Configuração usada na evolução
    """
    strategy_id: str
    timestamp: datetime
    tree_repr: str
    metrics: Dict[str, float]
    validation_results: Optional[Dict[str, Any]] = None
    monte_carlo_results: Optional[Dict[str, Any]] = None
    filter_results: Optional[List[Dict[str, Any]]] = None
    config: Optional[Dict[str, Any]] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Converte para dicionário (serializável)."""
        data = asdict(self)
        # Converte datetime para string
        data['timestamp'] = self.timestamp.isoformat()
        return data
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'StrategyRecord':
        """Cria instância a partir de dicionário."""
        data['timestamp'] = datetime.fromisoformat(data['timestamp'])
        return cls(**data)


class StrategyDatabank:
    """
    Banco de dados de estratégias aprovadas.
    
    Armazena estratégias em formato:
    - JSON/Parquet para metadados (métricas, validação)
    - Pickle para a lógica da estratégia (árvore GP compilada)
    """
    
    def __init__(self, databank_path: str = "data/databank"):
        """
        Inicializa databank.
        
        Args:
            databank_path: Caminho para pasta do databank
        """
        self.databank_path = Path(databank_path).resolve()
        self.strategies_path = self.databank_path / "strategies"
        self.metadata_path = self.databank_path / "metadata.parquet"
        self.oos_candidates_path = self.databank_path / "oos_candidates.parquet"

        # Cria diretórios se não existirem
        self.databank_path.mkdir(parents=True, exist_ok=True)
        self.strategies_path.mkdir(parents=True, exist_ok=True)

        # Cache de metadados
        self._metadata_cache: Optional[pd.DataFrame] = None
        self._oos_cache: Optional[pd.DataFrame] = None
    
    def save_strategy(
        self,
        strategy_id: str,
        strategy_func: Any,
        record: StrategyRecord
    ) -> bool:
        """
        Salva estratégia no databank.
        
        Args:
            strategy_id: ID único da estratégia
            strategy_func: Função compilada da estratégia
            record: Registro com metadados
            
        Returns:
            True se salvou com sucesso
        """
        try:
            # Salva função compilada (pickle)
            strategy_file = self.strategies_path / f"{strategy_id}.pkl"
            with open(strategy_file, 'wb') as f:
                pickle.dump(strategy_func, f)
            
            # Atualiza metadados
            self._update_metadata(record)
            
            return True
        except Exception as e:
            print(f"[ERRO] Erro ao salvar estrategia {strategy_id}: {e}")
            return False
    
    def _update_metadata(self, record: StrategyRecord):
        """Atualiza arquivo de metadados."""
        record_dict = record.to_dict()
        
        # Converte para DataFrame
        df_row = pd.DataFrame([{
            'strategy_id': record.strategy_id,
            'timestamp': record.timestamp,
            'tree_repr': record.tree_repr[:200],  # Primeiros 200 caracteres
            'sharpe_ratio': record.metrics.get('sharpe_ratio', 0.0),
            'total_return': record.metrics.get('total_return', 0.0),
            'max_drawdown': record.metrics.get('max_drawdown', 0.0),
            'win_rate': record.metrics.get('win_rate', 0.0),
            'num_trades': record.metrics.get('num_trades', 0),
            'train_fitness': record.metrics.get('train_fitness', 0.0),
            'test_fitness': record.metrics.get('test_fitness', 0.0),
            'validation_passed': record.validation_results.get('passed', False) if record.validation_results else False,
            'monte_carlo_robust': record.monte_carlo_results.get('robust', False) if record.monte_carlo_results else False,
            'monte_carlo_pass_rate': record.monte_carlo_results.get('pass_rate', 0.0) if record.monte_carlo_results else 0.0,
        }])
        
        # Carrega metadados existentes ou cria novo
        if self.metadata_path.exists():
            existing_df = pd.read_parquet(self.metadata_path)
            # Remove duplicata se existir
            existing_df = existing_df[existing_df['strategy_id'] != record.strategy_id]
            # Concatena
            df = pd.concat([existing_df, df_row], ignore_index=True)
        else:
            df = df_row
        
        # Salva
        df.to_parquet(self.metadata_path, index=False)
        self._metadata_cache = df
    
    def load_strategy(self, strategy_id: str) -> Optional[Any]:
        """
        Carrega função compilada da estratégia.
        
        Args:
            strategy_id: ID da estratégia
            
        Returns:
            Função compilada ou None se não encontrada
        """
        strategy_file = self.strategies_path / f"{strategy_id}.pkl"
        
        if not strategy_file.exists():
            return None
        
        try:
            with open(strategy_file, 'rb') as f:
                return pickle.load(f)
        except Exception as e:
            print(f"[ERRO] Erro ao carregar estrategia {strategy_id}: {e}")
            return None
    
    def get_metadata(self) -> pd.DataFrame:
        """
        Retorna metadados de todas as estratégias.
        
        Returns:
            DataFrame com metadados
        """
        if self._metadata_cache is not None:
            return self._metadata_cache
        
        if self.metadata_path.exists():
            self._metadata_cache = pd.read_parquet(self.metadata_path)
            return self._metadata_cache
        else:
            # Retorna DataFrame vazio
            return pd.DataFrame(columns=[
                'strategy_id', 'timestamp', 'tree_repr', 'sharpe_ratio',
                'total_return', 'max_drawdown', 'win_rate', 'num_trades',
                'train_fitness', 'test_fitness', 'validation_passed',
                'monte_carlo_robust', 'monte_carlo_pass_rate'
            ])
    
    def get_strategy_record(self, strategy_id: str) -> Optional[StrategyRecord]:
        """
        Carrega registro completo de uma estratégia.
        
        Args:
            strategy_id: ID da estratégia
            
        Returns:
            StrategyRecord ou None
        """
        metadata_file = self.databank_path / f"{strategy_id}_record.json"
        
        if not metadata_file.exists():
            return None
        
        try:
            with open(metadata_file, 'r') as f:
                data = json.load(f)
            return StrategyRecord.from_dict(data)
        except Exception as e:
            print(f"[ERRO] Erro ao carregar registro {strategy_id}: {e}")
            return None
    
    def save_strategy_record(self, record: StrategyRecord):
        """Salva registro completo em JSON."""
        record_file = self.databank_path / f"{record.strategy_id}_record.json"
        with open(record_file, 'w') as f:
            json.dump(record.to_dict(), f, indent=2, default=str)
    
    def list_strategies(self) -> List[str]:
        """
        Lista IDs de todas as estratégias salvas.
        
        Returns:
            Lista de IDs
        """
        metadata = self.get_metadata()
        return metadata['strategy_id'].tolist() if len(metadata) > 0 else []

    def append_oos_candidate(
        self,
        attempt_id: int,
        train_fitness: float,
        test_fitness: float,
        generation: Optional[int] = None,
        tree_repr: str = "",
        sharpe: Optional[float] = None,
        total_return: Optional[float] = None,
        num_trades: Optional[int] = None,
        max_drawdown: Optional[float] = None,
        win_rate: Optional[float] = None,
    ) -> None:
        """
        Registra uma estratégia que passou no Out-of-Sample (candidata a testes de robustez).
        Banco virtual: candidatos OOS.
        """
        row = pd.DataFrame([{
            "attempt_id": attempt_id,
            "timestamp": datetime.now().isoformat(),
            "train_fitness": float(train_fitness),
            "test_fitness": float(test_fitness),
            "generation": generation if generation is not None else -1,
            "tree_repr": (tree_repr or "")[:500],
            "sharpe_ratio": sharpe if sharpe is not None else 0.0,
            "total_return": total_return if total_return is not None else 0.0,
            "num_trades": num_trades if num_trades is not None else 0,
            "max_drawdown": max_drawdown if max_drawdown is not None else 0.0,
            "win_rate": win_rate if win_rate is not None else 0.0,
        }])
        if self.oos_candidates_path.exists():
            existing = pd.read_parquet(self.oos_candidates_path)
            existing = pd.concat([existing, row], ignore_index=True)
        else:
            existing = row
        existing.to_parquet(self.oos_candidates_path, index=False)
        self._oos_cache = existing

    def get_oos_candidates(self) -> pd.DataFrame:
        """Retorna o banco virtual de candidatos OOS (estratégias que passaram no teste)."""
        if self._oos_cache is not None:
            return self._oos_cache.copy()
        if not self.oos_candidates_path.exists():
            return pd.DataFrame(columns=[
                "attempt_id", "timestamp", "train_fitness", "test_fitness", "generation",
                "tree_repr", "sharpe_ratio", "total_return", "num_trades", "max_drawdown", "win_rate"
            ])
        self._oos_cache = pd.read_parquet(self.oos_candidates_path)
        return self._oos_cache.copy()

    def get_best_strategies(
        self,
        n: int = 10,
        sort_by: str = 'sharpe_ratio',
        min_sharpe: float = 0.5,
        min_trades: int = 10
    ) -> pd.DataFrame:
        """
        Retorna as melhores estratégias.
        
        Args:
            n: Número de estratégias
            sort_by: Coluna para ordenar
            min_sharpe: Sharpe mínimo
            min_trades: Trades mínimo
            
        Returns:
            DataFrame com melhores estratégias
        """
        metadata = self.get_metadata()
        
        if len(metadata) == 0:
            return pd.DataFrame()
        
        # Filtra
        filtered = metadata[
            (metadata['sharpe_ratio'] >= min_sharpe) &
            (metadata['num_trades'] >= min_trades)
        ]
        
        # Ordena
        filtered = filtered.sort_values(sort_by, ascending=False)
        
        # Retorna top N
        return filtered.head(n)
    
    def delete_strategy(self, strategy_id: str) -> bool:
        """
        Remove estratégia do databank.
        
        Args:
            strategy_id: ID da estratégia
            
        Returns:
            True se removeu com sucesso
        """
        try:
            # Remove arquivo pickle
            strategy_file = self.strategies_path / f"{strategy_id}.pkl"
            if strategy_file.exists():
                strategy_file.unlink()
            
            # Remove registro JSON
            record_file = self.databank_path / f"{strategy_id}_record.json"
            if record_file.exists():
                record_file.unlink()
            
            # Atualiza metadados
            metadata = self.get_metadata()
            if len(metadata) > 0:
                metadata = metadata[metadata['strategy_id'] != strategy_id]
                metadata.to_parquet(self.metadata_path, index=False)
                self._metadata_cache = metadata
            
            return True
        except Exception as e:
            print(f"[ERRO] Erro ao deletar estrategia {strategy_id}: {e}")
            return False
    
    def get_databank_stats(self) -> Dict[str, Any]:
        """
        Retorna estatísticas do databank.
        
        Returns:
            Dicionário com estatísticas (total_strategies, avg_sharpe, etc.)
        """
        metadata = self.get_metadata()
        
        if len(metadata) == 0:
            return {
                'total_strategies': 0,
                'avg_sharpe': 0.0,
                'avg_return': 0.0,
                'avg_drawdown': 0.0,
                'max_sharpe': 0.0,
                'min_drawdown': 0.0
            }
        
        return {
            'total_strategies': len(metadata),
            'avg_sharpe': float(metadata['sharpe_ratio'].mean()) if 'sharpe_ratio' in metadata.columns else 0.0,
            'avg_return': float(metadata['total_return'].mean()) if 'total_return' in metadata.columns else 0.0,
            'avg_drawdown': float(metadata['max_drawdown'].mean()) if 'max_drawdown' in metadata.columns else 0.0,
            'max_sharpe': float(metadata['sharpe_ratio'].max()) if 'sharpe_ratio' in metadata.columns else 0.0,
            'min_drawdown': float(metadata['max_drawdown'].min()) if 'max_drawdown' in metadata.columns else 0.0
        }
