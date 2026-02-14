"""
Backtester Module - Backtesting Vetorizado com VectorBT

Wrapper para VectorBT que permite backtesting rápido de estratégias genéticas.
Integra com funções compiladas do módulo genome para avaliação de fitness.
"""

from typing import Callable, Optional, Dict, Any
import numpy as np
from datetime import timedelta
import pandas as pd
import logging

# Lazy import do VectorBT (evita timeout na importação)
HAS_VECTORBT = None
vbt = None

def _import_vectorbt():
    """Importa VectorBT apenas quando necessário."""
    global HAS_VECTORBT, vbt
    if HAS_VECTORBT is None:
        try:
            import vectorbt as _vbt
            vbt = _vbt
            HAS_VECTORBT = True
        except ImportError:
            HAS_VECTORBT = False
            print("[AVISO] VectorBT nao instalado. Instale com: pip install vectorbt")
    return HAS_VECTORBT

from CryptoQuant.physics_lab import (
    calculate_hurst_exponent,
    calculate_shannon_entropy,
    is_strategy_compatible,
    classify_market_regime
)


class TransactionCostModel:
    """
    Modelo realista de custos para crypto.

    Componentes:
    1. Exchange fees (maker/taker)
    2. Slippage (dependente de volume)
    3. Spread (bid-ask)
    4. Funding rate (perpétuos)
    """

    def __init__(
        self,
        maker_fee: float = 0.0002,
        taker_fee: float = 0.0004,
        base_slippage: float = 0.0005,
        spread_pct: float = 0.0001,
        funding_rate: float = 0.0001,
    ):
        """
        Args:
            maker_fee: Fee maker (ex.: 0.02% Binance VIP0)
            taker_fee: Fee taker (ex.: 0.04% Binance VIP0)
            base_slippage: Slippage base (ex.: 0.05%)
            spread_pct: Spread bid-ask (ex.: 0.01%)
            funding_rate: Funding por período de 8h (ex.: 0.01% se long)
        """
        self.maker_fee = maker_fee
        self.taker_fee = taker_fee
        self.base_slippage = base_slippage
        self.spread_pct = spread_pct
        self.funding_rate = funding_rate

    def calculate_entry_cost(
        self,
        price: float,
        quantity: float,
        is_maker: bool = False,
        market_volume: float = 1e6,
    ) -> float:
        """
        Calcula custo total de entrada.

        Returns:
            Custo total em $ (positivo = custo a pagar).
        """
        notional = price * quantity

        fee = notional * (self.maker_fee if is_maker else self.taker_fee)

        order_impact = notional / market_volume
        slippage = notional * (self.base_slippage * (1 + order_impact * 10))

        spread_cost = notional * (self.spread_pct / 2)

        return fee + slippage + spread_cost

    def calculate_holding_cost(
        self,
        notional: float,
        holding_periods: int,
        is_long: bool = True,
    ) -> float:
        """
        Calcula funding rate acumulado.

        Args:
            notional: Valor da posição em $
            holding_periods: Número de períodos de funding (ex.: 3x/dia = 8h)
            is_long: True para long, False para short
        """
        sign = 1 if is_long else -1
        return notional * self.funding_rate * holding_periods * sign

    def effective_fee_rate(
        self,
        price: float = 50000.0,
        market_volume: float = 1e6,
        is_maker: bool = False,
    ) -> float:
        """
        Retorna taxa efetiva (fee + slippage + spread) para uso em backtester.

        Útil para passar como `fees` no VectorBT quando não há custo por trade.
        Baseado em 1 unidade de tamanho (quantity = 1) para ordem de referência.
        """
        cost = self.calculate_entry_cost(
            price=price,
            quantity=1.0,
            is_maker=is_maker,
            market_volume=market_volume,
        )
        notional = price * 1.0
        return cost / notional if notional > 0 else self.taker_fee


