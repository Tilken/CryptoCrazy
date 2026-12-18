"""Persistent Experiment Ledger and Cumulative Trial Counter.

Records every strategy hypothesis and validation verdict across sessions so:
1. True cumulative ``n_trials`` feeds DSR — preventing silent p-hacking across runs.
2. Rejected hypotheses and failure modes become structured feedback for the AI Quant Researcher.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

from ..validation.stats import TrialCounter

DEFAULT_REPORTS_DIR = Path(__file__).resolve().parents[3] / "data" / "reports"


class ExperimentLedger:
    """Append-only JSONL experiment log paired with persistent cumulative TrialCounter."""

    def __init__(self, reports_dir: Path | str | None = None) -> None:
        self.reports_dir = Path(reports_dir) if reports_dir else DEFAULT_REPORTS_DIR
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self.log_path = self.reports_dir / "experiment_log.jsonl"
        self.trials_path = self.reports_dir / "cumulative_trials.json"
        self.trials = TrialCounter.load(self.trials_path)

    def record(self, report_dict: dict[str, Any], *, run_id: str) -> None:
        entry = {
            "recorded_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "run_id": run_id,
            "strategy_name": report_dict.get("strategy_name"),
            "family": report_dict.get("family"),
            "symbol": report_dict.get("symbol"),
            "timeframe": report_dict.get("timeframe"),
            "passed": bool(report_dict.get("passed", False)),
            "n_configs_evaluated": int(report_dict.get("n_configs_evaluated", 0)),
            "n_trials_global": int(report_dict.get("n_trials_global", 0)),
            "dsr_oos": report_dict.get("dsr_oos"),
            "wfa_oos_sharpe": (report_dict.get("wfa") or {}).get("stitched_oos_sharpe"),
            "wfa_oos_return_pct": (report_dict.get("wfa") or {}).get("stitched_oos_return_pct"),
            "wfa_max_dd_pct": (report_dict.get("wfa") or {}).get("stitched_oos_max_dd_pct"),
            "pbo": (report_dict.get("pbo") or {}).get("pbo"),
            "cpcv_mean_sharpe": (report_dict.get("cpcv") or {}).get("mean_oos_sharpe"),
            "gates": report_dict.get("gates"),
            "rejection_reasons": report_dict.get("rejection_reasons"),
            "best_params": report_dict.get("best_params"),
        }
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, default=str) + "\n")

    def save_trials(self) -> None:
        self.trials.save(self.trials_path)

    def read_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        if not self.log_path.exists():
            return []
        lines = self.log_path.read_text(encoding="utf-8").splitlines()
        out = []
        for ln in lines[-limit:]:
            if ln.strip():
                out.append(json.loads(ln))
        return out
