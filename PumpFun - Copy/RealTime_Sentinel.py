"""
================================================================================
🎯 GRADUATION SNIPER V2 - Pipeline Multi-Estágio
================================================================================
Arquitetura de Pipeline de 3 Estágios para High-Throughput:
- Stage 1: Ingestão & Filtro Rápido (Volume Check)
- Stage 2: Análise de Mercado (DexScreener/Price)
- Stage 3: Investigação Profunda do Dev (Sherlock Holmes)
================================================================================
"""

import asyncio
import websockets
import json
import aiohttp
import pandas as pd
import os
import time
from datetime import datetime, timedelta
from collections import defaultdict, deque
from typing import Dict, Optional, Tuple, List
import logging

# ==========================================
# ⚙️ CONFIGURAÇÕES
# ==========================================
HELIUS_API_KEY = os.getenv("HELIUS_API_KEY", "f5d349c3-9ee9-47c1-88ae-abb37ac3e730")
WSS_URL = f"wss://mainnet.helius-rpc.com/?api-key={HELIUS_API_KEY}"
RPC_URL = f"https://mainnet.helius-rpc.com/?api-key={HELIUS_API_KEY}"

# Telegram será gerenciado pelo módulo Telegram_Notifier

# Arquivos (caminhos absolutos para compatibilidade)
BASE_DIR = os.path.dirname(os.path.dirname(__file__))
BLACKLIST_FILE = os.path.join(BASE_DIR, "blacklist_devs.csv")
WHITELIST_FILE = os.path.join(BASE_DIR, "whitelist_devs.csv")
DATASET_FILE = os.path.join(BASE_DIR, "training_dataset.csv")
WATCHLIST_FILE = os.path.join(BASE_DIR, "live_watchlist.csv")

PUMP_PROGRAM = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"

# Parâmetros de Filtragem
MIN_BUY_AMOUNT_SOL = 0.1  # Mínimo para considerar uma compra relevante
MIN_VOLUME_5MIN_SOL = 1.0  # Mínimo de volume em 5min para entrar na análise
GRADUATION_ZONE_MIN = 40000  # $40k USD
GRADUATION_ZONE_MAX = 60000  # $60k USD

# Serial Rugger Detection
MAX_TOKENS_24H = 10  # Se criou mais que isso em 24h, suspeito
SERIAL_RUGGER_THRESHOLD = 5  # Se criou 5+ tokens e todos morreram, é rugger

# Cache e TTL
MARKET_CAP_CACHE_TTL = 60  # Segundos
# TELEGRAM_ANTI_SPAM_TTL agora é gerenciado pelo Telegram_Notifier

# Watchdog
WATCHDOG_TIMEOUT = 60
MAX_BACKOFF_SECONDS = 64  # Exponential backoff máximo

# ML Configuration
ML_PROBABILITY_THRESHOLD = 0.70  # Threshold mínimo para trigger de compra (alta confiança)
ML_ALERT_PROBABILITY_THRESHOLD = 0.50  # Threshold para alerta (50% - mais permissivo)
ML_PRE_FILTER_SCORE = 50  # Score mínimo para passar pelo pré-filtro (evita inferir lixo)
ML_HIGH_SCORE_FALLBACK = 80  # Score alto para casos óbvios (quando ML não disponível ou prob baixa)
ML_HOT_RELOAD_INTERVAL = 600  # Verifica novo modelo a cada 10 minutos
ML_HIGH_SCORE_FALLBACK = 80  # Score alto para casos óbvios (quando ML não está disponível ou probabilidade baixa)

# Configurar logging com UTF-8 para suportar emojis no Windows
import sys
import io

# Força UTF-8 no stdout/stderr para Windows
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

# Handler de arquivo com UTF-8
file_handler = logging.FileHandler('sentinel.log', encoding='utf-8')
file_handler.setLevel(logging.INFO)

# Handler de console
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)

# Formatter
formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
file_handler.setFormatter(formatter)
console_handler.setFormatter(formatter)

# Configurar logger
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
logger.addHandler(file_handler)
logger.addHandler(console_handler)

# Import ML Predictor (após logger estar configurado)
try:
    from ML_Inference import MLPredictor
    ML_AVAILABLE = True
except ImportError:
    ML_AVAILABLE = False
    logger.warning("ML_Inference não disponível. Sistema operando em modo legado.")

# Import Telegram Notifier
try:
    from Telegram_Notifier import TelegramBot
    TELEGRAM_AVAILABLE = True
except ImportError as e:
    TELEGRAM_AVAILABLE = False
    logger.warning(f"Telegram_Notifier não disponível: {e}. Notificações Telegram desabilitadas.")


# ==========================================
# 🧠 SCORING ENGINE 2.0
# ==========================================
class ScoringEngine:
    """Motor de Scoring com métricas de Momentum e Segurança"""
    
    def __init__(self):
        self.buy_events = defaultdict(deque)  # token -> deque de timestamps de compras
        self.whale_transactions = defaultdict(list)  # token -> lista de compras de baleias
    
    def calculate_score(
        self,
        profile: Dict,
        token_data: Dict,
        buy_pressure_1m: int = 0,
        whale_presence: bool = False,
        dev_sold_pct: float = 0.0,
        is_serial_rugger: bool = False
    ) -> Tuple[int, List[str]]:
        """
        Calcula score 0-100 baseado em múltiplos fatores.
        
        Args:
            profile: Perfil do dev (balance, tx_count, etc)
            token_data: Dados do token (mcap, volume, etc)
            buy_pressure_1m: Número de compras únicas no último minuto
            whale_presence: Se alguma carteira comprou > 2% do supply
            dev_sold_pct: Porcentagem da posição do dev que foi vendida
            is_serial_rugger: Se o dev é um serial rugger
        
        Returns:
            (score, reasons)
        """
        score = 50  # Base
        reasons = []
        
        # 🚨 CRITICAL: Serial Rugger -> Score = 0
        if is_serial_rugger:
            return 0, ["[CRITICAL] SERIAL RUGGER DETECTED"]
        
        # 🚨 CRITICAL: Se Dev vendeu > 50% da posição -> Score = 0
        if dev_sold_pct > 50.0:
            return 0, ["[CRITICAL] DEV VENDEU > 50% - RUG PULL RISK"]
        
        # Fator Saldo do Dev
        bal = profile.get('balance', 0)
        if bal < 0.1:
            score -= 40
            reasons.append("Saldo Critico")
        elif bal < 1.0:
            score -= 10
            reasons.append("Saldo Baixo")
        elif bal > 5.0:
            score += 25
            reasons.append("Saldo Baleia")
        elif bal > 2.0:
            score += 10
            reasons.append("Saldo OK")
        
        # Fator Histórico do Dev
        txs = profile.get('tx_count', 0)
        if txs == 0:
            score -= 20
            reasons.append("Carteira Virgem")
        elif txs < 50:
            score += 10
            reasons.append("Historico Humano")
        elif txs > 2000:
            score -= 30
            reasons.append("Bot Farm")
        
        # 🚀 MOMENTUM: Velocity (compras no último minuto)
        if buy_pressure_1m > 20:
            score += 20
            reasons.append(f"Velocity Alta ({buy_pressure_1m} compras/min)")
        elif buy_pressure_1m > 10:
            score += 10
            reasons.append(f"Velocity Média ({buy_pressure_1m} compras/min)")
        elif buy_pressure_1m > 5:
            score += 5
            reasons.append(f"Velocity OK ({buy_pressure_1m} compras/min)")
        
        # 🐋 WHALE PRESENCE
        if whale_presence:
            score += 15
            reasons.append("Presenca de Baleia")
        
        # 📊 Market Cap (Zona de Graduação)
        mcap = token_data.get('market_cap', 0)
        if GRADUATION_ZONE_MIN <= mcap <= GRADUATION_ZONE_MAX:
            score += 20
            reasons.append(f"Na Zona de Graduacao (${mcap/1000:.0f}k)")
        elif mcap > GRADUATION_ZONE_MAX:
            score += 10
            reasons.append(f"Acima da Zona (${mcap/1000:.0f}k)")
        elif mcap < GRADUATION_ZONE_MIN:
            score -= 10
            reasons.append(f"Abaixo da Zona (${mcap/1000:.0f}k)")
        
        # Volume recente
        volume_5m = token_data.get('volume_5m_sol', 0)
        if volume_5m > 5.0:
            score += 10
            reasons.append(f"Volume Alto ({volume_5m:.1f} SOL)")
        elif volume_5m > 2.0:
            score += 5
            reasons.append(f"Volume OK ({volume_5m:.1f} SOL)")
        
        return max(0, min(100, score)), reasons
    
    def record_buy_event(self, token_mint: str, timestamp: float):
        """Registra um evento de compra para cálculo de velocity"""
        now = time.time()
        # Limpa eventos antigos (> 1 minuto)
        while self.buy_events[token_mint] and self.buy_events[token_mint][0] < now - 60:
            self.buy_events[token_mint].popleft()
        
        self.buy_events[token_mint].append(timestamp)
    
    def get_buy_pressure_1m(self, token_mint: str) -> int:
        """Retorna número de compras únicas no último minuto"""
        return len(self.buy_events.get(token_mint, deque()))


