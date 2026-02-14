"""
CryptoQuant - Interface Visual Completa (NiceGUI v2)

Sistema profissional de trading algorítmico com:
- Mineração evolutiva de estratégias
- Dashboard de performance
- Backtesting avançado
- Otimização de portfólio (HRP, RMT)
- Live trading (Paper + Real mode)
- Integração com SQLite database

Author: Quant Factory Team
Version: 2.0
"""

from nicegui import ui, app, run
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px
from pathlib import Path
import sys
import threading
import time
import logging
import asyncio
from datetime import datetime, timedelta
from collections import deque
from typing import Optional, Dict, Any, List
import requests
import json

# Add project to path
current_dir = Path(__file__).parent
if str(current_dir) not in sys.path:
    sys.path.insert(0, str(current_dir))

# Import CryptoQuant modules
try:
    from CryptoQuant.workflow import StrategyMiner, MiningConfig, StrategyDatabank
    from CryptoQuant.data_engine import DataLoader, get_data_cache
    from CryptoQuant.data_engine.bybit_fetcher import BybitDataFetcher
    from CryptoQuant.portfolio import optimize_strategies_portfolio
    from CryptoQuant.genome import compile_to_numba
    from CryptoQuant.simulation import VectorBTBacktester
    from CryptoQuant.validation import PostMiningValidator
    from CryptoQuant.physics_lab import (
        calculate_hurst_exponent,
        classify_market_regime,
        calculate_shannon_entropy
    )
except ImportError as e:
    print(f"❌ Import error: {e}")
    print("\nTo fix, run:")
    print("  pip install -r requirements.txt")
    print("  pip install -e .")
    sys.exit(1)

# ============================================================================
# CONFIGURATION
# ============================================================================

API_BASE_URL = "http://localhost:8000/api/v1"

# ============================================================================
# GLOBAL STATE (Thread-Safe)
# ============================================================================

class AppState:
    """Global application state (thread-safe)."""

    def __init__(self):
        # Mining state
        self.miner: Optional[StrategyMiner] = None
        self.mining_active = False
        self.mining_thread: Optional[threading.Thread] = None
        self.databank = StrategyDatabank("data/databank")
        self.config: Optional[MiningConfig] = None

        # Data state
        self.data: Optional[Dict] = None
        self.prices: Optional[np.ndarray] = None
        self.timestamps: Optional[np.ndarray] = None
        self.selected_symbol: Optional[str] = None

        # Mining results
        self.found_strategies: List[Dict] = []
        self.log_queue: deque = deque(maxlen=200)

        # Lock for thread-safe operations
        self.lock = threading.Lock()

    def add_log(self, message: str):
        """Add log message (thread-safe)."""
        with self.lock:
            timestamp = datetime.now().strftime("%H:%M:%S")
            self.log_queue.append(f"[{timestamp}] {message}")

    def get_logs(self) -> List[str]:
        """Get logs (thread-safe)."""
        with self.lock:
            return list(self.log_queue)

# Global state
state = AppState()

# ============================================================================
# LOGGING SETUP
# ============================================================================

class NiceGUILogHandler(logging.Handler):
    """Log handler that sends logs to global state."""

    def emit(self, record: logging.LogRecord):
        try:
            msg = self.format(record)
            msg = msg.replace('\x00', '').strip()
            if msg:
                state.add_log(msg)
        except Exception:
            pass

# Configure logger
handler = NiceGUILogHandler()
handler.setFormatter(logging.Formatter(
    '%(levelname)s - %(message)s'
))
handler.setLevel(logging.INFO)

root_logger = logging.getLogger()
root_logger.addHandler(handler)
root_logger.setLevel(logging.INFO)

# ============================================================================
# API HELPER FUNCTIONS
# ============================================================================

def api_get(endpoint: str, params: Dict = None) -> Dict:
    """Make GET request to API."""
    try:
        response = requests.get(f"{API_BASE_URL}{endpoint}", params=params, timeout=10)
        response.raise_for_status()
        return response.json()
    except Exception as e:
        logging.error(f"API GET error ({endpoint}): {e}")
        return {}

