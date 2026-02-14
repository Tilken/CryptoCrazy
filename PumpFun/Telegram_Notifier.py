"""
================================================================================
📱 TELEGRAM NOTIFIER - Módulo Assíncrono de Notificações
================================================================================
Módulo dedicado para envio de mensagens via Telegram Bot API.
- 100% assíncrono (aiohttp)
- Resiliência: não bloqueia o loop principal em caso de falha
- Rate limiting integrado
- Suporte a HTML/Markdown
================================================================================
"""

import os
import aiohttp
import asyncio
import time
import logging
from typing import Dict, Optional
from dotenv import load_dotenv

# Carrega variáveis de ambiente do .env
load_dotenv()

# Configuração
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
TELEGRAM_API_URL = "https://api.telegram.org/bot"
TELEGRAM_RATE_LIMIT_DELAY = 0.1  # 100ms entre mensagens (evita flood)
TELEGRAM_TIMEOUT = 5  # Segundos

# Logger
logger = logging.getLogger(__name__)


class TelegramBot:
    """
    Classe assíncrona para envio de mensagens via Telegram Bot API.
    
    Características:
    - Não bloqueia o loop principal
    - Tratamento robusto de erros (não levanta exceções)
    - Rate limiting automático
    - Anti-spam por token (TTL configurável)
    """
    
    def __init__(self, bot_token: Optional[str] = None, chat_id: Optional[str] = None):
        """
        Inicializa o bot Telegram.
        
        Args:
            bot_token: Token do bot (opcional, usa env var se não fornecido)
            chat_id: Chat ID (opcional, usa env var se não fornecido)
        """
        self.bot_token = bot_token or TELEGRAM_BOT_TOKEN
        self.chat_id = chat_id or TELEGRAM_CHAT_ID
        
        # Validação básica
        if not self.bot_token or not self.chat_id:
            logger.warning("[TELEGRAM] Token ou Chat ID não configurados. Notificações desabilitadas.")
            self.enabled = False
        else:
            self.enabled = True
            logger.info(f"[TELEGRAM] Bot inicializado. Chat ID: {self.chat_id[:5]}...{self.chat_id[-3:]}")
        
        # Controle de rate limiting
        self.last_message_time = 0.0
        
        # Anti-spam por token (mint -> timestamp)
        self.anti_spam_cache: Dict[str, float] = {}
        self.anti_spam_ttl = 600  # 10 minutos
        
        # Sessão HTTP assíncrona (será criada na primeira chamada)
        self._session: Optional[aiohttp.ClientSession] = None
    
    async def _get_session(self) -> aiohttp.ClientSession:
        """Obtém ou cria a sessão HTTP assíncrona"""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session
    
    async def _close_session(self):
        """Fecha a sessão HTTP"""
        if self._session and not self._session.closed:
            await self._session.close()
    
    async def send_message(
        self, 
        message: str, 
        parse_mode: str = "HTML",
        disable_web_page_preview: bool = False,
        token_mint: Optional[str] = None
    ) -> bool:
        """
        Envia mensagem para o Telegram.
        
        Args:
            message: Texto da mensagem (suporta HTML/Markdown)
            parse_mode: "HTML" ou "Markdown" (padrão: HTML)
            disable_web_page_preview: Desabilita preview de links
            token_mint: Mint do token (para anti-spam, opcional)
        
        Returns:
            True se enviado com sucesso, False caso contrário
        """
        if not self.enabled:
            return False
        
        # Anti-spam: se token_mint fornecido, verifica TTL
        if token_mint:
            now = time.time()
            if token_mint in self.anti_spam_cache:
                if now - self.anti_spam_cache[token_mint] < self.anti_spam_ttl:
                    logger.debug(f"[TELEGRAM] Anti-spam: token {token_mint[:8]}... já notificado recentemente")
                    return False
        
        # Rate limiting: aguarda se necessário
        now = time.time()
        time_since_last = now - self.last_message_time
        if time_since_last < TELEGRAM_RATE_LIMIT_DELAY:
            await asyncio.sleep(TELEGRAM_RATE_LIMIT_DELAY - time_since_last)
        
        try:
            session = await self._get_session()
            url = f"{TELEGRAM_API_URL}{self.bot_token}/sendMessage"
            
            payload = {
                "chat_id": self.chat_id,
                "text": message,
                "parse_mode": parse_mode,
                "disable_web_page_preview": disable_web_page_preview
            }
            
            timeout = aiohttp.ClientTimeout(total=TELEGRAM_TIMEOUT)
            
            async with session.post(url, json=payload, timeout=timeout) as resp:
                if resp.status == 200:
                    self.last_message_time = time.time()
                    
                    # Atualiza anti-spam cache
                    if token_mint:
                        self.anti_spam_cache[token_mint] = time.time()
                    
                    logger.debug(f"[TELEGRAM] Mensagem enviada com sucesso")
                    return True
                else:
                    error_text = await resp.text()
                    logger.warning(f"[TELEGRAM] Falha ao enviar: Status {resp.status} - {error_text}")
                    return False
        
        except asyncio.TimeoutError:
            logger.warning(f"[TELEGRAM] Timeout ao enviar mensagem (>{TELEGRAM_TIMEOUT}s)")
            return False
        except aiohttp.ClientError as e:
            logger.warning(f"[TELEGRAM] Erro de conexão: {e}")
            return False
        except Exception as e:
            # NUNCA levanta exceção - apenas loga
            logger.error(f"[TELEGRAM] Erro inesperado: {e}", exc_info=True)
            return False
    
    async def send_token_alert(self, token_data: Dict) -> bool:
        """
        Envia alerta formatado para um token específico.
        
        Args:
            token_data: Dicionário com dados do token:
                - mint: Endereço do token
                - name: Nome do token
                - ticker: Ticker do token
                - market_cap: Market cap em USD
                - score: Score calculado (0-100)
                - dev_wallet: Carteira do dev
                - dev_history: Histórico do dev (string)
                - volume_5m_sol: Volume em SOL (5min)
                - buy_pressure_1m: Pressão de compra (tx/min)
                - ml_probability: Probabilidade ML (0.0-1.0, opcional)
        
        Returns:
            True se enviado, False caso contrário
        """
        if not self.enabled:
            return False
        
        token_mint = token_data.get('mint', '')
        name = token_data.get('name', 'Token')
        ticker = token_data.get('ticker', 'N/A')
        mcap = token_data.get('market_cap', 0)
        score = token_data.get('score', 0)
        dev_wallet = token_data.get('dev_wallet', '')
        dev_history = token_data.get('dev_history', 'N/A')
        volume_5m = token_data.get('volume_5m_sol', 0)
        buy_pressure = token_data.get('buy_pressure_1m', 0)
        ml_probability = token_data.get('ml_probability')
        
        # Determina formato (ML ou regras)
        if ml_probability is not None:
            # Formato ML
            potential = self._get_potential_level(ml_probability, volume_5m, buy_pressure)
            model_date = self._get_model_training_date()
            
            message = f"""🤖 <b>SINAL DE INTELIGÊNCIA ARTIFICIAL</b>
🪙 <b>Token:</b> {name} (${ticker})

🔮 <b>Previsão do Modelo:</b> {ml_probability:.1%} de chance de Graduação
🔥 <b>Potencial Estimado:</b> {potential} (Baseado na volatilidade/volume)

📊 <b>Dados que geraram isso:</b>
• Volume 5m: {volume_5m:.2f} SOL
• Pressão de Compra: {buy_pressure:.0f} tx/min
• Dev Score: {score}/100
• Market Cap: ${mcap/1000:.0f}k

🔗 <a href="https://pump.fun/{token_mint}">VER NO PUMP.FUN</a> | <a href="https://gmgn.ai/sol/token/{token_mint}">GMGN</a>
________________________________
<i>Modelo treinado em: {model_date}</i>"""
        else:
            # Formato legado (regras)
            message = f"""🚀 <b>CANDIDATO A GRADUAÇÃO: {name} (${ticker})</b>

💰 MCAP: ${mcap/1000:.0f}k | 📊 Score: {score}/100

👤 Dev: {dev_wallet[:8]}...{dev_wallet[-6:]}
📈 History: {dev_history}

🔗 Links:
• <a href="https://dexscreener.com/solana/{token_mint}">DexScreener</a>
• <a href="https://gmgn.ai/sol/token/{token_mint}">GMGN</a>
• <a href="https://pump.fun/{token_mint}">Pump.fun</a>
________________________________
<i>Modo: Regras (ML não disponível)</i>"""
        
        return await self.send_message(message, token_mint=token_mint)
    
    def _get_potential_level(self, ml_prob: float, volume: float, buy_pressure: float) -> str:
        """Determina nível de potencial baseado em métricas"""
        if ml_prob >= 0.80 and volume > 5.0 and buy_pressure > 20:
            return "🔥 ALTO"
        elif ml_prob >= 0.60:
            return "⚡ MÉDIO-ALTO"
        elif ml_prob >= 0.50:
            return "📈 MÉDIO"
        else:
            return "⚠️ BAIXO"
    
    def _get_model_training_date(self) -> str:
        """Obtém data de treinamento do modelo (se disponível)"""
        try:
            import os
            model_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "sniper_model.joblib")
            if os.path.exists(model_path):
                mtime = os.path.getmtime(model_path)
                from datetime import datetime
                return datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")
        except:
            pass
        return "N/A"
    
    async def cleanup(self):
        """Limpa recursos (fecha sessão HTTP)"""
        await self._close_session()
    
    def __del__(self):
        """Destrutor: tenta fechar sessão se ainda estiver aberta"""
        if self._session and not self._session.closed:
            # Não podemos usar await em __del__, então apenas loga
            logger.debug("[TELEGRAM] Sessão ainda aberta no destrutor (será fechada no próximo ciclo)")
