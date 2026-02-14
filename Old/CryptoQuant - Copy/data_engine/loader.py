"""
DataLoader Module - Motor de Dados com Polars

Implementa carregamento eficiente de dados financeiros usando Polars LazyFrames
para avaliação preguiçosa e processamento paralelo.

Avaliação Preguiçosa (Lazy Evaluation):
- Polars constrói um plano de execução otimizado antes de processar dados
- Permite fusão de operações e minimização de cópias de memória
- Crítico ao manipular terabytes de dados de tick
"""

from typing import Optional, Union, Literal
from pathlib import Path
import polars as pl
import numpy as np
from datetime import datetime, timedelta


class DataLoader:
    """
    Carregador de dados financeiros otimizado com Polars.
    
    Utiliza LazyFrames para avaliação preguiçosa, permitindo que o Polars
    otimize o plano de execução antes de processar os dados. Isso é essencial
    para operações complexas de ETL em grandes volumes de dados.
    
    Attributes:
        df: DataFrame do Polars (eager) ou LazyFrame (lazy)
        lazy: Se True, mantém os dados como LazyFrame até collect()
    """
    
    def __init__(
        self,
        data: Optional[Union[pl.DataFrame, pl.LazyFrame]] = None,
        lazy: bool = True
    ):
        """
        Inicializa o DataLoader.
        
        Args:
            data: DataFrame ou LazyFrame do Polars (opcional)
            lazy: Se True, mantém operações como LazyFrame para otimização
        """
        self.lazy = lazy
        if data is not None:
            if isinstance(data, pl.LazyFrame):
                self._lazy_df = data
            elif isinstance(data, pl.DataFrame):
                self._lazy_df = data.lazy() if lazy else data
            else:
                raise TypeError("data deve ser pl.DataFrame ou pl.LazyFrame")
        else:
            self._lazy_df = None
    
    @classmethod
    def from_csv(
        cls,
        file_path: Union[str, Path],
        lazy: bool = True,
        **kwargs
    ) -> "DataLoader":
        """
        Carrega dados de um arquivo CSV usando Polars.
        
        Por padrão, usa scan_csv() que retorna um LazyFrame, permitindo
        que o Polars otimize o plano de execução antes de ler o arquivo.
        
        Args:
            file_path: Caminho para o arquivo CSV
            lazy: Se True, usa scan_csv() (lazy), senão read_csv() (eager)
            **kwargs: Argumentos adicionais para scan_csv/read_csv
            
        Returns:
            Instância de DataLoader
        """
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"Arquivo não encontrado: {file_path}")
        
        if lazy:
            # scan_csv cria um LazyFrame - avaliação preguiçosa
            lazy_df = pl.scan_csv(file_path, **kwargs)
        else:
            # read_csv cria um DataFrame - avaliação imediata
            df = pl.read_csv(file_path, **kwargs)
            lazy_df = df.lazy()
        
        return cls(data=lazy_df, lazy=lazy)
    
    @classmethod
    def from_parquet(
        cls,
        file_path: Union[str, Path],
        lazy: bool = True,
        **kwargs
    ) -> "DataLoader":
        """
        Carrega dados de um arquivo Parquet usando Polars.
        
        Parquet é otimizado para leitura colunar, ideal para séries temporais.
        
        Args:
            file_path: Caminho para o arquivo Parquet
            lazy: Se True, usa scan_parquet() (lazy), senão read_parquet() (eager)
            **kwargs: Argumentos adicionais para scan_parquet/read_parquet
            
        Returns:
            Instância de DataLoader
        """
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"Arquivo não encontrado: {file_path}")
        
        if lazy:
            # scan_parquet cria um LazyFrame - avaliação preguiçosa
            lazy_df = pl.scan_parquet(file_path, **kwargs)
        else:
            # read_parquet cria um DataFrame - avaliação imediata
            df = pl.read_parquet(file_path, **kwargs)
            lazy_df = df.lazy()
        
        return cls(data=lazy_df, lazy=lazy)
    
    def resample(
        self,
        time_column: str,
        interval: str,
        agg_dict: Optional[dict] = None,
        timezone: Optional[str] = None
    ) -> "DataLoader":
        """
        Reamostra dados temporais para diferentes intervalos (ex: Ticks -> M1, M5, H1).
        
        Resolve o problema da "Ilusão Intra-bar" mencionado na Seção 2.2 do manifesto:
        dados OHLC não revelam a ordem dos eventos dentro de uma vela.
        
        Esta função permite reamostrar dados de alta frequência (Ticks/Segundos)
        para intervalos maiores, preservando OHLC corretamente.
        
        Args:
            time_column: Nome da coluna de timestamp
            interval: Intervalo de reamostragem (ex: '1m', '5m', '1h', '1d')
            agg_dict: Dicionário de agregações por coluna.
                     Se None, usa padrão: {'open': 'first', 'high': 'max', 
                                           'low': 'min', 'close': 'last', 'volume': 'sum'}
            timezone: Timezone para conversão (opcional)
            
        Returns:
            Novo DataLoader com dados reamostrados (ainda como LazyFrame)
        """
        if self._lazy_df is None:
            raise ValueError("Nenhum dado carregado. Use from_csv() ou from_parquet() primeiro.")
        
        # Agregações padrão para dados OHLC
        if agg_dict is None:
            agg_dict = {
                'open': 'first',
                'high': 'max',
                'low': 'min',
                'close': 'last',
                'volume': 'sum'
            }
        
        # Mapeia strings de agregação para funções do Polars
        agg_map = {
            'first': lambda col: pl.col(col).first(),
            'last': lambda col: pl.col(col).last(),
            'max': lambda col: pl.col(col).max(),
            'min': lambda col: pl.col(col).min(),
            'sum': lambda col: pl.col(col).sum(),
            'mean': lambda col: pl.col(col).mean(),
            'avg': lambda col: pl.col(col).mean(),
            'std': lambda col: pl.col(col).std(),
            'count': lambda col: pl.col(col).count(),
        }
        
        # Constrói lista de agregações
        agg_expressions = []
        for col, agg_func in agg_dict.items():
            if agg_func.lower() in agg_map:
                agg_expressions.append(agg_map[agg_func.lower()](col).alias(col))
            else:
                raise ValueError(f"Função de agregação '{agg_func}' não suportada. Use: {list(agg_map.keys())}")
        
        # Verifica se a coluna de tempo já é datetime e converte se necessário
        try:
            # Tenta obter schema sem materializar
            schema = self._lazy_df.collect_schema()
            if time_column not in schema:
                raise ValueError(f"Coluna '{time_column}' não encontrada no DataFrame")
            
            col_type = schema[time_column]
            # Se não for datetime, tenta converter
            if not isinstance(col_type, (pl.Datetime, pl.Date)):
                # Tenta converter string para datetime
                try:
                    lazy_df = self._lazy_df.with_columns(
                        pl.col(time_column).str.to_datetime().alias(time_column)
                    )
                except Exception:
                    # Se falhar, tenta parse direto
                    lazy_df = self._lazy_df.with_columns(
                        pl.col(time_column).cast(pl.Datetime).alias(time_column)
                    )
            else:
                lazy_df = self._lazy_df
        except Exception as e:
            # Se não conseguir obter schema, tenta converter diretamente
            # (pode falhar se já for datetime, mas é melhor tentar)
            try:
                lazy_df = self._lazy_df.with_columns(
                    pl.col(time_column).str.to_datetime().alias(time_column)
                )
            except Exception:
                # Se falhar, assume que já é datetime
                lazy_df = self._lazy_df
        
        # Agrupa por intervalo de tempo e aplica agregações
        # Polars otimiza isso internamente usando avaliação preguiçosa
        # Sintaxe moderna do Polars: group_by_dynamic para reamostragem temporal
        resampled = (
            lazy_df
            .group_by_dynamic(
                time_column,
                every=interval,
                closed="left",
                label="left",
                include_boundaries=False
            )
            .agg(agg_expressions)
            .sort(time_column)
        )
        
        return DataLoader(data=resampled, lazy=self.lazy)
    
    def to_numpy(
        self,
        columns: Optional[list] = None,
        dtype: Optional[np.dtype] = None
    ) -> np.ndarray:
        """
        Converte dados para NumPy array, compatível com VectorBT.
        
        VectorBT requer arrays NumPy para backtesting vetorizado.
        Esta função materializa o LazyFrame e converte para NumPy.
        
        Args:
            columns: Lista de colunas a converter. Se None, converte todas numéricas.
            dtype: Tipo de dados NumPy (opcional)
            
        Returns:
            Array NumPy 2D (samples, features)
        """
        if self._lazy_df is None:
            raise ValueError("Nenhum dado carregado.")
        
        # Materializa o LazyFrame (executa o plano otimizado)
        df = self._lazy_df.collect()
        
        if columns is None:
            # Seleciona apenas colunas numéricas
            numeric_cols = [col for col in df.columns if df[col].dtype in [pl.Float64, pl.Float32, pl.Int64, pl.Int32]]
            columns = numeric_cols
        
        # Converte para NumPy
        array = df.select(columns).to_numpy()
        
        if dtype is not None:
            array = array.astype(dtype)
        
        return array
    
    def to_pandas(self):
        """
        Converte para Pandas DataFrame (para compatibilidade/legacy).
        
        Nota: Use apenas quando necessário. Polars é mais rápido.
        """
        if self._lazy_df is None:
            raise ValueError("Nenhum dado carregado.")
        
        df = self._lazy_df.collect()
        return df.to_pandas()
    
    def collect(self) -> pl.DataFrame:
        """
        Materializa o LazyFrame executando o plano otimizado.
        
        Esta é a única operação que realmente processa os dados.
        Todas as operações anteriores foram apenas construção do plano.
        
        Returns:
            DataFrame do Polars (materializado)
        """
        if self._lazy_df is None:
            raise ValueError("Nenhum dado carregado.")
        
        return self._lazy_df.collect()
    
    def get_lazy(self) -> pl.LazyFrame:
        """
        Retorna o LazyFrame para operações adicionais.
        
        Returns:
            LazyFrame do Polars
        """
        if self._lazy_df is None:
            raise ValueError("Nenhum dado carregado.")
        
        return self._lazy_df
    
    def __repr__(self) -> str:
        """Representação string do DataLoader."""
        if self._lazy_df is None:
            return "DataLoader(empty)"
        
        # Obtém schema sem materializar (usando collect_schema para evitar warning)
        try:
            schema = self._lazy_df.collect_schema()
            return f"DataLoader(lazy={self.lazy}, schema={schema})"
        except Exception:
            return f"DataLoader(lazy={self.lazy}, schema=<unavailable>)"