def api_post(endpoint: str, data: Dict = None) -> Dict:
    """Make POST request to API."""
    try:
        response = requests.post(f"{API_BASE_URL}{endpoint}", json=data, timeout=30)
        response.raise_for_status()
        return response.json()
    except Exception as e:
        logging.error(f"API POST error ({endpoint}): {e}")
        return {}

async def api_post_async(endpoint: str, data: Dict = None) -> Dict:
    """Make async POST request to API."""
    import aiohttp
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(f"{API_BASE_URL}{endpoint}", json=data, timeout=aiohttp.ClientTimeout(total=30)) as response:
                response.raise_for_status()
                return await response.json()
    except Exception as e:
        logging.error(f"API POST async error ({endpoint}): {e}")
        return {}

# ============================================================================
# DATA LOADING
# ============================================================================

async def fetch_market_data(symbol: str, interval: str, days: int) -> bool:
    """Fetch market data from Bybit or cache."""
    try:
        cache = get_data_cache()

        # Try cache first
        if cache.has_cached(symbol, interval, days, max_age_hours=24):
            logging.info(f"Loading {symbol} from cache...")
            cached = cache.load(symbol, interval, days)
            if cached:
                data, prices, timestamps = cached
                state.data = data
                state.prices = prices
                state.timestamps = timestamps
                state.selected_symbol = symbol
                ui.notify(f"✅ Loaded {len(prices)} candles from cache", type='positive')
                return True

        # Fetch from API
        logging.info(f"Fetching {symbol} from Bybit...")
        fetcher = BybitDataFetcher()

        loop = asyncio.get_event_loop()
        data, prices, timestamps = await loop.run_in_executor(
            None,
            lambda: fetcher.fetch_data_for_mining(symbol=symbol, interval=interval, days=days)
        )

        state.data = data
        state.prices = prices
        state.timestamps = timestamps
        state.selected_symbol = symbol

        # Save to cache
        cache.save(symbol, interval, days, data, prices, timestamps)

        ui.notify(f"✅ Loaded {len(prices)} candles", type='positive')
        logging.info(f"Data loaded: {len(prices)} points")
        return True

    except Exception as e:
        ui.notify(f"❌ Error loading data: {e}", type='negative')
        logging.error(f"Data loading error: {e}", exc_info=True)
        return False

# ============================================================================
# MINING FUNCTIONS
# ============================================================================

def start_mining(config: MiningConfig):
    """Start mining thread."""
    if state.mining_active:
        ui.notify("Mining already running!", type='warning')
        return

    if state.data is None or state.prices is None:
        ui.notify("Load market data first!", type='warning')
        return

    try:
        # Create miner
        state.miner = StrategyMiner(
            config=config,
            data=state.data,
            prices=state.prices,
            timestamps=state.timestamps,
            databank=state.databank
        )
        state.config = config

        # Mining thread
        def background_miner():
            while True:
                try:
                    if state.miner and state.mining_active:
                        state.miner.run_mining_loop()
                        if not state.mining_active:
                            logging.info("Mining completed normally")
                            break
                    else:
                        time.sleep(2.0)
                        if not state.mining_active:
                            break
                except KeyboardInterrupt:
                    logging.info("Mining interrupted by user")
                    state.mining_active = False
                    break
                except Exception as e:
                    logging.error(f"Critical error in mining thread: {e}", exc_info=True)
                    time.sleep(5.0)

        state.mining_active = True

        mining_thread = threading.Thread(
            target=background_miner,
            daemon=True,
            name="MiningThread"
        )
        mining_thread.start()
        state.mining_thread = mining_thread

        ui.notify("✅ Mining started!", type='positive')

    except Exception as e:
        ui.notify(f"❌ Error starting mining: {e}", type='negative')
        logging.error(f"Mining start error: {e}", exc_info=True)

def stop_mining():
    """Stop mining."""
    if not state.mining_active:
        return

    if state.miner:
        state.miner.stop_mining()

    state.mining_active = False
    state.mining_thread = None
    ui.notify("🛑 Mining stopped", type='info')

# ============================================================================
# UI COMPONENTS
# ============================================================================