class VectorBTBacktester:
    """
    Backtester vetorizado usando VectorBT.
    
    Permite testar estratégias genéticas em grandes volumes de dados
    de forma extremamente rápida usando operações vetorizadas.
    """
    
    def __init__(
        self,
        prices: np.ndarray,
        fees: float = 0.001,
        freq: str = '1d',
        initial_capital: float = 10000.0,
        cost_model: Optional[TransactionCostModel] = None,
    ):
        """
        Inicializa o backtester.

        Args:
            prices: Array de preços (close prices)
            fees: Taxa de comissão (padrão: 0.1%). Ignorado se cost_model for fornecido.
            freq: Frequência dos dados ('1d', '1h', '5m', etc.)
            initial_capital: Capital inicial (padrão: $10,000)
            cost_model: Modelo de custos realista. Se fornecido, fees é derivado dele.
        """
        self.prices = prices
        self.freq = freq
        self.initial_capital = initial_capital
        self.portfolio = None
        self.cost_model = cost_model

        if cost_model is not None:
            ref_price = float(np.nanmean(prices)) if len(prices) > 0 else 50000.0
            self.fees = cost_model.effective_fee_rate(
                price=ref_price,
                market_volume=1e6,
                is_maker=False,
            )
        else:
            self.fees = fees
    
    def run_backtest(
        self,
        entries: np.ndarray,
        exits: Optional[np.ndarray] = None,
        sl_stop: Optional[float] = None,
        tp_target: Optional[float] = None
    ):
        """
        Executa backtest vetorizado.
        
        Args:
            entries: Array booleano com sinais de entrada (True = comprar)
            exits: Array booleano com sinais de saída (True = vender)
                  Se None, usa lógica de saída padrão
            sl_stop: Stop loss (percentual, ex: 0.02 = 2%)
            tp_target: Take profit (percentual, ex: 0.05 = 5%)
            
        Returns:
            Portfolio do VectorBT com resultados do backtest
        """
        if not _import_vectorbt():
            raise ImportError("VectorBT nao esta instalado. Instale com: pip install vectorbt")
        
        # Garante que entries é booleano
        entries = entries.astype(bool)
        
        # Se exits não fornecido, cria lógica padrão
        if exits is None:
            exits = np.zeros_like(entries, dtype=bool)
        
        exits = exits.astype(bool)
        
        # Cria portfolio do VectorBT
        self.portfolio = vbt.Portfolio.from_signals(
            self.prices,
            entries=entries,
            exits=exits,
            freq=self.freq,
            fees=self.fees,
            init_cash=self.initial_capital,
            sl_stop=sl_stop,
            tp_stop=tp_target
        )
        
        return self.portfolio
    
    def get_metrics(self) -> Dict[str, float]:
        """
        Extrai métricas de performance do backtest.
        
        Returns:
            Dicionário com métricas (Sharpe, Sortino, Max Drawdown, etc.)
            TODOS os valores são convertidos para tipos Python nativos (float/int).
        """
        if self.portfolio is None:
            raise ValueError("Execute run_backtest() primeiro")
        
        def to_scalar(val):
            """
            Converte qualquer tipo de array/numpy para float Python puro.
            Blindagem agressiva contra arrays numpy que causam 'ambiguous truth value'.
            """
            # Se for None, retorna 0.0
            if val is None:
                return 0.0
            
            # Se for array numpy ou tipo numpy genérico
            if isinstance(val, (np.ndarray, np.generic)):
                try:
                    # Tenta extrair escalar usando .item() (funciona para arrays de dimensão-0 e dimensão-1)
                    return float(val.item())
                except (ValueError, AttributeError):
                    # Fallback para arrays com mais de 1 elemento (pega média ou último)
                    try:
                        if val.size == 0:
                            return 0.0
                        # Usa nanmean para ignorar NaN e pegar média
                        return float(np.nanmean(val))
                    except:
                        return 0.0
            
            # Se for Series do Polars ou Pandas
            if hasattr(val, 'item'):
                try:
                    return float(val.item())
                except (ValueError, AttributeError, TypeError):
                    try:
                        # Tenta pegar primeiro valor ou média
                        if hasattr(val, 'iloc'):
                            return float(val.iloc[0]) if len(val) > 0 else 0.0
                        elif hasattr(val, '__len__') and len(val) > 0:
                            return float(val[0])
                        else:
                            return 0.0
                    except:
                        return 0.0
            
            # Se for lista ou tupla
            if isinstance(val, (list, tuple)):
                if len(val) == 0:
                    return 0.0
                try:
                    return float(val[0]) if not np.isnan(val[0]) else 0.0
                except:
                    return 0.0
            
            # Se já for int ou float
            if isinstance(val, (int, float)):
                try:
                    result = float(val)
                    return result if not np.isnan(result) else 0.0
                except:
                    return 0.0
            
            # Fallback final: tenta converter direto
            try:
                result = float(val)
                return result if not np.isnan(result) else 0.0
            except (ValueError, TypeError, AttributeError):
                return 0.0
        
        returns = self.portfolio.returns()
        
        # Calcula métricas (podem retornar arrays numpy)
        total_return_raw = self.portfolio.total_return()
        sharpe_ratio_raw = self.portfolio.sharpe_ratio()
        sortino_ratio_raw = self.portfolio.sortino_ratio()
        max_drawdown_raw = self.portfolio.max_drawdown()
        win_rate_raw = self.portfolio.trades.win_rate()
        profit_factor_raw = self.portfolio.trades.profit_factor()
        num_trades_raw = len(self.portfolio.trades.records)
        
        # Converte todas as métricas para escalares Python usando conversor blindado
        metrics = {
            'total_return': to_scalar(total_return_raw),
            'sharpe_ratio': to_scalar(sharpe_ratio_raw),
            'sortino_ratio': to_scalar(sortino_ratio_raw),
            'max_drawdown': to_scalar(max_drawdown_raw),
            'win_rate': to_scalar(win_rate_raw),
            'profit_factor': to_scalar(profit_factor_raw),
            'num_trades': int(to_scalar(num_trades_raw)),
        }
        
        return metrics


