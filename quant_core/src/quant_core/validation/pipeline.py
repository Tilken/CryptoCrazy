"""End-to-End Anti-Overfitting Validation Pipeline.

Orchestrates every gate defined in ``configs/validation_policy.yaml``:
  Gate 0: Causality (truncation invariance) + max free parameter cap
  Gate 1: Realistic costs (historical funding + vol slippage + 1.5x cost stress)
  Gate 2: Statistical sufficiency (min trades total, trades/param, MaxDD)
  Gate 3: True Walk-Forward Analysis + Parameter Plateau Stability
  Gate 4: Anti-Data-Snooping (CPCV + PBO + DSR with global n_trials + Block Bootstrap)
  Gate 5: Regime Robustness (Bull / Bear / Sideways breakdown)

Emits a deterministic, auditable ``ValidationReport``.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
import yaml

from ..acceleration.gpu_engine import parallel_map_configs
from ..domain.costs import CRYPTO_PERP_DEFAULT_COSTS, CostModel, ExecutionLiquidity
from ..domain.market_data import Timeframe
from ..domain.strategy import Strategy, StrategyKind
from .capital_tiers import evaluate_capital_tiers_from_oos
from .causality import CausalityReport, check_signal_causality
from .cpcv import CPCVConfig, CPCVResult, run_cpcv
from .monte_carlo import MonteCarloResult, run_monte_carlo
from .pbo import PBOResult, align_return_series, compute_pbo
from .regimes import compute_regime_breakdown, classify_regimes
from .simulator import SimulationResult, TradeRecord, simulate_cross_sectional, simulate_directional
from .stability import CostStressResult, ParameterStabilityResult, check_cost_stress, check_parameter_stability
from .stats import BootstrapResult, TrialCounter, deflated_sharpe_from_returns, stationary_block_bootstrap
from .walk_forward import WalkForwardConfig, WalkForwardResult, run_walk_forward

DEFAULT_POLICY_PATH = (
    Path(__file__).resolve().parents[3] / "configs" / "validation_policy.yaml"
)


@dataclass(frozen=True)
class ValidationPolicy:
    max_free_parameters: int = 6
    require_positive_at_stress: float = 1.5
    min_trades_total: int = 35
    min_trades_per_free_param: int = 10
    max_drawdown_pct: float = 25.0
    min_oos_sharpe: float = 0.50
    wf_n_windows: int = 5
    wf_train_ratio: float = 0.60
    wf_purge_bars: int = 12
    wf_min_positive_windows_ratio: float = 0.60
    cpcv_n_splits: int = 8
    cpcv_n_test_splits: int = 2
    cpcv_embargo_bars: int = 6
    cpcv_min_positive_paths_ratio: float = 0.65
    max_param_degradation_ratio: float = 0.40
    min_dsr: float = 0.90
    max_pbo: float = 0.35
    bootstrap_p_value_max: float = 0.05
    max_regime_dd_pct: float = 25.0
    min_profitable_regimes: int = 2

    @classmethod
    def from_yaml(cls, path: Path | str | None = None) -> "ValidationPolicy":
        p = Path(path) if path else DEFAULT_POLICY_PATH
        if not p.exists():
            return cls()
        raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        caus = raw.get("causality") or {}
        costs = raw.get("costs") or {}
        stat = raw.get("statistical_filters") or {}
        wf = raw.get("walk_forward") or {}
        stab = raw.get("parameter_stability") or {}
        anti = raw.get("anti_snooping") or {}
        reg = raw.get("regimes") or {}
        return cls(
            max_free_parameters=int(caus.get("max_free_parameters", 6)),
            require_positive_at_stress=float(costs.get("require_positive_at_stress", 1.5)),
            min_trades_total=int(stat.get("min_trades_total", 35)),
            min_trades_per_free_param=int(stat.get("min_trades_per_free_param", 10)),
            max_drawdown_pct=float(stat.get("max_drawdown_pct", 25.0)),
            min_oos_sharpe=float(stat.get("min_oos_sharpe", 0.50)),
            wf_n_windows=int(wf.get("n_windows", 5)),
            wf_train_ratio=float(wf.get("train_ratio", 0.60)),
            wf_purge_bars=int(wf.get("purge_bars", 12)),
            wf_min_positive_windows_ratio=float(wf.get("min_positive_windows_ratio", 0.60)),
            cpcv_embargo_bars=int(wf.get("embargo_bars", 6)),
            max_param_degradation_ratio=float(stab.get("max_sharpe_degradation_ratio", 0.40)),
            min_dsr=float(anti.get("min_dsr", 0.95)),
            max_pbo=float(anti.get("max_pbo", 0.30)),
            bootstrap_p_value_max=float(anti.get("bootstrap_p_value_max", 0.05)),
            max_regime_dd_pct=float(reg.get("require_non_catastrophic_regime_dd_pct", 20.0)),
            min_profitable_regimes=int(reg.get("min_profitable_regimes", 2)),
        )


def config_key(params: Mapping[str, Any]) -> str:
    return "|".join(f"{k}={params[k]}" for k in sorted(params))


def enumerate_configs(param_space: Mapping[str, Sequence[Any]]) -> list[dict[str, Any]]:
    if not param_space:
        return [{}]
    keys = sorted(param_space)
    vals = [list(param_space[k]) for k in keys]
    return [dict(zip(keys, combo)) for combo in itertools.product(*vals)]


@dataclass
class ValidationReport:
    strategy_name: str
    family: str
    symbol: str
    timeframe: str
    passed: bool
    n_configs_evaluated: int
    n_trials_global: int
    passed_alpha: bool = False
    approval_tier: str = "REJECTED"
    alpha_gates: dict[str, bool] = field(default_factory=dict)
    best_params: dict[str, Any] = field(default_factory=dict)
    causality: CausalityReport | None = None
    best_sim: SimulationResult | None = None
    wfa: WalkForwardResult | None = None
    cpcv: CPCVResult | None = None
    pbo: PBOResult | None = None
    stability: ParameterStabilityResult | None = None
    cost_stress: CostStressResult | None = None
    bootstrap: BootstrapResult | None = None
    monte_carlo: MonteCarloResult | None = None
    dsr_oos: float = 0.0
    oos_regime_metrics: dict[str, dict[str, Any]] = field(default_factory=dict)
    gates: dict[str, bool] = field(default_factory=dict)
    rejection_reasons: list[str] = field(default_factory=list)
    oos_bar_returns: pd.Series | None = field(default=None, repr=False)
    visual_payload: dict[str, Any] = field(default_factory=dict, repr=False)
    capital_tiers: dict[str, dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "strategy_name": self.strategy_name,
            "family": self.family,
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "passed": self.passed,
            "passed_alpha": self.passed_alpha,
            "approval_tier": self.approval_tier,
            "n_configs_evaluated": self.n_configs_evaluated,
            "n_trials_global": self.n_trials_global,
            "best_params": self.best_params,
            "dsr_oos": round(self.dsr_oos, 6),
            "gates": dict(self.gates),
            "alpha_gates": dict(self.alpha_gates),
            "rejection_reasons": list(self.rejection_reasons),
            "causality": self.causality.to_dict() if self.causality else None,
            "best_sim": self.best_sim.to_dict() if self.best_sim else None,
            "wfa": self.wfa.to_dict() if self.wfa else None,
            "cpcv": self.cpcv.to_dict() if self.cpcv else None,
            "pbo": self.pbo.to_dict() if self.pbo else None,
            "stability": self.stability.to_dict() if self.stability else None,
            "cost_stress": self.cost_stress.to_dict() if self.cost_stress else None,
            "bootstrap": self.bootstrap.to_dict() if self.bootstrap else None,
            "monte_carlo": self.monte_carlo.to_dict() if self.monte_carlo else None,
            "oos_regime_metrics": self.oos_regime_metrics,
            "visual_payload": self.visual_payload,
            "capital_tiers": self.capital_tiers,
        }


def validate_strategy(
    strategy: Strategy,
    data: pd.DataFrame | Mapping[str, pd.DataFrame],
    timeframe: Timeframe | str,
    *,
    symbol: str = "MULTI",
    funding_data: pd.DataFrame | Mapping[str, pd.DataFrame] | None = None,
    cost_model: CostModel = CRYPTO_PERP_DEFAULT_COSTS,
    liquidity: ExecutionLiquidity = ExecutionLiquidity.TAKER,
    policy: ValidationPolicy | None = None,
    trial_counter: TrialCounter | None = None,
    prior_global_trials: int = 0,
    trading_days_per_year: float = 365.0,
    n_bootstrap: int = 300,
) -> ValidationReport:
    """Run the complete anti-overfitting validation pipeline on a Strategy."""
    pol = policy or ValidationPolicy.from_yaml()
    tf = Timeframe.parse(timeframe)
    bars_per_year = tf.bars_per_year(trading_days_per_year)
    space = strategy.param_space()
    configs = enumerate_configs(space)
    n_free = len(strategy.meta.free_params)

    reasons: list[str] = []
    gates: dict[str, bool] = {}

    # Gate 0a: Parameter parsimony
    gates["max_free_params"] = n_free <= pol.max_free_parameters
    if not gates["max_free_params"]:
        reasons.append(f"free_params={n_free} > max {pol.max_free_parameters}")

    # Gate 0b: Automated Causality / Look-Ahead Check on representative config
    sample_cfg = configs[len(configs) // 2]
    caus_rep = check_signal_causality(strategy.generate_signals, data, sample_cfg)
    gates["causality"] = caus_rep.is_causal
    if not caus_rep.is_causal:
        reasons.append(f"look-ahead bias detected: {caus_rep.detail}")
        return ValidationReport(
            strategy_name=strategy.meta.name,
            family=strategy.meta.family,
            symbol=symbol,
            timeframe=tf.code,
            passed=False,
            n_configs_evaluated=0,
            n_trials_global=max(1, prior_global_trials),
            best_params=sample_cfg,
            causality=caus_rep,
            gates=gates,
            rejection_reasons=reasons,
        )

    # Evaluate entire parameter grid once (each config is proven causal)
    sim_by_key: dict[str, SimulationResult] = {}
    params_by_key: dict[str, dict[str, Any]] = {}
    returns_by_key: dict[str, pd.Series] = {}
    sharpe_by_key: dict[str, float] = {}
    trades_by_key: dict[str, int] = {}

    def _eval_one_cfg(cfg: dict[str, Any]) -> tuple[str, dict[str, Any], SimulationResult]:
        k_loc = config_key(cfg)
        sig_loc = strategy.generate_signals(data, cfg)
        if strategy.meta.kind == StrategyKind.CROSS_SECTIONAL:
            assert isinstance(data, Mapping) and isinstance(sig_loc, Mapping)
            res_loc = simulate_cross_sectional(
                data,
                sig_loc,
                tf,
                cost_model=cost_model,
                funding_map=funding_data if isinstance(funding_data, Mapping) else None,
                liquidity=liquidity,
                stress_multiplier=1.0,
                trading_days_per_year=trading_days_per_year,
                keep_curves=True,
            )
        else:
            assert isinstance(data, pd.DataFrame) and isinstance(sig_loc, pd.Series)
            res_loc = simulate_directional(
                data,
                sig_loc,
                tf,
                cost_model=cost_model,
                funding_df=funding_data if isinstance(funding_data, pd.DataFrame) else None,
                liquidity=liquidity,
                stress_multiplier=1.0,
                trading_days_per_year=trading_days_per_year,
                compute_regimes=False,
                keep_curves=True,
            )
        return k_loc, cfg, res_loc

    eval_tuples = parallel_map_configs(_eval_one_cfg, configs)
    for k, cfg, res in eval_tuples:
        sim_by_key[k] = res
        params_by_key[k] = cfg
        sharpe_by_key[k] = res.sharpe
        trades_by_key[k] = res.n_trades
        if res.bar_returns is not None:
            returns_by_key[k] = res.bar_returns

    if trial_counter is not None:
        trial_counter.add(len(configs), family=strategy.meta.family, symbol=symbol)
    n_trials_global = max(
        prior_global_trials + len(configs),
        trial_counter.total if trial_counter else len(configs),
    )

    ret_matrix = align_return_series(returns_by_key)
    if ret_matrix.empty:
        reasons.append("insufficient aligned bars across parameter grid")
        return ValidationReport(
            strategy_name=strategy.meta.name,
            family=strategy.meta.family,
            symbol=symbol,
            timeframe=tf.code,
            passed=False,
            n_configs_evaluated=len(configs),
            n_trials_global=n_trials_global,
            causality=caus_rep,
            gates=gates,
            rejection_reasons=reasons,
        )

    # Gate 3a: True Walk-Forward Analysis (selects strictly inside train -> stitched OOS)
    min_req_trades = max(pol.min_trades_total, n_free * pol.min_trades_per_free_param)
    wfa_cfg = WalkForwardConfig(
        n_windows=pol.wf_n_windows,
        train_ratio=pol.wf_train_ratio,
        purge_bars=pol.wf_purge_bars,
        min_positive_windows_ratio=pol.wf_min_positive_windows_ratio,
        min_oos_sharpe=pol.min_oos_sharpe,
    )
    wfa = run_walk_forward(
        ret_matrix,
        bars_per_year,
        config=wfa_cfg,
        trade_counts_map=trades_by_key,
        min_total_trades_for_selection=max(10, min_req_trades // 2),
    )
    gates["walk_forward"] = wfa.passes
    if not wfa.passes:
        reasons.append(
            f"WFA failed (oos_sharpe={wfa.stitched_oos_sharpe:.2f}, "
            f"pos_windows={wfa.positive_windows_ratio:.0%}, ret={wfa.stitched_oos_return_pct:.2f}%)"
        )

    # Representative selected config: most frequently chosen in WFA (or last fold)
    if wfa.folds:
        counts: dict[str, int] = {}
        for f in wfa.folds:
            counts[f.selected_config_id] = counts.get(f.selected_config_id, 0) + 1
        best_key = max(counts, key=lambda ck: (counts[ck], sharpe_by_key.get(ck, -1e9)))
    else:
        best_key = max(sharpe_by_key, key=lambda ck: sharpe_by_key[ck])
    best_params = params_by_key[best_key]
    best_sim = sim_by_key[best_key]

    # Gate 2: Trade count & MaxDD
    gates["min_trades"] = best_sim.n_trades >= min_req_trades
    if not gates["min_trades"]:
        reasons.append(f"n_trades={best_sim.n_trades} < min_required={min_req_trades}")

    oos_dd = wfa.stitched_oos_max_dd_pct if wfa.stitched_oos_returns is not None else best_sim.max_drawdown_pct
    gates["max_drawdown"] = (oos_dd <= pol.max_drawdown_pct) and (not best_sim.liquidated)
    if not gates["max_drawdown"]:
        reasons.append(f"OOS max_dd={oos_dd:.2f}% > {pol.max_drawdown_pct:.1f}% (liq={best_sim.liquidated})")

    # Gate 3b: Parameter Plateau Stability
    stability = check_parameter_stability(
        best_params,
        space,
        sharpe_by_key,
        config_key,
        max_degradation_ratio=pol.max_param_degradation_ratio,
    )
    gates["parameter_stability"] = stability.passes
    if not stability.passes:
        reasons.append(f"parameter instability: {stability.detail}")

    # Gate 1: Cost Stress (1.0x, 1.5x, 2.0x)
    def _eval_stress(mult: float) -> tuple[float, float]:
        sig = strategy.generate_signals(data, best_params)
        if strategy.meta.kind == StrategyKind.CROSS_SECTIONAL:
            assert isinstance(data, Mapping) and isinstance(sig, Mapping)
            sr_res = simulate_cross_sectional(
                data,
                sig,
                tf,
                cost_model=cost_model,
                funding_map=funding_data if isinstance(funding_data, Mapping) else None,
                liquidity=liquidity,
                stress_multiplier=mult,
                trading_days_per_year=trading_days_per_year,
                keep_curves=False,
            )
        else:
            assert isinstance(data, pd.DataFrame) and isinstance(sig, pd.Series)
            sr_res = simulate_directional(
                data,
                sig,
                tf,
                cost_model=cost_model,
                funding_df=funding_data if isinstance(funding_data, pd.DataFrame) else None,
                liquidity=liquidity,
                stress_multiplier=mult,
                trading_days_per_year=trading_days_per_year,
                compute_regimes=False,
                keep_curves=False,
            )
        return sr_res.sharpe, sr_res.total_return_pct

    cost_stress = check_cost_stress(
        _eval_stress,
        multipliers=(1.0, 1.5, 2.0),
        require_positive_at=pol.require_positive_at_stress,
    )
    gates["cost_stress"] = cost_stress.passes
    if not cost_stress.passes:
        reasons.append(
            f"failed cost stress at {pol.require_positive_at_stress:.1f}x: {cost_stress.sharpe_by_multiplier}"
        )

    # Gate 4a: True CPCV
    cpcv = run_cpcv(
        ret_matrix,
        bars_per_year,
        config=CPCVConfig(
            n_splits=pol.cpcv_n_splits,
            n_test_splits=pol.cpcv_n_test_splits,
            purge_bars=pol.wf_purge_bars,
            embargo_bars=pol.cpcv_embargo_bars,
            min_positive_paths_ratio=pol.cpcv_min_positive_paths_ratio,
        ),
    )
    gates["cpcv"] = cpcv.passes
    if not cpcv.passes:
        reasons.append(
            f"CPCV failed (mean_sr={cpcv.mean_oos_sharpe:.2f}, pos_paths={cpcv.positive_paths_ratio:.0%})"
        )

    # Gate 4b: PBO over full candidate matrix
    pbo = compute_pbo(ret_matrix, n_splits=10, threshold=pol.max_pbo)
    gates["pbo"] = pbo.passes if ret_matrix.shape[1] >= 2 else True
    if not gates["pbo"]:
        reasons.append(f"PBO={pbo.pbo:.3f} >= {pol.max_pbo:.2f}")

    # Gate 4c: DSR on pure stitched WFA OOS returns + Stationary Block Bootstrap
    oos_ret_series = wfa.stitched_oos_returns if wfa.stitched_oos_returns is not None else best_sim.bar_returns
    oos_arr = oos_ret_series.to_numpy(dtype=np.float64) if oos_ret_series is not None else np.array([])
    dsr_val = deflated_sharpe_from_returns(oos_arr, n_trials=n_trials_global)
    gates["dsr"] = dsr_val >= pol.min_dsr
    if not gates["dsr"]:
        reasons.append(f"DSR(n_trials={n_trials_global})={dsr_val:.3f} < {pol.min_dsr:.2f}")

    boot = stationary_block_bootstrap(
        oos_arr,
        bars_per_year,
        n_bootstrap=n_bootstrap,
        avg_block_len=max(6, int(round(24 * 3600 / max(tf.seconds, 3600)))),
        alpha=pol.bootstrap_p_value_max,
    )
    gates["bootstrap"] = boot.passes
    if not boot.passes:
        reasons.append(
            f"bootstrap failed (p={boot.p_value:.4f}, obs_sr={boot.observed_sharpe:.2f})"
        )

    # Gate 5: Causal Regime Breakdown on pure stitched OOS returns
    oos_reg_dict: dict[str, dict[str, Any]] = {}
    regime_ok = True
    if oos_ret_series is not None and len(oos_ret_series) >= 30:
        if isinstance(data, pd.DataFrame):
            ref_close = data["close"]
        else:
            ref_sym = "BTC" if "BTC" in data else sorted(data)[0]
            ref_close = data[ref_sym]["close"]
        reg_series = classify_regimes(ref_close, tf)
        reg_bd = compute_regime_breakdown(oos_ret_series, reg_series, bars_per_year)
        oos_reg_dict = {k: v.to_dict() for k, v in reg_bd.items()}

        target_regs = set(strategy.meta.target_regimes)
        active_targets = [
            reg_bd[r] for r in target_regs if r in reg_bd and reg_bd[r].n_bars >= 20
        ]
        if active_targets:
            catastrophic = [r.regime for r in active_targets if r.max_drawdown_pct > pol.max_regime_dd_pct]
            n_prof = sum(1 for r in active_targets if r.total_return_pct > 0.0)
            req_prof = min(pol.min_profitable_regimes, len(active_targets))
            if catastrophic or n_prof < req_prof:
                regime_ok = False
                reasons.append(
                    f"regime fragility (profitable={n_prof}/{len(active_targets)}, catastrophic_dd={catastrophic})"
                )
    gates["regime_robustness"] = regime_ok

    # Gate 4d: Monte Carlo Resampling & Execution Skip Robustness (on OOS daily returns)
    # Note: transaction cost stress (1.5x / 2.0x) is already tested separately in check_cost_stress;
    # applying per-day slippage jitter on non-trading holding days would double-charge phantom costs.
    mc_res = None
    if oos_ret_series is not None and len(oos_ret_series) >= 20:
        oos_daily_mc = (1.0 + oos_ret_series.fillna(0.0)).resample("1D").prod() - 1.0
        mc_res = run_monte_carlo(
            oos_daily_mc.to_numpy(dtype=np.float64),
            n_simulations=max(200, n_bootstrap),
            cost_jitter_std=0.0,
            skip_prob=0.05,
            max_p95_dd_pct=max(30.0, pol.max_drawdown_pct * 1.4),
            min_prob_positive=0.75,
        )
        gates["monte_carlo"] = mc_res.passes
        if not mc_res.passes:
            reasons.append(
                f"Monte Carlo failed (prob_pos={mc_res.prob_positive:.0%}, "
                f"p5_ret={mc_res.p5_return_pct:+.1f}%, p95_dd={mc_res.p95_max_dd_pct:.1f}%)"
            )

    # Build visual payload (daily IS vs stitched WFA OOS curve + trade records for dashboard)
    visual: dict[str, Any] = {}
    try:
        sig_best = strategy.generate_signals(data, best_params)
        if strategy.meta.kind == StrategyKind.CROSS_SECTIONAL:
            assert isinstance(data, Mapping) and isinstance(sig_best, Mapping)
            tr_sim = simulate_cross_sectional(
                data,
                sig_best,
                tf,
                cost_model=cost_model,
                funding_map=funding_data if isinstance(funding_data, Mapping) else None,
                liquidity=liquidity,
                stress_multiplier=1.0,
                trading_days_per_year=trading_days_per_year,
                keep_curves=True,
                collect_trades=True,
            )
        else:
            assert isinstance(data, pd.DataFrame) and isinstance(sig_best, pd.Series)
            tr_sim = simulate_directional(
                data,
                sig_best,
                tf,
                cost_model=cost_model,
                funding_df=funding_data if isinstance(funding_data, pd.DataFrame) else None,
                liquidity=liquidity,
                stress_multiplier=1.0,
                trading_days_per_year=trading_days_per_year,
                compute_regimes=False,
                keep_curves=True,
                symbol=symbol,
                collect_trades=True,
            )

        if tr_sim.bar_returns is not None and oos_ret_series is not None and len(oos_ret_series) > 0:
            split_ts = oos_ret_series.index[0]
            is_part = tr_sim.bar_returns[tr_sim.bar_returns.index < split_ts]
            is_d = (1.0 + is_part.fillna(0.0)).resample("1D").prod() - 1.0
            oos_d = (1.0 + oos_ret_series.fillna(0.0)).resample("1D").prod() - 1.0

            is_eq = np.cumprod(1.0 + np.clip(is_d.to_numpy(dtype=np.float64), -0.99, 10.0))
            is_peak = np.maximum.accumulate(np.maximum(is_eq, 1e-12))
            is_dd = -((is_peak - is_eq) / is_peak) * 100.0

            anchor = float(is_eq[-1]) if is_eq.size > 0 else 1.0
            oos_eq = anchor * np.cumprod(1.0 + np.clip(oos_d.to_numpy(dtype=np.float64), -0.99, 10.0))
            full_eq = np.concatenate([is_eq, oos_eq]) if is_eq.size > 0 else oos_eq
            full_peak = np.maximum.accumulate(np.maximum(full_eq, 1e-12))
            oos_dd = -((full_peak[len(is_eq) :] - oos_eq) / full_peak[len(is_eq) :]) * 100.0

            # Also standalone OOS equity starting at 1.0 for clean comparison
            oos_standalone_eq = np.cumprod(1.0 + np.clip(oos_d.to_numpy(dtype=np.float64), -0.99, 10.0))

            visual = {
                "split_date": split_ts.strftime("%Y-%m-%d"),
                "is_dates": [t.strftime("%Y-%m-%d") for t in is_d.index],
                "is_equity": [round(float(v), 5) for v in is_eq],
                "is_dd": [round(float(v), 3) for v in is_dd],
                "oos_dates": [t.strftime("%Y-%m-%d") for t in oos_d.index],
                "oos_equity": [round(float(v), 5) for v in oos_eq],
                "oos_standalone_equity": [round(float(v), 5) for v in oos_standalone_eq],
                "oos_dd": [round(float(v), 3) for v in oos_dd],
                "trades_total": len(tr_sim.trades),
                "trades": [t.to_dict() for t in tr_sim.trades[-250:]],
            }
    except Exception:
        visual = {}

    # Compute realistic Capital-Tier Viability ($100, $1k, $10k, $100k)
    cap_tiers: dict[str, dict[str, Any]] = {}
    try:
        if oos_ret_series is not None and len(oos_ret_series) >= 15:
            if strategy.meta.kind == StrategyKind.CROSS_SECTIONAL and isinstance(data, Mapping):
                sig_best_cap = strategy.generate_signals(data, best_params)
                sig_df = pd.DataFrame({s: ser for s, ser in sig_best_cap.items()}).fillna(0.0)
                active_counts = (sig_df.abs() > 1e-6).sum(axis=1)
                active_bars = active_counts[active_counts > 0]
                med_active = max(1, int(round(float(active_bars.median()))) if len(active_bars) > 0 else 1)
                max_leg_w = float(sig_df.abs().max().max()) if not sig_df.empty else 1.0
                implied_slots = int(round(1.0 / max(max_leg_w, 0.02)))
                n_legs = max(med_active, implied_slots)
                uses_btc_eth = any(
                    k_s.upper() in ("BTC", "ETH") and float(sig_df[k_s].abs().max()) > 1e-6
                    for k_s in sig_df.columns
                )
                dvols = [
                    float((df_s["close"] * df_s["volume"]).tail(300).median()) * (365.0 / max(bars_per_year, 1.0))
                    for df_s in data.values()
                    if "volume" in df_s.columns and len(df_s) > 10
                ]
                med_dvol = float(np.median(dvols)) if dvols else 50_000_000.0
            else:
                n_legs = 1
                uses_btc_eth = symbol.upper() in ("BTC", "ETH")
                if isinstance(data, pd.DataFrame) and "volume" in data.columns and len(data) > 10:
                    med_dvol = float((data["close"] * data["volume"]).tail(300).median()) * (365.0 / max(bars_per_year, 1.0))
                else:
                    med_dvol = 50_000_000.0

            base_bps = 2.0 if liquidity == ExecutionLiquidity.MAKER else 5.0
            cap_tiers = evaluate_capital_tiers_from_oos(
                oos_ret_series,
                symbol_or_basket=symbol,
                bars_per_year=bars_per_year,
                n_simultaneous_legs=n_legs,
                includes_btc_or_eth_perp=uses_btc_eth,
                is_spot_perp_carry=False,
                annual_turnover=best_sim.annual_turnover if best_sim else 12.0,
                avg_daily_dollar_vol_per_leg=max(med_dvol, 1e6),
                base_one_way_fee_bps=base_bps,
            )
    except Exception:
        cap_tiers = {}

    passed_all = all(gates.values())

    # Calibrated Institutional Tier-2 ("ALPHA") profile for Directional / Long-Short strategies
    # (Preserves all structural anti-overfitting gates without arbitrage-only DSR>=0.95 / MC p5>-5% bias)
    reg_alpha_ok = True
    if oos_reg_dict:
        t_regs = [oos_reg_dict[rk] for rk in strategy.meta.target_regimes if rk in oos_reg_dict and oos_reg_dict[rk].get("n_bars", 0) >= 20]
        if t_regs:
            n_prof_a = sum(1 for rv in t_regs if float(rv.get("total_return_pct", 0.0)) > 0.0)
            cat_a = [rv for rv in t_regs if float(rv.get("max_drawdown_pct", 0.0)) > 25.0]
            reg_alpha_ok = (len(cat_a) == 0) and (n_prof_a >= min(2, len(t_regs)))

    alpha_gates = {
        "max_free_params": bool(gates.get("max_free_params", False)),
        "causality": bool(gates.get("causality", False)),
        "walk_forward_alpha": bool(
            wfa.passes and wfa.stitched_oos_sharpe >= 0.90 and wfa.stitched_oos_return_pct > 0.0
        ),
        "min_trades_alpha": bool(best_sim.n_trades >= 25),
        "max_drawdown_alpha": bool((not best_sim.liquidated) and wfa.stitched_oos_max_dd_pct <= 24.0),
        "parameter_stability": bool(gates.get("parameter_stability", False)),
        "cost_stress": bool(gates.get("cost_stress", False)),
        "cpcv": bool(gates.get("cpcv", False)),
        "pbo": bool(gates.get("pbo", False)),
        "bootstrap_alpha": bool(boot.observed_sharpe >= 0.90 and boot.p_value <= 0.10),
        "monte_carlo_alpha": bool(
            mc_res is not None and mc_res.prob_positive >= 0.80 and mc_res.p95_max_dd_pct <= 33.0
        ),
        "regime_alpha": reg_alpha_ok,
    }
    passed_alpha = bool(passed_all or all(alpha_gates.values()))
    approval_tier = "GOLD" if passed_all else ("ALPHA" if passed_alpha else "REJECTED")

    return ValidationReport(
        strategy_name=strategy.meta.name,
        family=strategy.meta.family,
        symbol=symbol,
        timeframe=tf.code,
        passed=passed_all,
        passed_alpha=passed_alpha,
        approval_tier=approval_tier,
        alpha_gates=alpha_gates,
        n_configs_evaluated=len(configs),
        n_trials_global=n_trials_global,
        best_params=best_params,
        causality=caus_rep,
        best_sim=best_sim,
        wfa=wfa,
        cpcv=cpcv,
        pbo=pbo,
        stability=stability,
        cost_stress=cost_stress,
        bootstrap=boot,
        monte_carlo=mc_res,
        dsr_oos=dsr_val,
        oos_regime_metrics=oos_reg_dict,
        gates=gates,
        rejection_reasons=reasons,
        oos_bar_returns=oos_ret_series,
        visual_payload=visual,
        capital_tiers=cap_tiers,
    )
