"""
Quant Factory - Interface Visual (NiceGUI)

Plataforma de trabalho para mineração e análise de estratégias.
Usa NiceGUI para interface responsiva sem travamentos.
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
from datetime import datetime, timedelta
from collections import deque
from typing import Optional, Dict, Any, List

# Adiciona diretório pai ao path
current_dir = Path(__file__).parent
parent_dir = current_dir.parent
if str(parent_dir) not in sys.path:
    sys.path.insert(0, str(parent_dir))

try:
    from CryptoQuant.workflow import StrategyMiner, MiningConfig, StrategyDatabank
    from CryptoQuant.data_engine import DataLoader, get_data_cache
    from CryptoQuant.data_engine.bybit_fetcher import BybitDataFetcher
    from CryptoQuant.portfolio import optimize_strategies_portfolio
    from CryptoQuant.genome import compile_to_numba
    from CryptoQuant.simulation import VectorBTBacktester
    from CryptoQuant.validation import PostMiningValidator
except ImportError as e:
    print(f"❌ Erro de importacao: {e}")
    print("\nPara corrigir, execute:")
    print("  pip install -r requirements.txt")
    print("  pip install -e .")
    sys.exit(1)

# ============================================================================
# ESTADO GLOBAL (Thread-Safe)
# ============================================================================

class MiningState:
    """Estado global da aplicação (thread-safe)."""
    
    def __init__(self):
        self.miner: Optional[StrategyMiner] = None
        self.mining_active = False
        self.mining_thread: Optional[threading.Thread] = None
        self.databank = StrategyDatabank("data/databank")
        self.config: Optional[MiningConfig] = None
        self.data: Optional[Dict] = None
        self.prices: Optional[np.ndarray] = None
        self.timestamps: Optional[np.ndarray] = None
        self.selected_symbol: Optional[str] = None
        self.found_strategies: List[Dict] = []
        self.log_queue: deque = deque(maxlen=100)
        self.lock = threading.Lock()
    
    def add_log(self, message: str):
        """Adiciona log de forma thread-safe."""
        with self.lock:
            self.log_queue.append(message)
    
    def get_logs(self) -> List[str]:
        """Retorna logs (thread-safe)."""
        with self.lock:
            return list(self.log_queue)

# Estado global
state = MiningState()

# ============================================================================
# LOGGER CONFIGURADO
# ============================================================================

class NiceGUILogHandler(logging.Handler):
    """Handler de logging que envia logs para o estado global."""
    
    def emit(self, record: logging.LogRecord):
        try:
                msg = self.format(record)
                # Remove caracteres de controle que podem quebrar o display
                msg = msg.replace('\x00', '').strip()
                if msg:  # Só adiciona se não estiver vazio
                    state.add_log(msg)
        except Exception:
            pass  # Ignora erros silenciosamente para não quebrar o logger

# Configura logger
handler = NiceGUILogHandler()
handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s', datefmt='%H:%M:%S'))
handler.setLevel(logging.INFO)

# Configura root e crypto_logger para que logs do miner (thread) cheguem à UI
root_logger = logging.getLogger()
for h in root_logger.handlers[:]:
    root_logger.removeHandler(h)
root_logger.addHandler(handler)
root_logger.setLevel(logging.INFO)

# Logger usado pelo miner/evolver: handler DIRETO para não depender de propagação
crypto_logger = logging.getLogger('CryptoQuant')
crypto_logger.setLevel(logging.INFO)
crypto_logger.propagate = False  # Evita duplicação: não propaga para root (root já tem o handler)
for h in crypto_logger.handlers[:]:
    crypto_logger.removeHandler(h)
crypto_logger.addHandler(handler)  # Garante que logs do miner vão para state.add_log

workflow_logger = logging.getLogger('CryptoQuant.workflow.miner')
workflow_logger.setLevel(logging.INFO)
workflow_logger.propagate = True

# ============================================================================
# FUNÇÕES DE CALLBACK
# ============================================================================

def on_strategy_found(record):
    """Callback quando estratégia é encontrada."""
    state.found_strategies.append({
        'id': record.strategy_id,
        'timestamp': datetime.now().isoformat(),
        'sharpe': record.metrics.get('sharpe_ratio', 0.0)
    })


def on_strategy_found_with_ui(record):
    """Callback quando estratégia é encontrada - atualiza UI em tempo real."""
    global mining_approved_list
    
    # Adiciona ao estado
    state.found_strategies.append({
        'id': record.strategy_id,
        'timestamp': datetime.now().isoformat(),
        'sharpe': record.metrics.get('sharpe_ratio', 0.0),
        'return': record.metrics.get('total_return', 0.0),
        'trades': record.metrics.get('num_trades', 0)
    })
    
    # Log
    logging.info(f"APROVADA: {record.strategy_id} | Sharpe: {record.metrics.get('sharpe_ratio', 0.0):.2f}")
    
    # Tenta atualizar a UI (pode falhar se não estiver no contexto correto)
    try:
        if mining_approved_list is not None:
            # Adiciona nova estratégia no topo da lista
            sharpe = record.metrics.get('sharpe_ratio', 0.0)
            ret = record.metrics.get('total_return', 0.0) * 100
            trades = record.metrics.get('num_trades', 0)
            
            with mining_approved_list:
                with ui.row().classes("w-full items-center gap-2 p-1").style("background-color: #2d4a2d; border-radius: 4px;"):
                    ui.badge(f"#{len(state.found_strategies)}", color="green").classes("text-xs")
                    ui.label(f"Sharpe: {sharpe:.2f}").classes("text-xs font-bold")
                    ui.label(f"Ret: {ret:.1f}%").classes("text-xs")
                    ui.label(f"T: {trades}").classes("text-xs text-gray-400")
    except Exception as e:
        # UI update pode falhar se chamado de thread diferente - ok, ignora
        pass

def start_mining():
    """Inicia mineração em thread separada (até atingir alvo no banco de robustez)."""
    if state.mining_active:
        ui.notify("Mineração já está ativa!", type='warning')
        return

    if state.config is None:
        ui.notify("Configure os parâmetros primeiro!", type='error')
        return

    try:
        logging.info(f"Alvo: {state.config.target_valid_strategies} estratégias no banco de robustez")

        # Cria miner com logger configurado
        miner = StrategyMiner(
            config=state.config,
            logger=crypto_logger,  # Usa o logger que tem o handler do NiceGUI
            on_strategy_found=on_strategy_found_with_ui
        )
        
        state.miner = miner
        state.found_strategies = []
        
        # Log e atualização da área de log ANTES de iniciar a thread (evita ficar "Aguardando logs...")
        first_msg = "Mineração iniciada - aguardando primeira geração..."
        logging.info(first_msg)
        state.add_log(first_msg)
        try:
            if mining_log_area is not None:
                logs = state.get_logs()
                text = '\n'.join(logs[-50:]) if logs else first_msg
                mining_log_area.value = text
                mining_log_area.update()
        except Exception:
            pass
        
        # Thread de mineração com proteção robusta
        def background_miner():
            # Loop infinito para garantir que thread nunca morre
            while True:
                try:
                    # Verifica se miner ainda existe e está ativo
                    if state.miner and state.mining_active:
                        miner.run_mining_loop()
                        # Se run_mining_loop() retornar normalmente, verifica se deve continuar
                        if not state.mining_active:
                            logging.info("Mineração finalizada normalmente")
                            break
                    else:
                        # Se miner não existe mais, aguarda um pouco antes de verificar novamente
                        time.sleep(2.0)
                        # Se mining_active for False por muito tempo, sai do loop
                        if not state.mining_active:
                            break
                except KeyboardInterrupt:
                    logging.info("Mineração interrompida pelo usuário")
                    state.mining_active = False
                    break
                except Exception as e:
                    # Erro crítico na thread - registra mas NÃO MATA A THREAD
                    logging.error(f"ERRO CRÍTICO na thread de mineracao (reiniciando loop...): {e}", exc_info=True)
                    # Aguarda antes de tentar novamente
                    try:
                        time.sleep(5.0)
                    except:
                        pass
                    # CONTINUA o loop - não mata a thread
                    # Isso é crítico para manter conexão com NiceGUI
        
        # IMPORTANTE: Seta mining_active ANTES de iniciar a thread
        # para evitar race condition onde a thread sai imediatamente
        state.mining_active = True
        
        mining_thread = threading.Thread(
            target=background_miner,
            daemon=True,
            name="NiceGUIMiningThread"
        )
        mining_thread.start()
        
        state.mining_thread = mining_thread

        ui.notify("✅ Mineração iniciada!", type='positive')
        
    except Exception as e:
        ui.notify(f"❌ Erro ao iniciar mineração: {e}", type='negative')
        logging.error(f"Erro ao iniciar mineracao: {e}", exc_info=True)

def stop_mining():
    """Para mineração."""
    if not state.mining_active:
        return
    
    if state.miner:
        state.miner.stop_mining()
    
    state.mining_active = False
    state.mining_thread = None
    ui.notify("🛑 Mineração parada", type='info')


def _validate_databank_strategies_sync(
    databank,
    data: Dict[str, np.ndarray],
    prices: np.ndarray,
    timestamps: Optional[np.ndarray],
    run_cpcv: bool,
    run_mc: bool,
    run_eco: bool,
    run_wf: bool
) -> List[Dict[str, Any]]:
    """Executa validação pós-mineração em todas as estratégias do databank (para run.executor)."""
    from CryptoQuant.validation import PostMiningValidator
    validator = PostMiningValidator()
    results = []
    for sid in databank.list_strategies():
        func = databank.load_strategy(sid)
        if func is None:
            continue
        r = validator.validate_strategy(
            sid, func, data, prices, timestamps,
            run_cpcv=run_cpcv, run_monte_carlo=run_mc,
            run_econophysics=run_eco, run_walk_forward=run_wf
        )
        num_passed = sum([
            r.passed_basic, r.passed_cpcv, r.passed_monte_carlo,
            r.passed_econophysics, r.passed_walk_forward, r.passed_multi_tf
        ])
        results.append({
            'strategy_id': r.strategy_id,
            'sharpe': r.sharpe_ratio,
            'passed_basic': r.passed_basic,
            'passed_cpcv': r.passed_cpcv,
            'passed_mc': r.passed_monte_carlo,
            'passed_eco': r.passed_econophysics,
            'passed_wf': r.passed_walk_forward,
            'overall_passed': r.overall_passed,
            'overall_score': r.overall_score,
            'num_passed': num_passed,
        })
    return results


# Cache global do fetcher (não serializável em JSON)
_bybit_fetcher_cache = None

async def fetch_bybit_data(symbol: str, interval: str, days: int, status_label=None, use_cache: bool = True) -> bool:
    """Busca dados da Bybit de forma assíncrona e atualiza o estado global."""
    global _bybit_fetcher_cache
    
    import asyncio
    
    cache = get_data_cache()
    
    # Tenta carregar do cache primeiro
    if use_cache and cache.has_cached(symbol, interval, days, max_age_hours=24):
        if status_label:
            status_label.text = f"📂 Carregando do cache..."
            status_label.classes(remove="text-green-400 text-red-400", add="text-yellow-400")
        
        try:
            cached = cache.load(symbol, interval, days)
            if cached:
                data, prices, timestamps = cached
                state.data = data
                state.prices = prices
                state.timestamps = timestamps
                state.selected_symbol = symbol
                
                if status_label:
                    status_label.text = f"✅ {len(prices)} candles (cache)"
                    status_label.classes(remove="text-yellow-400 text-red-400", add="text-green-400")
                
                ui.notify(f"✅ Dados carregados do cache: {len(prices)} candles de {symbol}", type='positive')
                logging.info(f"Dados carregados do cache para {symbol}: {len(prices)} pontos")
                
                try:
                    data_status_card.refresh()
                except Exception:
                    pass
                
                return True
        except Exception as e:
            logging.warning(f"Erro ao carregar cache, buscando da API: {e}")
    
    # Busca da API
    if _bybit_fetcher_cache is None:
        _bybit_fetcher_cache = BybitDataFetcher()

    fetcher = _bybit_fetcher_cache
    
    # Atualiza status
    if status_label:
        status_label.text = f"🔄 Buscando {symbol} ({days} dias)..."
        status_label.classes(remove="text-green-400 text-red-400", add="text-yellow-400")

    try:
        # Executa em thread separada para não bloquear a UI
        loop = asyncio.get_event_loop()
        data, prices, timestamps = await loop.run_in_executor(
            None,
            lambda: fetcher.fetch_data_for_mining(symbol=symbol, interval=interval, days=days)
        )
        
        state.data = data
        state.prices = prices
        state.timestamps = timestamps
        state.selected_symbol = symbol
        
        # Salva no cache
        cache.save(symbol, interval, days, data, prices, timestamps)
        
        # Atualiza status
        if status_label:
            status_label.text = f"✅ {len(prices)} candles de {symbol}"
            status_label.classes(remove="text-yellow-400 text-red-400", add="text-green-400")
        
        ui.notify(f"✅ Dados carregados: {len(prices)} candles de {symbol}", type='positive')
        logging.info(f"Dados Bybit carregados para {symbol}: {len(prices)} pontos")
        
        # Atualiza status na UI
        try:
            data_status_card.refresh()
        except Exception:
            pass
        
        return True
        
    except Exception as e:
        # Atualiza status de erro
        if status_label:
            status_label.text = f"❌ Erro: {str(e)[:30]}..."
            status_label.classes(remove="text-yellow-400 text-green-400", add="text-red-400")
        
        ui.notify(f"❌ Erro ao buscar dados: {e}", type='negative')
        logging.error(f"Erro ao buscar dados Bybit: {e}", exc_info=True)
        return False


def generate_synthetic_data(n_points: int) -> None:
    """Gera dados sintéticos e atualiza o estado global."""
    try:
        np.random.seed(42)
        start_date = datetime(2023, 1, 1)
        timestamps = np.array([start_date + timedelta(days=i) for i in range(n_points)])

        prices = 100 + np.cumsum(np.random.randn(n_points) * 0.5)

        data = {
            'open': np.roll(prices, 1),
            'high': prices * 1.01,
            'low': prices * 0.99,
            'close': prices,
            'volume': np.random.randint(1000, 10000, n_points).astype(float),
        }
        data['open'][0] = 100

        state.data = data
        state.prices = prices
        state.timestamps = timestamps
        state.selected_symbol = "SINTETICO"

        ui.notify(f"✅ Dados sintéticos gerados: {n_points} pontos", type='positive')
        logging.info(f"Dados sintéticos gerados: {n_points} pontos")
        # Atualiza status na UI
        try:
            data_status_card.refresh()
        except Exception:
            pass
    except Exception as e:
        ui.notify(f"❌ Erro ao gerar dados sintéticos: {e}", type='negative')
        logging.error(f"Erro ao gerar dados sintéticos: {e}", exc_info=True)

# ============================================================================
# UI - CONFIGURAÇÃO (MELHORADA)
# ============================================================================

# Componente reativo para status dos dados
@ui.refreshable
def data_status_card():
    """Card de status dos dados - reativo."""
    with ui.card().classes("w-full mb-4").style("background-color: #1e1e1e;"):
        with ui.row().classes("w-full items-center gap-4"):
            if state.data is not None and state.prices is not None:
                ui.icon('check_circle', size='lg', color='green')
                ui.label(f"📊 Dados carregados: {state.selected_symbol or 'Sintético'} ({len(state.prices)} candles)").classes("text-body1 font-semibold")
            else:
                ui.icon('warning', size='lg', color='orange')
                ui.label("⚠️ Nenhum dado carregado. Carregue dados antes de salvar configuração.").classes("text-body1")


def create_config_tab():
    """Cria aba de configuração com interface melhorada."""
    # Header
    with ui.row().classes("w-full items-center justify-between mb-4"):
        ui.label("⚙️ Configuração de Mineração").classes("text-h4 font-bold")
        # Status da configuração
        config_status = ui.label("").classes("text-body2")
        if state.config is not None:
            config_status.text = "✅ Configuração salva"
            config_status.classes("text-green-500")
        else:
            config_status.text = "⚠️ Configure e salve antes de minerar"
            config_status.classes("text-orange-500")
    
    # Status dos dados (reativo)
    data_status_card()
    
    # Layout principal: 2 colunas
    with ui.row().classes("w-full gap-6"):
        # ========== COLUNA ESQUERDA: DADOS ==========
        with ui.column().classes("w-1/2 gap-4"):
            # Card: Fonte de Dados
            with ui.card().classes("w-full").style("background-color: #1e1e1e; border: 1px solid #333;"):
                ui.label("📥 Fonte de Dados").classes("text-h5 font-bold mb-3")
                
                data_source = ui.radio(
                    ["Bybit API", "Dados Sintéticos"],
                    value="Bybit API"
                ).props("inline").classes("mb-4")
                
                # Bybit API
                with ui.card().bind_visibility_from(data_source, "value", lambda v: v == "Bybit API").classes("mt-2").style("background-color: #252525;"):
                    # Usa cache global em vez de app.storage (não serializável)
                    global _bybit_fetcher_cache
                    if _bybit_fetcher_cache is None:
                        _bybit_fetcher_cache = BybitDataFetcher()
                    
                    try:
                        symbols = _bybit_fetcher_cache.get_symbols_list()
                    except Exception:
                        symbols = _bybit_fetcher_cache.POPULAR_SYMBOLS
                    
                    with ui.column().classes("gap-3"):
                        ui.label("Moeda:").classes("text-sm font-semibold")
                        config_bybit_symbol = ui.select(
                            symbols,
                            value=symbols[0] if symbols else "BTCUSDT"
                        ).classes("w-full")
                        
                        with ui.row().classes("w-full gap-3"):
                            with ui.column().classes("flex-1"):
                                ui.label("Intervalo:").classes("text-sm font-semibold")
                                config_bybit_interval = ui.select(
                                    ["1m", "5m", "15m", "30m", "1h", "4h", "1d"],
                                    value="1h"
                                )
                            with ui.column().classes("flex-1"):
                                ui.label("Dias:").classes("text-sm font-semibold")
                                config_bybit_days = ui.number(
                                    value=365,
                                    min=30,
                                    max=1095,
                                    step=30
                                )

                        # Status label para feedback visual
                        bybit_status_label = ui.label("Nenhum dado carregado").classes("text-sm text-gray-400")
                        
                        # Handler assíncrono para buscar dados
                        async def on_fetch_bybit() -> None:
                            symbol = config_bybit_symbol.value
                            interval = config_bybit_interval.value
                            days = int(config_bybit_days.value or 0)
                            if not symbol or days <= 0:
                                ui.notify("Preencha símbolo e dias válidos.", type='warning')
                                return
                            
                            # Desabilita botão e mostra loading
                            bybit_button.props("loading=true disabled=true")
                            bybit_status_label.text = f"🔄 Conectando à Bybit..."
                            bybit_status_label.classes(remove="text-gray-400 text-green-400 text-red-400", add="text-yellow-400")
                            
                            try:
                                await fetch_bybit_data(
                                    symbol=symbol, 
                                    interval=interval, 
                                    days=days,
                                    status_label=bybit_status_label
                                )
                            finally:
                                bybit_button.props("loading=false disabled=false")
                        
                        bybit_button = ui.button("📥 BUSCAR DADOS DA BYBIT", on_click=on_fetch_bybit).props("color=primary size=lg").classes("w-full mt-2")
                        
                        # Mostrar dados em cache
                        with ui.expansion("📂 Dados em Cache", icon="folder").classes("w-full mt-2"):
                            @ui.refreshable
                            def cache_list():
                                cache = get_data_cache()
                                cached_items = cache.list_cached()
                                
                                if not cached_items:
                                    ui.label("Nenhum dado em cache").classes("text-gray-400 text-sm")
                                else:
                                    ui.label(f"Cache: {cache.get_cache_size_mb():.2f} MB").classes("text-xs text-gray-500 mb-2")
                                    for item in cached_items:
                                        with ui.row().classes("w-full items-center gap-2"):
                                            ui.label(f"{item['symbol']} | {item['interval']} | {item['days']}d | {item['n_points']} pts").classes("text-sm flex-1")
                                            
                                            async def load_cached(s=item['symbol'], i=item['interval'], d=item['days']):
                                                await fetch_bybit_data(s, i, d, bybit_status_label, use_cache=True)
                                            
                                            ui.button(icon="download", on_click=load_cached).props("flat dense size=sm").tooltip("Carregar")
                            
                            cache_list()
                            
                            with ui.row().classes("w-full gap-2 mt-2"):
                                def clear_cache():
                                    cache = get_data_cache()
                                    cache.clear()
                                    cache_list.refresh()
                                    ui.notify("Cache limpo!", type='info')
                                
                                ui.button("🗑️ Limpar Cache", on_click=clear_cache).props("flat dense size=sm color=negative")
                
                # Dados Sintéticos
                with ui.card().bind_visibility_from(data_source, "value", lambda v: v == "Dados Sintéticos").classes("mt-2").style("background-color: #252525;"):
                    with ui.column().classes("gap-3"):
                        ui.label("Número de pontos:").classes("text-sm font-semibold")
                        config_synthetic_points = ui.slider(
                            min=500,
                            max=5000,
                            value=1000
                        )
                        points_label = ui.label(f"Valor: {int(config_synthetic_points.value)}")

                        def update_points_label() -> None:
                            points_label.text = f"Valor: {int(config_synthetic_points.value)}"

                        config_synthetic_points.on('update:modelValue', update_points_label)

                        # Handler local para gerar dados sintéticos usando o slider atual
                        def on_generate_synthetic() -> None:
                            n_points = int(config_synthetic_points.value or 0)
                            if n_points <= 0:
                                ui.notify("Número de pontos deve ser maior que zero.", type='warning')
                                return
                            generate_synthetic_data(n_points=n_points)

                        ui.button("🎲 Gerar Dados Sintéticos", on_click=on_generate_synthetic).props("color=secondary").classes("w-full mt-2")
        
        # ========== COLUNA DIREITA: FILTROS E EVOLUÇÃO ==========
        with ui.column().classes("w-1/2 gap-4"):
            # Card: Filtros
            with ui.card().classes("w-full").style("background-color: #1e1e1e; border: 1px solid #333;"):
                ui.label("🔍 Filtros de Qualidade").classes("text-h5 font-bold mb-3")
                
                with ui.column().classes("gap-3"):
                    config_use_physics = ui.checkbox("Filtros de Física (Hurst + Entropia)", value=False)  # Desabilitado por padrão
                    
                    # Modo de Saída (NOVO)
                    with ui.row().classes("w-full gap-3 items-center"):
                        ui.label("Modo de Saída:").classes("text-sm")
                        config_exit_mode = ui.select(
                            options={
                                'holding': 'Holding Period (recomendado)',
                                'atr_stop': 'ATR Stop/TP',
                                'signal': 'Sinal Invertido'
                            },
                            value='holding'
                        ).classes("flex-1")
                        ui.tooltip("Holding: mantém posição por tempo adaptativo. ATR: stop/take profit baseado em volatilidade. Signal: sai quando sinal muda.")
                    
                    with ui.row().classes("w-full gap-3"):
                        with ui.column().classes("flex-1"):
                            ui.label("Mín. Trades:").classes("text-sm")
                            config_min_trades = ui.number(value=5, min=1, step=1)  # Reduzido de 10
                        with ui.column().classes("flex-1"):
                            ui.label("Trades/Semana:").classes("text-sm")
                            config_min_trades_per_week = ui.number(value=0.25, min=0.0, step=0.05)  # Reduzido de 1.0
                    
                    with ui.row().classes("w-full gap-3"):
                        with ui.column().classes("flex-1"):
                            ui.label("Sharpe Mínimo:").classes("text-sm")
                            config_min_sharpe = ui.number(value=0.3, min=0.0, step=0.1)  # Reduzido de 0.5
                        with ui.column().classes("flex-1"):
                            ui.label("DD Máx (%):").classes("text-sm")
                            config_max_drawdown = ui.number(value=60, min=10, step=5)  # Aumentado de 50
            
            # Card: Evolução Genética
            with ui.card().classes("w-full").style("background-color: #1e1e1e; border: 1px solid #333;"):
                ui.label("🧬 Evolução Genética").classes("text-h5 font-bold mb-3")
                
                with ui.column().classes("gap-3"):
                    with ui.row().classes("w-full gap-3"):
                        with ui.column().classes("flex-1"):
                            ui.label("População por geração:").classes("text-sm")
                            config_population_size = ui.number(value=200, min=50, max=500, step=50)
                            ui.tooltip("Mais indivíduos = mais diversidade = maior chance de estratégias que passam no OOS. 200–300 recomendado.")
                        with ui.column().classes("flex-1"):
                            ui.label("Gerações:").classes("text-sm")
                            config_n_generations = ui.number(value=50, min=10, step=5)
                    
                    with ui.row().classes("w-full gap-3"):
                        with ui.column().classes("flex-1"):
                            ui.label("Fitness Alvo:").classes("text-sm")
                            config_target_fitness = ui.number(value=1.0, min=0.0, step=0.1)
                        with ui.column().classes("flex-1"):
                            ui.label("Parar após N gens sem melhoria:").classes("text-sm")
                            config_max_gens_no_improve = ui.number(value=30, min=5, max=100, step=5)
                    
                    with ui.row().classes("w-full gap-3 mt-2"):
                        with ui.column().classes("flex-1"):
                            ui.label("Ilhas (diversidade):").classes("text-sm")
                            config_n_islands = ui.number(value=4, min=1, max=8, step=1)
                            ui.tooltip("1 = desligado; 4–8 = múltiplas populações com migração")
                        with ui.column().classes("flex-1"):
                            ui.label("Migrar a cada (gens):").classes("text-sm")
                            config_migration_interval = ui.number(value=10, min=5, max=30, step=1)
                        with ui.column().classes("flex-1"):
                            ui.label("Indivíduos por migração:").classes("text-sm")
                            config_migration_size = ui.number(value=2, min=1, max=5, step=1)
    
    # ========== LINHA 2: VALIDAÇÃO E MONTE CARLO ==========
    with ui.row().classes("w-full gap-6 mt-4"):
        # Card: Validação
        with ui.card().classes("w-1/2").style("background-color: #1e1e1e; border: 1px solid #333;"):
            ui.label("✅ Validação Estatística").classes("text-h5 font-bold mb-3")
            
            with ui.column().classes("gap-3"):
                config_use_validation = ui.checkbox("CPCV + DSR", value=True)
                ui.label("Número de Testes (DSR):").classes("text-sm")
                config_validation_num_tests = ui.number(value=100, min=10, step=10)
                ui.label("Confiança Mínima (%):").classes("text-sm")
                config_validation_min_confidence = ui.number(value=95, min=80, step=5)
        
        # Card: Monte Carlo
        with ui.card().classes("w-1/2").style("background-color: #1e1e1e; border: 1px solid #333;"):
            ui.label("🎲 Monte Carlo").classes("text-h5 font-bold mb-3")
            
            with ui.column().classes("gap-3"):
                config_use_monte_carlo = ui.checkbox("Ativar Monte Carlo", value=True)
                ui.label("Simulações:").classes("text-sm")
                config_mc_simulations = ui.number(value=50, min=10, step=10)
                ui.label("Taxa Mín. Passagem (%):").classes("text-sm")
                config_mc_min_pass_rate = ui.number(value=70, min=50, step=5)
    
    # ========== LINHA 2.5: MULTI-TIMEFRAME (NOVO) ==========
    with ui.card().classes("w-full mt-4").style("background-color: #1e1e1e; border: 1px solid #4A90E2;"):
        ui.label("📊 Validação Multi-Timeframe").classes("text-h5 font-bold mb-3")
        ui.label("Testa estratégias em múltiplos timeframes para garantir robustez").classes("text-xs text-gray-400 mb-2")
        
        with ui.row().classes("w-full gap-6"):
            with ui.column().classes("flex-1"):
                config_use_multi_tf = ui.checkbox("Ativar Multi-Timeframe", value=False)
                ui.label("Timeframes para testar:").classes("text-sm mt-2")
                with ui.row().classes("gap-2"):
                    config_tf_2h = ui.checkbox("2h", value=True).classes("text-xs")
                    config_tf_4h = ui.checkbox("4h", value=True).classes("text-xs")
                    config_tf_6h = ui.checkbox("6h", value=False).classes("text-xs")
                    config_tf_12h = ui.checkbox("12h", value=False).classes("text-xs")
                    config_tf_1d = ui.checkbox("1d", value=False).classes("text-xs")
            
            with ui.column().classes("flex-1"):
                ui.label("Sharpe Mínimo por TF:").classes("text-sm")
                config_min_sharpe_tf = ui.number(value=0.2, min=0.0, max=2.0, step=0.1)
                config_require_all_positive = ui.checkbox("Exigir Sharpe > 0 em todos TFs", value=True).classes("text-sm mt-2")
    
    # ========== LINHA 3: CONFIGURAÇÃO DE MINERAÇÃO ==========
    with ui.card().classes("w-full mt-4").style("background-color: #1e1e1e; border: 1px solid #333;"):
        ui.label("⛏️ Configuração de Mineração").classes("text-h5 font-bold mb-3")
        ui.label("Mineração roda até atingir o alvo no banco de robustez (OOS → testes de robustez → salva).").classes("text-sm text-gray-400 mb-3")
        with ui.row().classes("w-full gap-6"):
            with ui.column().classes("flex-1"):
                ui.label("Alvo no banco de robustez:").classes("text-sm font-semibold")
                config_target_robust = ui.number(value=100, min=10, step=10)
            with ui.column().classes("flex-1"):
                ui.label("Intervalo entre Tentativas (seg):").classes("text-sm font-semibold")
                config_mining_interval = ui.number(value=1.0, min=0.1, step=0.1)
    
    # ========== BOTÃO SALVAR ==========
    # Handler local que lê os inputs e monta MiningConfig
    def save_config_handler() -> None:
        logging.info("Iniciando save_config_handler...")
        
        if state.data is None or state.prices is None or state.timestamps is None:
            ui.notify("⚠️ Carregue ou gere dados primeiro.", type='warning')
            logging.warning("Dados não carregados ao tentar salvar config")
            return
        try:
            logging.info("Montando configuração...")
            # Monta lista de timeframes selecionados
            target_tfs = []
            if config_tf_2h.value:
                target_tfs.append('2h')
            if config_tf_4h.value:
                target_tfs.append('4h')
            if config_tf_6h.value:
                target_tfs.append('6h')
            if config_tf_12h.value:
                target_tfs.append('12h')
            if config_tf_1d.value:
                target_tfs.append('1d')
            
            # Obtém timeframe de origem (se disponível)
            source_tf = '1h'  # Default
            try:
                if config_bybit_interval and config_bybit_interval.value:
                    source_tf = config_bybit_interval.value
            except:
                pass
            
            cfg = MiningConfig(
                data=state.data,
                prices=state.prices,
                timestamps=state.timestamps,
                source_timeframe=source_tf,
                symbol=state.selected_symbol,
                # Evolução
                population_size=int(config_population_size.value or 200),
                n_generations=int(config_n_generations.value or 50),
                target_fitness=float(config_target_fitness.value or 1.0),
                max_generations_without_improvement=int(config_max_gens_no_improve.value or 30),
                n_islands=int(config_n_islands.value or 1),
                migration_interval=int(config_migration_interval.value or 10),
                migration_size=int(config_migration_size.value or 2),
                # Filtros
                min_trades=int(config_min_trades.value or 5),
                min_trades_per_week=float(config_min_trades_per_week.value or 0.0),
                min_sharpe=float(config_min_sharpe.value or 0.3),
                max_drawdown=float(config_max_drawdown.value or 50.0) / 100.0,
                use_physics_filters=bool(config_use_physics.value),
                exit_mode=str(config_exit_mode.value or 'holding'),
                # Validação
                validate_best=bool(config_use_validation.value),
                validation_num_tests=int(config_validation_num_tests.value or 100),
                validation_min_confidence=float(config_validation_min_confidence.value or 95.0) / 100.0,
                # Multi-Timeframe (NOVO)
                use_multi_timeframe=bool(config_use_multi_tf.value),
                target_timeframes=target_tfs if target_tfs else ['2h', '4h'],
                min_sharpe_per_tf=float(config_min_sharpe_tf.value or 0.2),
                require_all_tf_positive=bool(config_require_all_positive.value),
                # Monte Carlo (testes de robustez após OOS)
                use_monte_carlo=bool(config_use_monte_carlo.value),
                monte_carlo_simulations=int(config_mc_simulations.value or 100),
                monte_carlo_min_pass_rate=float(config_mc_min_pass_rate.value or 70.0) / 100.0,
                # Mineração: sempre até X estratégias no banco de robustez
                target_valid_strategies=int(config_target_robust.value or 100),
                mining_interval=float(config_mining_interval.value or 1.0),
                databank_path="data/databank",
            )

            # Validações básicas
            if cfg.population_size <= 0 or cfg.n_generations <= 0:
                raise ValueError("População e gerações devem ser > 0.")
            if cfg.min_trades <= 0:
                raise ValueError("Mínimo de trades deve ser > 0.")

            state.config = cfg
            config_status.text = "✅ Configuração salva"
            config_status.classes("text-green-500")
            
            logging.info(f"Configuração salva: pop={cfg.population_size}, gens={cfg.n_generations}, exit_mode={cfg.exit_mode}")
            ui.notify("✅ Configuração salva! Vá para a aba '⛏️ Mineração'.", type='positive')
        except Exception as e:
            error_msg = f"Erro ao salvar configuração: {e}"
            ui.notify(f"❌ {error_msg}", type='negative')
            logging.error(error_msg, exc_info=True)

    with ui.row().classes("w-full justify-center mt-6"):
        ui.button("💾 Salvar Configuração", on_click=save_config_handler).props("color=primary size=lg").classes("px-8 py-3")

# ============================================================================
# UI - MINERAÇÃO (MELHORADA)
# ============================================================================

# Variáveis globais para elementos da UI de mineração
mining_metrics_labels = {}
mining_convergence_plot = None
mining_strategy_plot = None
mining_log_area = None
mining_status_label = None
mining_status_card = None
# Referências às figuras Plotly para atualização
mining_convergence_fig = None
mining_strategy_fig = None
# Timer de atualização da UI (global; criado no contexto da página para não perder slot)
mining_timer = None
# Referências da aba Mineração (para o timer atualizar sem depender do slot da aba)
mining_status_indicator = None
mining_status_text = None
mining_databank_table = None
mining_oos_table = None
mining_approved_list = None


def update_mining_ui():
    """Atualiza UI de mineração a cada segundo. Chamada pelo timer no contexto da página."""
    global mining_timer
    try:
        if not state.mining_active or state.miner is None:
            if mining_status_label:
                mining_status_label.text = "⏸️ Mineração inativa"
                if mining_status_card:
                    mining_status_card.style("background-color: #2d2d2d;")
            if mining_status_indicator is not None:
                mining_status_indicator.text = "⚫"
            if mining_status_text is not None:
                mining_status_text.text = "Mineração inativa"
            return

        if state.mining_thread and not state.mining_thread.is_alive():
            if mining_status_label:
                mining_status_label.text = "⚠️ Thread reiniciando..."
                if mining_status_card:
                    mining_status_card.style("background-color: #2d2d1b;")

        if mining_status_label:
            try:
                if state.config:
                    saved = len(state.databank.list_strategies())
                    target = state.config.target_valid_strategies
                    pct = (saved / target * 100) if target > 0 else 0
                    mining_status_label.text = f"✅ ATIVA | {saved}/{target} no banco de robustez ({pct:.0f}%)"
                else:
                    mining_status_label.text = "✅ Mineração ATIVA"
            except Exception:
                mining_status_label.text = "✅ Mineração ATIVA"
            if mining_status_card:
                mining_status_card.style("background-color: #1b2d1b;")
        if mining_status_indicator is not None:
            mining_status_indicator.text = "🟢"
        if mining_status_text is not None:
            mining_status_text.text = "Mineração ATIVA"

        # Atualiza área de log primeiro (antes de get_stats/gráficos), para não ficar "Aguardando logs..."
        if mining_log_area is not None:
            try:
                logs = state.get_logs()
                if logs and len(logs) > 0:
                    new_text = '\n'.join(logs[-50:])
                    if mining_log_area.value != new_text:
                        mining_log_area.value = new_text
                        mining_log_area.update()
            except Exception:
                pass

        stats = state.miner.get_stats()
        if mining_metrics_labels and 'total_generated' in mining_metrics_labels:
            try:
                mining_metrics_labels['total_generated'].text = f"Geradas: {stats.get('total_generated', 0)}"
                mining_metrics_labels['passed_is'].text = f"IS: {stats.get('passed_is', 0)}"
                mining_metrics_labels['passed_oos'].text = f"OOS: {stats.get('passed_oos', 0)}"
                mining_metrics_labels['passed_mc'].text = f"MC: {stats.get('passed_mc', 0)}"
                mining_metrics_labels['saved'].text = f"Salvas: {stats.get('saved', 0)}"
                gen = stats.get('current_generation', 0)
                if gen > 0:
                    mining_metrics_labels['current_generation'].text = f"Gen: {gen}"
            except (KeyError, TypeError, AttributeError):
                pass

        if mining_convergence_plot is not None and state.miner is not None:
            try:
                fitness_history = state.miner.get_fitness_history()
                if fitness_history and len(fitness_history) > 0:
                    # Usa só as últimas 100 entradas para não travar a UI
                    fitness_history = fitness_history[-100:] if len(fitness_history) > 100 else fitness_history
                    df_fitness = pd.DataFrame(fitness_history)
                    required_cols = ['generation', 'avg_fitness', 'max_fitness']
                    if all(col in df_fitness.columns for col in required_cols):
                        df_fitness = df_fitness.dropna(subset=required_cols)
                        if len(df_fitness) > 0:
                            fig = mining_convergence_plot.figure
                            fig.data = []
                            fig.add_trace(go.Scatter(
                                x=df_fitness['generation'], y=df_fitness['avg_fitness'],
                                mode='lines+markers', name='Fitness Médio',
                                line=dict(color='#4A90E2', width=2), marker=dict(size=4)))
                            fig.add_trace(go.Scatter(
                                x=df_fitness['generation'], y=df_fitness['max_fitness'],
                                mode='lines+markers', name='Melhor Fitness',
                                line=dict(color='#50C878', width=2), marker=dict(size=5)))
                            if 'test_fitness' in df_fitness.columns:
                                td = df_fitness[df_fitness['test_fitness'].notna()]
                                if len(td) > 0:
                                    fig.add_trace(go.Scatter(
                                        x=td['generation'], y=td['test_fitness'],
                                        mode='lines+markers', name='Fitness Teste (OOS)',
                                        line=dict(color='#FFA500', width=2, dash='dash'), marker=dict(size=4)))
                            fig.update_layout(
                                title="Evolução do Fitness por Geração",
                                xaxis_title="Geração", yaxis_title="Fitness (Sharpe Ratio)",
                                height=300, hovermode='x unified',
                                plot_bgcolor='#1e1e1e', paper_bgcolor='#1e1e1e', font=dict(color='white'),
                                xaxis=dict(gridcolor='#333'), yaxis=dict(gridcolor='#333'))
                            mining_convergence_plot.update()
            except Exception:
                pass

        if mining_strategy_plot is not None and state.miner is not None:
            strategy_info = state.miner.get_last_best_strategy_info()
            if strategy_info is not None:
                try:
                    prices = strategy_info['prices']
                    entries = strategy_info['entries']
                    exits = strategy_info['exits']
                    equity = strategy_info['equity_curve']
                    fig = mining_strategy_plot.figure
                    fig.data = []
                    fig.add_trace(go.Scatter(y=prices, mode='lines', name='Preço', line=dict(color='white', width=1), opacity=0.7))
                    entry_indices = np.where(entries)[0]
                    if len(entry_indices) > 0:
                        fig.add_trace(go.Scatter(x=entry_indices, y=prices[entry_indices], mode='markers', name='Compra',
                            marker=dict(symbol='triangle-up', size=10, color='#50C878', line=dict(width=1, color='darkgreen'))))
                    exit_indices = np.where(exits)[0]
                    if len(exit_indices) > 0:
                        fig.add_trace(go.Scatter(x=exit_indices, y=prices[exit_indices], mode='markers', name='Venda',
                            marker=dict(symbol='triangle-down', size=10, color='#FF6B6B', line=dict(width=1, color='darkred'))))
                    fig.add_trace(go.Scatter(y=equity, mode='lines', name='Equity Curve', line=dict(color='#4A90E2', width=2), yaxis='y2', opacity=0.8))
                    fig.update_layout(
                        title=f"Candidata Atual (Geração {strategy_info.get('generation', 'N/A')}) | Sharpe: {strategy_info.get('sharpe', 0):.2f} | Trades: {strategy_info.get('num_trades', 0)}",
                        xaxis_title="Período", yaxis_title="Preço",
                        yaxis2=dict(title="Equity", overlaying='y', side='right'),
                        height=300, hovermode='x unified',
                        plot_bgcolor='#1e1e1e', paper_bgcolor='#1e1e1e', font=dict(color='white'),
                        xaxis=dict(gridcolor='#333'), yaxis=dict(gridcolor='#333'))
                    mining_strategy_plot.update()
                except Exception:
                    pass

        if mining_oos_table is not None:
            try:
                oos_df = state.databank.get_oos_candidates()
                if len(oos_df) > 0:
                    mining_oos_table.rows = oos_df.to_dict('records')
                    mining_oos_table.update()
            except Exception:
                pass
        if mining_databank_table is not None:
            try:
                metadata = state.databank.get_metadata()
                if len(metadata) > 0:
                    mining_databank_table.rows = metadata.to_dict('records')
                    mining_databank_table.update()
            except Exception:
                pass
    except RuntimeError as e:
        if 'parent slot' in str(e).lower() or 'deleted' in str(e).lower():
            if mining_timer is not None:
                mining_timer.active = False
            return
        raise


def create_mining_tab():
    """Cria aba de mineração com interface melhorada."""
    global mining_metrics_labels, mining_convergence_plot, mining_strategy_plot
    global mining_log_area, mining_status_label, mining_status_card
    global mining_convergence_fig, mining_strategy_fig
    global mining_status_indicator, mining_status_text, mining_databank_table
    global mining_approved_list, mining_oos_table, mining_databank_table

    # Header
    with ui.row().classes("w-full items-center justify-between mb-4"):
        ui.label("⛏️ Mineração de Estratégias").classes("text-h4 font-bold")
        mining_status_card = ui.card().classes("px-4 py-2")
        with mining_status_card:
            mining_status_label = ui.label("Mineração inativa").classes("text-body1 font-semibold")

    with ui.row().classes("w-full mb-4 items-center gap-2").style("background-color: #1e1e1e; border: 1px solid #333; padding: 0.75rem; border-radius: 8px;"):
        ui.label("🎯 Mineração contínua até").classes("text-sm font-semibold")
        ui.badge("X estratégias no banco de robustez", color="green")
        ui.label("(alvo definido na aba Configuração). OOS → testes de robustez → salva no banco.").classes("text-xs text-gray-400")

    # ========== LINHA 1: CONTROLES E STATUS ==========
    with ui.row().classes("w-full gap-4 mb-4"):
        # Card: Controles
        with ui.card().classes("flex-1").style("background-color: #1e1e1e; border: 1px solid #333;"):
            ui.label("🎮 Controles").classes("text-h5 font-bold mb-3")
            with ui.column().classes("gap-3"):
                with ui.row().classes("w-full gap-3"):
                    mining_start_btn = ui.button("🚀 Iniciar Mineração", on_click=start_mining).props("color=positive size=lg").classes("flex-1")
                    mining_stop_btn = ui.button("🛑 Parar", on_click=stop_mining).props("color=negative size=lg").classes("flex-1")
                
                # Status visual (será atualizado pelo timer; globais para o timer no contexto da página)
                status_indicator = ui.label("⚫").classes("text-2xl")
                status_text = ui.label("Mineração inativa").classes("text-body1")
                mining_status_indicator = status_indicator
                mining_status_text = status_text
        
        # Card: Métricas Rápidas
        with ui.card().classes("flex-1").style("background-color: #1e1e1e; border: 1px solid #333;"):
            ui.label("📊 Métricas em Tempo Real").classes("text-h5 font-bold mb-3")
            with ui.grid(columns=3).classes("w-full gap-2"):
                mining_metrics_labels = {
                    'total_generated': ui.label("Geradas: 0").classes("text-sm"),
                    'passed_is': ui.label("IS: 0").classes("text-sm"),
                    'passed_oos': ui.label("OOS: 0").classes("text-sm"),
                    'passed_mc': ui.label("MC: 0").classes("text-sm"),
                    'saved': ui.label("Salvas: 0").classes("text-sm font-bold text-green-400"),
                    'current_generation': ui.label("Gen: 0").classes("text-sm")
                }
        
        # Card: Estratégias Aprovadas (NOVO - estilo StrategyQuant)
        with ui.card().classes("flex-1").style("background-color: #1b2d1b; border: 2px solid #50C878;"):
            ui.label("✅ Aprovadas em Tempo Real").classes("text-h5 font-bold mb-2 text-green-400")
            mining_approved_list = ui.column().classes("gap-1 overflow-auto").style("max-height: 120px;")
    
    # ========== LINHA 2: GRÁFICOS ==========
    with ui.row().classes("w-full gap-4 mb-4"):
        # Card: Convergência
        with ui.card().classes("flex-1").style("background-color: #1e1e1e; border: 1px solid #333;"):
            ui.label("📈 Convergência (Fitness)").classes("text-h5 font-bold mb-2")
            # Figura vazia inicial; será atualizada pelo timer
            empty_fig_conv = go.Figure()
            empty_fig_conv.update_layout(
                title="Aguardando primeira geração...",
                xaxis_title="Geração",
                yaxis_title="Fitness (Sharpe Ratio)",
                height=300,
                plot_bgcolor='#1e1e1e',
                paper_bgcolor='#1e1e1e',
                font=dict(color='white'),
            )
            # Cria elemento plotly e depois acessa a figura através dele
            mining_convergence_plot = ui.plotly(empty_fig_conv).classes("w-full")
            mining_convergence_fig = mining_convergence_plot.figure  # Usa a figura do elemento
        
        # Card: Preview da Estratégia
        with ui.card().classes("flex-1").style("background-color: #1e1e1e; border: 1px solid #333;"):
            ui.label("👁️ Candidata Atual (Preview)").classes("text-h5 font-bold mb-2")
            empty_fig_strat = go.Figure()
            empty_fig_strat.update_layout(
                title="Aguardando primeira estratégia...",
                height=300,
                plot_bgcolor='#1e1e1e',
                paper_bgcolor='#1e1e1e',
                font=dict(color='white'),
            )
            # Cria elemento plotly e depois acessa a figura através dele
            mining_strategy_plot = ui.plotly(empty_fig_strat).classes("w-full")
            mining_strategy_fig = mining_strategy_plot.figure  # Usa a figura do elemento
    
    # ========== LINHA 3: LOGS ==========
    with ui.card().classes("w-full mb-4").style("background-color: #1e1e1e; border: 1px solid #333;"):
        ui.label("📋 Log de Console").classes("text-h5 font-bold mb-2")
        # Cria textarea com valor inicial
        mining_log_area = ui.textarea(value="Aguardando logs...").props("readonly").classes("w-full").style(
            "height: 150px; font-family: 'Courier New', monospace; font-size: 11px; "
            "background-color: #0a0a0a; color: #00ff00;"
        )
    
    # ========== LINHA 4: BANCO VIRTUAL (OOS + ROBUSTEZ) ==========
    with ui.card().classes("w-full").style("background-color: #1e1e1e; border: 1px solid #333;"):
        ui.label("📊 Banco virtual").classes("text-h5 font-bold mb-3")
        ui.label("Candidatos OOS = passaram no teste; Banco de robustez = passaram nos testes de robustez (MC/validação). Portfólio usa só o banco de robustez.").classes("text-sm text-gray-400 mb-3")
        with ui.row().classes("w-full gap-4"):
            with ui.column().classes("flex-1"):
                ui.label("Candidatos OOS (aguardando/em testes de robustez)").classes("text-body2 font-semibold mb-2")
                oos_table = ui.table(
                    columns=[
                        {'name': 'attempt_id', 'label': 'Tentativa', 'field': 'attempt_id'},
                        {'name': 'train_fitness', 'label': 'Fitness Treino', 'field': 'train_fitness'},
                        {'name': 'test_fitness', 'label': 'Fitness Teste', 'field': 'test_fitness'},
                        {'name': 'generation', 'label': 'Gen', 'field': 'generation'},
                        {'name': 'sharpe_ratio', 'label': 'Sharpe', 'field': 'sharpe_ratio'},
                        {'name': 'num_trades', 'label': 'Trades', 'field': 'num_trades'},
                    ],
                    rows=[],
                    row_key='attempt_id',
                ).classes("w-full")
                mining_oos_table = oos_table
            with ui.column().classes("flex-1"):
                ui.label("Banco de robustez (aprovadas para portfólio)").classes("text-body2 font-semibold mb-2")
                databank_table = ui.table(
                    columns=[
                        {'name': 'strategy_id', 'label': 'ID', 'field': 'strategy_id'},
                        {'name': 'sharpe_ratio', 'label': 'Sharpe', 'field': 'sharpe_ratio'},
                        {'name': 'total_return', 'label': 'Retorno', 'field': 'total_return'},
                        {'name': 'max_drawdown', 'label': 'Drawdown', 'field': 'max_drawdown'},
                        {'name': 'num_trades', 'label': 'Trades', 'field': 'num_trades'},
                        {'name': 'win_rate', 'label': 'Win Rate', 'field': 'win_rate'},
                    ],
                    rows=[],
                    row_key='strategy_id',
                ).classes("w-full")
                mining_databank_table = databank_table

    # Atualiza tabelas iniciais do banco virtual
    try:
        oos_df = state.databank.get_oos_candidates()
        if len(oos_df) > 0:
            mining_oos_table.rows = oos_df.to_dict('records')
            mining_oos_table.update()
        metadata = state.databank.get_metadata()
        if len(metadata) > 0:
            mining_databank_table.rows = metadata.to_dict('records')
            mining_databank_table.update()
    except Exception:
        pass
    
    # ========== LINHA 5: VALIDAÇÃO PÓS-MINERAÇÃO ==========
    with ui.card().classes("w-full mt-4").style(
            "background: linear-gradient(180deg, #1e1e1e 0%, #252530 100%); "
            "border: 1px solid #3d3d5c; border-radius: 8px;"
    ):
        with ui.row().classes("w-full items-center gap-3 mb-2"):
            ui.icon("science", size="lg").classes("text-blue-400")
            ui.label("Validação Pós-Mineração").classes("text-h5 font-bold text-white")
        ui.label(
            "Testes rigorosos nas estratégias do databank: CPCV+DSR, Monte Carlo, Econofísica (Hurst/Entropy), Walk-Forward. "
            "Critério de aprovação: teste básico aprovado + pelo menos 3 testes no total + score ≥ 0.5."
        ).classes("text-sm text-gray-400 mb-3")
        
        with ui.row().classes("w-full gap-6 flex-wrap"):
            pm_run_cpcv = ui.checkbox("CPCV + DSR", value=True).props("dense")
            pm_run_mc = ui.checkbox("Monte Carlo (50 sims)", value=True).props("dense")
            pm_run_eco = ui.checkbox("Econofísica (Hurst/Entropy)", value=True).props("dense")
            pm_run_wf = ui.checkbox("Walk-Forward", value=False).props("dense")
        
        validation_result_area = ui.column().classes("w-full mt-4")
        
        async def run_post_mining_validation():
            """Executa testes de econofísica no mercado atual."""
            if state.data is None or state.prices is None:
                ui.notify("Carregue dados primeiro!", type='warning')
                return
            
            ui.notify("Analisando condições de mercado...", type='info')
            
            with validation_result_area:
                validation_result_area.clear()
                
                try:
                    from CryptoQuant.physics_lab import (
                        calculate_hurst_exponent,
                        classify_market_regime,
                        calculate_shannon_entropy
                    )
                    
                    # Calcula Hurst Exponent
                    hurst = calculate_hurst_exponent(state.prices, method="R/S")
                    regime = classify_market_regime(hurst)
                    
                    # Calcula Entropy (usa nanmean: série tem NaN no início por janela incompleta)
                    entropy = calculate_shannon_entropy(state.prices, window=min(252, len(state.prices)//2))
                    if isinstance(entropy, np.ndarray):
                        valid = np.isfinite(entropy)
                        mean_entropy = float(np.nanmean(entropy)) if np.any(valid) else np.nan
                    else:
                        mean_entropy = float(entropy) if np.isfinite(entropy) else np.nan
                    
                    # Card: Análise do Mercado
                    with ui.card().classes("w-full").style(
                            "background-color: #1a1a24; border: 1px solid #2d2d3d; border-radius: 8px;"
                    ):
                        with ui.row().classes("w-full items-center gap-2 mb-3"):
                            ui.icon("analytics", size="sm").classes("text-blue-400")
                            ui.label("Análise do Mercado Atual").classes("text-lg font-bold text-white")
                        
                        with ui.row().classes("w-full gap-6 flex-wrap"):
                            with ui.column().classes("gap-0"):
                                ui.label("Hurst Exponent").classes("text-xs text-gray-500")
                                color = "text-green-400" if 0.4 <= hurst <= 0.6 else "text-yellow-400"
                                ui.label(f"{hurst:.4f}").classes(f"text-xl font-bold {color}")
                            with ui.column().classes("gap-0"):
                                ui.label("Regime").classes("text-xs text-gray-500")
                                regime_colors = {
                                    "mean_reverting": "text-blue-400",
                                    "random_walk": "text-yellow-400",
                                    "trending": "text-green-400"
                                }
                                ui.label(regime).classes(f"text-xl font-bold {regime_colors.get(regime, 'text-white')}")
                            with ui.column().classes("gap-0"):
                                ui.label("Shannon Entropy").classes("text-xs text-gray-500")
                                entropy_text = f"{mean_entropy:.4f}" if np.isfinite(mean_entropy) else "N/A"
                                ui.label(entropy_text).classes("text-xl font-bold text-white")
                        
                        ui.separator().classes("my-3")
                        with ui.column().classes("gap-1"):
                            if regime == "random_walk":
                                ui.label("Mercado em passeio aleatório. Estratégias de tendência podem não performar bem.").classes("text-yellow-400 text-sm")
                            elif regime == "trending":
                                ui.label("Mercado em tendência. Favorável a momentum e trend-following.").classes("text-green-400 text-sm")
                            else:
                                ui.label("Mercado com reversão à média. Favorável a mean-reversion.").classes("text-blue-400 text-sm")
                            if np.isfinite(mean_entropy):
                                if mean_entropy < 0.3:
                                    ui.label("Baixa entropia: mercado mais previsível.").classes("text-gray-400 text-sm")
                                elif mean_entropy > 0.7:
                                    ui.label("Alta entropia: mercado mais imprevisível.").classes("text-gray-400 text-sm")
                            else:
                                ui.label("Entropia não disponível (poucos dados).").classes("text-gray-500 text-sm")
                    
                    # Estatísticas do databank
                    metadata = state.databank.get_metadata()
                    if len(metadata) > 0:
                        ui.separator().classes("my-4")
                        with ui.card().classes("w-full").style(
                                "background-color: #1a1a24; border: 1px solid #2d2d3d; border-radius: 8px;"
                        ):
                            with ui.row().classes("w-full items-center gap-2 mb-2"):
                                ui.icon("folder", size="sm").classes("text-green-400")
                                ui.label(f"{len(metadata)} estratégias no databank").classes("text-lg font-bold text-white")
                            avg_sharpe = metadata['sharpe_ratio'].mean()
                            avg_return = metadata['total_return'].mean()
                            avg_trades = metadata['num_trades'].mean()
                            with ui.row().classes("w-full gap-6"):
                                with ui.column().classes("gap-0"):
                                    ui.label("Sharpe médio").classes("text-xs text-gray-500")
                                    ui.label(f"{avg_sharpe:.3f}").classes("text-lg font-bold text-white")
                                with ui.column().classes("gap-0"):
                                    ui.label("Retorno médio").classes("text-xs text-gray-500")
                                    ui.label(f"{avg_return*100:.2f}%").classes("text-lg font-bold text-white")
                                with ui.column().classes("gap-0"):
                                    ui.label("Trades médio").classes("text-xs text-gray-500")
                                    ui.label(f"{avg_trades:.0f}").classes("text-lg font-bold text-white")
                    
                    # Validação nas estratégias do databank (CPCV, MC, Econofísica, WF)
                    strategy_ids = state.databank.list_strategies()
                    run_cpcv = pm_run_cpcv.value
                    run_mc = pm_run_mc.value
                    run_eco = pm_run_eco.value
                    run_wf = pm_run_wf.value
                    if len(strategy_ids) > 0 and (run_cpcv or run_mc or run_eco or run_wf):
                        ui.notify(f"Validando {len(strategy_ids)} estratégias...", type='info')
                        try:
                            validation_results = await run.executor(
                                None,
                                _validate_databank_strategies_sync,
                                state.databank,
                                state.data,
                                state.prices,
                                state.timestamps,
                                run_cpcv,
                                run_mc,
                                run_eco,
                                run_wf,
                            )
                            if validation_results:
                                ui.separator().classes("my-4")
                                n_approved = sum(1 for r in validation_results if r['overall_passed'])
                                with ui.card().classes("w-full").style(
                                        "background-color: #1a1a24; border: 1px solid #2d2d3d; border-radius: 8px;"
                                ):
                                    with ui.row().classes("w-full items-center justify-between mb-3"):
                                        with ui.row().classes("items-center gap-2"):
                                            ui.icon("check_circle", size="sm").classes(
                                                "text-green-400" if n_approved > 0 else "text-gray-500"
                                            )
                                            ui.label("Resultados da Validação").classes("text-lg font-bold text-white")
                                        ui.badge(
                                            f"{n_approved} de {len(validation_results)} aprovadas",
                                            color="positive" if n_approved > 0 else "grey"
                                        ).classes("text-sm")
                                    rows = [
                                        {
                                            'strategy_id': r['strategy_id'],
                                            'Sharpe': f"{r['sharpe']:.3f}",
                                            'Score': f"{r['overall_score']:.2f}",
                                            'Testes': f"{r['num_passed']}/6",
                                            'CPCV': '✅' if r['passed_cpcv'] else '—',
                                            'MC': '✅' if r['passed_mc'] else '—',
                                            'Eco': '✅' if r['passed_eco'] else '—',
                                            'WF': '✅' if r['passed_wf'] else '—',
                                            'Aprovada': '✅ Aprovada' if r['overall_passed'] else '❌ Reprovada',
                                        }
                                        for r in validation_results
                                    ]
                                    cols = [
                                        {'name': 'strategy_id', 'label': 'ID', 'field': 'strategy_id'},
                                        {'name': 'Sharpe', 'label': 'Sharpe', 'field': 'Sharpe'},
                                        {'name': 'Score', 'label': 'Score', 'field': 'Score'},
                                        {'name': 'Testes', 'label': 'Testes', 'field': 'Testes'},
                                        {'name': 'CPCV', 'label': 'CPCV', 'field': 'CPCV'},
                                        {'name': 'MC', 'label': 'MC', 'field': 'MC'},
                                        {'name': 'Eco', 'label': 'Eco', 'field': 'Eco'},
                                        {'name': 'WF', 'label': 'WF', 'field': 'WF'},
                                        {'name': 'Aprovada', 'label': 'Aprovada', 'field': 'Aprovada'},
                                    ]
                                    table = ui.table(columns=cols, rows=rows, row_key='strategy_id').classes("w-full")
                                    # Estilo: linhas aprovadas em destaque (via slot ou row class se NiceGUI suportar)
                                    table.props("flat bordered dense")
                        except Exception as ve:
                            ui.label(f"Erro ao validar estratégias: {ve}").classes("text-red-400")
                    
                    ui.notify("Análise concluída!", type='positive')
                    
                except Exception as e:
                    ui.label(f"Erro na análise: {e}").classes("text-red-400")
                    logging.error(f"Erro na validação: {e}", exc_info=True)
        
        ui.button("🔬 VALIDAR ESTRATÉGIAS", on_click=run_post_mining_validation).props("color=secondary size=lg").classes("w-full mt-2")

# ============================================================================
# UI - PORTFÓLIO (MELHORADA)
# ============================================================================

def create_portfolio_tab():
    """Cria aba de portfólio com interface melhorada."""
    ui.label("📈 Análise e Otimização de Portfólio").classes("text-h4 font-bold mb-4")
    
    metadata = state.databank.get_metadata()
    
    if len(metadata) == 0:
        with ui.card().classes("w-full").style("background-color: #2d1b1b; border: 2px solid #ff6b6b;"):
            with ui.row().classes("items-center gap-3"):
                ui.icon('error', size='lg', color='red')
                ui.label("⚠️ Nenhuma estratégia no databank. Execute mineração primeiro!").classes("text-body1 font-semibold")
        return
    
    # Card: Filtros
    with ui.card().classes("w-full mb-4").style("background-color: #1e1e1e; border: 1px solid #333;"):
        ui.label("🔍 Filtros de Seleção").classes("text-h5 font-bold mb-3")
        with ui.row().classes("w-full gap-4"):
            with ui.column().classes("flex-1"):
                ui.label("Sharpe Mínimo:").classes("text-sm font-semibold")
                portfolio_min_sharpe = ui.number(value=0.5, min=0.0, step=0.1)
            with ui.column().classes("flex-1"):
                ui.label("Trades Mínimo:").classes("text-sm font-semibold")
                portfolio_min_trades = ui.number(value=10, min=1, step=1)
            with ui.column().classes("flex-1"):
                ui.label("Drawdown Máx (%):").classes("text-sm font-semibold")
                portfolio_max_dd = ui.number(value=50, min=0, step=5)
        
        ui.button("🔍 Aplicar Filtros", on_click=lambda: update_filtered_table()).props("color=primary").classes("mt-3")
    
    # Tabela de estratégias filtradas
    filtered_table = ui.table(
        columns=[
            {'name': 'strategy_id', 'label': 'ID', 'field': 'strategy_id'},
            {'name': 'sharpe_ratio', 'label': 'Sharpe', 'field': 'sharpe_ratio'},
            {'name': 'total_return', 'label': 'Retorno', 'field': 'total_return'},
            {'name': 'max_drawdown', 'label': 'Drawdown', 'field': 'max_drawdown'},
        ],
        rows=[],
        row_key='strategy_id',
        selection='multiple',
    ).classes("w-full")
    
    def update_filtered_table():
        filtered = metadata[
            (metadata['sharpe_ratio'] >= portfolio_min_sharpe.value) &
            (metadata['num_trades'] >= portfolio_min_trades.value) &
            (metadata['max_drawdown'] >= -portfolio_max_dd.value / 100.0)
        ]
        filtered_table.rows = filtered.to_dict('records')
        filtered_table.update()
        ui.notify(f"✅ {len(filtered)} estratégias atendem aos critérios", type='positive')
    
    # Otimização
    def optimize_portfolio():
        selected = filtered_table.selected
        if not selected:
            ui.notify("⚠️ Selecione estratégias primeiro!", type='warning')
            return
        
        selected_ids = [row['strategy_id'] for row in selected]
        
        ui.notify("⏳ Otimizando portfólio...", type='info')
        
        try:
            strategy_returns = []
            strategy_names = []
            
            for strat_id in selected_ids:
                strategy_func = state.databank.load_strategy(strat_id)
                if strategy_func is None:
                    continue
                
                data = state.config.data
                entries = strategy_func(data)
                if len(entries) != len(state.config.prices):
                    entries = np.resize(entries, len(state.config.prices))
                entries = entries.astype(bool)
                
                exits = np.roll(entries, 1) & ~entries
                exits[0] = False
                
                backtester = VectorBTBacktester(state.config.prices, fees=0.001)
                portfolio = backtester.run_backtest(entries, exits)
                
                returns = portfolio.returns()
                strategy_returns.append(returns)
                strategy_names.append(strat_id)
            
            if len(strategy_returns) > 0:
                result = optimize_strategies_portfolio(
                    strategy_returns=strategy_returns,
                    strategy_names=strategy_names,
                    use_rmt=True,
                    min_weight=0.0,
                    max_weight=1.0
                )
                
                # Mostra resultados em card
                with ui.card().classes("w-full mt-4").style("background-color: #1e1e1e; border: 1px solid #333;"):
                    ui.label("📊 Alocação Otimizada").classes("text-h5 font-bold mb-3")
                    alloc_data = [
                        {
                            'Estratégia': name,
                            'Peso (%)': f"{alloc['weight'] * 100:.2f}",
                            'Contribuição Risco (%)': f"{alloc['risk_contribution_pct']:.2f}"
                        }
                        for name, alloc in result['strategy_allocations'].items()
                    ]
                    
                    alloc_table = ui.table(
                        columns=[
                            {'name': 'Estratégia', 'label': 'Estratégia', 'field': 'Estratégia'},
                            {'name': 'Peso (%)', 'label': 'Peso (%)', 'field': 'Peso (%)'},
                            {'name': 'Contribuição Risco (%)', 'label': 'Contribuição Risco (%)', 'field': 'Contribuição Risco (%)'}
                        ],
                        rows=alloc_data
                    ).classes("w-full")
                    
                    # Métricas
                    ui.label("📈 Métricas do Portfólio").classes("text-h5 font-bold mt-4 mb-3")
                    with ui.grid(columns=4).classes("w-full gap-3"):
                        with ui.card().style("background-color: #252525;"):
                            ui.label("Retorno").classes("text-sm")
                            ui.label(f"{result['stats']['portfolio_return']*252*100:.2f}%").classes("text-h6 font-bold text-green-400")
                        with ui.card().style("background-color: #252525;"):
                            ui.label("Volatilidade").classes("text-sm")
                            ui.label(f"{result['stats']['portfolio_std']*np.sqrt(252)*100:.2f}%").classes("text-h6 font-bold")
                        with ui.card().style("background-color: #252525;"):
                            ui.label("Sharpe").classes("text-sm")
                            ui.label(f"{result['stats']['sharpe_ratio']*np.sqrt(252):.2f}").classes("text-h6 font-bold text-blue-400")
                        with ui.card().style("background-color: #252525;"):
                            ui.label("Estratégias").classes("text-sm")
                            ui.label(f"{result['stats']['n_strategies']}").classes("text-h6 font-bold")
                
                ui.notify("✅ Portfólio otimizado com sucesso!", type='positive')
            else:
                ui.notify("❌ Erro ao carregar estratégias", type='negative')
        
        except Exception as e:
            ui.notify(f"❌ Erro ao otimizar portfólio: {e}", type='negative')
            logging.error(f"Erro ao otimizar portfolio: {e}", exc_info=True)
    
    with ui.row().classes("w-full justify-center mt-4"):
        ui.button("🔧 Otimizar Portfólio", on_click=optimize_portfolio).props("color=primary size=lg").classes("px-8 py-3")
    
    # Atualiza tabela inicial
    update_filtered_table()

# ============================================================================
# UI - ANÁLISE DE ESTRATÉGIA (NOVA)
# ============================================================================

def create_strategy_analysis_tab():
    """Cria aba de análise detalhada de estratégia individual."""
    ui.label("🔬 Análise de Estratégia Individual").classes("text-h4 font-bold mb-4")
    
    metadata = state.databank.get_metadata()
    
    if len(metadata) == 0:
        with ui.card().classes("w-full").style("background-color: #2d1b1b; border: 2px solid #ff6b6b;"):
            with ui.row().classes("items-center gap-3"):
                ui.icon('error', size='lg', color='red')
                ui.label("⚠️ Nenhuma estratégia no databank. Execute mineração primeiro!").classes("text-body1 font-semibold")
        return
    
    # Seletor de estratégia
    strategies_list = metadata['strategy_id'].tolist()
    
    with ui.card().classes("w-full mb-4").style("background-color: #1e1e1e; border: 1px solid #333;"):
        ui.label("📋 Selecione uma Estratégia").classes("text-h5 font-bold mb-3")
        strategy_select = ui.select(
            options=strategies_list,
            value=strategies_list[0] if strategies_list else None,
            label="Estratégia"
        ).classes("w-full")
    
    # Container para análise (será atualizado dinamicamente)
    analysis_container = ui.column().classes("w-full")
    
    def analyze_strategy():
        """Analisa a estratégia selecionada."""
        analysis_container.clear()
        
        if not strategy_select.value:
            return
        
        strat_id = strategy_select.value
        strategy_func = state.databank.load_strategy(strat_id)
        
        if strategy_func is None:
            with analysis_container:
                ui.label("❌ Erro ao carregar estratégia").classes("text-red-500")
            return
        
        # Verifica se dados estão carregados
        if state.data is None or state.prices is None:
            with analysis_container:
                ui.label("⚠️ Carregue dados primeiro na aba Configuração").classes("text-orange-500")
            return
        
        try:
            # Gera sinais
            entries = strategy_func(state.data)
            if len(entries) != len(state.prices):
                entries = np.resize(entries, len(state.prices))
            entries = entries.astype(bool)
            
            exits = np.roll(entries, 1) & ~entries
            exits[0] = False
            
            # Backtest
            backtester = VectorBTBacktester(state.prices, fees=0.001)
            portfolio = backtester.run_backtest(entries, exits)
            metrics = backtester.get_metrics()
            
            # Obtém equity curve
            try:
                if hasattr(portfolio, 'value'):
                    equity = portfolio.value()
                    if hasattr(equity, 'values'):
                        equity = equity.values
                else:
                    equity = np.cumprod(1 + portfolio.returns()) * state.prices[0]
            except:
                equity = state.prices
            
            with analysis_container:
                # Métricas em cards
                ui.label("📊 Métricas de Performance").classes("text-h5 font-bold mb-3")
                with ui.grid(columns=6).classes("w-full gap-3 mb-4"):
                    with ui.card().style("background-color: #252525;"):
                        ui.label("Sharpe Ratio").classes("text-sm text-gray-400")
                        sharpe = float(metrics.get('sharpe_ratio', 0))
                        color = "text-green-400" if sharpe > 1 else "text-yellow-400" if sharpe > 0 else "text-red-400"
                        ui.label(f"{sharpe:.2f}").classes(f"text-h5 font-bold {color}")
                    
                    with ui.card().style("background-color: #252525;"):
                        ui.label("Retorno Total").classes("text-sm text-gray-400")
                        ret = float(metrics.get('total_return', 0)) * 100
                        color = "text-green-400" if ret > 0 else "text-red-400"
                        ui.label(f"{ret:.2f}%").classes(f"text-h5 font-bold {color}")
                    
                    with ui.card().style("background-color: #252525;"):
                        ui.label("Max Drawdown").classes("text-sm text-gray-400")
                        dd = abs(float(metrics.get('max_drawdown', 0))) * 100
                        color = "text-green-400" if dd < 20 else "text-yellow-400" if dd < 40 else "text-red-400"
                        ui.label(f"{dd:.2f}%").classes(f"text-h5 font-bold {color}")
                    
                    with ui.card().style("background-color: #252525;"):
                        ui.label("Win Rate").classes("text-sm text-gray-400")
                        wr = float(metrics.get('win_rate', 0)) * 100
                        color = "text-green-400" if wr > 50 else "text-yellow-400" if wr > 40 else "text-red-400"
                        ui.label(f"{wr:.1f}%").classes(f"text-h5 font-bold {color}")
                    
                    with ui.card().style("background-color: #252525;"):
                        ui.label("Profit Factor").classes("text-sm text-gray-400")
                        pf = float(metrics.get('profit_factor', 0))
                        color = "text-green-400" if pf > 1.5 else "text-yellow-400" if pf > 1 else "text-red-400"
                        ui.label(f"{pf:.2f}").classes(f"text-h5 font-bold {color}")
                    
                    with ui.card().style("background-color: #252525;"):
                        ui.label("Trades").classes("text-sm text-gray-400")
                        trades = int(metrics.get('num_trades', 0))
                        ui.label(f"{trades}").classes("text-h5 font-bold")
                
                # Gráfico de Equity Curve
                ui.label("📈 Equity Curve").classes("text-h5 font-bold mb-3")
                with ui.card().classes("w-full").style("background-color: #1e1e1e; border: 1px solid #333;"):
                    fig_equity = go.Figure()
                    
                    # Preço normalizado
                    normalized_price = state.prices / state.prices[0] * 100
                    fig_equity.add_trace(go.Scatter(
                        y=normalized_price,
                        mode='lines',
                        name='Buy & Hold',
                        line=dict(color='gray', width=1),
                        opacity=0.5
                    ))
                    
                    # Equity
                    normalized_equity = np.array(equity).flatten()
                    if len(normalized_equity) > 0:
                        normalized_equity = normalized_equity / normalized_equity[0] * 100
                        fig_equity.add_trace(go.Scatter(
                            y=normalized_equity,
                            mode='lines',
                            name='Estratégia',
                            line=dict(color='#4A90E2', width=2)
                        ))
                    
                    # Entradas e saídas
                    entry_indices = np.where(entries)[0]
                    if len(entry_indices) > 0 and len(entry_indices) < 200:  # Limita para não poluir
                        fig_equity.add_trace(go.Scatter(
                            x=entry_indices,
                            y=normalized_price[entry_indices],
                            mode='markers',
                            name='Compra',
                            marker=dict(symbol='triangle-up', size=8, color='#50C878')
                        ))
                    
                    exit_indices = np.where(exits)[0]
                    if len(exit_indices) > 0 and len(exit_indices) < 200:
                        fig_equity.add_trace(go.Scatter(
                            x=exit_indices,
                            y=normalized_price[exit_indices],
                            mode='markers',
                            name='Venda',
                            marker=dict(symbol='triangle-down', size=8, color='#FF6B6B')
                        ))
                    
                    fig_equity.update_layout(
                        title=f"Estratégia: {strat_id}",
                        xaxis_title="Período",
                        yaxis_title="Valor Normalizado",
                        height=400,
                        plot_bgcolor='#1e1e1e',
                        paper_bgcolor='#1e1e1e',
                        font=dict(color='white'),
                        hovermode='x unified'
                    )
                    ui.plotly(fig_equity).classes("w-full")
                
                # Distribuição de Retornos
                with ui.row().classes("w-full gap-4 mt-4"):
                    with ui.card().classes("flex-1").style("background-color: #1e1e1e; border: 1px solid #333;"):
                        ui.label("📊 Distribuição de Retornos").classes("text-h6 font-bold mb-2")
                        
                        returns = portfolio.returns()
                        if hasattr(returns, 'values'):
                            returns = returns.values
                        returns = np.array(returns).flatten()
                        returns = returns[~np.isnan(returns)]
                        
                        if len(returns) > 0:
                            fig_hist = go.Figure()
                            fig_hist.add_trace(go.Histogram(
                                x=returns * 100,
                                nbinsx=50,
                                name='Retornos',
                                marker_color='#4A90E2'
                            ))
                            fig_hist.update_layout(
                                xaxis_title="Retorno (%)",
                                yaxis_title="Frequência",
                                height=250,
                                plot_bgcolor='#1e1e1e',
                                paper_bgcolor='#1e1e1e',
                                font=dict(color='white')
                            )
                            ui.plotly(fig_hist).classes("w-full")
                    
                    with ui.card().classes("flex-1").style("background-color: #1e1e1e; border: 1px solid #333;"):
                        ui.label("📅 Estatísticas Adicionais").classes("text-h6 font-bold mb-2")
                        
                        # Calcula estatísticas adicionais
                        if len(returns) > 0:
                            avg_return = np.mean(returns) * 100
                            std_return = np.std(returns) * 100
                            skew = float(pd.Series(returns).skew()) if len(returns) > 2 else 0
                            
                            with ui.column().classes("gap-2"):
                                ui.label(f"Retorno Médio: {avg_return:.4f}%").classes("text-sm")
                                ui.label(f"Volatilidade: {std_return:.4f}%").classes("text-sm")
                                ui.label(f"Skewness: {skew:.4f}").classes("text-sm")
                                ui.label(f"Total de Barras: {len(state.prices)}").classes("text-sm")
                                ui.label(f"Trades/Barra: {trades/len(state.prices)*100:.2f}%").classes("text-sm")
        
        except Exception as e:
            with analysis_container:
                ui.label(f"❌ Erro na análise: {e}").classes("text-red-500")
                logging.error(f"Erro na análise de estratégia: {e}", exc_info=True)
    
    # Botão de análise
    ui.button("🔍 Analisar Estratégia", on_click=analyze_strategy).props("color=primary size=lg").classes("mt-4")


# ============================================================================
# UI - WALK-FORWARD MATRIX (NOVA)
# ============================================================================

def create_walkforward_tab():
    """Cria aba de Walk-Forward Matrix."""
    ui.label("🔄 Walk-Forward Matrix").classes("text-h4 font-bold mb-4")
    
    metadata = state.databank.get_metadata()
    
    if len(metadata) == 0:
        with ui.card().classes("w-full").style("background-color: #2d1b1b; border: 2px solid #ff6b6b;"):
            with ui.row().classes("items-center gap-3"):
                ui.icon('error', size='lg', color='red')
                ui.label("⚠️ Nenhuma estratégia no databank. Execute mineração primeiro!").classes("text-body1 font-semibold")
        return
    
    strategies_list = metadata['strategy_id'].tolist()
    
    # Configuração
    with ui.card().classes("w-full mb-4").style("background-color: #1e1e1e; border: 1px solid #333;"):
        ui.label("⚙️ Configuração Walk-Forward").classes("text-h5 font-bold mb-3")
        
        with ui.row().classes("w-full gap-4"):
            with ui.column().classes("flex-1"):
                ui.label("Estratégia:").classes("text-sm font-semibold")
                wf_strategy_select = ui.select(
                    options=strategies_list,
                    value=strategies_list[0] if strategies_list else None
                ).classes("w-full")
            
            with ui.column().classes("flex-1"):
                ui.label("Número de Períodos:").classes("text-sm font-semibold")
                wf_n_periods = ui.number(value=10, min=3, max=20, step=1)
            
            with ui.column().classes("flex-1"):
                ui.label("Ratio In-Sample (%):").classes("text-sm font-semibold")
                wf_is_ratio = ui.number(value=70, min=50, max=90, step=5)
            
            with ui.column().classes("flex-1"):
                ui.label("Modo:").classes("text-sm font-semibold")
                wf_anchored = ui.checkbox("Anchored", value=False)
    
    # Container para resultados
    wf_results_container = ui.column().classes("w-full")
    
    def run_walkforward():
        """Executa Walk-Forward Matrix."""
        wf_results_container.clear()
        
        if not wf_strategy_select.value:
            ui.notify("Selecione uma estratégia!", type='warning')
            return
        
        if state.data is None or state.prices is None:
            ui.notify("Carregue dados primeiro na aba Configuração!", type='warning')
            return
        
        strategy_func = state.databank.load_strategy(wf_strategy_select.value)
        if strategy_func is None:
            ui.notify("Erro ao carregar estratégia!", type='error')
            return
        
        ui.notify("⏳ Executando Walk-Forward Matrix...", type='info')
        
        try:
            from CryptoQuant.validation import run_walk_forward_matrix
            
            result = run_walk_forward_matrix(
                strategy_func=strategy_func,
                data=state.data,
                prices=state.prices,
                n_periods=int(wf_n_periods.value or 10),
                is_ratio=float(wf_is_ratio.value or 70) / 100,
                anchored=bool(wf_anchored.value),
                fees=0.001
            )
            
            with wf_results_container:
                # Métricas principais
                ui.label("📊 Resultados Walk-Forward").classes("text-h5 font-bold mb-3")
                
                with ui.grid(columns=5).classes("w-full gap-3 mb-4"):
                    with ui.card().style("background-color: #252525;"):
                        ui.label("Sharpe OOS Médio").classes("text-sm text-gray-400")
                        color = "text-green-400" if result.avg_oos_sharpe > 0.5 else "text-yellow-400" if result.avg_oos_sharpe > 0 else "text-red-400"
                        ui.label(f"{result.avg_oos_sharpe:.2f}").classes(f"text-h5 font-bold {color}")
                    
                    with ui.card().style("background-color: #252525;"):
                        ui.label("Consistência").classes("text-sm text-gray-400")
                        color = "text-green-400" if result.consistency > 0.7 else "text-yellow-400" if result.consistency > 0.5 else "text-red-400"
                        ui.label(f"{result.consistency:.1%}").classes(f"text-h5 font-bold {color}")
                    
                    with ui.card().style("background-color: #252525;"):
                        ui.label("Robustez Score").classes("text-sm text-gray-400")
                        color = "text-green-400" if result.robustness_score > 60 else "text-yellow-400" if result.robustness_score > 40 else "text-red-400"
                        ui.label(f"{result.robustness_score:.0f}").classes(f"text-h5 font-bold {color}")
                    
                    with ui.card().style("background-color: #252525;"):
                        ui.label("Degradação").classes("text-sm text-gray-400")
                        color = "text-green-400" if result.avg_degradation > 0.7 else "text-yellow-400" if result.avg_degradation > 0.5 else "text-red-400"
                        ui.label(f"{result.avg_degradation:.1%}").classes(f"text-h5 font-bold {color}")
                    
                    with ui.card().style("background-color: #252525;"):
                        ui.label("Overfitting Score").classes("text-sm text-gray-400")
                        color = "text-green-400" if result.overfit_score < 30 else "text-yellow-400" if result.overfit_score < 50 else "text-red-400"
                        ui.label(f"{result.overfit_score:.0f}").classes(f"text-h5 font-bold {color}")
                
                # Status de Overfitting
                if result.is_overfit:
                    with ui.card().classes("w-full mb-4").style("background-color: #3d1b1b; border: 2px solid #ff6b6b;"):
                        ui.label("⚠️ ALERTA: Possível Overfitting Detectado").classes("text-h6 font-bold text-red-400")
                        for reason in result.overfit_reasons:
                            ui.label(f"• {reason}").classes("text-sm text-red-300")
                else:
                    with ui.card().classes("w-full mb-4").style("background-color: #1b3d1b; border: 2px solid #50C878;"):
                        ui.label("✅ Estratégia Parece Robusta").classes("text-h6 font-bold text-green-400")
                        for reason in result.overfit_reasons:
                            ui.label(f"• {reason}").classes("text-sm text-green-300")
                
                # Gráfico de Walk-Forward Matrix
                with ui.row().classes("w-full gap-4"):
                    # Gráfico de Sharpe por período
                    with ui.card().classes("flex-1").style("background-color: #1e1e1e; border: 1px solid #333;"):
                        ui.label("📈 Sharpe por Período").classes("text-h6 font-bold mb-2")
                        
                        if len(result.periods) > 0:
                            fig_sharpe = go.Figure()
                            
                            periods_x = [p.period_id for p in result.periods]
                            is_sharpes = [p.is_sharpe for p in result.periods]
                            oos_sharpes = [p.oos_sharpe for p in result.periods]
                            
                            fig_sharpe.add_trace(go.Bar(
                                x=periods_x,
                                y=is_sharpes,
                                name='In-Sample',
                                marker_color='#4A90E2'
                            ))
                            
                            fig_sharpe.add_trace(go.Bar(
                                x=periods_x,
                                y=oos_sharpes,
                                name='Out-of-Sample',
                                marker_color='#50C878'
                            ))
                            
                            fig_sharpe.add_hline(y=0, line_dash="dash", line_color="white", opacity=0.5)
                            
                            fig_sharpe.update_layout(
                                barmode='group',
                                xaxis_title="Período",
                                yaxis_title="Sharpe Ratio",
                                height=300,
                                plot_bgcolor='#1e1e1e',
                                paper_bgcolor='#1e1e1e',
                                font=dict(color='white')
                            )
                            ui.plotly(fig_sharpe).classes("w-full")
                    
                    # Gráfico de Degradação
                    with ui.card().classes("flex-1").style("background-color: #1e1e1e; border: 1px solid #333;"):
                        ui.label("📉 Degradação IS→OOS").classes("text-h6 font-bold mb-2")
                        
                        if len(result.periods) > 0:
                            fig_deg = go.Figure()
                            
                            degradations = [p.degradation for p in result.periods if p.degradation != float('inf')]
                            
                            if degradations:
                                fig_deg.add_trace(go.Scatter(
                                    x=list(range(1, len(degradations) + 1)),
                                    y=degradations,
                                    mode='lines+markers',
                                    name='Degradação',
                                    line=dict(color='#FFA500', width=2),
                                    marker=dict(size=8)
                                ))
                                
                                fig_deg.add_hline(y=1.0, line_dash="dash", line_color="green", opacity=0.7, 
                                                 annotation_text="Ideal (1.0)")
                                fig_deg.add_hline(y=0.5, line_dash="dash", line_color="red", opacity=0.7,
                                                 annotation_text="Crítico (0.5)")
                                
                                fig_deg.update_layout(
                                    xaxis_title="Período",
                                    yaxis_title="OOS/IS Ratio",
                                    height=300,
                                    plot_bgcolor='#1e1e1e',
                                    paper_bgcolor='#1e1e1e',
                                    font=dict(color='white')
                                )
                                ui.plotly(fig_deg).classes("w-full")
                
                # Tabela de períodos
                ui.label("📋 Detalhes por Período").classes("text-h5 font-bold mt-4 mb-3")
                
                periods_data = [
                    {
                        'Período': p.period_id,
                        'IS Sharpe': f"{p.is_sharpe:.2f}",
                        'OOS Sharpe': f"{p.oos_sharpe:.2f}",
                        'IS Return': f"{p.is_return*100:.2f}%",
                        'OOS Return': f"{p.oos_return*100:.2f}%",
                        'IS Trades': p.is_trades,
                        'OOS Trades': p.oos_trades,
                        'Degradação': f"{p.degradation:.1%}" if p.degradation != float('inf') else "N/A"
                    }
                    for p in result.periods
                ]
                
                ui.table(
                    columns=[
                        {'name': 'Período', 'label': '#', 'field': 'Período'},
                        {'name': 'IS Sharpe', 'label': 'IS Sharpe', 'field': 'IS Sharpe'},
                        {'name': 'OOS Sharpe', 'label': 'OOS Sharpe', 'field': 'OOS Sharpe'},
                        {'name': 'IS Return', 'label': 'IS Return', 'field': 'IS Return'},
                        {'name': 'OOS Return', 'label': 'OOS Return', 'field': 'OOS Return'},
                        {'name': 'IS Trades', 'label': 'IS Trades', 'field': 'IS Trades'},
                        {'name': 'OOS Trades', 'label': 'OOS Trades', 'field': 'OOS Trades'},
                        {'name': 'Degradação', 'label': 'Degradação', 'field': 'Degradação'},
                    ],
                    rows=periods_data
                ).classes("w-full")
            
            ui.notify("✅ Walk-Forward Matrix concluído!", type='positive')
            
        except Exception as e:
            ui.notify(f"❌ Erro: {e}", type='negative')
            logging.error(f"Erro no Walk-Forward: {e}", exc_info=True)
    
    # Botão de execução
    ui.button("▶️ Executar Walk-Forward", on_click=run_walkforward).props("color=primary size=lg").classes("mt-4")


# ============================================================================
# UI PRINCIPAL
# ============================================================================

@ui.page('/')
def main_page():
    """Página principal."""
    ui.dark_mode().enable()
    
    # CSS Customizado para visual profissional
    ui.add_head_html('''
    <style>
        :root {
            --primary: #6366f1;
            --primary-dark: #4f46e5;
            --success: #10b981;
            --warning: #f59e0b;
            --danger: #ef4444;
            --bg-dark: #0f0f0f;
            --bg-card: #1a1a1a;
            --bg-card-hover: #252525;
            --border: #2a2a2a;
            --text-primary: #ffffff;
            --text-secondary: #a1a1aa;
        }
        
        body {
            background: linear-gradient(135deg, #0f0f0f 0%, #1a1a2e 100%);
            font-family: 'Inter', -apple-system, sans-serif;
        }
        
        .glass-card {
            background: rgba(26, 26, 26, 0.8);
            backdrop-filter: blur(10px);
            border: 1px solid rgba(255, 255, 255, 0.1);
            border-radius: 12px;
            transition: all 0.3s ease;
        }
        
        .glass-card:hover {
            border-color: rgba(99, 102, 241, 0.3);
            box-shadow: 0 8px 32px rgba(99, 102, 241, 0.1);
        }
        
        .stat-card {
            background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
            border: 1px solid rgba(99, 102, 241, 0.2);
            border-radius: 12px;
            padding: 16px;
        }
        
        .stat-value {
            font-size: 2rem;
            font-weight: 700;
            background: linear-gradient(135deg, #6366f1 0%, #8b5cf6 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }
        
        .mining-active {
            animation: pulse 2s infinite;
        }
        
        @keyframes pulse {
            0%, 100% { opacity: 1; }
            50% { opacity: 0.7; }
        }
        
        .progress-bar {
            height: 8px;
            border-radius: 4px;
            background: #2a2a2a;
            overflow: hidden;
        }
        
        .progress-bar-fill {
            height: 100%;
            background: linear-gradient(90deg, #6366f1 0%, #8b5cf6 100%);
            transition: width 0.5s ease;
        }
        
        .btn-primary {
            background: linear-gradient(135deg, #6366f1 0%, #4f46e5 100%);
            border: none;
            border-radius: 8px;
            padding: 12px 24px;
            font-weight: 600;
            transition: all 0.3s ease;
        }
        
        .btn-primary:hover {
            transform: translateY(-2px);
            box-shadow: 0 4px 20px rgba(99, 102, 241, 0.4);
        }
        
        .header-gradient {
            background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
            border-bottom: 1px solid rgba(99, 102, 241, 0.2);
        }
    </style>
    ''')
    
    # Header principal
    with ui.row().classes("w-full items-center justify-between mb-6 p-4 header-gradient"):
        with ui.row().classes("items-center gap-3"):
            ui.icon("insights", size="lg").classes("text-indigo-400")
            ui.label("Quant Factory Pro").classes("text-h4 font-bold")
            ui.badge("v3.0", color='indigo').props("outline")
        
        with ui.row().classes("gap-4 items-center"):
            databank_stats = state.databank.get_databank_stats()
            
            # Stats no header
            with ui.row().classes("gap-6"):
                with ui.column().classes("items-center"):
                    ui.label(str(databank_stats['total_strategies'])).classes("text-xl font-bold text-indigo-400")
                    ui.label("Estratégias").classes("text-xs text-gray-500")
                
            config_badge = ui.badge("Sem Config", color='orange')
            # Atualiza badge dinamicamente
            if state.config is not None:
                config_badge.text = "Config OK"
                config_badge.props("color=green")
    
    # Tabs - Adicionadas novas abas
    with ui.tabs().classes("w-full mb-4") as tabs:
        ui.tab('⚙️ Configuração')
        ui.tab('⛏️ Mineração')
        ui.tab('🔬 Análise')
        ui.tab('🔄 Walk-Forward')
        ui.tab('📈 Portfólio')
    
    with ui.tab_panels(tabs, value='⚙️ Configuração').classes("w-full"):
        with ui.tab_panel('⚙️ Configuração'):
            create_config_tab()
        
        with ui.tab_panel('⛏️ Mineração'):
            create_mining_tab()
        
        with ui.tab_panel('🔬 Análise'):
            create_strategy_analysis_tab()
        
        with ui.tab_panel('🔄 Walk-Forward'):
            create_walkforward_tab()
        
        with ui.tab_panel('📈 Portfólio'):
            create_portfolio_tab()

    # Timer a cada 2s para não disputar lock com miner e manter conexão WebSocket
    global mining_timer
    mining_timer = ui.timer(2.0, update_mining_ui)


# Timer cleanup é gerenciado automaticamente pelo NiceGUI quando a página é destruída


# ============================================================================
# INICIALIZAÇÃO
# ============================================================================

if __name__ in {"__main__", "__mp_main__"}:
    # reconnect_timeout alto evita "Connection lost" durante mineração longa
    ui.run(
        title="Quant Factory Pro",
        dark=True,
        port=8080,
        show=True,
        storage_secret="quant_factory_pro_secret_key_2024_secure_random_string_12345",
        reconnect_timeout=120.0,  # 120s antes de considerar cliente desconectado
    )