# ==========================================
# 🏗️ PIPELINE MANAGER
# ==========================================
class PipelineManager:
    """Gerenciador de Pipeline Multi-Estágio"""
    
    def __init__(self):
        self.blacklist = set()
        self.whitelist = set()
        self.session: Optional[aiohttp.ClientSession] = None
        self.brain = ScoringEngine()
        
        # ==========================================
        # 🎯 PIPELINE DE 3 FILAS
        # ==========================================
        self.queue_ingestion = asyncio.Queue(maxsize=10000)  # Stage 1: Entrada
        self.queue_market_analysis = asyncio.Queue(maxsize=2000)  # Stage 2: Análise de Mercado
        self.queue_dev_investigation = asyncio.Queue(maxsize=500)  # Stage 3: Investigação Profunda
        
        # Cache de Market Cap (token -> (mcap, timestamp))
        self.market_cap_cache: Dict[str, Tuple[float, float]] = {}
        
        # Telegram Notifier (módulo separado)
        if TELEGRAM_AVAILABLE:
            self.notifier = TelegramBot()
        else:
            self.notifier = None
            logger.warning("[TELEGRAM] Notificador não disponível. Alertas Telegram desabilitados.")
        
        # Watchlist ativa (token -> dados)
        self.active_watchlist: Dict[str, Dict] = {}
        
        # Low Market Cap Watchlist (tokens com mcap baixo para re-verificar depois)
        self.low_mcap_watchlist: Dict[str, Dict] = {}  # mint -> {timestamp, mcap, retry_count}
        
        # Volume tracking (token -> deque de (timestamp, volume_sol))
        self.volume_tracker: Dict[str, deque] = defaultdict(deque)
        
        # Tracking de tokens vistos (token -> primeira vez visto)
        self.tokens_seen: Dict[str, float] = {}
        
        # Cache de volumes conhecidos (para detectar tokens novos)
        self.token_volumes: Dict[str, float] = {}  # mint -> último volume conhecido
        
        # Cache de histórico de devs (dev_wallet -> lista de tokens criados)
        self.dev_token_history: Dict[str, List[Dict]] = defaultdict(list)
        
        # Throttling RPC
        self.last_rpc_call = 0.0
        self.rpc_call_delay = 0.1  # 100ms entre chamadas RPC
        self.rpc_call_count = 0
        self.rpc_rate_limit_reset = time.time()
        
        # ML Predictor (com fallback para modo legado)
        self.ml_predictor = None
        self.ml_enabled = False
        self.ml_model_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "sniper_model.joblib")
        self.ml_model_mtime = 0  # Timestamp da última modificação do modelo
        self.ml_mode = "legacy"  # 'ml', 'legacy', 'hybrid'
        
        if ML_AVAILABLE:
            self._load_ml_model()
        
        # Métricas
        self.stage1_processed = 0
        self.stage1_rejected = 0
        self.stage2_processed = 0
        self.stage2_rejected = 0
        self.stage3_processed = 0
        self.stage3_rejected = 0
        self.logs_processed = 0
        self.start_time = time.time()
        self.last_useful_data = time.time()
        self.force_restart = False
        self.backoff_seconds = 2
        
        # Contadores para relatório periódico
        self.tokens_tracked_period = 0  # Tokens rastreados no período atual
        self.tokens_added_to_watchlist_period = 0  # Tokens adicionados à watchlist no período
        self.last_periodic_report_time = time.time()
        self.periodic_report_interval = 600  # 10 minutos
        
        # Inicializa arquivos CSV se não existirem
        self.initialize_csv_files()
        
        self.load_intelligence()
        self.load_watchlist()
    
    def initialize_csv_files(self):
        """Cria arquivos CSV se não existirem"""
        # Blacklist
        if not os.path.exists(BLACKLIST_FILE):
            df = pd.DataFrame(columns=['dev_wallet'])
            df.to_csv(BLACKLIST_FILE, index=False)
            logger.info(f"Arquivo criado: {BLACKLIST_FILE}")
        
        # Whitelist
        if not os.path.exists(WHITELIST_FILE):
            df = pd.DataFrame(columns=['dev_wallet'])
            df.to_csv(WHITELIST_FILE, index=False)
            logger.info(f"Arquivo criado: {WHITELIST_FILE}")
        
        # Dataset com coluna de estágio de rejeição
        if not os.path.exists(DATASET_FILE):
            df = pd.DataFrame(columns=[
                'timestamp', 'mint', 'dev_wallet', 'balance', 'tx_count', 'score',
                'market_cap', 'volume_5m_sol', 'buy_pressure_1m', 'whale_presence',
                'dev_sold_pct', 'motivos', 'rejected_at_stage', 'is_serial_rugger',
                'dev_tokens_created_24h', 'dev_tokens_dead_24h'
            ])
            df.to_csv(DATASET_FILE, index=False)
            logger.info(f"Arquivo criado: {DATASET_FILE}")
        
        # Watchlist
        if not os.path.exists(WATCHLIST_FILE):
            df = pd.DataFrame(columns=[
                'timestamp', 'mint', 'dev_wallet', 'balance', 'tx_count', 'score',
                'market_cap', 'volume_5m_sol', 'buy_pressure_1m', 'whale_presence',
                'dev_sold_pct', 'motivos', 'status_sniper', 'added_at'
            ])
            df.to_csv(WATCHLIST_FILE, index=False)
            logger.info(f"Arquivo criado: {WATCHLIST_FILE}")
    
    def load_intelligence(self):
        """Carrega blacklist e whitelist"""
        if os.path.exists(BLACKLIST_FILE):
            try:
                df = pd.read_csv(BLACKLIST_FILE)
                if 'dev_wallet' in df.columns and len(df) > 0:
                    self.blacklist = set(df['dev_wallet'].tolist())
            except Exception as e:
                logger.warning(f"Erro ao carregar blacklist: {e}")
        
        if os.path.exists(WHITELIST_FILE):
            try:
                df = pd.read_csv(WHITELIST_FILE)
                if 'dev_wallet' in df.columns and len(df) > 0:
                    self.whitelist = set(df['dev_wallet'].tolist())
            except Exception as e:
                logger.warning(f"Erro ao carregar whitelist: {e}")
        
        logger.info(f"Memoria carregada: {len(self.blacklist)} Blacklist | {len(self.whitelist)} Whitelist")
    
    def load_watchlist(self):
        """Carrega watchlist ativa"""
        if os.path.exists(WATCHLIST_FILE):
            try:
                df = pd.read_csv(WATCHLIST_FILE)
                for _, row in df.iterrows():
                    mint = row.get('mint', '')
                    if mint:
                        self.active_watchlist[mint] = row.to_dict()
            except Exception as e:
                logger.warning(f"Erro ao carregar watchlist: {e}")
        
        logger.info(f"Watchlist carregada: {len(self.active_watchlist)} tokens")
    
    # ==========================================
    # 🤖 ML MODEL MANAGEMENT
    # ==========================================
    
    def _load_ml_model(self):
        """Carrega modelo ML com fallback para modo legado"""
        try:
            if os.path.exists(self.ml_model_path):
                self.ml_predictor = MLPredictor(self.ml_model_path)
                if self.ml_predictor.model_loaded:
                    self.ml_enabled = True
                    self.ml_mode = "hybrid"
                    self.ml_model_mtime = os.path.getmtime(self.ml_model_path)
                    logger.info("[ML] Modelo carregado com sucesso. Modo: HÍBRIDO (Regras + ML)")
                else:
                    logger.warning("[ML] Falha ao carregar modelo. Modo: LEGADO")
                    self.ml_enabled = False
                    self.ml_mode = "legacy"
            else:
                logger.info("[ML] Modelo não encontrado. Modo: LEGADO (apenas regras)")
                self.ml_enabled = False
                self.ml_mode = "legacy"
        except Exception as e:
            logger.error(f"[ML] Erro ao carregar modelo: {e}. Modo: LEGADO")
            self.ml_enabled = False
            self.ml_mode = "legacy"
    
    def reload_ml_model(self):
        """Recarrega modelo ML (hot-reload)"""
        try:
            if os.path.exists(self.ml_model_path):
                current_mtime = os.path.getmtime(self.ml_model_path)
                if current_mtime > self.ml_model_mtime:
                    logger.info("🧠 CÉREBRO ATUALIZADO: Novo modelo detectado! Recarregando...")
                    self._load_ml_model()
                    if self.ml_enabled:
                        model_date = datetime.fromtimestamp(current_mtime).strftime("%Y-%m-%d %H:%M:%S")
                        logger.info(f"🧠 CÉREBRO ATUALIZADO: Novo modelo carregado com sucesso! (Treinado em: {model_date})")
                    return True
        except Exception as e:
            logger.error(f"[ML] Erro ao recarregar modelo: {e}")
        return False
    
    def get_model_training_date(self) -> str:
        """Retorna data/hora de treinamento do modelo"""
        try:
            if os.path.exists(self.ml_model_path):
                mtime = os.path.getmtime(self.ml_model_path)
                return datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")
        except:
            pass
        return "N/A"
    
    # ==========================================
    # 📡 API CALLS
    # ==========================================
    
    async def rpc_call(self, method: str, params: List) -> Optional[Dict]:
        """Chamada RPC assíncrona com throttling"""
        if not self.session:
            return None
        
        # Throttling: aguarda delay mínimo entre chamadas
        now = time.time()
        time_since_last_call = now - self.last_rpc_call
        if time_since_last_call < self.rpc_call_delay:
            await asyncio.sleep(self.rpc_call_delay - time_since_last_call)
        
        # Rate limiting: máximo 100 calls por segundo
        if now - self.rpc_rate_limit_reset > 1.0:
            self.rpc_call_count = 0
            self.rpc_rate_limit_reset = now
        
        if self.rpc_call_count >= 100:
            await asyncio.sleep(1.0 - (now - self.rpc_rate_limit_reset))
            self.rpc_call_count = 0
            self.rpc_rate_limit_reset = time.time()
        
        try:
            self.last_rpc_call = time.time()
            self.rpc_call_count += 1
            
            async with self.session.post(
                RPC_URL,
                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                timeout=aiohttp.ClientTimeout(total=10)
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data.get("result")
                elif resp.status == 429:
                    logger.warning("[RPC] Rate limit atingido, aguardando...")
                    await asyncio.sleep(2.0)
        except Exception as e:
            logger.debug(f"RPC call failed: {e}")
        return None
    
    async def get_market_cap_from_dexscreener(self, mint: str) -> Optional[float]:
        """Consulta DexScreener para obter Market Cap com cache"""
        now = time.time()
        
        # Verifica cache
        if mint in self.market_cap_cache:
            cached_mcap, cached_time = self.market_cap_cache[mint]
            if now - cached_time < MARKET_CAP_CACHE_TTL:
                return cached_mcap
        
        # Consulta API
        url = f"https://api.dexscreener.com/latest/dex/tokens/{mint}"
        try:
            async with self.session.get(url, timeout=aiohttp.ClientTimeout(total=5)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    pairs = data.get('pairs', [])
                    
                    if pairs:
                        best_pair = None
                        for p in pairs:
                            if p.get('quoteToken', {}).get('symbol') == 'SOL':
                                if best_pair is None or float(p.get('liquidity', {}).get('usd', 0)) > float(best_pair.get('liquidity', {}).get('usd', 0)):
                                    best_pair = p
                        
                        if best_pair:
                            mcap = float(best_pair.get('fdv', 0))
                            self.market_cap_cache[mint] = (mcap, now)
                            return mcap
        except Exception as e:
            logger.debug(f"Erro ao consultar DexScreener para {mint}: {e}")
        
        return None
    
    def track_volume(self, token_mint: str, volume_sol: float):
        """Rastreia volume por token"""
        now = time.time()
        self.volume_tracker[token_mint].append((now, volume_sol))
        
        # Limpa dados antigos (> 5 minutos)
        while self.volume_tracker[token_mint] and self.volume_tracker[token_mint][0][0] < now - 300:
            self.volume_tracker[token_mint].popleft()
    
    def get_volume_5m(self, token_mint: str) -> float:
        """Retorna volume total dos últimos 5 minutos"""
        total = 0.0
        for _, vol in self.volume_tracker.get(token_mint, deque()):
            total += vol
        return total
    
    # ==========================================
    # 📱 TELEGRAM
    # ==========================================
    
    # ==========================================
    # 📱 TELEGRAM (delegado para Telegram_Notifier)
    # ==========================================
    
    async def send_telegram_alert(self, token_data: Dict):
        """Envia alerta formatado para Telegram (delegado para Telegram_Notifier)"""
        if self.notifier:
            await self.notifier.send_token_alert(token_data)
        else:
            logger.debug("[TELEGRAM] Notificador não disponível, alerta ignorado")
    
    async def send_system_alert(self, message: str, alert_type: str = "INFO"):
        """Envia alerta de sistema para Telegram (delegado para Telegram_Notifier)"""
        if not self.notifier:
            return
        
        # Formata mensagem se necessário
        if not message.startswith("<"):
            emoji_map = {
                "START": "🟢",
                "WATCHDOG": "⚠️",
                "ERROR": "❌",
                "STOP": "🛑",
                "INFO": "ℹ️"
            }
            emoji = emoji_map.get(alert_type, "ℹ️")
            formatted_message = f"{emoji} <b>{alert_type}: {message}</b>"
        else:
            formatted_message = message
        
        await self.notifier.send_message(formatted_message)
    
    # ==========================================
    # 🔍 STAGE 1: INGESTÃO & FILTRO RÁPIDO
    # ==========================================
    
    async def stage1_process(self, raw_event: Dict):
        """
        Stage 1: Filtro rápido sem chamadas de API.
        Verifica se é Buy > 0.1 SOL ou Create.
        CORREÇÃO: Tokens novos (sem histórico) passam automaticamente.
        """
        try:
            signature = raw_event.get('signature')
            logs = raw_event.get('logs', [])
            event_type = None
            
            # Detecta tipo de evento
            is_create = any("Instruction: Create" in log for log in logs)
            is_buy = any("Instruction: Buy" in log for log in logs)
            
            if is_create:
                event_type = "create"
            elif is_buy:
                # Para Buy, assume que é relevante (Stage 2 fará verificação real)
                event_type = "buy"
            else:
                # Não é evento de interesse
                self.stage1_rejected += 1
                logger.debug(f"[STAGE1] Evento não é Create nem Buy: {signature[:8]}...")
                return
            
            # CORREÇÃO: Stage 1 não filtra por volume - deixa Stage 2 decidir com dados reais
            # Tokens novos (sem histórico) passam automaticamente
            
            # Prepara evento para Stage 2
            event_data = {
                'signature': signature,
                'type': event_type,
                'timestamp': raw_event.get('timestamp', time.time()),
                'logs': logs
            }
            
            # Backpressure: Se fila 2 está cheia, descarta eventos Buy (mas mantém Create)
            if self.queue_market_analysis.qsize() > 1500:
                if event_type == "buy":
                    self.stage1_rejected += 1
                    logger.debug(f"[STAGE1] Fila 2 cheia, descartando Buy: {signature[:8]}...")
                    return
            
            # Envia para Stage 2
            try:
                self.queue_market_analysis.put_nowait(event_data)
                self.stage1_processed += 1
                logger.debug(f"[STAGE1] Evento {event_type} enviado para Stage 2: {signature[:8]}...")
            except asyncio.QueueFull:
                self.stage1_rejected += 1
                logger.debug(f"[STAGE1] Fila 2 cheia, evento descartado: {signature[:8]}...")
        
        except Exception as e:
            logger.error(f"Erro no Stage 1: {e}")
    
    async def stage1_worker(self):
        """Worker do Stage 1: Consome fila de ingestão"""
        logger.info("[STAGE1] Worker iniciado")
        
        while not self.force_restart:
            try:
                raw_event = await asyncio.wait_for(self.queue_ingestion.get(), timeout=1.0)
                await self.stage1_process(raw_event)
                self.queue_ingestion.task_done()
            except asyncio.TimeoutError:
                continue
            except Exception as e:
                logger.error(f"Erro no stage1_worker: {e}")
    
    # ==========================================
    # 📊 STAGE 2: ANÁLISE DE MERCADO
    # ==========================================
    
    async def stage2_process(self, event_data: Dict):
        """
        Stage 2: Análise de mercado (DexScreener).
        Verifica se MCap está na zona de graduação.
        """
        try:
            signature = event_data.get('signature')
            event_type = event_data.get('type')
            
            # Obtém transação completa
            tx = await self.rpc_call(
                "getTransaction",
                [signature, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}]
            )
            
            if not tx or not tx.get("meta") or tx["meta"].get("err"):
                self.stage2_rejected += 1
                logger.debug(f"[DEBUG] Token {signature[:8]}... rejeitado no Stage 2. Motivo: Falha ao obter transacao")
                return
            
            # Extrai informações básicas
            try:
                post_balances = tx["meta"].get("postTokenBalances", [])
                if not post_balances:
                    self.stage2_rejected += 1
                    logger.debug(f"[DEBUG] Token {signature[:8]}... rejeitado no Stage 2. Motivo: Sem postTokenBalances")
                    return
                
                mint = post_balances[0].get("mint")
                if not mint:
                    self.stage2_rejected += 1
                    logger.debug(f"[DEBUG] Token {signature[:8]}... rejeitado no Stage 2. Motivo: Sem mint na transacao")
                    return
                
                acct_keys = tx['transaction']['message']['accountKeys']
                dev_wallet = next((a['pubkey'] for a in acct_keys if a.get('signer')), None)
                
                if not dev_wallet:
                    self.stage2_rejected += 1
                    logger.debug(f"[DEBUG] Token {mint[:8] if mint else signature[:8]}... rejeitado no Stage 2. Motivo: Sem dev_wallet")
                    return
            except Exception as e:
                self.stage2_rejected += 1
                logger.debug(f"[STAGE2] Erro ao extrair dados: {e}")
                return
            
            # Verifica blacklist
            if dev_wallet in self.blacklist:
                self.stage2_rejected += 1
                logger.debug(f"[DEBUG] Token {mint[:8]}... rejeitado no Stage 2. Motivo: Dev {dev_wallet[:8]}... em blacklist")
                return
            
            # Marca token como visto
            is_new_token = mint not in self.tokens_seen
            if is_new_token:
                self.tokens_seen[mint] = event_data.get('timestamp', time.time())
            
            # Verifica se está na watchlist
            is_in_watchlist = mint in self.active_watchlist
            
            # Obtém Market Cap
            market_cap = await self.get_market_cap_from_dexscreener(mint)
            
            if market_cap is None:
                # Se é Create ou token novo, permite passar mesmo sem mcap (será calculado depois)
                if event_type == "create" or is_new_token:
                    logger.debug(f"[STAGE2] Token novo sem mcap ainda, permitindo: {mint[:8]}...")
                else:
                    self.stage2_rejected += 1
                    logger.debug(f"[STAGE2] Nao foi possivel obter mcap: {mint[:8]}...")
                    return
            
            # CORREÇÃO: Estratégia inteligente para Market Cap
            if not is_in_watchlist:
                if market_cap:
                    if GRADUATION_ZONE_MIN <= market_cap <= GRADUATION_ZONE_MAX:
                        # Na zona de graduação - envia para Stage 3
                        logger.debug(f"[STAGE2] Token na zona de graduacao: {mint[:8]}... (mcap: ${market_cap/1000:.0f}k)")
                    elif market_cap > 100000:
                        # Muito alto - já graduou, descarta
                        self.stage2_rejected += 1
                        logger.debug(f"[DEBUG] Token {mint[:8]}... rejeitado no Stage 2. Motivo: Mcap ${market_cap/1000:.0f}k > $100k (ja graduou)")
                        return
                    elif market_cap < 10000:
                        # Baixo mcap - adiciona à low_mcap_watchlist para re-verificar depois
                        if mint not in self.low_mcap_watchlist:
                            self.low_mcap_watchlist[mint] = {
                                'timestamp': time.time(),
                                'mcap': market_cap,
                                'retry_count': 0,
                                'dev_wallet': dev_wallet
                            }
                            logger.debug(f"[DEBUG] Token {mint[:8]}... adiado (Low MCap Watchlist). Motivo: Mcap ${market_cap/1000:.0f}k < $10k (sera re-verificado em 5min)")
                        else:
                            # Já está na lista, incrementa retry
                            self.low_mcap_watchlist[mint]['retry_count'] += 1
                            # Se já tentou 3 vezes e ainda está baixo, descarta
                            if self.low_mcap_watchlist[mint]['retry_count'] >= 3:
                                logger.debug(f"[DEBUG] Token {mint[:8]}... rejeitado no Stage 2. Motivo: Mcap ainda baixo apos 3 tentativas (${market_cap/1000:.0f}k)")
                                del self.low_mcap_watchlist[mint]
                                self.stage2_rejected += 1
                                return
                        # Não envia para Stage 3 ainda, mas mantém na watchlist de baixo mcap
                        self.stage2_rejected += 1
                        return
                    else:
                        # Entre $10k e $40k - fora da zona, mas não muito baixo
                        self.stage2_rejected += 1
                        logger.debug(f"[DEBUG] Token {mint[:8]}... rejeitado no Stage 2. Motivo: Mcap ${market_cap/1000:.0f}k fora da zona (Min: ${GRADUATION_ZONE_MIN/1000:.0f}k, Max: ${GRADUATION_ZONE_MAX/1000:.0f}k)")
                        return
                else:
                    # Sem market cap ainda - se é Create ou token novo, permite passar
                    if event_type == "create" or is_new_token:
                        logger.debug(f"[DEBUG] Token {mint[:8]}... passando Stage 2. Motivo: Token novo sem mcap ainda (sera calculado no Stage 3)")
                    else:
                        self.stage2_rejected += 1
                        logger.debug(f"[DEBUG] Token {mint[:8]}... rejeitado no Stage 2. Motivo: Nao foi possivel obter mcap da API")
                        return
            
            # Se está na watchlist mas mcap < $30k, remove
            if is_in_watchlist and market_cap and market_cap < 30000:
                self.remove_from_watchlist(mint)
                self.stage2_rejected += 1
                return
            
            # Prepara dados para Stage 3
            stage2_data = {
                'signature': signature,
                'type': event_type,
                'timestamp': event_data.get('timestamp'),
                'mint': mint,
                'dev_wallet': dev_wallet,
                'market_cap': market_cap,
                'tx': tx,
                'is_new_token': is_new_token,
                'is_in_watchlist': is_in_watchlist
            }
            
            # Backpressure: Se fila 3 está cheia, descarta (Stage 3 é pesado)
            if self.queue_dev_investigation.qsize() > 400:
                self.stage2_rejected += 1
                logger.debug(f"[STAGE2] Fila 3 cheia, descartando: {mint[:8]}...")
                return
            
            # Envia para Stage 3
            try:
                self.queue_dev_investigation.put_nowait(stage2_data)
                self.stage2_processed += 1
            except asyncio.QueueFull:
                self.stage2_rejected += 1
                logger.debug(f"[STAGE2] Fila 3 cheia, evento descartado: {mint[:8]}...")
        
        except Exception as e:
            logger.error(f"Erro no Stage 2: {e}")
    
    async def stage2_worker(self):
        """Worker do Stage 2: Consome fila de análise de mercado"""
        logger.info("[STAGE2] Worker iniciado")
        
        while not self.force_restart:
            try:
                event_data = await asyncio.wait_for(self.queue_market_analysis.get(), timeout=1.0)
                await self.stage2_process(event_data)
                self.queue_market_analysis.task_done()
            except asyncio.TimeoutError:
                continue
            except Exception as e:
                logger.error(f"Erro no stage2_worker: {e}")
    
    # ==========================================
    # 🔍 STAGE 3: INVESTIGAÇÃO PROFUNDA DO DEV
    # ==========================================
    
    async def analyze_dev_token_history(self, dev_wallet: str) -> Tuple[bool, int, int]:
        """
        Analisa histórico de tokens criados pelo dev.
        Retorna: (is_serial_rugger, tokens_created_24h, tokens_dead_24h)
        """
        now = time.time()
        twenty_four_hours_ago = now - 86400
        
        # Verifica cache
        if dev_wallet in self.dev_token_history:
            recent_tokens = [
                t for t in self.dev_token_history[dev_wallet]
                if t.get('timestamp', 0) > twenty_four_hours_ago
            ]
            
            tokens_created_24h = len(recent_tokens)
            tokens_dead_24h = sum(1 for t in recent_tokens if t.get('is_dead', False))
            
            # Serial Rugger: > 10 tokens em 24h OU > 5 tokens e todos morreram
            is_serial_rugger = (
                tokens_created_24h > MAX_TOKENS_24H or
                (tokens_created_24h >= SERIAL_RUGGER_THRESHOLD and tokens_dead_24h == tokens_created_24h)
            )
            
            return is_serial_rugger, tokens_created_24h, tokens_dead_24h
        
        # Se não tem cache, busca histórico
        try:
            # Obtém últimas 100 transações do dev
            sigs = await self.rpc_call("getSignaturesForAddress", [dev_wallet, {"limit": 100}])
            
            if not sigs:
                return False, 0, 0
            
            tokens_created = []
            
            # Analisa transações recentes (últimas 50 para não demorar muito)
            for sig_info in sigs[:50]:
                if sig_info.get('err'):
                    continue
                
                sig = sig_info['signature']
                block_time = sig_info.get('blockTime', 0)
                
                if block_time < twenty_four_hours_ago:
                    break  # Mais antigo que 24h
                
                # Obtém transação
                tx = await self.rpc_call(
                    "getTransaction",
                    [sig, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}]
                )
                
                if not tx:
                    continue
                
                logs = tx.get('meta', {}).get('logMessages', [])
                
                # Verifica se é criação de token na Pump.fun
                is_pump = any(PUMP_PROGRAM in log for log in logs)
                is_create = any("Instruction: Create" in log for log in logs)
                
                if is_pump and is_create:
                    post_balances = tx.get('meta', {}).get('postTokenBalances', [])
                    if post_balances:
                        mint = post_balances[0].get('mint')
                        if mint:
                            # Verifica se token está morto (mcap < $1k ou sem par)
                            mcap = await self.get_market_cap_from_dexscreener(mint)
                            is_dead = mcap is None or mcap < 1000
                            
                            tokens_created.append({
                                'mint': mint,
                                'timestamp': block_time,
                                'is_dead': is_dead
                            })
            
            # Atualiza cache
            self.dev_token_history[dev_wallet] = tokens_created
            
            tokens_created_24h = len(tokens_created)
            tokens_dead_24h = sum(1 for t in tokens_created if t.get('is_dead', False))
            
            # Serial Rugger detection
            is_serial_rugger = (
                tokens_created_24h > MAX_TOKENS_24H or
                (tokens_created_24h >= SERIAL_RUGGER_THRESHOLD and tokens_dead_24h == tokens_created_24h)
            )
            
            return is_serial_rugger, tokens_created_24h, tokens_dead_24h
        
        except Exception as e:
            logger.debug(f"Erro ao analisar histórico do dev: {e}")
            return False, 0, 0
    
    async def stage3_process(self, stage2_data: Dict):
        """
        Stage 3: Investigação profunda do dev.
        Análise pesada: histórico, Serial Rugger check, score final.
        """
        try:
            mint = stage2_data.get('mint')
            dev_wallet = stage2_data.get('dev_wallet')
            tx = stage2_data.get('tx')
            market_cap = stage2_data.get('market_cap')
            event_type = stage2_data.get('type')
            event_timestamp = stage2_data.get('timestamp', time.time())
            
            # Análise profunda do dev
            profile = await self.get_dev_profile(dev_wallet)
            
            # Serial Rugger Check
            is_serial_rugger, tokens_created_24h, tokens_dead_24h = await self.analyze_dev_token_history(dev_wallet)
            
            if is_serial_rugger:
                logger.warning(f"[STAGE3] SERIAL RUGGER DETECTED: {dev_wallet[:8]}... ({tokens_created_24h} tokens em 24h)")
                self.blacklist.add(dev_wallet)
                # Salva rejeição
                self.save_rejection(mint, dev_wallet, "serial_rugger", {
                    'tokens_created_24h': tokens_created_24h,
                    'tokens_dead_24h': tokens_dead_24h
                })
                self.stage3_rejected += 1
                return
            
            # Registra evento de compra para velocity (se for Buy)
            if event_type == "buy":
                self.brain.record_buy_event(mint, event_timestamp)
                
                # Tenta estimar volume
                try:
                    pre_balances = tx.get("meta", {}).get("preBalances", [])
                    post_balances = tx.get("meta", {}).get("postBalances", [])
                    if pre_balances and post_balances:
                        volume_sol = abs((pre_balances[0] - post_balances[0]) / 1e9)
                        if volume_sol > MIN_BUY_AMOUNT_SOL:
                            self.track_volume(mint, volume_sol)
                except:
                    pass
            
            # Calcula métricas
            volume_5m = self.get_volume_5m(mint)
            buy_pressure_1m = self.brain.get_buy_pressure_1m(mint)
            whale_presence = self.check_whale_presence(tx, mint)
            dev_sold_pct = self.check_dev_sell(tx, dev_wallet, mint)
            
            # Calcula score final
            token_data = {
                'market_cap': market_cap or 0,
                'volume_5m_sol': volume_5m
            }
            
            score, reasons = self.brain.calculate_score(
                profile,
                token_data,
                buy_pressure_1m,
                whale_presence,
                dev_sold_pct,
                is_serial_rugger
            )
            
            # Prepara dados para salvamento
            data_row = {
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "mint": mint,
                "dev_wallet": dev_wallet,
                "balance": profile['balance'],
                "tx_count": profile['tx_count'],
                "score": score,
                "market_cap": market_cap or 0,
                "volume_5m_sol": volume_5m,
                "buy_pressure_1m": buy_pressure_1m,
                "whale_presence": whale_presence,
                "dev_sold_pct": dev_sold_pct,
                "motivos": str(reasons),
                "rejected_at_stage": None,  # Passou por todos os estágios
                "is_serial_rugger": is_serial_rugger,
                "dev_tokens_created_24h": tokens_created_24h,
                "dev_tokens_dead_24h": tokens_dead_24h
            }
            
            # Salva no dataset
            self.save_to_dataset(data_row)
            
            # ==========================================
            # 🤖 LÓGICA HÍBRIDA: REGRAS + ML
            # ==========================================
            
            ml_probability = None
            ml_recommendation = None
            ml_reason = None
            
            # Pré-filtro: Só usa ML se score das regras for razoável
            use_ml = self.ml_enabled and score >= ML_PRE_FILTER_SCORE
            
            if use_ml:
                try:
                    # Prepara metadata para ML
                    metadata = {
                        'mint': mint,
                        'dev_wallet': dev_wallet,
                        'ticker': None  # Pode ser obtido via API se necessário
                    }
                    
                    # Faz predição ML
                    ml_result = self.ml_predictor.predict(data_row, metadata)
                    
                    if ml_result:
                        ml_probability = ml_result['probability']
                        ml_recommendation = ml_result['recommendation']
                        ml_reason = ml_result.get('reason', '')
                        
                        # Adiciona ML probability ao data_row para salvamento
                        data_row['ml_probability'] = ml_probability
                        data_row['ml_recommendation'] = ml_recommendation
                except Exception as e:
                    logger.error(f"[ML] Erro na inferência: {e}")
                    use_ml = False
            
            # Log com informações híbridas
            if ml_probability is not None:
                ml_status = "✅" if ml_probability >= ML_PROBABILITY_THRESHOLD else "⏳"
                logger.info(
                    f"[STAGE3] {mint[:8]}... | "
                    f"Score Regra: {score}/100 | "
                    f"ML Prob: {ml_probability:.0%} {ml_status} | "
                    f"MCap: ${(market_cap or 0)/1000:.0f}k"
                )
            else:
                logger.info(f"[STAGE3] {mint[:8]}... | Score: {score}/100 | MCap: ${(market_cap or 0)/1000:.0f}k | Modo: LEGADO")
            
            # ==========================================
            # 🎯 DECISÃO FINAL (HÍBRIDA)
            # ==========================================
            
            # Lógica híbrida: Envia alerta se:
            # 1. ML Probability >= 50% OU
            # 2. Score de Regras >= 80 (casos óbvios que ML ainda não aprendeu)
            should_alert = False
            alert_reason = ""
            
            if use_ml and ml_probability is not None:
                if ml_probability >= ML_ALERT_PROBABILITY_THRESHOLD:  # 50% de probabilidade
                    should_alert = True
                    alert_reason = f"ML Prob: {ml_probability:.1%}"
                elif score >= ML_HIGH_SCORE_FALLBACK:  # Score muito alto (casos óbvios)
                    should_alert = True
                    alert_reason = f"Score Alto: {score}/100 (ML: {ml_probability:.1%})"
            elif not use_ml and score >= ML_HIGH_SCORE_FALLBACK:
                # Modo legado: Score muito alto
                should_alert = True
                alert_reason = f"Score Alto: {score}/100 (Modo Legado)"
            
            if should_alert:
                is_in_watchlist = stage2_data.get('is_in_watchlist', False)
                if not is_in_watchlist:
                    self.save_to_watchlist(data_row)
                    self.tokens_added_to_watchlist_period += 1  # Incrementa contador
                
                # Prepara dados para Telegram
                token_data['name'] = f"Token {mint[:8]}"
                token_data['ticker'] = mint[:4].upper()
                token_data['score'] = score
                token_data['market_cap'] = market_cap or 0
                token_data['volume_5m_sol'] = volume_5m
                token_data['buy_pressure_1m'] = buy_pressure_1m
                token_data['dev_wallet'] = dev_wallet
                token_data['dev_history'] = f"{profile['tx_count']} txs, {tokens_created_24h} tokens 24h"
                token_data['mint'] = mint
                
                # Adiciona ML data se disponível
                if ml_probability is not None:
                    token_data['ml_probability'] = ml_probability
                
                logger.info(f"[ALERT] {mint[:8]}... | {alert_reason}")
                await self.send_telegram_alert(token_data)
            
            elif score <= 20:
                logger.warning(f"[STAGE3] Score baixo ({score}) - Auto-ban: {dev_wallet[:8]}...")
                self.blacklist.add(dev_wallet)
            
            self.stage3_processed += 1
            self.tokens_tracked_period += 1  # Incrementa contador de tokens rastreados
        
        except Exception as e:
            logger.error(f"Erro no Stage 3: {e}", exc_info=True)
            self.stage3_rejected += 1
    
    async def stage3_worker(self):
        """Worker do Stage 3: Consome fila de investigação profunda"""
        logger.info("[STAGE3] Worker iniciado")
        
        while not self.force_restart:
            try:
                stage2_data = await asyncio.wait_for(self.queue_dev_investigation.get(), timeout=1.0)
                await self.stage3_process(stage2_data)
                self.queue_dev_investigation.task_done()
            except asyncio.TimeoutError:
                continue
            except Exception as e:
                logger.error(f"Erro no stage3_worker: {e}")
    
    # ==========================================
    # 🔧 FUNÇÕES AUXILIARES
    # ==========================================
    
    async def get_dev_profile(self, dev_wallet: str) -> Dict:
        """Obtém perfil do desenvolvedor"""
        sigs = await self.rpc_call("getSignaturesForAddress", [dev_wallet, {"limit": 50}])
        bal_resp = await self.rpc_call("getBalance", [dev_wallet])
        
        balance = 0.0
        if bal_resp and 'value' in bal_resp:
            balance = bal_resp['value'] / 1e9
        
        return {
            "dev_wallet": dev_wallet,
            "tx_count": len(sigs) if sigs else 0,
            "balance": balance
        }
    
    def check_whale_presence(self, tx_data: Dict, token_mint: str) -> bool:
        """Verifica se alguma carteira comprou > 2% do supply"""
        try:
            pre_balances = tx_data.get("meta", {}).get("preTokenBalances", [])
            post_balances = tx_data.get("meta", {}).get("postTokenBalances", [])
            
            if not pre_balances or not post_balances:
                return False
            
            for pre_bal in pre_balances:
                if pre_bal.get("mint") == token_mint:
                    pre_amount = pre_bal.get("uiTokenAmount", {}).get("uiAmount", 0)
                    for post_bal in post_balances:
                        if post_bal.get("mint") == token_mint:
                            post_amount = post_bal.get("uiTokenAmount", {}).get("uiAmount", 0)
                            diff = post_amount - pre_amount
                            
                            if diff > 0 and pre_amount > 0:
                                pct = (diff / pre_amount) * 100
                                if pct > 2.0:
                                    return True
            
            return False
        except:
            return False
    
    def check_dev_sell(self, tx_data: Dict, dev_wallet: str, token_mint: str) -> float:
        """Verifica se o dev vendeu tokens e retorna a porcentagem vendida"""
        try:
            pre_balances = tx_data.get("meta", {}).get("preTokenBalances", [])
            post_balances = tx_data.get("meta", {}).get("postTokenBalances", [])
            
            if not pre_balances or not post_balances:
                return 0.0
            
            dev_pre_amount = 0.0
            dev_post_amount = 0.0
            
            for pre_bal in pre_balances:
                if pre_bal.get("owner") == dev_wallet and pre_bal.get("mint") == token_mint:
                    dev_pre_amount = pre_bal.get("uiTokenAmount", {}).get("uiAmount", 0)
            
            for post_bal in post_balances:
                if post_bal.get("owner") == dev_wallet and post_bal.get("mint") == token_mint:
                    dev_post_amount = post_bal.get("uiTokenAmount", {}).get("uiAmount", 0)
            
            if dev_pre_amount > 0:
                sold = dev_pre_amount - dev_post_amount
                if sold > 0:
                    pct_sold = (sold / dev_pre_amount) * 100
                    return pct_sold
            
            return 0.0
        except:
            return 0.0
    
    def save_to_dataset(self, data_row: Dict):
        """Salva análise no dataset de treino"""
        try:
            df = pd.DataFrame([data_row])
            header = not os.path.exists(DATASET_FILE)
            df.to_csv(DATASET_FILE, mode='a', header=header, index=False)
        except PermissionError:
            logger.error(f"PERMISSAO NEGADA em '{DATASET_FILE}'!")
        except Exception as e:
            logger.error(f"Erro ao salvar dataset: {e}")
    
    def save_rejection(self, mint: str, dev_wallet: str, stage: str, metadata: Dict = None):
        """Salva rejeição no dataset com estágio de rejeição"""
        try:
            data_row = {
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "mint": mint or "unknown",
                "dev_wallet": dev_wallet,
                "balance": 0,
                "tx_count": 0,
                "score": 0,
                "market_cap": 0,
                "volume_5m_sol": 0,
                "buy_pressure_1m": 0,
                "whale_presence": False,
                "dev_sold_pct": 0,
                "motivos": f"Rejeitado no {stage}",
                "rejected_at_stage": stage,
                "is_serial_rugger": metadata.get('is_serial_rugger', False) if metadata else False,
                "dev_tokens_created_24h": metadata.get('tokens_created_24h', 0) if metadata else 0,
                "dev_tokens_dead_24h": metadata.get('tokens_dead_24h', 0) if metadata else 0
            }
            
            df = pd.DataFrame([data_row])
            header = not os.path.exists(DATASET_FILE)
            df.to_csv(DATASET_FILE, mode='a', header=header, index=False)
        except Exception as e:
            logger.error(f"Erro ao salvar rejeição: {e}")
    
    def save_to_watchlist(self, data_row: Dict):
        """Adiciona token à watchlist"""
        try:
            data_row['status_sniper'] = 'PENDENTE'
            data_row['added_at'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            df = pd.DataFrame([data_row])
            header = not os.path.exists(WATCHLIST_FILE)
            df.to_csv(WATCHLIST_FILE, mode='a', header=header, index=False)
            
            self.active_watchlist[data_row['mint']] = data_row
            logger.info(f"[WATCHLIST] {data_row['mint'][:8]}... adicionado")
        except Exception as e:
            logger.error(f"Erro ao salvar watchlist: {e}")
    
    def remove_from_watchlist(self, token_mint: str):
        """Remove token da watchlist"""
        if token_mint in self.active_watchlist:
            del self.active_watchlist[token_mint]
            
            try:
                if os.path.exists(WATCHLIST_FILE):
                    df = pd.read_csv(WATCHLIST_FILE)
                    df = df[df['mint'] != token_mint]
                    df.to_csv(WATCHLIST_FILE, index=False)
                    logger.info(f"[REMOVED] {token_mint[:8]}... removido da Watchlist")
            except Exception as e:
                logger.error(f"Erro ao remover da watchlist: {e}")
    
    # ==========================================
    # 📡 LISTENER WORKER
    # ==========================================
    
    async def listener_worker(self):
        """Worker que escuta WebSocket e envia para Stage 1"""
        logger.info("[LISTENER] Worker iniciado")
        
        while not self.force_restart:
            try:
                async with websockets.connect(WSS_URL) as ws:
                    await ws.send(json.dumps({
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "logsSubscribe",
                        "params": [
                            {"mentions": [PUMP_PROGRAM]},
                            {"commitment": "processed"}
                        ]
                    }))
                    
                    logger.info("[OK] Conectado ao WebSocket! Monitorando...")
                    self.last_useful_data = time.time()
                    self.backoff_seconds = 2
                    
                    while not self.force_restart:
                        try:
                            msg = await asyncio.wait_for(ws.recv(), timeout=5.0)
                            self.logs_processed += 1
                            data = json.loads(msg)
                            
                            if "params" in data:
                                self.last_useful_data = time.time()
                                logs = data["params"]["result"]["value"]["logs"]
                                sig = data["params"]["result"]["value"]["signature"]
                                
                                # Envia para Stage 1 (fila de ingestão)
                                raw_event = {
                                    'signature': sig,
                                    'logs': logs,
                                    'timestamp': time.time()
                                }
                                
                                try:
                                    self.queue_ingestion.put_nowait(raw_event)
                                except asyncio.QueueFull:
                                    # Fila 1 cheia, descarta
                                    pass
                            
                        except asyncio.TimeoutError:
                            continue
                        except Exception as e:
                            logger.error(f"Erro ao receber mensagem: {e}")
                            break
                
            except Exception as e:
                logger.error(f"Erro de conexao WebSocket: {e}")
                logger.info(f"[RECONNECT] Reconectando em {self.backoff_seconds}s...")
                if self.session:
                    asyncio.create_task(self.send_system_alert(
                        f"Erro de conexao WebSocket: {str(e)[:100]}",
                        "ERROR"
                    ))
                await asyncio.sleep(self.backoff_seconds)
                self.backoff_seconds = min(self.backoff_seconds * 2, MAX_BACKOFF_SECONDS)
    
    # ==========================================
    # 🎯 WATCHDOG E HEARTBEAT
    # ==========================================
    
    async def send_periodic_report(self):
        """Envia relatório periódico se nenhuma moeda foi adicionada à watchlist"""
        # Sempre envia relatório se não houve tokens adicionados
        if self.tokens_added_to_watchlist_period == 0:
            low_mcap_count = len(self.low_mcap_watchlist)
            
            message = (
                f"📊 <b>RELATÓRIO DE RASTREAMENTO (10 min)</b>\n\n"
                f"🔍 Tokens Rastreados: <b>{self.tokens_tracked_period}</b>\n"
                f"✅ Tokens Adicionados à Watchlist: <b>0</b>\n"
                f"📈 Taxa de Sucesso: <b>0%</b>\n"
                f"⏳ Tokens em Observação (Low MCap): <b>{low_mcap_count}</b>\n\n"
            )
            
            if self.tokens_tracked_period > 0:
                message += (
                    f"💡 <i>Sistema ativo e monitorando. Nenhum token atendeu aos critérios de graduação no período.</i>\n"
                    f"📝 <i>Verifique os logs [DEBUG] para ver motivos de rejeição.</i>\n\n"
                )
            else:
                message += (
                    f"💡 <i>Sistema ativo. Aguardando tokens na zona de graduação...</i>\n\n"
                )
            
            message += f"🔗 <a href=\"https://pump.fun\">Acessar Pump.fun</a>"
            
            await self.send_system_alert(message, "INFO")
            logger.info(f"[REPORT] Período: {self.tokens_tracked_period} tokens rastreados, {self.tokens_added_to_watchlist_period} adicionados, {low_mcap_count} em observação")
        else:
            # Se houve tokens adicionados, apenas loga (não envia relatório)
            logger.info(f"[REPORT] Período: {self.tokens_tracked_period} tokens rastreados, {self.tokens_added_to_watchlist_period} adicionados")
        
        # Reset contadores para próximo período
        self.tokens_tracked_period = 0
        self.tokens_added_to_watchlist_period = 0
    
    async def check_low_mcap_tokens(self):
        """Re-verifica tokens de baixo mcap a cada 5 minutos"""
        while not self.force_restart:
            try:
                await asyncio.sleep(300)  # 5 minutos
                
                if not self.low_mcap_watchlist:
                    continue
                
                logger.debug(f"[LOW_MCAP] Re-verificando {len(self.low_mcap_watchlist)} tokens de baixo mcap...")
                
                tokens_to_remove = []
                for mint, data in self.low_mcap_watchlist.items():
                    # Verifica se passou tempo suficiente desde última verificação
                    if time.time() - data['timestamp'] < 300:  # 5 minutos
                        continue
                    
                    # Re-consulta mcap
                    new_mcap = await self.get_market_cap_from_dexscreener(mint)
                    
                    if new_mcap:
                        if GRADUATION_ZONE_MIN <= new_mcap <= GRADUATION_ZONE_MAX:
                            # Agora está na zona! Envia para Stage 3
                            logger.info(f"[LOW_MCAP] Token entrou na zona! {mint[:8]}... (mcap: ${new_mcap/1000:.0f}k)")
                            
                            # Prepara dados para Stage 3 (simulado)
                            # Nota: Em produção, você precisaria re-obter a transação
                            # Por simplicidade, apenas remove da lista e deixa ser detectado novamente
                            tokens_to_remove.append(mint)
                        elif new_mcap > 100000:
                            # Já graduou, remove
                            tokens_to_remove.append(mint)
                        else:
                            # Ainda baixo, atualiza timestamp
                            data['timestamp'] = time.time()
                            data['mcap'] = new_mcap
                
                # Remove tokens que saíram da lista
                for mint in tokens_to_remove:
                    del self.low_mcap_watchlist[mint]
                
            except Exception as e:
                logger.error(f"Erro ao verificar low mcap tokens: {e}")
    
    async def heartbeat(self):
        """Monitora saúde do sistema, hot-reload do modelo ML e relatórios periódicos"""
        last_ml_check = time.time()
        
        while not self.force_restart:
            uptime = int(time.time() - self.start_time)
            silence = int(time.time() - self.last_useful_data)
            status = "[OK]" if silence < 30 else f"[SILENCIO] ({silence}s)"
            
            dataset_size = 0
            if os.path.exists(DATASET_FILE):
                dataset_size = os.path.getsize(DATASET_FILE) / 1024  # KB
            
            queue1_size = self.queue_ingestion.qsize()
            queue2_size = self.queue_market_analysis.qsize()
            queue3_size = self.queue_dev_investigation.qsize()
            
            # Hot-reload do modelo ML a cada 10 minutos
            if time.time() - last_ml_check > ML_HOT_RELOAD_INTERVAL:
                if self.reload_ml_model():
                    last_ml_check = time.time()
                else:
                    last_ml_check = time.time()
            
            # Relatório periódico a cada 10 minutos
            if time.time() - self.last_periodic_report_time > self.periodic_report_interval:
                await self.send_periodic_report()
                self.last_periodic_report_time = time.time()
            
            ml_status = f"ML:{self.ml_mode.upper()}" if self.ml_enabled else "ML:OFF"
            
            logger.info(
                f"[HEARTBEAT] Uptime: {uptime}s | "
                f"Logs: {self.logs_processed} | "
                f"Q1: {queue1_size} | Q2: {queue2_size} | Q3: {queue3_size} | "
                f"S1: {self.stage1_processed}/{self.stage1_rejected} | "
                f"S2: {self.stage2_processed}/{self.stage2_rejected} | "
                f"S3: {self.stage3_processed}/{self.stage3_rejected} | "
                f"Dataset: {dataset_size:.1f}KB | {ml_status} | {status}"
            )
            
            if silence > WATCHDOG_TIMEOUT:
                logger.warning("[WATCHDOG] Conexao zumbi detectada. Reiniciando...")
                if self.session:
                    asyncio.create_task(self.send_system_alert(
                        f"Watchdog ativado. Reiniciando conexao. Silencio: {silence}s",
                        "WATCHDOG"
                    ))
                self.force_restart = True
                break
            
            await asyncio.sleep(5)
    
    # ==========================================
    # 🚀 MAIN RUN
    # ==========================================
    
    async def run(self):
        """Executa o pipeline principal"""
        logger.info("="*60)
        logger.info("GRADUATION SNIPER V2 - Pipeline Multi-Estágio")
        logger.info(f"Pasta: {os.getcwd()}")
        logger.info("="*60)
        
        # Testa permissões
        try:
            with open(DATASET_FILE, "a") as f:
                f.write("")
            logger.info("[OK] Permissoes de escrita OK")
        except PermissionError:
            logger.error(f"[ERRO] PERMISSAO NEGADA para '{DATASET_FILE}'")
            return
        except Exception as e:
            logger.error(f"[ERRO] Erro: {e}")
            return
        
        self.session = aiohttp.ClientSession()
        
        # Teste de conexão Telegram (valida credenciais)
        logger.info("[STARTUP] Testando conexão Telegram...")
        test_message = "🟢 SENTINELA INICIADO v3 (Modular). Monitorando Pump.fun..."
        telegram_ok = False
        if self.notifier:
            telegram_ok = await self.notifier.send_message(test_message)
            if telegram_ok:
                logger.info("[STARTUP] ✅ Telegram OK - Credenciais válidas")
            else:
                logger.warning("[STARTUP] ⚠️ Falha ao enviar teste Telegram. Verifique credenciais.")
        else:
            logger.warning("[STARTUP] Telegram Notifier não disponível")
        
        # Envia alerta de início completo com link da Pump.fun
        start_message = (
            f"🟢 <b>RASTREAMENTO INICIADO</b>\n\n"
            f"🤖 Graduation Sniper V3 - Pipeline Multi-Estágio (Modular)\n"
            f"🧠 Modo: {self.ml_mode.upper()}\n"
            f"📊 Monitorando tokens na zona de graduação ($40k-$60k)\n"
            f"📈 Low MCap Watchlist: {len(self.low_mcap_watchlist)} tokens\n\n"
            f"🔗 <a href=\"https://pump.fun\">Acessar Pump.fun</a>\n\n"
            f"⏰ Relatórios periódicos a cada 10 minutos"
        )
        if self.notifier:
            await self.notifier.send_message(start_message)
        
        try:
            while True:
                self.force_restart = False
                self.last_useful_data = time.time()
                
                # Inicia todos os workers
                listener_task = asyncio.create_task(self.listener_worker())
                stage1_task = asyncio.create_task(self.stage1_worker())
                stage2_task = asyncio.create_task(self.stage2_worker())
                stage3_task = asyncio.create_task(self.stage3_worker())
                heartbeat_task = asyncio.create_task(self.heartbeat())
                low_mcap_checker_task = asyncio.create_task(self.check_low_mcap_tokens())
                
                # Aguarda até que force_restart seja True
                while not self.force_restart:
                    await asyncio.sleep(1)
                
                # Cancela tasks
                listener_task.cancel()
                stage1_task.cancel()
                stage2_task.cancel()
                stage3_task.cancel()
                heartbeat_task.cancel()
                low_mcap_checker_task.cancel()
                
                try:
                    await asyncio.gather(
                        listener_task, stage1_task, stage2_task, stage3_task, 
                        heartbeat_task, low_mcap_checker_task,
                        return_exceptions=True
                    )
                except:
                    pass
                
                logger.info("[RESTART] Reiniciando workers...")
                await asyncio.sleep(2)
        
        except KeyboardInterrupt:
            logger.info("\n[!] Sentinela desligada pelo usuario")
            if self.session:
                await self.send_system_alert(
                    "Sistema parado manualmente pelo usuario",
                    "STOP"
                )
        except Exception as e:
            logger.error(f"[ERRO CRITICO] {e}", exc_info=True)
            if self.session:
                await self.send_system_alert(
                    f"Erro critico: {str(e)[:200]}",
                    "ERROR"
                )
        finally:
            if self.session:
                await self.session.close()
            if self.notifier:
                await self.notifier.cleanup()


# ==========================================
# 🎬 ENTRY POINT
# ==========================================
if __name__ == "__main__":
    pipeline = PipelineManager()
    try:
        asyncio.run(pipeline.run())
    except KeyboardInterrupt:
        logger.info("\n[!] Sentinela desligada.")
    except Exception as e:
        logger.error(f"Erro fatal: {e}", exc_info=True)
