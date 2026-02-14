"""
================================================================================
🎯 BASE GRADUATION SNIPER V3 - Pipeline Multi-Estágio (EVM / Uniswap V2)
================================================================================
- Migrado de Solana (Pump.fun) para Base (L2 / EVM)
- Mantém arquitetura de pipeline assíncrono (3 estágios) + ML + Telegram
- Listener agora monitora eventos PairCreated de uma Uniswap V2 Factory na Base
================================================================================
"""

import asyncio
import json
import os
import time
import logging
from datetime import datetime
from collections import defaultdict, deque
from typing import Dict, Optional, Tuple, List

import aiohttp
import websockets
import pandas as pd
from web3 import AsyncWeb3

# Carregar variáveis de ambiente do .env (antes de usar os.getenv)
try:
    from dotenv import load_dotenv
    # Carrega o .env do diretório do script
    env_path = os.path.join(os.path.dirname(__file__), '.env')
    load_dotenv(env_path)
except ImportError:
    # Se dotenv não estiver instalado, continua sem erro
    pass
except Exception:
    # Ignora erros ao carregar .env (será logado depois quando logger estiver configurado)
    pass

from eth_abi import decode as eth_decode_abi

# Compatibilidade com diferentes versões do web3.py
# Tenta importar AsyncHTTPProvider de diferentes locais
AsyncHTTPProvider = None
try:
    from web3.providers.async_rpc import AsyncHTTPProvider
except ImportError:
    try:
        from web3.providers.async_base import AsyncHTTPProvider
    except ImportError:
        # Para web3.py 7.x+, AsyncHTTPProvider está em AsyncWeb3
        pass

# ==========================================
# ⚙️ CONFIGURAÇÕES GLOBAIS (BASE / EVM)
# ==========================================

# URLs de RPC/WSS da Base (configure no .env)
BASE_RPC_URL = os.getenv("BASE_RPC_URL", "https://mainnet.base.org")
BASE_WSS_URL = os.getenv("BASE_WSS_URL", "wss://mainnet.base.org")

# Verifica se a API key parece inválida (muito curta ou padrão)
def _check_api_key_validity(url: str) -> bool:
    """Verifica se a URL parece ter uma API key válida."""
    if "alchemy.com" in url.lower() or "infura.io" in url.lower():
        # API keys geralmente têm pelo menos 32 caracteres
        # Se a URL termina com algo muito curto, pode estar incompleta
        parts = url.split("/")
        if len(parts) > 0:
            last_part = parts[-1]
            # Remove query params se houver
            last_part = last_part.split("?")[0]
            if len(last_part) < 20:
                return False
    return True

# Avisa se a API key parece inválida (será logado depois quando logger estiver configurado)
_API_KEY_WARNING = None
if not _check_api_key_validity(BASE_RPC_URL):
    _API_KEY_WARNING = (
        f"⚠️ API Key na URL RPC parece inválida ou incompleta: {BASE_RPC_URL[:50]}...\n"
        f"Considere usar o RPC público como fallback ou verificar sua API key."
    )

# ==========================================
# 🏭 FACTORIES DA BASE (Hardcoded Fallbacks)
# ==========================================
# Uniswap V3 Factory (Base Network) - Oficial
UNISWAP_V3_FACTORY_ADDRESS = "0x33128a8fC17869897dcE68Ed026d694621f6FDfD".lower()

# Uniswap V3 Pool CREATE2 init code hash (padrão oficial)
POOL_INIT_CODE_HASH = "0xe34f199b19b2b4f47f68442619d555527d244f78a3297ea89325f843f87b8b54"

# Factories V2 (Forks) - Onde a liquidez de memecoins realmente está
SUSHISWAP_V2_FACTORY_ADDRESS = "0x71524B4f93c58fcbF659783284E38825f0622859".lower()
BASESWAP_V2_FACTORY_ADDRESS = "0xFDa619b6d20975be80A10332cD39b9a4b0FAa8BB".lower()
ALIENBASE_V2_FACTORY_ADDRESS = "0x322813Fd9A801c5507c9de605d63CEA4f2CE6c44".lower()

# Endereços do .env (opcional, usa fallbacks se não configurado)
_factory_v2_raw = os.getenv("UNISWAP_V2_FACTORY", "")
UNISWAP_V2_FACTORY_ADDRESS = _factory_v2_raw.strip().lower() if _factory_v2_raw else ""

_weth_raw = os.getenv("WETH_ADDRESS", "")
WETH_ADDRESS = _weth_raw.strip().lower() if _weth_raw else ""

# WETH padrão na Base (fallback se não configurado)
if not WETH_ADDRESS:
    WETH_ADDRESS = "0x4200000000000000000000000000000000000006".lower()

# ==========================================
# 🎯 TARGETS DE MONITORAMENTO
# ==========================================
# Dicionário que mapeia {Endereço Factory: (Tipo, Nome DEX)}
WATCH_TARGETS = {
    UNISWAP_V3_FACTORY_ADDRESS: ("v3", "Uniswap V3"),
    SUSHISWAP_V2_FACTORY_ADDRESS: ("v2", "SushiSwap"),
    BASESWAP_V2_FACTORY_ADDRESS: ("v2", "BaseSwap"),
    ALIENBASE_V2_FACTORY_ADDRESS: ("v2", "AlienBase"),
}

# Se houver uma factory V2 customizada no .env, adiciona também
if UNISWAP_V2_FACTORY_ADDRESS and UNISWAP_V2_FACTORY_ADDRESS not in WATCH_TARGETS:
    WATCH_TARGETS[UNISWAP_V2_FACTORY_ADDRESS] = ("v2", "Custom V2")

# Debug: verifica se as variáveis foram carregadas (será logado depois quando logger estiver configurado)
if not UNISWAP_V2_FACTORY_ADDRESS:
    _ENV_WARNING = f"UNISWAP_V2_FACTORY não encontrado no .env (valor bruto: '{_factory_v2_raw}')"
else:
    _ENV_WARNING = None

# Limite mínimo de liquidez inicial em WETH (ETH na Base)
# Reduzido para 0.05 ETH para aumentar sensibilidade na Base (muitas pools legítimas começam pequenas)
MIN_INITIAL_LIQUIDITY_ETH = float(os.getenv("MIN_INITIAL_LIQUIDITY_ETH", "0.05"))

# Arquivos CSV (caminhos absolutos)
BASE_DIR = os.path.dirname(os.path.dirname(__file__))
BLACKLIST_FILE = os.path.join(BASE_DIR, "blacklist_devs.csv")
WHITELIST_FILE = os.path.join(BASE_DIR, "whitelist_devs.csv")
DATASET_FILE = os.path.join(BASE_DIR, "training_dataset.csv")
WATCHLIST_FILE = os.path.join(BASE_DIR, "live_watchlist.csv")

# Watchdog
WATCHDOG_TIMEOUT = 600  # 10 minutos (eventos PoolCreated/PairCreated são esparsos)
MAX_BACKOFF_SECONDS = 64  # Exponential backoff máximo

# ML Configuration (mantido; modelo precisa ser retreinado para dados da Base)
ML_PROBABILITY_THRESHOLD = 0.70
ML_ALERT_PROBABILITY_THRESHOLD = 0.50
ML_PRE_FILTER_SCORE = 50
ML_HIGH_SCORE_FALLBACK = 80
ML_HOT_RELOAD_INTERVAL = 600

# Configurar logging com UTF-8 para suportar emojis no Windows
import sys
import io

if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

# Configura logger apenas uma vez (evita duplicação de logs)
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Remove handlers existentes para evitar duplicação
if logger.handlers:
    logger.handlers.clear()

# Desabilita propagação para evitar logs duplicados do logger root
logger.propagate = False

# Cria handlers apenas se não existirem
file_handler = logging.FileHandler("sentinel.log", encoding="utf-8")
file_handler.setLevel(logging.INFO)

console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)

formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
file_handler.setFormatter(formatter)
console_handler.setFormatter(formatter)

logger.addHandler(file_handler)
logger.addHandler(console_handler)

# Loga avisos sobre .env se necessário
if '_ENV_WARNING' in globals() and _ENV_WARNING:
    logger.warning(_ENV_WARNING)
    logger.warning(f"Verifique se o arquivo .env está em: {os.path.dirname(__file__)}")

if '_API_KEY_WARNING' in globals() and _API_KEY_WARNING:
    logger.warning(_API_KEY_WARNING)
    logger.warning(
        "💡 DICA: Para usar RPC público (sem API key), configure no .env:\n"
        "BASE_RPC_URL=https://mainnet.base.org\n"
        "BASE_WSS_URL=wss://mainnet.base.org"
    )

# Log de configuração de factories (após logger estar configurado)
logger.info(f"[CONFIG] Monitorando {len(WATCH_TARGETS)} factories: {', '.join([info[1] for info in WATCH_TARGETS.values()])}")

# Import ML Predictor
try:
    from ML_Inference import MLPredictor

    ML_AVAILABLE = True
except ImportError:
    ML_AVAILABLE = False
    logger.warning(
        "ML_Inference não disponível. Sistema operando em modo LEGADO (apenas regras). "
        "IMPORTANTE: o modelo atual foi treinado em dados Solana e deve ser retreinado para Base."
    )

# Import Telegram Notifier
try:
    from Telegram_Notifier import TelegramBot

    TELEGRAM_AVAILABLE = True
except ImportError as e:
    TELEGRAM_AVAILABLE = False
    logger.warning(
        f"Telegram_Notifier não disponível: {e}. Notificações Telegram desabilitadas."
    )


# ==========================================
# 🧠 SCORING ENGINE 2.0 (ADAPTADO PARA BASE)
# ==========================================

class ScoringEngine:
    """
    Motor de Scoring com métricas de Momentum e Segurança.
    Agora focado em:
      - Saldo do Dev em ETH
      - Nonce da carteira (tx_count)
      - Liquidez inicial em WETH
    """

    def __init__(self):
        # Em EVM, podemos futuramente registrar compras on-chain;
        # por enquanto mantemos estrutura para compatibilidade com ML.
        self.buy_events = defaultdict(deque)  # token -> deque de timestamps

    def calculate_score(
        self,
        profile: Dict,
        token_data: Dict,
        buy_pressure_1m: int = 0,
        whale_presence: bool = False,
        dev_sold_pct: float = 0.0,
        is_serial_rugger: bool = False,
    ) -> Tuple[int, List[str]]:
        """
        Calcula score 0-100 baseado em múltiplos fatores.

        Nota: vários campos são mantidos por compatibilidade com o pipeline de ML,
        mas alguns ainda serão sempre 0 até termos uma camada de captura de fluxo
        de ordens na Base.
        """

        score = 50
        reasons: List[str] = []

        # Serial Rugger (placeholder - ainda não mapeado na Base)
        if is_serial_rugger:
            return 0, ["[CRITICAL] SERIAL RUGGER DETECTED"]

        # Dev vendeu > 50% (não mapeado ainda na Base, mantido para compatibilidade)
        if dev_sold_pct > 50.0:
            return 0, ["[CRITICAL] DEV VENDEU > 50% - RUG PULL RISK"]

        # Saldo do Dev em ETH
        bal = profile.get("balance", 0.0)  # já em ETH
        if bal < 0.1:
            score -= 40
            reasons.append("Saldo Dev muito baixo (<0.1 ETH)")
        elif bal < 0.5:
            score -= 10
            reasons.append("Saldo Dev baixo (<0.5 ETH)")
        elif bal > 5.0:
            score += 25
            reasons.append("Dev com saldo alto (>5 ETH)")
        elif bal > 2.0:
            score += 10
            reasons.append("Dev com saldo razoável (>2 ETH)")

        # Nonce / tx_count (histórico da carteira)
        txs = profile.get("tx_count", 0)
        if txs == 0:
            score -= 20
            reasons.append("Carteira virgem (nonce 0)")
        elif txs < 20:
            score += 5
            reasons.append("Histórico moderado (nonce < 20)")
        elif txs > 2000:
            score -= 25
            reasons.append("Carteira com muitas txs (possível bot)")

        # Liquidez inicial em WETH
        liq_eth = token_data.get("initial_liquidity_eth", 0.0)
        if liq_eth >= 5.0:
            score += 25
            reasons.append(f"Liquidez alta ({liq_eth:.2f} WETH)")
        elif liq_eth >= 1.0:
            score += 15
            reasons.append(f"Liquidez razoável ({liq_eth:.2f} WETH)")
        elif liq_eth >= MIN_INITIAL_LIQUIDITY_ETH:
            score += 5
            reasons.append(f"Liquidez mínima ok ({liq_eth:.2f} WETH)")
        else:
            score -= 20
            reasons.append(f"Liquidez muito baixa ({liq_eth:.2f} WETH)")

        # Placeholder para buy_pressure_1m / whale_presence (ainda não implementados na Base)
        if buy_pressure_1m > 0:
            reasons.append(f"Buy pressure placeholder ({buy_pressure_1m}/min)")
        if whale_presence:
            reasons.append("Whale presence placeholder")

        return max(0, min(100, score)), reasons


