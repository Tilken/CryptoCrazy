"""
Gymnasium Environment para Reinforcement Learning no Econofisica Trading System.
Usa as 14 features físicas como espaço de observação.
"""
import gymnasium as gym
from gymnasium import spaces
import numpy as np
import pandas as pd
from typing import Optional, Tuple

from backend.core.physics.features import PhysicsFeatures
from backend.core.strategies.base import BaseStrategy

class TradingEnv(gym.Env):
    """
    Ambiente de trading customizado que utiliza features de econofísica.
    Ações: 0 (Flat), 1 (Long), 2 (Short)
    """
    metadata = {"render_modes": ["human"]}

    def __init__(self, df: pd.DataFrame, initial_balance: float = 1000.0, commission: float = 0.0006):
        super(TradingEnv, self).__init__()
        
        self.df = df.copy()
        self.initial_balance = initial_balance
        self.commission = commission
        
        # Ações: 0=Flat, 1=Long, 2=Short
        self.action_space = spaces.Discrete(3)
        
        # Espaço de observação: 14 features físicas + posição atual (0, 1, 2)
        # Normalizado entre -5 e 5 para a maioria das features
        self.observation_space = spaces.Box(
            low=-10.0, high=10.0, shape=(15,), dtype=np.float32
        )
        
        self.reset()

    def reset(self, seed: Optional[int] = None, options: Optional[dict] = None) -> Tuple[np.ndarray, dict]:
        super().reset(seed=seed)
        
        self.balance = self.initial_balance
        self.net_worth = self.initial_balance
        self.current_step = 50  # Warmup para features
        self.position = 0  # 0: Flat, 1: Long, 2: Short
        self.entry_price = 0.0
        # V4 fix: track entry balance and margin for correct short PnL
        self._entry_balance = self.initial_balance
        self._margin = 0.0
        
        self.history = []
        
        obs = self._get_observation()
        return obs, {}

    def _get_observation(self) -> np.ndarray:
        # Pega fatia de dados até o step atual
        df_slice = self.df.iloc[max(0, self.current_step-150):self.current_step]
        close_arr = df_slice["close"].values
        returns_arr = np.diff(np.log(close_arr + 1e-10))
        current_price = close_arr[-1]
        
        # Calcula as 10 principais features físicas
        hurst = BaseStrategy.hurst_exponent(close_arr[-100:])
        entropy = BaseStrategy.shannon_entropy(returns_arr[-50:])
        dfa_alpha = PhysicsFeatures.dfa(returns_arr) if len(returns_arr) >= 40 else 0.5
        vol_reg = PhysicsFeatures.volatility_regime(close_arr).vol_ratio if len(close_arr) >= 65 else 1.0
        ms_h = PhysicsFeatures.multi_scale_hurst(close_arr).regime_stability if len(close_arr) >= 30 else 0.5
        levy = PhysicsFeatures.levy_tail_index(returns_arr) if len(returns_arr) >= 20 else 3.0
        tsallis = PhysicsFeatures.tsallis_entropy(returns_arr) if len(returns_arr) >= 10 else 0.5
        psd_beta = PhysicsFeatures.psd_beta(returns_arr) if len(returns_arr) >= 32 else 1.0
        
        # Kalman
        kalman_xs, _ = BaseStrategy.kalman_filter(close_arr, 0.001, 0.1)
        fair_price = kalman_xs[-1]
        kalman_dev = (current_price - fair_price) / (np.std(close_arr[-20:]) + 1e-8)
        
        # GK Vol
        gk_vol = PhysicsFeatures.garman_klass_vol(df_slice.iloc[-20:]) if len(df_slice) >= 20 else 0.01

        # Concatenar features (10 principais) + preencher com zeros até 14 + posição
        feats = np.array([
            hurst, entropy, dfa_alpha, vol_reg, ms_h, 
            levy, tsallis, psd_beta, kalman_dev, gk_vol,
            0.0, 0.0, 0.0, 0.0, # Placeholders para futuras features
            float(self.position)
        ], dtype=np.float32)
        
        # Clip para evitar NaNs/Infs no RL
        return np.clip(feats, -10.0, 10.0)

    def step(self, action: int) -> Tuple[np.ndarray, float, bool, bool, dict]:
        self.current_step += 1
        
        if self.current_step >= len(self.df) - 1:
            done = True
        else:
            done = False
            
        current_price = self.df.iloc[self.current_step]["close"]
        prev_net_worth = self.net_worth
        
        # Lógica de Trading
        # Ação: 0=Flat, 1=Long, 2=Short
        if action != self.position:
            # Fechar posição anterior
            if self.position != 0:
                pnl = 0
                if self.position == 1: # Long
                    pnl = (current_price - self.entry_price) / self.entry_price
                elif self.position == 2: # Short
                    pnl = (self.entry_price - current_price) / self.entry_price
                
                self.balance += self.balance * pnl
                self.balance -= self.balance * self.commission # Taxa de fechamento
            
            # Abrir nova posição
            self.position = action
            if self.position != 0:
                self.entry_price = current_price
                self._entry_balance = self.balance  # V4 fix: save balance before commission
                self._margin = self.balance
                self.balance -= self.balance * self.commission # Taxa de abertura

        # Atualizar Net Worth (valor nocional)
        if self.position == 1:
            self.net_worth = self.balance * (current_price / self.entry_price)
        elif self.position == 2:
            # V4 fix: correct short PnL = (entry - current) * quantity
            quantity = self._entry_balance / self.entry_price
            pnl = (self.entry_price - current_price) * quantity
            self.net_worth = self.balance + max(0, pnl)
        else:
            self.net_worth = self.balance
            
        # Recompensa: Sharpe Incremental ou Log Return
        reward = np.log(self.net_worth / prev_net_worth + 1e-10)
        
        # Penalidade por Drawdown excessivo
        if self.net_worth < self.initial_balance * 0.7:
            done = True
            reward -= 10.0
            
        obs = self._get_observation()
        
        return obs, float(reward), done, False, {"net_worth": self.net_worth}