def evaluate_strategy_fitness(
    strategy_func: Callable,
    data: Dict[str, np.ndarray],
    prices: np.ndarray,
    timestamps: Optional[np.ndarray] = None,
    fees: float = 0.0005,  # 0.05% por trade
    apply_physics_filters: bool = False,  # Desabilitado por padrão (muito restritivo)
    min_trades: int = 5,  # Reduzido para permitir estratégias posicionais
    min_trades_per_week: float = 0.0,  # Desabilitado por padrão
    exit_mode: str = "holding"  # "signal", "holding", "atr_stop"
) -> tuple:
    """
    Avalia fitness de uma estratégia genética usando VectorBT.
    
    Esta é a função de fitness principal para o algoritmo genético.
    Suporta múltiplos modos de saída para diferentes estilos de trading.
    
    Args:
        strategy_func: Função compilada da estratégia GP
        data: Dicionário com dados de mercado e indicadores
        prices: Array de preços (close)
        timestamps: Array de timestamps (opcional)
        fees: Taxa de comissão
        apply_physics_filters: Se True, aplica filtros de Hurst/Entropia
        min_trades: Número mínimo de trades
        min_trades_per_week: Mínimo de trades por semana (0 = desabilitado)
        exit_mode: Modo de saída ("signal", "holding", "atr_stop")
        
    Returns:
        Tupla com fitness (Sharpe Ratio)
    """
    logger = logging.getLogger("CryptoQuant.Fitness")
    try:
        # Gera sinais de entrada usando a estratégia GP
        entries = strategy_func(data)
        
        # Garante que entries é array do tamanho correto
        if len(entries) != len(prices):
            entries = np.resize(entries, len(prices))
        
        # Converte para booleano de forma robusta
        entries = np.asarray(entries)
        if entries.dtype == bool:
            pass
        elif np.issubdtype(entries.dtype, np.floating):
            entries = entries > 0.5  # Threshold para float
        else:
            entries = entries.astype(bool)
        
        # Aplica filtros de física se solicitado
        if apply_physics_filters:
            if 'entropy' not in data:
                entropy = calculate_shannon_entropy(prices, window=min(252, len(prices)//2))
                entropy = np.asarray(entropy)
                low_entropy_mask = np.zeros(len(prices), dtype=bool)
                if len(entropy) >= len(prices):
                    low_entropy_mask[:] = entropy[-len(prices):] < 0.3
                else:
                    low_entropy_mask[-len(entropy):] = entropy < 0.3
                
                if np.any(low_entropy_mask):
                    entries = entries & ~low_entropy_mask
        
        # ============================================================
        # MODOS DE SAÍDA - Diferentes estratégias para diferentes estilos
        # ============================================================
        
        if exit_mode == "signal":
            # Modo original: sai quando sinal de entrada desaparece
            exits = np.roll(entries, 1) & ~entries
            exits[0] = False
            sl_stop = None
            tp_target = None
            
        elif exit_mode == "holding":
            # Modo Holding: mantém posição por N candles após entrada
            # Versão otimizada com numpy (sem loop Python lento)
            signal_count = np.sum(entries)
            if signal_count == 0:
                return (-10.0,)  # Sem sinais
            
            # Holding period fixo baseado na frequência de sinais
            signal_ratio = signal_count / len(prices)
            
            if signal_ratio > 0.10:
                holding_period = 5  # Daytrade
            elif signal_ratio > 0.02:
                holding_period = 20  # Swing curto
            elif signal_ratio > 0.005:
                holding_period = 50  # Swing
            else:
                holding_period = 100  # Posicional
            
            # Método vetorizado: saída após N candles do sinal
            # Simples: entra quando entries=True, sai após holding_period candles
            exits = np.roll(entries, holding_period)
            exits[:holding_period] = False
            
            # Stop/Take profit
            sl_stop = 0.05
            tp_target = 0.10
            
        elif exit_mode == "atr_stop":
            # Modo ATR Stop: usa volatilidade para definir stops
            high = data.get('high', prices)
            low = data.get('low', prices)
            close = prices
            
            # Calcula ATR simples (sem numba para simplicidade)
            period = 14
            tr = np.maximum(
                high[1:] - low[1:],
                np.maximum(
                    np.abs(high[1:] - close[:-1]),
                    np.abs(low[1:] - close[:-1])
                )
            )
            tr = np.insert(tr, 0, 0)
            atr_vals = np.zeros_like(close)
            atr_vals[period-1] = np.mean(tr[:period])
            for i in range(period, len(tr)):
                atr_vals[i] = (atr_vals[i-1] * (period-1) + tr[i]) / period
            atr_vals[:period-1] = atr_vals[period-1]
            
            # Stop baseado em ATR (2x ATR)
            avg_atr = np.mean(atr_vals[atr_vals > 0])
            avg_price = np.mean(close)
            sl_pct = min(0.10, max(0.02, 2 * avg_atr / avg_price))  # Entre 2% e 10%
            tp_pct = sl_pct * 2  # Risk:Reward 1:2
            
            exits = np.roll(entries, 1) & ~entries
            exits[0] = False
            sl_stop = sl_pct
            tp_target = tp_pct
            
        else:  # Fallback para modo signal
            exits = np.roll(entries, 1) & ~entries
            exits[0] = False
            sl_stop = None
            tp_target = None
        
        # Verifica se há pelo menos alguns sinais de entrada
        if np.sum(entries) == 0:
            return (-10.0,)
        
        # Executa backtest
        backtester = VectorBTBacktester(prices, fees=fees)
        portfolio = backtester.run_backtest(entries, exits, sl_stop=sl_stop, tp_target=tp_target)
        
        # Extrai métricas
        metrics = backtester.get_metrics()
        
        # Verifica número mínimo de trades
        if metrics['num_trades'] < min_trades:
            # Penalidade proporcional mas não catastrófica
            penalty = (min_trades - metrics['num_trades']) / max(1, min_trades)
            return (max(-5.0, -penalty * 5),)
        
        # Verifica requisito de trades por semana (se habilitado)
        if min_trades_per_week > 0:
            if timestamps is not None and len(timestamps) > 1:
                try:
                    start_time = pd.to_datetime(timestamps[0])
                    end_time = pd.to_datetime(timestamps[-1])
                    duration_weeks = (end_time - start_time).total_seconds() / (7 * 24 * 3600)
                    if duration_weeks > 0:
                        trades_per_week = metrics['num_trades'] / duration_weeks
                    else:
                        trades_per_week = metrics['num_trades']
                except Exception:
                    trades_per_week = metrics['num_trades'] / max(1, len(prices) / 168)
            else:
                estimated_weeks = max(1, len(prices) / 168)
                trades_per_week = metrics['num_trades'] / estimated_weeks
            
            if trades_per_week < min_trades_per_week:
                penalty = (min_trades_per_week - trades_per_week) / min_trades_per_week
                return (max(-3.0, -penalty * 3),)
        
        # Fitness principal: Sharpe Ratio
        fitness = metrics['sharpe_ratio']
        
        # Bonus para métricas positivas (encoraja boas estratégias)
        if metrics['total_return'] > 0:
            fitness += 0.1  # Bonus por retorno positivo
        
        if metrics['win_rate'] > 0.5:
            fitness += 0.1  # Bonus por win rate > 50%
        
        # Penaliza drawdowns extremos (suave)
        if metrics['max_drawdown'] < -0.5:  # Drawdown > 50%
            fitness *= 0.8
        
        # Garante que fitness não seja NaN ou infinito
        if not np.isfinite(fitness):
            fitness = -1.0
        
        return (fitness,)
        
    except Exception as e:
        logger.warning(f"Erro em evaluate_strategy_fitness: {e}")
        return (-100.0,)