# ==========================================
# 🏗️ PIPELINE MANAGER (BASE / UNISWAP V2)
# ==========================================

class PoolLifecycleManager:
    """
    Gerencia o ciclo de vida das pools usando arquivos Parquet:
      - pending_pools.parquet: pools recém-detectadas aguardando liquidez.
      - active_trades.parquet: pools com liquidez encontrada (banco de dados de lucro).

    Este gerenciador é intencionalmente desacoplado do Listener: toda
    verificação de liquidez e preço ocorre em workers de background.
    """

    def __init__(self, web3: AsyncWeb3, base_dir: str, weth_address: str):
        self.web3 = web3
        self.base_dir = base_dir
        self.weth_address = weth_address

        self.pending_path = os.path.join(base_dir, "pending_pools.parquet")
        self.active_path = os.path.join(base_dir, "active_trades.parquet")

        # Lock simples para evitar corrupção em leituras/gravações concorrentes
        self._lock = asyncio.Lock()

        # Cache de contrato WETH (para balanceOf)
        self._weth_contract = None

        self._pending_columns = [
            "pool_address",
            "token0",
            "token1",
            "factory",
            "tx_hash",
            "creation_time",
            "status",  # WAITING / DEAD / GRADUATED
        ]

        self._active_columns = [
            "pool_address",
            "liquidity_found_at",
            "entry_price",
            "current_price",
            "max_price",
            "roi_pct",
        ]

    async def _load_parquet(self, path: str, columns: List[str]) -> pd.DataFrame:
        """Carrega um Parquet em DataFrame, garantindo colunas básicas."""
        try:
            if not os.path.exists(path):
                return pd.DataFrame(columns=columns)
            df = pd.read_parquet(path, engine="pyarrow")
            # Garante que todas as colunas existam
            for col in columns:
                if col not in df.columns:
                    df[col] = None
            return df
        except Exception as e:
            logger.warning(f"[POOL] Erro ao ler {path}: {e}. Recriando DataFrame vazio.")
            return pd.DataFrame(columns=columns)

    async def _save_parquet(self, df: pd.DataFrame, path: str) -> None:
        """Salva um DataFrame em Parquet com engine pyarrow, tolerante a erros."""
        try:
            df.to_parquet(path, index=False, engine="pyarrow")
        except Exception as e:
            logger.warning(f"[POOL] Erro ao salvar {path}: {e}")

    async def add_pool(
        self,
        pool_address: str,
        token0: str,
        token1: str,
        factory: str,
        tx_hash: str,
    ) -> None:
        """
        Adiciona uma nova pool ao pending_pools.parquet (status WAITING).
        Chamado imediatamente pelo Stage 1 ao detectar um novo par/pool.
        """
        pool_address = (pool_address or "").lower()
        token0 = (token0 or "").lower()
        token1 = (token1 or "").lower()
        factory = (factory or "").lower()
        tx_hash = (tx_hash or "").lower()

        async with self._lock:
            df = await self._load_parquet(self.pending_path, self._pending_columns)

            if not df.empty and pool_address in df["pool_address"].astype(str).str.lower().values:
                # Já está rastreado
                return

            now = datetime.utcnow().isoformat()
            new_row = {
                "pool_address": pool_address,
                "token0": token0,
                "token1": token1,
                "factory": factory,
                "tx_hash": tx_hash,
                "creation_time": now,
                "status": "WAITING",
            }
            df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)
            await self._save_parquet(df, self.pending_path)

    async def _get_weth_contract(self):
        """Inicializa (se necessário) e retorna o contrato WETH ERC20."""
        if self._weth_contract is None:
            try:
                erc20_abi = [
                    {
                        "constant": True,
                        "inputs": [{"name": "_owner", "type": "address"}],
                        "name": "balanceOf",
                        "outputs": [{"name": "balance", "type": "uint256"}],
                        "stateMutability": "view",
                        "type": "function",
                    }
                ]
                self._weth_contract = self.web3.eth.contract(
                    address=self.weth_address,
                    abi=erc20_abi,
                )
            except Exception as e:
                logger.warning(f"[POOL] Erro ao inicializar contrato WETH: {e}")
                self._weth_contract = None
        return self._weth_contract

    async def _get_liquidity_eth(self, pool_address: str) -> Optional[float]:
        """Retorna a liquidez em WETH para uma pool (balanceOf(pool_address))."""
        try:
            contract = await self._get_weth_contract()
            if contract is None:
                return None
            balance_wei = await contract.functions.balanceOf(pool_address).call()
            return float(balance_wei) / 1e18
        except Exception as e:
            logger.debug(f"[POOL] Falha ao obter liquidez para {pool_address[:8]}...: {e}")
            return None

    async def check_pending_liquidity(
        self,
        target_queue: asyncio.Queue,
        min_liquidity_eth: Optional[float] = None,
        max_age_hours: int = 24,
    ) -> None:
        """
        Verifica pools WAITING em pending_pools.parquet:
          - Se liquidez > min_liquidity_eth: move para active_trades.parquet (GRADUATED) e reinjeta no Stage 3.
          - Se idade > max_age_hours e sem liquidez: marca como DEAD.
        """
        # Define threshold de liquidez: usa parâmetro, env ou constante global
        if min_liquidity_eth is None:
            try_env = os.getenv("MIN_INITIAL_LIQUIDITY_ETH")
            if try_env is not None:
                try:
                    min_liquidity_eth = float(try_env)
                except ValueError:
                    min_liquidity_eth = MIN_INITIAL_LIQUIDITY_ETH
            else:
                min_liquidity_eth = MIN_INITIAL_LIQUIDITY_ETH

        async with self._lock:
            pending = await self._load_parquet(self.pending_path, self._pending_columns)
            if pending.empty:
                return

            now = datetime.utcnow()
            # Garante tipo datetime
            pending["creation_time_dt"] = pd.to_datetime(
                pending["creation_time"], errors="coerce"
            )

            # Filtra apenas WAITING (case-insensitive)
            pending_waiting = pending[
                pending["status"].astype(str).str.upper() == "WAITING"
            ]
            logger.info(
                f"[POOL] 🕵️ Verificando liquidez de {len(pending_waiting)} pools pendentes..."
            )
            if pending_waiting.empty:
                return

            # DataFrame de ativos
            active = await self._load_parquet(self.active_path, self._active_columns)

            for idx, row in pending_waiting.iterrows():

                ct = row.get("creation_time_dt")
                if pd.isna(ct):
                    age_hours = max_age_hours + 1
                else:
                    age_hours = (now - ct.to_pydatetime()).total_seconds() / 3600.0

                pool = str(row.get("pool_address", "")).lower()
                if not pool:
                    pending.at[idx, "status"] = "DEAD"
                    continue

                # Primeiro trata idade > max_age_hours
                if age_hours > max_age_hours:
                    pending.at[idx, "status"] = "DEAD"
                    logger.info(
                        f"[POOL] ⚰️ Pool {pool[:8]}... marcada como DEAD (>{max_age_hours}h sem liquidez)."
                    )
                    continue

                # Verifica liquidez atual
                liq = await self._get_liquidity_eth(pool)
                if liq is None:
                    continue

                if liq >= min_liquidity_eth:
                    # Graduada para active_trades
                    pending.at[idx, "status"] = "GRADUATED"
                    now_iso = now.isoformat()
                    new_active = {
                        "pool_address": pool,
                        "liquidity_found_at": now_iso,
                        "entry_price": None,
                        "current_price": None,
                        "max_price": None,
                        "roi_pct": None,
                    }
                    active = pd.concat(
                        [active, pd.DataFrame([new_active])], ignore_index=True
                    )
                    logger.info(
                        f"[POOL] 💧 Liquidez detectada em {pool[:8]}...: {liq:.4f} ETH. "
                        "Movida para active_trades."
                    )

                    # Reinjeção no pipeline (Stage 3) para análise completa
                    tx_hash = str(row.get("tx_hash") or "").lower()
                    if not tx_hash:
                        logger.warning(
                            f"[POOL] Pool {pool[:8]}... graduada sem tx_hash. "
                            "Ignorando reinjeção em Stage 3 para evitar falha na busca do dev."
                        )
                    else:
                        event_data = {
                            "pair_address": pool,
                            "token0": str(row.get("token0") or "").lower(),
                            "token1": str(row.get("token1") or "").lower(),
                            "initial_liquidity_eth": liq,
                            "tx_hash": tx_hash,
                            "timestamp": datetime.utcnow().timestamp(),
                            "dex_name": "Unknown",
                            "factory_address": str(row.get("factory") or "").lower(),
                            "is_delayed_analysis": True,
                        }
                        try:
                            await target_queue.put(event_data)
                            logger.info(
                                f"[POOL] 🔁 Pool {pool[:8]}... reinjetada no Stage 3 "
                                "(análise atrasada)."
                            )
                        except Exception as e:
                            logger.warning(
                                f"[POOL] Falha ao reinjetar pool {pool[:8]}... no Stage 3: {e}"
                            )

            # Salva atualizações
            pending.drop(columns=["creation_time_dt"], inplace=True, errors="ignore")
            await self._save_parquet(pending, self.pending_path)
            await self._save_parquet(active, self.active_path)

    async def _fetch_price(self, pool_address: str) -> Optional[float]:
        """
        Placeholder para busca de preço atual da pool.
        TODO: integrar DexScreener ou leitura on-chain.
        """
        try:
            # MVP: ainda não integrado. Apenas loga e retorna None.
            logger.debug(f"[POOL] _fetch_price placeholder para {pool_address[:8]}...")
            return None
        except Exception as e:
            logger.debug(f"[POOL] Falha em _fetch_price: {e}")
            return None

    async def update_prices(self) -> None:
        """
        Atualiza preços/ROI das pools em active_trades.parquet.
        MVP: estrutura pronta, mas _fetch_price ainda é placeholder.
        """
        async with self._lock:
            active = await self._load_parquet(self.active_path, self._active_columns)
            if active.empty:
                return

            updated = False
            for idx, row in active.iterrows():
                pool = str(row.get("pool_address", "")).lower()
                if not pool:
                    continue

                price = await self._fetch_price(pool)
                if price is None:
                    continue

                # Atualiza preços e ROI (MVP: assume entry_price já setado em algum momento)
                entry = row.get("entry_price")
                max_price = row.get("max_price")

                active.at[idx, "current_price"] = price
                if max_price is None or price > max_price:
                    active.at[idx, "max_price"] = price

                if entry not in (None, 0):
                    roi_pct = (price - entry) / entry * 100.0
                    active.at[idx, "roi_pct"] = roi_pct

                updated = True

            if updated:
                await self._save_parquet(active, self.active_path)