def create_metric_card(title: str, value: str, icon: str, color: str = "blue"):
    """Create a metric display card."""
    with ui.card().classes(f"flex-1 border-l-4 border-{color}-500").style(
        "background-color: #1e1e1e; border-right: 1px solid #333; border-top: 1px solid #333; border-bottom: 1px solid #333;"
    ):
        with ui.row().classes("items-center gap-2"):
            ui.icon(icon).classes(f"text-{color}-400 text-2xl")
            with ui.column():
                ui.label(title).classes("text-gray-400 text-xs")
                ui.label(value).classes("text-white text-lg font-bold")

def create_chart_card(title: str, fig: go.Figure) -> ui.plotly:
    """Create a chart card with Plotly figure."""
    with ui.card().classes("flex-1").style("background-color: #1e1e1e; border: 1px solid #333;"):
        ui.label(title).classes("text-h6 font-bold mb-2")
        plot = ui.plotly(fig).classes("w-full")
        return plot

# ============================================================================
# PAGE: DASHBOARD
# ============================================================================

def create_dashboard_page():
    """Create main dashboard page."""
    ui.label("📊 Dashboard").classes("text-h4 font-bold mb-4")

    # Metrics row
    with ui.row().classes("w-full gap-4 mb-6"):
        # Fetch dashboard summary from API
        try:
            summary = api_get("/live/dashboard/summary")

            create_metric_card(
                "Active Sessions",
                str(summary.get("active_sessions", 0)),
                "play_circle",
                "green"
            )
            create_metric_card(
                "Total Strategies",
                str(summary.get("total_strategies", 0)),
                "psychology",
                "blue"
            )
            create_metric_card(
                "Open Positions",
                str(summary.get("open_positions", 0)),
                "trending_up",
                "yellow"
            )
            create_metric_card(
                "Total P&L",
                f"${summary.get('total_pnl', 0):.2f}",
                "attach_money",
                "purple"
            )
        except Exception as e:
            logging.error(f"Error loading dashboard: {e}")
            for i in range(4):
                create_metric_card("Loading...", "...", "hourglass_empty", "gray")

    # Charts row
    with ui.row().classes("w-full gap-4 mb-6"):
        # Performance chart
        fig1 = go.Figure()
        fig1.add_trace(go.Scatter(
            x=[1, 2, 3, 4, 5],
            y=[10, 15, 13, 17, 20],
            mode='lines+markers',
            name='Portfolio Value',
            line=dict(color='#4A90E2', width=2)
        ))
        fig1.update_layout(
            title="Portfolio Performance",
            height=300,
            plot_bgcolor='#1e1e1e',
            paper_bgcolor='#1e1e1e',
            font=dict(color='white')
        )
        create_chart_card("📈 Performance", fig1)

        # Strategy distribution
        fig2 = go.Figure()
        fig2.add_trace(go.Bar(
            x=['Active', 'Validated', 'Testing'],
            y=[5, 12, 8],
            marker_color=['#50C878', '#4A90E2', '#FFA500']
        ))
        fig2.update_layout(
            title="Strategy Status",
            height=300,
            plot_bgcolor='#1e1e1e',
            paper_bgcolor='#1e1e1e',
            font=dict(color='white')
        ))
        create_chart_card("🎯 Strategies", fig2)

    # Recent activity table
    with ui.card().classes("w-full").style("background-color: #1e1e1e; border: 1px solid #333;"):
        ui.label("📋 Recent Activity").classes("text-h6 font-bold mb-3")

        # Placeholder table
        ui.table(
            columns=[
                {'name': 'time', 'label': 'Time', 'field': 'time'},
                {'name': 'type', 'label': 'Type', 'field': 'type'},
                {'name': 'description', 'label': 'Description', 'field': 'description'},
                {'name': 'status', 'label': 'Status', 'field': 'status'},
            ],
            rows=[
                {'time': '10:15:32', 'type': 'Trade', 'description': 'Opened LONG BTCUSDT', 'status': 'Success'},
                {'time': '10:12:18', 'type': 'Strategy', 'description': 'Strategy #42 validated', 'status': 'Success'},
                {'time': '10:08:45', 'type': 'Mining', 'description': 'Generation 15 completed', 'status': 'Success'},
            ],
            row_key='time'
        ).classes("w-full")

# Continue na próxima parte...