class PipelineManager:
    """Gerenciador de Pipeline Multi-Estágio para a rede Base (EVM)."""

    def __init__(self):
        self.blacklist = set()
        self.whitelist = set()
        self.session: Optional[aiohttp.ClientSession] = None
        self.brain = ScoringEngine()
        
        # Flag para indicar se deve usar RPC público como fallback
        self.use_public_rpc_fallback = False
        self.original_rpc_url = BASE_RPC_URL
        self.original_wss_url = BASE_WSS_URL
        self.current_wss_url = BASE_WSS_URL  # URL WSS atual (pode mudar para RPC público)

        # Web3 (HTTP) para chamadas de leitura
        # Compatibilidade com diferentes versões do web3.py
        if AsyncHTTPProvider is not None:
            # web3.py 6.x e anteriores
            self.web3 = AsyncWeb3(AsyncHTTPProvider(BASE_RPC_URL))
        else:
            # web3.py 7.x+ - AsyncHTTPProvider está dentro de AsyncWeb3
            self.web3 = AsyncWeb3(AsyncWeb3.AsyncHTTPProvider(BASE_RPC_URL))

        # Gerenciador de ciclo de vida de pools (Parquet)
        self.pool_manager = PoolLifecycleManager(self.web3, BASE_DIR, WETH_ADDRESS)

        # ==========================================
        # 🎯 PIPELINE DE 3 FILAS
        # ==========================================
        self.queue_ingestion = asyncio.Queue(maxsize=10000)  # Stage 1
        self.queue_market_analysis = asyncio.Queue(maxsize=2000)  # Stage 2
        self.queue_dev_investigation = asyncio.Queue(maxsize=500)  # Stage 3

        # Telegram Notifier
        if TELEGRAM_AVAILABLE:
            self.notifier = TelegramBot()
        else:
            self.notifier = None
            logger.warning(
                "[TELEGRAM] Notificador não disponível. Alertas Telegram desabilitados."
            )

        # Watchlist ativa (par -> dados)
        self.active_watchlist: Dict[str, Dict] = {}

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
        self.tokens_tracked_period = 0  # Contador no Stage 1 (todos os pares detectados)
        self.tokens_analyzed_period = 0  # Contador no Stage 3 (pares analisados profundamente)
        self.tokens_added_to_watchlist_period = 0
        self.last_periodic_report_time = time.time()
        self.periodic_report_interval = 600

        # RPC Rate Limiting
        self.rpc_call_delay = 0.1  # 100ms entre chamadas
        self.rpc_rate_limit_reset = time.time()
        self.rpc_call_count = 0
        self.last_rpc_call = 0.0

        # Caches e Trackers
        self.market_cap_cache: Dict[str, Tuple[float, float]] = {}
        self.volume_tracker: Dict[str, deque] = defaultdict(deque)
        self.dev_token_history: Dict[str, List[Dict]] = {}
        self.tokens_seen: Dict[str, float] = {}
        self.low_mcap_watchlist: Dict[str, Dict] = {}
        
        # Mapeia subscription IDs para factories (para rastrear origem dos logs)
        # {subscription_id: (factory_address, version, dex_name)}
        self.subscription_map: Dict[str, Tuple[str, str, str]] = {}

        # ML
        self.ml_predictor = None
        self.ml_enabled = False
        self.ml_model_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "sniper_model.joblib"
        )
        self.ml_model_mtime = 0
        self.ml_mode = "legacy"
        if ML_AVAILABLE:
            self._load_ml_model()

        # Inicializa arquivos CSV / memórias
        self.initialize_csv_files()
        self.load_intelligence()
        self.load_watchlist()

    # ==========================================
    # 🧠 ML MODEL MANAGEMENT
    # ==========================================

    def _load_ml_model(self):
        """Carrega modelo ML com fallback para modo legado."""
        try:
            if os.path.exists(self.ml_model_path):
                try:
                    self.ml_predictor = MLPredictor(self.ml_model_path)
                    if self.ml_predictor.model_loaded:
                        self.ml_enabled = True
                        self.ml_mode = "hybrid"
                        self.ml_model_mtime = os.path.getmtime(self.ml_model_path)
                        logger.info(
                            "[ML] Modelo carregado com sucesso (TREINADO EM SOLANA). "
                            "Recomenda-se retreinar para dados da Base."
                        )
                    else:
                        logger.warning("[ML] Falha ao carregar modelo. Modo LEGADO.")
                        self.ml_enabled = False
                        self.ml_mode = "legacy"
                except Exception as ml_error:
                    # Erro específico do modelo (compatibilidade de versão, StringDtype, etc)
                    # Não loga como ERROR para evitar spam - apenas WARNING
                    error_msg = str(ml_error)
                    if "StringDtype" in error_msg:
                        logger.warning(
                            "[ML] Erro de compatibilidade ao carregar modelo (StringDtype). "
                            "Modo LEGADO será usado. Considere retreinar o modelo."
                        )
                    else:
                        logger.warning(
                            f"[ML] Erro ao carregar modelo: {error_msg[:100]}. "
                            "Modo LEGADO será usado."
                        )
                    self.ml_enabled = False
                    self.ml_mode = "legacy"
            else:
                logger.info("[ML] Modelo não encontrado. Modo LEGADO (apenas regras).")
                self.ml_enabled = False
                self.ml_mode = "legacy"
        except Exception as e:
            # Apenas loga se for um erro inesperado (não relacionado ao modelo)
            logger.error(f"[ML] Erro inesperado ao carregar modelo: {e}. Modo LEGADO.")
            self.ml_enabled = False
            self.ml_mode = "legacy"

    def reload_ml_model(self):
        """Hot-reload do modelo ML."""
        try:
            if os.path.exists(self.ml_model_path):
                current_mtime = os.path.getmtime(self.ml_model_path)
                if current_mtime > self.ml_model_mtime:
                    logger.info("🧠 Novo modelo ML detectado. Recarregando...")
                    self._load_ml_model()
                    if self.ml_enabled:
                        model_date = datetime.fromtimestamp(current_mtime).strftime(
                            "%Y-%m-%d %H:%M:%S"
                        )
                        logger.info(
                            f"🧠 Modelo ML recarregado com sucesso (treinado em: {model_date})"
                        )
                    return True
        except Exception as e:
            logger.error(f"[ML] Erro ao recarregar modelo: {e}")
        return False

    def get_model_training_date(self) -> str:
        try:
            if os.path.exists(self.ml_model_path):
                mtime = os.path.getmtime(self.ml_model_path)
                return datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            pass
        return "N/A"

    # ==========================================
    # 📂 CSV / MEMÓRIA
    # ==========================================

    def initialize_csv_files(self):
        """Cria arquivos CSV se não existirem."""
        if not os.path.exists(BLACKLIST_FILE):
            df = pd.DataFrame(columns=["dev_wallet"])
            df.to_csv(BLACKLIST_FILE, index=False)
            logger.info(f"Arquivo criado: {BLACKLIST_FILE}")

        if not os.path.exists(WHITELIST_FILE):
            df = pd.DataFrame(columns=["dev_wallet"])
            df.to_csv(WHITELIST_FILE, index=False)
            logger.info(f"Arquivo criado: {WHITELIST_FILE}")

        if not os.path.exists(DATASET_FILE):
            df = pd.DataFrame(
                columns=[
                    "timestamp",
                    "pair_address",
                    "token_address",
                    "dev_wallet",
                    "balance",
                    "tx_count",
                    "score",
                    "initial_liquidity_eth",
                    "buy_pressure_1m",
                    "whale_presence",
                    "dev_sold_pct",
                    "motivos",
                    "rejected_at_stage",
                    "is_serial_rugger",
                    "dev_tokens_created_24h",
                    "dev_tokens_dead_24h",
                    "ml_probability",
                    "ml_recommendation",
                    "dex_name",
                    "factory_address",
                    "potential",
                    "tx_count_45s",
                    "volume_estimated_45s",
                ]
            )
            df.to_csv(DATASET_FILE, index=False)
            logger.info(f"Arquivo criado: {DATASET_FILE}")

        if not os.path.exists(WATCHLIST_FILE):
            df = pd.DataFrame(
                columns=[
                    "timestamp",
                    "pair_address",
                    "token_address",
                    "dev_wallet",
                    "balance",
                    "tx_count",
                    "score",
                    "initial_liquidity_eth",
                    "buy_pressure_1m",
                    "whale_presence",
                    "dev_sold_pct",
                    "motivos",
                    "status_sniper",
                    "added_at",
                    "dex_name",
                    "factory_address",
                    "potential",
                    "tx_count_45s",
                    "volume_estimated_45s",
                ]
            )
            df.to_csv(WATCHLIST_FILE, index=False)
            logger.info(f"Arquivo criado: {WATCHLIST_FILE}")

    def load_intelligence(self):
        """Carrega blacklist/whitelist."""
        if os.path.exists(BLACKLIST_FILE):
            try:
                df = pd.read_csv(BLACKLIST_FILE)
                if "dev_wallet" in df.columns and len(df) > 0:
                    self.blacklist = set(a.lower() for a in df["dev_wallet"].tolist())
            except Exception as e:
                logger.warning(f"Erro ao carregar blacklist: {e}")

        if os.path.exists(WHITELIST_FILE):
            try:
                df = pd.read_csv(WHITELIST_FILE)
                if "dev_wallet" in df.columns and len(df) > 0:
                    self.whitelist = set(a.lower() for a in df["dev_wallet"].tolist())
            except Exception as e:
                logger.warning(f"Erro ao carregar whitelist: {e}")

        logger.info(
            f"Memória carregada: {len(self.blacklist)} blacklist | {len(self.whitelist)} whitelist"
        )

    def load_watchlist(self):
        """Carrega watchlist ativa."""
        if os.path.exists(WATCHLIST_FILE):
            try:
                # Tenta ler com tratamento de erros mais tolerante
                df = pd.read_csv(WATCHLIST_FILE, on_bad_lines='skip', engine='python')
                for _, row in df.iterrows():
                    pair = str(row.get("pair_address", "")).lower()
                    if pair and pair != "nan":
                        self.active_watchlist[pair] = row.to_dict()
            except Exception as e:
                logger.warning(f"Erro ao carregar watchlist: {e}")
                # Se o arquivo está corrompido, tenta recriar
                try:
                    logger.info("Tentando recriar watchlist com estrutura correta...")
                    backup_file = WATCHLIST_FILE + ".backup"
                    if os.path.exists(WATCHLIST_FILE):
                        import shutil
                        shutil.copy2(WATCHLIST_FILE, backup_file)
                        logger.info(f"Backup criado: {backup_file}")
                    # Recria o arquivo com estrutura correta
                    self.initialize_csv_files()
                except Exception as e2:
                    logger.error(f"Erro ao recriar watchlist: {e2}")

        logger.info(f"Watchlist carregada: {len(self.active_watchlist)} pares")

    # ==========================================
    # 📱 TELEGRAM (delegado)
    # ==========================================

    async def send_telegram_alert(self, token_data: Dict):
        if self.notifier:
            await self.notifier.send_token_alert(token_data)

    async def send_system_alert(self, message: str, alert_type: str = "INFO"):
        if not self.notifier:
            return
        if not message.startswith("<"):
            emoji_map = {
                "START": "🟢",
                "WATCHDOG": "⚠️",
                "ERROR": "❌",
                "STOP": "🛑",
                "INFO": "ℹ️",
            }
            emoji = emoji_map.get(alert_type, "ℹ️")
            formatted_message = f"{emoji} <b>{alert_type}: {message}</b>"
        else:
            formatted_message = message
        await self.notifier.send_message(formatted_message)

    # ==========================================
    # 🔍 STAGE 1: INGESTÃO (PAIR CREATED)
    # ==========================================

    def _compute_v3_pool_address(self, factory: str, token0: str, token1: str, fee: int) -> str:
        """
        Calcula o endereço da pool Uniswap V3 via CREATE2.
        Salt = keccak256(abi.encode(token0, token1, fee)).
        address = keccak256(0xff ++ factory ++ salt ++ init_code_hash)[12:].
        """
        def _norm(s: str) -> str:
            s = (s or "").strip().lower()
            if s.startswith("0x"):
                s = s[2:]
            return s.zfill(40)

        factory_b = bytes.fromhex(_norm(factory))
        init_b = bytes.fromhex(POOL_INIT_CODE_HASH.lower().replace("0x", "").zfill(64))

        t0 = AsyncWeb3.to_checksum_address("0x" + _norm(token0))
        t1 = AsyncWeb3.to_checksum_address("0x" + _norm(token1))
        salt_h = self.web3.solidity_keccak(
            ["address", "address", "uint24"],
            [t0, t1, fee],
        )
        salt_b = bytes.fromhex(salt_h.hex().replace("0x", "").zfill(64)) if hasattr(salt_h, "hex") else bytes(salt_h)

        payload = b"\xff" + factory_b + salt_b + init_b
        h = self.web3.keccak(payload)
        raw = h.hex() if hasattr(h, "hex") else h.hex()
        addr_hex = raw.replace("0x", "").zfill(64)[-40:]
        return AsyncWeb3.to_checksum_address("0x" + addr_hex)

    def _manual_decode_v3(self, data_bytes) -> Tuple[Optional[int], Optional[int], Optional[str]]:
        """
        Decodificador manual e tolerante para payload de PoolCreated V3.

        - Interpreta sempre os primeiros 32 bytes como uint24 (fee) com padding.
        - Próximos 32 bytes como int24 (tickSpacing) com padding e sinal.
        - Se houver bytes após o offset 64, tenta extrair o endereço da pool
          usando os últimos 20 bytes.

        Nunca levanta exceção; em caso de erro retorna (None, None, None).
        """
        try:
            # Garante formato bytes
            if isinstance(data_bytes, str):
                hex_str = data_bytes[2:] if data_bytes.startswith("0x") else data_bytes
                data = bytes.fromhex(hex_str)
            else:
                data = bytes(data_bytes)

            if len(data) < 64:
                return None, None, None

            # 0..32 -> fee (uint24 com padding)
            fee_bytes = data[0:32]
            # 32..64 -> tickSpacing (int24 com padding)
            tick_bytes = data[32:64]

            fee = int.from_bytes(fee_bytes, byteorder="big", signed=False)
            tick_spacing = int.from_bytes(tick_bytes, byteorder="big", signed=True)

            pool_address: Optional[str] = None
            # Se há bytes após 64, tenta extrair endereço da pool
            if len(data) > 64:
                # Se há pelo menos 20 bytes após o offset 64, usa os últimos 20 como endereço
                if len(data) - 64 >= 20:
                    tail = data[-20:]
                    hex_addr = tail.hex()
                    try:
                        pool_address = AsyncWeb3.to_checksum_address("0x" + hex_addr)
                    except Exception:
                        pool_address = "0x" + hex_addr

            return fee, tick_spacing, pool_address
        except Exception as e:
            logger.debug(f"[STAGE1] Falha em _manual_decode_v3: {e}")
            return None, None, None

    async def stage1_process(self, raw_event: Dict):
        """
        Stage 1: decodifica logs PairCreated (V2) ou PoolCreated (V3) e extrai:
          - token0, token1, pair/pool_address, tx_hash, block_number, version, dex_name
        Identifica a fonte usando WATCH_TARGETS e adiciona dex_name ao evento.
        Tokens novos (sem histórico) passam automaticamente para Stage 2.
        """
        try:
            self.tokens_tracked_period += 1  # Conta tudo que chega do Listener (mesmo se rejeitado depois)
            log = raw_event.get("log", {})
            tx_hash = log.get("transactionHash", "")
            log_address = log.get("address", "").lower()
            
            # Converte block_number corretamente (pode vir como hex string ou int)
            block_number_raw = log.get("blockNumber", 0)
            if isinstance(block_number_raw, str):
                # Se for hex string, converte para int
                block_number = int(block_number_raw, 16) if block_number_raw.startswith("0x") else int(block_number_raw)
            else:
                block_number = int(block_number_raw) if block_number_raw else 0

            # Obtém informações de origem do raw_event (vindas do listener)
            dex_name = raw_event.get("dex_name", "Unknown")
            version = raw_event.get("version", "v2")
            factory_address = raw_event.get("factory_address", log_address)
            
            # Valida se temos informações mínimas
            if not dex_name or not version:
                # Fallback: tenta identificar usando WATCH_TARGETS
                factory_info = WATCH_TARGETS.get(log_address)
                if factory_info:
                    version, dex_name = factory_info
                    factory_address = log_address
                else:
                    self.stage1_rejected += 1
                    logger.warning(f"[STAGE1] ❌ Rejeitado (Factory desconhecida): {log_address[:10]}...")
                    return
            
            is_v3 = (version == "v3")
            is_v2 = (version == "v2")

            topics = log.get("topics", [])
            data_hex = log.get("data", "0x")

            if len(topics) < 3:
                self.stage1_rejected += 1
                logger.warning(f"[STAGE1] ❌ Rejeitado (Tópicos insuficientes): {len(topics)} < 3 | TX: {tx_hash[:10]}...")
                return

            # topics[1] = token0, topics[2] = token1 (indexed address em ambos V2 e V3)
            token0 = ("0x" + topics[1][-40:]).lower()
            token1 = ("0x" + topics[2][-40:]).lower()

            # Focamos apenas em pares contra WETH
            if WETH_ADDRESS and WETH_ADDRESS not in (token0, token1):
                self.stage1_rejected += 1
                logger.info(f"[STAGE1] ❌ Rejeitado (Não é WETH): {token0} / {token1}")
                return

            if is_v3:
                # V3: PoolCreated(address token0, address token1, uint24 fee, int24 tickSpacing, address pool)
                # Em alguns L2 (ex.: Base) o data pode ter tamanhos variados; usamos decodificação manual tolerante.
                data_bytes = bytes.fromhex(data_hex[2:]) if data_hex.startswith("0x") else bytes()

                fee, tick_spacing, pool_address = self._manual_decode_v3(data_bytes)

                if fee is None:
                    # Payload ilegível para V3, rejeita sem crashar
                    self.stage1_rejected += 1
                    logger.warning(
                        f"[STAGE1] ❌ Rejeitado (V3 payload inválido): {len(data_bytes)} bytes | TX: {tx_hash[:10]}..."
                    )
                    return

                # Se o endereço não veio no payload, calcula via CREATE2
                if pool_address is None:
                    try:
                        pool_address = self._compute_v3_pool_address(log_address, token0, token1, fee)
                        logger.info(
                            f"[STAGE1] 🧮 Endereço V3 Calculado (CREATE2): {pool_address[:8]}... (fee: {fee})"
                        )
                    except Exception as e:
                        self.stage1_rejected += 1
                        logger.warning(
                            f"[STAGE1] ❌ Rejeitado (falha CREATE2 V3): TX {tx_hash[:10]}... | Erro: {e}"
                        )
                        return

                pool_address = pool_address.lower()
                logger.info(f"[STAGE1] Nova Pool V3 Detectada ({dex_name}): {pool_address[:8]}... (fee: {fee})")

                # Persiste imediatamente no PoolLifecycleManager (arquitetura non-blocking)
                try:
                    await self.pool_manager.add_pool(pool_address, token0, token1, factory_address, tx_hash)
                except Exception as e:
                    logger.warning(f"[POOL] Falha ao registrar pool V3 em pending_pools: {e}")

                event_data = {
                    "pair_address": pool_address,  # Mantém nome "pair_address" para compatibilidade
                    "token0": token0,
                    "token1": token1,
                    "tx_hash": tx_hash,
                    "block_number": block_number,
                    "timestamp": time.time(),
                    "version": "v3",
                    "fee": fee,
                    "dex_name": dex_name,  # Nome do DEX (ex: "Uniswap V3")
                    "factory_address": factory_address,  # Endereço da factory de origem
                }
            else:
                # V2: PairCreated(address token0, address token1, address pair, uint256)
                # data = abi.encode(pair, uint256)
                data_bytes = bytes.fromhex(data_hex[2:]) if data_hex.startswith("0x") else bytes()
                if len(data_bytes) < 64:
                    self.stage1_rejected += 1
                    logger.warning(f"[STAGE1] ❌ Rejeitado (V2 data insuficiente): {len(data_bytes)} bytes < 64 | TX: {tx_hash[:10]}...")
                    return
                decoded = eth_decode_abi(["address", "uint256"], data_bytes)
                pair_address = decoded[0].lower()
                
                logger.info(f"[STAGE1] Novo Par V2 Detectado ({dex_name}): {pair_address[:8]}...")

                # Persiste imediatamente no PoolLifecycleManager (arquitetura non-blocking)
                try:
                    await self.pool_manager.add_pool(pair_address, token0, token1, factory_address, tx_hash)
                except Exception as e:
                    logger.warning(f"[POOL] Falha ao registrar pool V2 em pending_pools: {e}")
                
                event_data = {
                    "pair_address": pair_address,
                    "token0": token0,
                    "token1": token1,
                    "tx_hash": tx_hash,
                    "block_number": block_number,
                    "timestamp": time.time(),
                    "version": "v2",
                    "dex_name": dex_name,  # Nome do DEX (ex: "SushiSwap", "BaseSwap")
                    "factory_address": factory_address,  # Endereço da factory de origem
                }

            # Backpressure
            if self.queue_market_analysis.qsize() > 1500:
                self.stage1_rejected += 1
                pair_or_pool = event_data.get("pair_address", "")[:8]
                logger.warning(f"[STAGE1] ❌ Rejeitado (Fila cheia): {pair_or_pool}... | queue size > 1500")
                return

            await self.queue_market_analysis.put(event_data)
            self.stage1_processed += 1

        except Exception as e:
            self.stage1_rejected += 1
            logger.error(f"Erro no Stage 1: {e}", exc_info=True)

    async def stage1_worker(self):
        logger.info("[STAGE1] Worker iniciado (Ingestão PairCreated V2 + PoolCreated V3)")
        while not self.force_restart:
            try:
                raw_event = await asyncio.wait_for(self.queue_ingestion.get(), timeout=1.0)
                await self.stage1_process(raw_event)
                self.queue_ingestion.task_done()
            except asyncio.TimeoutError:
                continue
            except Exception as e:
                logger.error(f"Erro no stage1_worker: {e}", exc_info=True)

    # ==========================================
    # 📊 STAGE 2: ANÁLISE DE LIQUIDEZ
    # ==========================================

    async def get_initial_liquidity_eth(self, pair_address: str, token0: str, token1: str, version: str = "v2") -> float:
        """
        Consulta a liquidez em WETH usando APENAS balanceOf(WETH) no endereço do par/pool.
        Método UNIVERSAL que funciona para V2 e V3.
        
        Args:
            pair_address: Endereço do par (V2) ou pool (V3)
            token0: Endereço do token0 (não usado, mantido para compatibilidade)
            token1: Endereço do token1 (não usado, mantido para compatibilidade)
            version: "v2" ou "v3" (não usado, mantido para compatibilidade)
        """
        try:
            # WETH na Base: 0x4200000000000000000000000000000000000006
            weth_address = WETH_ADDRESS or "0x4200000000000000000000000000000000000006"
            
            # ABI ERC20 padrão para balanceOf
            erc20_abi = [
                {
                    "constant": True,
                    "inputs": [{"name": "_owner", "type": "address"}],
                    "name": "balanceOf",
                    "outputs": [{"name": "balance", "type": "uint256"}],
                    "type": "function"
                }
            ]
            
            # Instancia contrato WETH e consulta balanceOf do par/pool
            weth_contract = self.web3.eth.contract(address=weth_address, abi=erc20_abi)
            balance_wei = await weth_contract.functions.balanceOf(pair_address).call()
            
            # Converte de Wei para ETH
            liquidity_eth = float(balance_wei) / 1e18
            
            return liquidity_eth
            
        except Exception as e:
            logger.debug(f"Erro ao obter liquidez inicial (balanceOf WETH): {e}")
            return 0.0

    async def stage2_process(self, event_data: Dict):
        """
        Stage 2: verifica liquidez inicial do par/pool recém-criado.
        - Se liquidez em WETH < MIN_INITIAL_LIQUIDITY_ETH, descarta (mas pool já está no Parquet).
        - Suporta V2 e V3.
        """
        try:
            pair_address = event_data["pair_address"]
            token0 = event_data["token0"]
            token1 = event_data["token1"]
            version = event_data.get("version", "v2")

            initial_liq_eth = await self.get_initial_liquidity_eth(
                pair_address, token0, token1, version
            )

            if initial_liq_eth < MIN_INITIAL_LIQUIDITY_ETH:
                self.stage2_rejected += 1
                logger.info(
                    f"[STAGE2] ⏳ {pair_address[:8]}... | Liq: {initial_liq_eth:.4f} ETH | "
                    f"Enviado para o Laboratório (Parquet)"
                )
                return

            # Prepara evento para Stage 3
            stage3_data = {
                **event_data,
                "initial_liquidity_eth": initial_liq_eth,
            }

            if self.queue_dev_investigation.qsize() > 400:
                self.stage2_rejected += 1
                logger.warning(
                    f"[STAGE2] ❌ Rejeitado (Fila Stage 3 cheia): {pair_address[:8]}... | "
                    f"Liq: {initial_liq_eth:.4f} ETH"
                )
                return

            await self.queue_dev_investigation.put(stage3_data)
            self.stage2_processed += 1

        except Exception as e:
            self.stage2_rejected += 1
            logger.error(f"Erro no Stage 2: {e}", exc_info=True)

    async def stage2_worker(self):
        logger.info("[STAGE2] Worker iniciado (Análise de Liquidez)")
        while not self.force_restart:
            try:
                event_data = await asyncio.wait_for(
                    self.queue_market_analysis.get(), timeout=1.0
                )
                await self.stage2_process(event_data)
                self.queue_market_analysis.task_done()
            except asyncio.TimeoutError:
                continue
            except Exception as e:
                logger.error(f"Erro no stage2_worker: {e}", exc_info=True)

    # ==========================================
    # 🕵️ STAGE 3: INVESTIGAÇÃO DO DEV / SCORE / ML
    # ==========================================

    async def get_dev_profile(self, dev_wallet: str) -> Dict:
        """Obtém dados básicos do dev na Base."""
        try:
            bal_wei = await self.web3.eth.get_balance(dev_wallet)
            tx_count = await self.web3.eth.get_transaction_count(dev_wallet)
            balance_eth = float(bal_wei) / 1e18
            return {"balance": balance_eth, "tx_count": tx_count}
        except Exception as e:
            logger.debug(f"Erro ao obter perfil do dev: {e}")
            return {"balance": 0.0, "tx_count": 0}

    async def check_honeypot(self, token_address: str) -> bool:
        """
        Placeholder para verificação de honeypot na Base.
        TODO: implementar lógica real (simular compra/venda via RPC).
        """
        logger.debug(f"[HONEYPOT] Placeholder para token {token_address[:8]}...")
        return False

    async def validate_pair_potential(self, pair_address: str, creation_block: int, wait_seconds: int = 45) -> Tuple[str, int, float]:
        """
        Wait & Sniff: Aguarda e valida o potencial de um par recém-criado.
        
        Args:
            pair_address: Endereço do par/pool
            creation_block: Bloco onde o par foi criado
            wait_seconds: Tempo de espera antes de validar (padrão 45s)
        
        Returns:
            Tuple[potencial, tx_count, volume_estimated]
            - potencial: "ALTO", "MÉDIO", ou "LIXO"
            - tx_count: Número de transações detectadas
            - volume_estimated: Volume estimado em ETH
        """
        try:
            # 1. Aguarda o período de "sniff"
            logger.info(f"[STAGE3] ⏳ Aguardando {wait_seconds}s para validar potencial do par {pair_address[:8]}...")
            await asyncio.sleep(wait_seconds)
            
            # 2. Obtém bloco atual
            current_block = await self.web3.eth.block_number
            blocks_to_check = min(current_block - creation_block, 50)  # Limita a 50 blocos
            
            if blocks_to_check <= 0:
                logger.debug(f"[STAGE3] Par muito recente. Blocos desde criação: {blocks_to_check}")
                return "LIXO", 0, 0.0
            
            # 3. Consulta logs de Swap do par (tópico Swap)
            # Tópico Swap para V2: Swap(address indexed sender, uint amount0In, uint amount1In, uint amount0Out, uint amount1Out, address indexed to)
            # Tópico Swap para V3: Swap(address indexed sender, address indexed recipient, int256 amount0, int256 amount1, uint160 sqrtPriceX96, uint128 liquidity, int24 tick)
            try:
                # Calcula tópico Swap V2 (mais comum)
                swap_signature_v2 = "Swap(address,uint256,uint256,uint256,uint256,address)"
                swap_topic_bytes_v2 = self.web3.keccak(text=swap_signature_v2)
                
                # Converte para hex corretamente
                if hasattr(swap_topic_bytes_v2, 'hex'):
                    swap_topic_v2 = swap_topic_bytes_v2.hex()
                elif isinstance(swap_topic_bytes_v2, bytes):
                    swap_topic_v2 = "0x" + swap_topic_bytes_v2.hex()
                else:
                    swap_topic_v2 = str(swap_topic_bytes_v2)
                    if not swap_topic_v2.startswith("0x"):
                        swap_topic_v2 = "0x" + swap_topic_v2
                
                # Valida formato
                if not swap_topic_v2.startswith("0x") or len(swap_topic_v2) != 66:
                    logger.warning(f"[STAGE3] Tópico Swap inválido. Usando fallback (tx_count).")
                    raise ValueError("Invalid swap topic")
                
                # Consulta logs de Swap do par nos últimos blocos
                from_block = max(creation_block, current_block - blocks_to_check)
                to_block = current_block
                
                swap_logs = await self.web3.eth.get_logs({
                    "address": pair_address,
                    "topics": [swap_topic_v2],
                    "fromBlock": from_block,
                    "toBlock": to_block
                })
                
                tx_count = len(swap_logs)
                
                # 4. Estima volume (soma dos valores de Swap)
                volume_estimated = 0.0
                for log in swap_logs:
                    try:
                        # Tenta extrair valores do log (dados não-indexados)
                        data = log.get("data", "0x")
                        if len(data) > 2:
                            # Decodifica: amount0In, amount1In, amount0Out, amount1Out (cada um é uint256 = 32 bytes)
                            data_bytes = bytes.fromhex(data[2:])
                            if len(data_bytes) >= 128:  # 4 * 32 bytes
                                amounts = eth_decode_abi(["uint256", "uint256", "uint256", "uint256"], data_bytes)
                                # Soma entradas e saídas (em WETH, assumindo que um dos tokens é WETH)
                                total_wei = sum(amounts)
                                volume_estimated += float(total_wei) / 1e18
                    except Exception:
                        # Se falhar ao decodificar, conta apenas a transação
                        pass
                
                # 5. Classifica potencial
                if tx_count > 15 or volume_estimated > 2.0:
                    potencial = "ALTO"
                elif tx_count > 5:
                    potencial = "MÉDIO"
                else:
                    potencial = "LIXO"
                
                logger.info(
                    f"[STAGE3] 📊 Potencial validado: {potencial} | "
                    f"TXs: {tx_count} | Volume estimado: {volume_estimated:.3f} ETH"
                )
                
                return potencial, tx_count, volume_estimated
                
            except Exception as e:
                logger.warning(f"[STAGE3] Erro ao consultar logs de Swap: {e}. Usando fallback (tx_count).")
                
                # Fallback: usa transaction count do par (menos preciso, mas funciona)
                try:
                    tx_count = await self.web3.eth.get_transaction_count(pair_address)
                    # Se o par foi criado recentemente, tx_count pode ser baixo mesmo com atividade
                    # Usa heurística: se tx_count > 5, considera MÉDIO
                    if tx_count > 15:
                        return "ALTO", tx_count, 0.0
                    elif tx_count > 5:
                        return "MÉDIO", tx_count, 0.0
                    else:
                        return "LIXO", tx_count, 0.0
                except Exception:
                    return "LIXO", 0, 0.0
                    
        except Exception as e:
            logger.error(f"[STAGE3] Erro ao validar potencial: {e}")
            return "LIXO", 0, 0.0

    async def stage3_process(self, stage2_data: Dict):
        """
        Stage 3:
          - Identifica o dev (criador da tx que originou PairCreated)
          - Calcula score via ScoringEngine
          - (Opcional) Usa ML para decisão híbrida
          - Gera alerta Telegram se critérios forem atendidos
        """
        try:
            pair_address = stage2_data["pair_address"]
            token0 = stage2_data["token0"]
            token1 = stage2_data["token1"]
            initial_liq_eth = stage2_data["initial_liquidity_eth"]
            tx_hash = stage2_data["tx_hash"]

            # Define o "token alvo" como o que não é WETH
            if WETH_ADDRESS and token0 == WETH_ADDRESS:
                token_address = token1
            elif WETH_ADDRESS and token1 == WETH_ADDRESS:
                token_address = token0
            else:
                token_address = token0  # fallback

            # Tx para descobrir o dev (from)
            tx = await self.web3.eth.get_transaction(tx_hash)
            dev_wallet = str(tx["from"]).lower()

            if dev_wallet in self.blacklist:
                self.stage3_rejected += 1
                logger.debug(
                    f"[STAGE3] Dev em blacklist: {dev_wallet[:8]}... par {pair_address[:8]}..."
                )
                return

            profile = await self.get_dev_profile(dev_wallet)

            # Placeholder: buy_pressure_1m / whale_presence / dev_sold_pct ainda não mapeados na Base
            buy_pressure_1m = 0
            whale_presence = False
            dev_sold_pct = 0.0
            is_serial_rugger = False

            token_data = {
                "initial_liquidity_eth": initial_liq_eth,
                "token_address": token_address,
                "pair_address": pair_address,
            }

            score, motivos = self.brain.calculate_score(
                profile,
                token_data,
                buy_pressure_1m=buy_pressure_1m,
                whale_presence=whale_presence,
                dev_sold_pct=dev_sold_pct,
                is_serial_rugger=is_serial_rugger,
            )

            # Monta linha de dataset (para futura retreinagem ML na Base)
            timestamp = datetime.utcnow().isoformat()
            
            # Obtém dex_name do stage2_data (vem do stage1_process)
            dex_name = stage2_data.get("dex_name", "Unknown")
            factory_address = stage2_data.get("factory_address", "")
            
            data_row = {
                "timestamp": timestamp,
                "pair_address": pair_address,
                "token_address": token_address,
                "dev_wallet": dev_wallet,
                "balance": profile.get("balance", 0.0),
                "tx_count": profile.get("tx_count", 0),
                "score": score,
                "initial_liquidity_eth": initial_liq_eth,
                "buy_pressure_1m": buy_pressure_1m,
                "whale_presence": whale_presence,
                "dev_sold_pct": dev_sold_pct,
                "motivos": ";".join(motivos),
                "rejected_at_stage": "",
                "is_serial_rugger": is_serial_rugger,
                "dev_tokens_created_24h": 0,
                "dev_tokens_dead_24h": 0,
                "ml_probability": None,
                "ml_recommendation": "",
                "dex_name": dex_name,  # Nome da DEX (ex: "SushiSwap", "Uniswap V3")
                "factory_address": factory_address,  # Endereço da factory
            }

            # ML (modo híbrido)
            ml_probability = None
            ml_recommendation = None
            if self.ml_enabled and score >= ML_PRE_FILTER_SCORE:
                try:
                    ml_result = self.ml_predictor.predict(
                        data_row,
                        metadata={
                            "mint": token_address,
                            "dev_wallet": dev_wallet,
                            "pair": pair_address,
                        },
                    )
                    ml_probability = float(ml_result.get("probability", 0.0))
                    ml_recommendation = ml_result.get("recommendation", "")
                    data_row["ml_probability"] = ml_probability
                    data_row["ml_recommendation"] = ml_recommendation
                except Exception as e:
                    logger.warning(
                        f"[ML] Falha na inferência (provavelmente por features novas da Base). "
                        f"Erro: {e}"
                    )

            # Honeypot placeholder
            is_honeypot = await self.check_honeypot(token_address)
            if is_honeypot:
                score = 0
                motivos.append("Honeypot detectado (placeholder)")

            # ==========================================
            # WAIT & SNIFF: Validação de Potencial
            # ==========================================
            # Obtém block_number (pode vir como hex string ou int)
            block_number_raw = stage2_data.get("block_number", 0)
            if isinstance(block_number_raw, str):
                # Se for hex string, converte para int
                block_number = int(block_number_raw, 16) if block_number_raw.startswith("0x") else int(block_number_raw)
            else:
                block_number = int(block_number_raw) if block_number_raw else 0
            
            # Se não tiver block_number, tenta obter do bloco atual (fallback)
            if block_number == 0:
                try:
                    block_number = await self.web3.eth.block_number
                    logger.warning(f"[STAGE3] Block number não encontrado. Usando bloco atual: {block_number}")
                except Exception:
                    block_number = 0
            
            potencial, tx_count_45s, volume_estimated = await self.validate_pair_potential(
                pair_address, block_number, wait_seconds=45
            )
            
            # Adiciona métricas de potencial ao data_row
            data_row["potential"] = potencial
            data_row["tx_count_45s"] = tx_count_45s
            data_row["volume_estimated_45s"] = volume_estimated
            
            # Se for LIXO, não prossegue com alerta (mas salva no dataset)
            if potencial == "LIXO":
                logger.info(
                    f"[STAGE3] 🗑️ Par {pair_address[:8]}... classificado como LIXO "
                    f"({tx_count_45s} TXs em 45s). Não será alertado."
                )
                # Salva no dataset mesmo sendo lixo (para análise futura)
                try:
                    df = pd.DataFrame([data_row])
                    df.to_csv(DATASET_FILE, mode="a", header=not os.path.exists(DATASET_FILE), index=False)
                except Exception as e:
                    logger.warning(f"Erro ao salvar no dataset: {e}")
                
                self.stage3_processed += 1
                self.tokens_analyzed_period += 1  # Incrementa contador de pares analisados
                return  # Encerra sem alertar

            # Se chegou aqui, potencial é MÉDIO ou ALTO - continua processamento
            motivos.append(f"Potencial: {potencial} ({tx_count_45s} TXs, {volume_estimated:.3f} ETH)")

            # Salva no dataset
            try:
                df = pd.DataFrame([data_row])
                df.to_csv(DATASET_FILE, mode="a", header=not os.path.exists(DATASET_FILE), index=False)
            except Exception as e:
                logger.warning(f"Erro ao salvar no dataset: {e}")

            # Decisão híbrida (regras + ML)
            should_alert = False
            alert_reason = ""

            if ml_probability is not None:
                if ml_probability >= ML_ALERT_PROBABILITY_THRESHOLD:
                    should_alert = True
                    alert_reason = f"ML Prob: {ml_probability:.1%} | Potencial: {potencial}"
                elif score >= ML_HIGH_SCORE_FALLBACK:
                    should_alert = True
                    alert_reason = f"Score Alto: {score}/100 (ML: {ml_probability:.1%}) | Potencial: {potencial}"
            else:
                if score >= ML_HIGH_SCORE_FALLBACK:
                    should_alert = True
                    alert_reason = f"Score Alto: {score}/100 (Modo Legado) | Potencial: {potencial}"

            if should_alert:
                if pair_address not in self.active_watchlist:
                    self.save_to_watchlist(data_row)
                    self.tokens_added_to_watchlist_period += 1

                token_data_alert = {
                    "name": f"Pair {pair_address[:8]}",
                    "ticker": "BASE",
                    "score": score,
                    "market_cap": 0,  # não calculado ainda
                    "volume_5m_sol": volume_estimated,  # Volume estimado em 45s
                    "buy_pressure_1m": tx_count_45s,  # TXs em 45s como proxy
                    "dev_wallet": dev_wallet,
                    "dev_history": f"nonce={profile.get('tx_count', 0)}",
                    "mint": token_address,
                    "pair_address": pair_address,
                    "initial_liquidity_eth": initial_liq_eth,
                    "potential": potencial,  # ALTO, MÉDIO, ou LIXO
                    "dex_name": dex_name,  # Nome da DEX
                }
                if ml_probability is not None:
                    token_data_alert["ml_probability"] = ml_probability

                logger.info(
                    f"[ALERT] 🚀 {token_address[:8]}... | {alert_reason} | "
                    f"Liquidez: {initial_liq_eth:.2f} ETH | "
                    f"Volume 45s: {volume_estimated:.3f} ETH | "
                    f"TXs: {tx_count_45s}"
                )
                await self.send_telegram_alert(token_data_alert)

            self.stage3_processed += 1
            self.tokens_analyzed_period += 1  # Incrementa contador de pares analisados profundamente

        except Exception as e:
            self.stage3_rejected += 1
            logger.error(f"Erro no Stage 3: {e}", exc_info=True)

    async def stage3_worker(self):
        logger.info("[STAGE3] Worker iniciado (Investigação do Dev / Score / ML)")
        while not self.force_restart:
            try:
                stage2_data = await asyncio.wait_for(
                    self.queue_dev_investigation.get(), timeout=1.0
                )
                await self.stage3_process(stage2_data)
                self.queue_dev_investigation.task_done()
            except asyncio.TimeoutError:
                continue
            except Exception as e:
                logger.error(f"Erro no stage3_worker: {e}", exc_info=True)

    # ==========================================
    # 📈 CSV: WATCHLIST
    # ==========================================

    def save_to_watchlist(self, data_row: Dict):
        try:
            pair = data_row.get("pair_address", "")
            df = pd.DataFrame([data_row])
            df["status_sniper"] = "ACTIVE"
            df["added_at"] = datetime.utcnow().isoformat()
            
            # Garante que dex_name e factory_address existam
            if "dex_name" not in df.columns:
                df["dex_name"] = data_row.get("dex_name", "Unknown")
            if "factory_address" not in df.columns:
                df["factory_address"] = data_row.get("factory_address", "")
            
            df.to_csv(WATCHLIST_FILE, mode="a", header=not os.path.exists(WATCHLIST_FILE), index=False)
            if pair:
                self.active_watchlist[pair] = data_row
        except Exception as e:
            logger.warning(f"Erro ao salvar na watchlist: {e}")

    # ==========================================
    # ⏱️ HEARTBEAT / RELATÓRIO / ML HOT-RELOAD
    # ==========================================

    async def send_periodic_report(self):
        if self.tokens_added_to_watchlist_period == 0:
            message = (
                f"📊 <b>RELATÓRIO BASE (10 min)</b>\n\n"
                f"🔍 Detectados: <b>{self.tokens_tracked_period}</b>\n"
                f"🔬 Analisados Profundamente: <b>{self.tokens_analyzed_period}</b>\n"
                f"✅ Pares adicionados à watchlist: <b>0</b>\n"
                f"📈 Taxa de sucesso: <b>0%</b>\n\n"
                f"💡 <i>Sistema ativo. Nenhum par atendeu aos critérios neste período.</i>\n\n"
                f"🔗 <a href=\"https://basescan.org\">BaseScan</a>"
            )
            await self.send_system_alert(message, "INFO")
        self.tokens_tracked_period = 0
        self.tokens_analyzed_period = 0
        self.tokens_added_to_watchlist_period = 0

    async def heartbeat(self):
        last_ml_check = time.time()
        while not self.force_restart:
            try:
                await asyncio.sleep(5)

                # Hot-reload ML
                if time.time() - last_ml_check > ML_HOT_RELOAD_INTERVAL:
                    self.reload_ml_model()
                    last_ml_check = time.time()

                # Relatório periódico
                if time.time() - self.last_periodic_report_time > self.periodic_report_interval:
                    await self.send_periodic_report()
                    self.last_periodic_report_time = time.time()

            except Exception as e:
                logger.error(f"Erro no heartbeat: {e}", exc_info=True)

    async def liquidity_checker_worker(self):
        """Worker periódico que verifica liquidez das pools pendentes (Parquet)."""
        logger.info("[POOL] Worker de liquidez iniciado (intervalo 60s)")
        while not self.force_restart:
            try:
                await self.pool_manager.check_pending_liquidity(self.queue_dev_investigation)
            except Exception as e:
                logger.error(f"[POOL] Erro no liquidity_checker_worker: {e}", exc_info=True)
            await asyncio.sleep(60)

    async def price_monitor_worker(self):
        """Worker periódico que atualiza preços/ROI das pools ativas (Parquet)."""
        logger.info("[POOL] Worker de preços iniciado (intervalo 300s)")
        while not self.force_restart:
            try:
                await self.pool_manager.update_prices()
            except Exception as e:
                logger.error(f"[POOL] Erro no price_monitor_worker: {e}", exc_info=True)
            await asyncio.sleep(300)

    # ==========================================
    # 🔊 LISTENER (eth_subscribe logs / PairCreated)
    # ==========================================

    # ==========================================
    # 🔊 MULTI-DEX LISTENER (DEFINITIVO)
    # ==========================================

    async def listener_worker(self):
        """
        Monitora eventos de múltiplas Factories na Base simultaneamente.
        - Conecta via WebSocket (tenta .env primeiro, depois RPC público automaticamente)
        - Monitora 4 Factories hardcoded: Uniswap V3, SushiSwap V2, BaseSwap V2, AlienBase V2
        - Fallback automático para RPC público em caso de erro 403/401
        """
        # ==========================================
        # 1. CONFIGURAÇÃO DE ALVOS (HARDCODED)
        # ==========================================
        # Calcula tópico PairCreated para V2 (corrigido com padding)
        try:
            pair_created_signature = "PairCreated(address,address,address,uint256)"
            pair_created_topic_bytes = self.web3.keccak(text=pair_created_signature)
            
            # Converte para string hex corretamente
            if hasattr(pair_created_topic_bytes, 'hex'):
                # HexBytes já tem método hex() que retorna com 0x
                hex_str = pair_created_topic_bytes.hex()
                # Garante que começa com 0x
                if not hex_str.startswith("0x"):
                    hex_str = "0x" + hex_str
                pair_created_topic = hex_str
            elif isinstance(pair_created_topic_bytes, bytes):
                # Se for bytes, adiciona 0x e converte
                hex_str = pair_created_topic_bytes.hex()
                pair_created_topic = "0x" + hex_str
            else:
                # Fallback: converte para string
                pair_created_topic = str(pair_created_topic_bytes)
                if not pair_created_topic.startswith("0x"):
                    pair_created_topic = "0x" + pair_created_topic
            
            # Remove 0x temporariamente para processar
            hex_part = pair_created_topic.replace("0x", "").lower()
            
            # Garante padding correto (64 caracteres hex)
            if len(hex_part) < 64:
                # Preenche com zeros à esquerda
                hex_part = hex_part.zfill(64)
            elif len(hex_part) > 64:
                # Se for maior, pega os primeiros 64 caracteres
                hex_part = hex_part[:64]
            
            # Reconstrói com 0x + 64 hex = 66 caracteres total
            pair_created_topic = "0x" + hex_part
            
            # Valida formato final (deve ter exatamente 66 caracteres: 0x + 64 hex)
            if not pair_created_topic.startswith("0x") or len(pair_created_topic) != 66:
                logger.error(f"[LISTENER] ❌ Tópico V2 inválido após correção (tamanho: {len(pair_created_topic)}). Usando fallback.")
                pair_created_topic = "0x0d3648bd0f6ba80134a33ba9275ac585d9d315f0ad8355cddefde31afa28d0e9"
            else:
                logger.info(f"[LISTENER] ✅ Tópico V2 PairCreated calculado: {pair_created_topic} (tamanho: {len(pair_created_topic)})")
        except Exception as e:
            logger.error(f"[LISTENER] ❌ Erro ao calcular tópico V2: {e}. Usando fallback.")
            pair_created_topic = "0x0d3648bd0f6ba80134a33ba9275ac585d9d315f0ad8355cddefde31afa28d0e9"
        
        # Tópico V3 PoolCreated (confirmado)
        pool_created_topic = "0x783cca1c0412dd0d695e784568c96da2e9c22ff989357a2e8b1d9b2b4e6b7118"
        
        # Armazena para polling mode
        self.pair_created_topic = pair_created_topic
        self.pool_created_topic = pool_created_topic
        
        # Factories hardcoded (conforme especificação)
        FACTORIES = {
            "0x33128a8fc17869897dce68ed026d694621f6fdfd": {
                "name": "Uniswap V3",
                "type": "v3",
                "topic": pool_created_topic
            },
            "0x71524b4f93c58fcbf659783284e38825f0622859": {
                "name": "SushiSwap",
                "type": "v2",
                "topic": pair_created_topic
            },
            "0xfda619b6d20975be80a10332cd39b9a4b0faa8bb": {
                "name": "BaseSwap",
                "type": "v2",
                "topic": pair_created_topic
            },
            "0x322813fd9a801c5507c9de605d63cea4f2ce6c44": {
                "name": "AlienBase",
                "type": "v2",
                "topic": pair_created_topic
            }
        }
        
        logger.info(f"[LISTENER] 🎯 Monitorando {len(FACTORIES)} DEXes: {', '.join([f['name'] for f in FACTORIES.values()])}")
        
        # ==========================================
        # 2. CONFIGURAÇÃO DE URL (COM FALLBACK)
        # ==========================================
        wss_url = os.getenv("BASE_WSS_URL", "wss://mainnet.base.org")
        public_wss_url = "wss://mainnet.base.org"
        use_public_rpc = False
        
        # Função para ofuscar URL nos logs
        def _obfuscate_url(url: str) -> str:
            """Ofusca API key na URL para logs."""
            if "alchemy.com" in url.lower() or "infura.io" in url.lower():
                parts = url.split("/")
                if len(parts) > 3:
                    return "/".join(parts[:-1]) + "/***API_KEY_HIDDEN***"
            return url
        
        # ==========================================
        # 3. LOOP PRINCIPAL DE CONEXÃO
        # ==========================================
        while not self.force_restart:
            try:
                current_url = public_wss_url if use_public_rpc else wss_url
                safe_url = _obfuscate_url(current_url)
                
                logger.info(f"[LISTENER] 🔌 Conectando a {safe_url}...")
                
                # Conexão WebSocket (SEM extra_headers - causa crash no Windows)
                async with websockets.connect(
                    current_url,
                    ping_interval=20,
                    ping_timeout=10
                ) as ws:
                    logger.info("[LISTENER] ✅ Conectado! Enviando subscrições...")
                    
                    # Mapeia subscription IDs para factories
                    subscription_map = {}
                    subscription_counter = 1
                    
                    # Envia subscrição para cada factory
                    for factory_address, factory_info in FACTORIES.items():
                        try:
                            sub_msg = {
                                "jsonrpc": "2.0",
                                "id": subscription_counter,
                                "method": "eth_subscribe",
                                "params": [
                                    "logs",
                                    {
                                        "address": factory_address,
                                        "topics": [factory_info["topic"]]
                                    }
                                ]
                            }
                            
                            await ws.send(json.dumps(sub_msg))
                            await asyncio.sleep(0.1)  # Pequeno delay entre subscrições
                            
                            # Recebe confirmação
                            resp_raw = await ws.recv()
                            resp = json.loads(resp_raw)
                            
                            if "result" in resp:
                                sub_id = resp["result"]
                                subscription_map[sub_id] = (factory_address, factory_info["name"], factory_info["type"])
                                logger.info(f"[LISTENER] ✅ {factory_info['name']} subscrito (ID: {sub_id})")
                            else:
                                logger.warning(f"[LISTENER] ⚠️ Falha ao subscrever {factory_info['name']}: {resp.get('error', 'Unknown')}")
                            
                            subscription_counter += 1
                            
                        except Exception as e:
                            logger.error(f"[LISTENER] Erro ao subscrever {factory_info['name']}: {e}")
                            continue
                    
                    if not subscription_map:
                        logger.error("[LISTENER] ❌ Nenhuma subscrição bem-sucedida. Reconectando...")
                        await asyncio.sleep(5)
                        continue
                    
                    logger.info(f"[LISTENER] 📡 {len(subscription_map)} subscrições ativas. Escutando eventos...")
                    
                    # ==========================================
                    # 4. LOOP DE RECEBIMENTO DE EVENTOS (COM PING)
                    # ==========================================
                    last_ping_time = time.time()
                    ping_interval = 30  # Ping a cada 30s para manter conexão viva
                    
                    while not self.force_restart:
                        try:
                            # Timeout menor para permitir ping periódico
                            timeout = min(30, WATCHDOG_TIMEOUT // 20)  # 30s ou 1/20 do watchdog
                            
                            try:
                                msg = await asyncio.wait_for(ws.recv(), timeout=timeout)
                                data = json.loads(msg)
                                
                                # Ignora respostas de subscrição (já processadas)
                                if "id" in data and isinstance(data.get("id"), int):
                                    continue
                                
                                # Processa eventos de log
                                if "params" in data and "result" in data["params"]:
                                    log = data["params"]["result"]
                                    
                                    # Identifica origem usando subscription ID ou address
                                    sub_id = data["params"].get("subscription")
                                    factory_address = log.get("address", "").lower()
                                    
                                    dex_name = "Unknown"
                                    version = "v2"
                                    
                                    if sub_id and sub_id in subscription_map:
                                        _, dex_name, version = subscription_map[sub_id]
                                    elif factory_address in FACTORIES:
                                        dex_name = FACTORIES[factory_address]["name"]
                                        version = FACTORIES[factory_address]["type"]
                                    
                                    # Enriquece evento com metadados
                                    raw_event = {
                                        "log": log,
                                        "dex_name": dex_name,
                                        "version": version,
                                        "factory_address": factory_address
                                    }
                                    
                                    # Envia para Stage 1
                                    try:
                                        self.queue_ingestion.put_nowait(raw_event)
                                        self.logs_processed += 1
                                        self.last_useful_data = time.time()
                                        
                                        # Log visual
                                        emoji_map = {
                                            "Uniswap V3": "🦄",
                                            "SushiSwap": "🍣",
                                            "BaseSwap": "💎",
                                            "AlienBase": "👽"
                                        }
                                        emoji = emoji_map.get(dex_name, "📊")
                                        logger.info(f"{emoji} [{dex_name}] Novo {'Pool' if version == 'v3' else 'Par'} detectado! TX: {log.get('transactionHash', '')[:10]}...")
                                        
                                    except asyncio.QueueFull:
                                        pass
                                
                            except asyncio.TimeoutError:
                                # Timeout: verifica se precisa fazer ping
                                current_time = time.time()
                                if current_time - last_ping_time >= ping_interval:
                                    try:
                                        # Faz ping para manter conexão viva
                                        pong_waiter = await ws.ping()
                                        await asyncio.wait_for(pong_waiter, timeout=5)
                                        self.last_useful_data = time.time()  # Atualiza mesmo sem novos eventos
                                        last_ping_time = current_time
                                        logger.debug("[LISTENER] Ping/Pong OK - Conexão viva")
                                    except Exception as ping_error:
                                        logger.warning(f"[LISTENER] Ping falhou: {ping_error}. Reconectando...")
                                        break
                                
                                # Verifica watchdog (última atualização útil)
                                if time.time() - self.last_useful_data > WATCHDOG_TIMEOUT:
                                    logger.warning(
                                        f"[WATCHDOG] Nenhum evento útil há {WATCHDOG_TIMEOUT}s. "
                                        "Reconectando..."
                                    )
                                    break
                            
                        except websockets.exceptions.ConnectionClosed:
                            logger.warning("[LISTENER] Conexão fechada pelo servidor. Reconectando...")
                            break
                        except Exception as e:
                            logger.error(f"[LISTENER] Erro ao processar mensagem: {e}")
                            break
                
            except websockets.exceptions.InvalidStatus as e:
                # Tratamento robusto de InvalidStatus (converte para string antes de logar)
                error_str = str(e)
                status_code = None
                
                # Tenta extrair status code do erro
                try:
                    if hasattr(e, 'response') and hasattr(e.response, 'status_code'):
                        status_code = e.response.status_code
                    elif hasattr(e, 'status_code'):
                        status_code = e.status_code
                    else:
                        # Extrai do string do erro
                        import re
                        match = re.search(r'(\d{3})', error_str)
                        if match:
                            status_code = int(match.group(1))
                except Exception:
                    pass
                
                safe_url = _obfuscate_url(wss_url if not use_public_rpc else public_wss_url)
                logger.error("=" * 60)
                logger.error(f"[LISTENER] ❌ ERRO DE CONEXÃO WSS")
                logger.error(f"[LISTENER] URL: {safe_url}")
                logger.error(f"[LISTENER] Erro: {error_str}")
                logger.error("=" * 60)
                
                # Se for 403/401, tenta RPC público automaticamente
                if status_code in (403, 401) or "403" in error_str or "401" in error_str:
                    if not use_public_rpc:
                        logger.critical("[LISTENER] 🚨 ERRO 403/401: API Key inválida ou sem suporte WSS")
                        logger.warning("[LISTENER] 🔄 Alternando AUTOMATICAMENTE para RPC Público da Base...")
                        use_public_rpc = True
                        # Atualiza web3 para usar RPC público também
                        try:
                            public_rpc = "https://mainnet.base.org"
                            if AsyncHTTPProvider is not None:
                                self.web3 = AsyncWeb3(AsyncHTTPProvider(public_rpc))
                            else:
                                self.web3 = AsyncWeb3(AsyncWeb3.AsyncHTTPProvider(public_rpc))
                            logger.info("[LISTENER] ✅ RPC público configurado")
                        except Exception as e:
                            logger.error(f"[LISTENER] Erro ao configurar RPC público: {e}")
                        await asyncio.sleep(2)
                        continue
                    else:
                        logger.error("[LISTENER] ❌ RPC público também falhou. Encerrando listener.")
                        return
                
                # Outro erro HTTP, aguarda e tenta novamente
                logger.warning(f"[LISTENER] Erro HTTP {status_code or 'UNKNOWN'}. Aguardando 5s...")
                await asyncio.sleep(5)
                
            except Exception as e:
                error_str = str(e)
                logger.error(f"[LISTENER] ❌ Erro de conexão: {error_str}")
                
                # Se for erro 403/401, tenta RPC público
                if ("403" in error_str or "401" in error_str) and not use_public_rpc:
                    logger.warning("[LISTENER] 🔄 Tentando RPC público...")
                    use_public_rpc = True
                    await asyncio.sleep(2)
                    continue
                
                logger.info("[LISTENER] ⏳ Aguardando 5s antes de reconectar...")
                await asyncio.sleep(5)

    async def _listener_polling_mode(self, last_block: Optional[int]) -> Optional[int]:
        """
        Modo fallback: Polling via RPC quando WebSocket não está disponível.
        Consulta novos blocos periodicamente e filtra logs PairCreated (V2) e PoolCreated (V3).
        
        Returns:
            Último bloco processado (para próxima iteração) ou None se houver erro crítico
        """
        try:
            # Não deve chegar aqui com last_block None, mas se chegar, tenta obter
            if last_block is None:
                try:
                    last_block = await self.web3.eth.block_number
                    logger.info(f"[LISTENER-POLLING] Iniciando do bloco {last_block}")
                except Exception as e:
                    error_str = str(e)
                    if "403" in error_str or "Forbidden" in error_str:
                        logger.error("[LISTENER-POLLING] ❌ API Key inválida (403). Não é possível continuar.")
                        raise  # Propaga o erro para o caller tratar
                    elif "429" in error_str or "Too Many Requests" in error_str:
                        logger.warning("[LISTENER-POLLING] ⚠️ Rate limit (429). Aguardando...")
                        raise  # Propaga para o caller aguardar
                    else:
                        logger.error(f"[LISTENER-POLLING] Erro ao obter bloco inicial: {e}")
                        return None
            
            try:
                current_block = await self.web3.eth.block_number
            except Exception as e:
                logger.error(f"[LISTENER-POLLING] Erro ao obter bloco atual: {e}")
                await asyncio.sleep(5)
                return last_block
            
            if current_block > last_block:
                # Consulta logs do último bloco até o atual
                from_block = last_block + 1
                to_block = min(current_block, last_block + 10)  # Limita a 10 blocos por vez
                
                logger.debug(
                    f"[LISTENER-POLLING] Consultando blocos {from_block} a {to_block} "
                    f"({to_block - from_block + 1} blocos)"
                )
                
                all_logs = []
                
                # Consulta todas as factories definidas em WATCH_TARGETS
                for factory_address, (version, dex_name) in WATCH_TARGETS.items():
                    try:
                        if version == "v3" and hasattr(self, 'pool_created_topic'):
                            # V3: PoolCreated
                            logs = await self.web3.eth.get_logs({
                                "address": factory_address,
                                "topics": [self.pool_created_topic],
                                "fromBlock": from_block,
                                "toBlock": to_block
                            })
                            if logs:
                                # Adiciona informações de origem aos logs
                                for log in logs:
                                    log["_source_factory"] = factory_address
                                    log["_source_version"] = "v3"
                                    log["_source_dex"] = dex_name
                                all_logs.extend(logs)
                                logger.debug(f"[LISTENER-POLLING] {len(logs)} eventos {dex_name} (V3) encontrados")
                        elif version == "v2" and hasattr(self, 'pair_created_topic'):
                            # V2: PairCreated
                            logs = await self.web3.eth.get_logs({
                                "address": factory_address,
                                "topics": [self.pair_created_topic],
                                "fromBlock": from_block,
                                "toBlock": to_block
                            })
                            if logs:
                                # Adiciona informações de origem aos logs
                                for log in logs:
                                    log["_source_factory"] = factory_address
                                    log["_source_version"] = "v2"
                                    log["_source_dex"] = dex_name
                                all_logs.extend(logs)
                                logger.debug(f"[LISTENER-POLLING] {len(logs)} eventos {dex_name} (V2) encontrados")
                    except Exception as e:
                        logger.warning(f"[LISTENER-POLLING] Erro ao consultar {dex_name}: {e}")
                
                # Processa logs encontrados
                processed_count = 0
                for log in all_logs:
                    try:
                        # Normaliza o formato do log
                        if isinstance(log.get("address"), bytes):
                            log_address = log["address"].hex()
                        else:
                            log_address = log.get("address", "")
                        
                        topics = []
                        for t in log.get("topics", []):
                            if hasattr(t, 'hex'):
                                topics.append(t.hex())
                            else:
                                topics.append(t)
                        
                        data = log.get("data", "")
                        if hasattr(data, 'hex'):
                            data = data.hex()
                        
                        block_number = log.get("blockNumber", 0)
                        if not isinstance(block_number, str):
                            block_number = hex(block_number)
                        
                        tx_hash = log.get("transactionHash", "")
                        if hasattr(tx_hash, 'hex'):
                            tx_hash = tx_hash.hex()
                        
                        raw_event = {"log": {
                            "address": log_address,
                            "topics": topics,
                            "data": data,
                            "blockNumber": block_number,
                            "transactionHash": tx_hash
                        }}
                        
                        try:
                            self.queue_ingestion.put_nowait(raw_event)
                            self.logs_processed += 1
                            self.last_useful_data = time.time()
                            processed_count += 1
                        except asyncio.QueueFull:
                            logger.warning("[LISTENER-POLLING] Fila de ingestão cheia. Descartando eventos.")
                            break
                    except Exception as e:
                        logger.warning(f"[LISTENER-POLLING] Erro ao processar log: {e}")
                        continue
                
                if processed_count > 0:
                    logger.info(f"[LISTENER-POLLING] {processed_count} eventos processados (V2 + V3)")
                
                last_block = to_block
            else:
                # Nenhum bloco novo, aguarda um pouco
                await asyncio.sleep(3)
            
            return last_block
            
        except Exception as e:
            logger.error(f"[LISTENER-POLLING] Erro no modo polling: {e}", exc_info=True)
            await asyncio.sleep(5)
            return last_block

    # ==========================================
    # 🎬 RUN
    # ==========================================

    async def run(self):
        """Executa o pipeline principal com gerenciamento robusto de tasks."""
        self.session = aiohttp.ClientSession()

        # Mensagem de startup para validar Telegram
        if self.notifier:
            ok = await self.notifier.send_message(
                "🟢 SENTINELA BASE INICIADO v3 (Modular). Monitorando pares Uniswap V2/V3 na Base..."
            )
            if ok:
                logger.info("[STARTUP] Telegram OK.")
            else:
                logger.warning("[STARTUP] Falha ao enviar mensagem de teste ao Telegram.")

        start_message = (
            f"🟢 <b>RASTREAMENTO INICIADO - BASE</b>\n\n"
            f"🧠 Modo: {self.ml_mode.upper()}\n"
            f"📊 Monitorando eventos PairCreated (V2) e PoolCreated (V3) na Base\n"
            f"💧 Liquidez mínima: {MIN_INITIAL_LIQUIDITY_ETH:.2f} WETH\n\n"
            f"🔗 <a href=\"https://basescan.org\">BaseScan</a>"
        )
        await self.send_system_alert(start_message, "START")

        # Inicializa tasks
        listener_task = None
        stage1_task = None
        stage2_task = None
        stage3_task = None
        heartbeat_task = None
        liquidity_task = None
        price_task = None

        try:
            # Cria tasks uma única vez
            listener_task = asyncio.create_task(self.listener_worker())
            stage1_task = asyncio.create_task(self.stage1_worker())
            stage2_task = asyncio.create_task(self.stage2_worker())
            stage3_task = asyncio.create_task(self.stage3_worker())
            heartbeat_task = asyncio.create_task(self.heartbeat())
            # Workers de background para ciclo de vida das pools (arquitetura non-blocking)
            liquidity_task = asyncio.create_task(self.liquidity_checker_worker())
            price_task = asyncio.create_task(self.price_monitor_worker())

            logger.info("[RUN] ✅ Todos os workers iniciados. Sistema operacional.")

            # Aguarda todas as tasks com return_exceptions para não parar se uma falhar
            # Isso permite que o sistema continue rodando mesmo se uma task específica falhar
            await asyncio.gather(
                listener_task,
                stage1_task,
                stage2_task,
                stage3_task,
                heartbeat_task,
                liquidity_task,
                price_task,
                return_exceptions=True
            )

        except KeyboardInterrupt:
            logger.info("\n[!] Sentinela desligada pelo usuário")
            await self.send_system_alert("Sistema parado manualmente pelo usuário", "STOP")
        except Exception as e:
            logger.error(f"[ERRO CRÍTICO] {e}", exc_info=True)
            await self.send_system_alert(f"Erro crítico: {str(e)[:200]}", "ERROR")
        finally:
            # Cancela todas as tasks antes de fechar
            tasks_to_cancel = [
                listener_task,
                stage1_task,
                stage2_task,
                stage3_task,
                heartbeat_task,
                liquidity_task,
                price_task,
            ]
            for task in tasks_to_cancel:
                if task and not task.done():
                    task.cancel()
            
            # Aguarda cancelamento com timeout
            try:
                await asyncio.wait_for(
                    asyncio.gather(*[t for t in tasks_to_cancel if t], return_exceptions=True),
                    timeout=5.0
                )
            except asyncio.TimeoutError:
                logger.warning("[RUN] Timeout ao aguardar cancelamento de tasks")
            except Exception as e:
                logger.warning(f"[RUN] Erro ao aguardar cancelamento: {e}")
            
            # Fecha recursos
            if self.session:
                try:
                    await self.session.close()
                except Exception as e:
                    logger.warning(f"[RUN] Erro ao fechar session: {e}")
            
            if TELEGRAM_AVAILABLE and self.notifier:
                try:
                    await self.notifier.cleanup()
                except Exception as e:
                    logger.warning(f"[RUN] Erro ao limpar notifier: {e}")
            
            logger.info("[RUN] Sistema encerrado.")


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
