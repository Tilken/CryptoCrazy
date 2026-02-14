"""
Sistema de Notificações - Telegram e Discord
NÃO ALTERA O CÓDIGO EXISTENTE - Pode ser importado e usado separadamente
"""
import aiohttp
import asyncio
import logging
from typing import Dict, Optional
from datetime import datetime
import os
import sys
from pathlib import Path

# Adiciona o diretório pai ao path para importar módulos
BASE_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(BASE_DIR))

logger = logging.getLogger(__name__)


class Notifier:
    """Sistema de notificações para Telegram e Discord"""
    
    def __init__(self):
        # Configurações do Telegram (opcional)
        self.telegram_bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
        self.telegram_chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
        
        # Configurações do Discord (opcional)
        self.discord_webhook_url = os.getenv("DISCORD_WEBHOOK_URL", "")
        
        self.enabled = bool(self.telegram_bot_token or self.discord_webhook_url)
        
        if self.enabled:
            logger.info("✅ Sistema de notificações ativado")
        else:
            logger.warning("⚠️ Notificações desativadas - Configure TELEGRAM_BOT_TOKEN ou DISCORD_WEBHOOK_URL")
    
    async def send_telegram(self, message: str) -> bool:
        """Envia mensagem via Telegram"""
        if not self.telegram_bot_token or not self.telegram_chat_id:
            return False
        
        try:
            url = f"https://api.telegram.org/bot{self.telegram_bot_token}/sendMessage"
            payload = {
                "chat_id": self.telegram_chat_id,
                "text": message,
                "parse_mode": "HTML"
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.post(url, json=payload, timeout=10) as resp:
                    return resp.status == 200
        except Exception as e:
            logger.error(f"Erro ao enviar Telegram: {e}")
            return False
    
    async def send_discord(self, message: str, embed: Optional[Dict] = None) -> bool:
        """Envia mensagem via Discord webhook"""
        if not self.discord_webhook_url:
            return False
        
        try:
            payload = {"content": message}
            
            if embed:
                payload["embeds"] = [embed]
            
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.discord_webhook_url,
                    json=payload,
                    timeout=10
                ) as resp:
                    return resp.status in [200, 204]
        except Exception as e:
            logger.error(f"Erro ao enviar Discord: {e}")
            return False
    
    async def notify_opportunity(self, opportunity: Dict):
        """Notifica sobre uma oportunidade detectada"""
        if not self.enabled:
            return
        
        score = opportunity.get('opportunity_score', 0)
        token_name = opportunity.get('token_name', 'N/A')
        token_symbol = opportunity.get('token_symbol', 'N/A')
        token_mint = opportunity.get('token_mint', 'N/A')
        creator = opportunity.get('creator', 'N/A')
        creator_success = opportunity.get('creator_success_rate', 0) * 100
        liquidity = opportunity.get('initial_liquidity', 0)
        
        # Mensagem formatada
        message = f"""
🚨 <b>OPORTUNIDADE DE ALTO POTENCIAL DETECTADA!</b>

🪙 <b>Token:</b> {token_name} (${token_symbol})
📍 <b>Mint:</b> <code>{token_mint[:16]}...</code>
🎯 <b>Score:</b> {score}/100
👤 <b>Criador:</b> <code>{creator[:16]}...</code>
📊 <b>Taxa Sucesso Criador:</b> {creator_success:.1f}%
💰 <b>Liquidez Inicial:</b> ${liquidity:,.0f}

⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
        """.strip()
        
        # Embed para Discord
        discord_embed = {
            "title": "🚨 Oportunidade de Alto Potencial",
            "color": 0x00ff00 if score >= 80 else 0xffaa00,
            "fields": [
                {"name": "Token", "value": f"{token_name} (${token_symbol})", "inline": True},
                {"name": "Score", "value": f"{score}/100", "inline": True},
                {"name": "Criador", "value": f"{creator[:16]}...", "inline": False},
                {"name": "Taxa Sucesso", "value": f"{creator_success:.1f}%", "inline": True},
                {"name": "Liquidez", "value": f"${liquidity:,.0f}", "inline": True},
            ],
            "timestamp": datetime.now().isoformat(),
            "footer": {"text": "Pump.fun Whale Tracker"}
        }
        
        # Envia para ambos (se configurados)
        tasks = []
        if self.telegram_bot_token:
            tasks.append(self.send_telegram(message))
        if self.discord_webhook_url:
            tasks.append(self.send_discord(message, discord_embed))
        
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
            logger.info("📤 Notificação enviada")
    
    async def notify_whale_entry(self, token_data: Dict, whale_data: Dict):
        """Notifica quando baleia conhecida entra em token"""
        if not self.enabled:
            return
        
        token_symbol = token_data.get('symbol', 'N/A')
        token_mint = token_data.get('mint', 'N/A')
        whale_address = whale_data.get('address', 'N/A')
        whale_success = whale_data.get('success_rate', 0) * 100
        whale_volume = whale_data.get('total_volume_sol', 0)
        
        message = f"""
🐋 <b>BALEIA DETECTADA EM TOKEN!</b>

🪙 <b>Token:</b> ${token_symbol}
📍 <b>Mint:</b> <code>{token_mint[:16]}...</code>
🐋 <b>Baleia:</b> <code>{whale_address[:16]}...</code>
📊 <b>Taxa Sucesso:</b> {whale_success:.1f}%
💰 <b>Volume Histórico:</b> {whale_volume:.2f} SOL

⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
        """.strip()
        
        discord_embed = {
            "title": "🐋 Baleia Detectada",
            "color": 0x0099ff,
            "fields": [
                {"name": "Token", "value": f"${token_symbol}", "inline": True},
                {"name": "Baleia", "value": f"{whale_address[:16]}...", "inline": False},
                {"name": "Taxa Sucesso", "value": f"{whale_success:.1f}%", "inline": True},
                {"name": "Volume", "value": f"{whale_volume:.2f} SOL", "inline": True},
            ],
            "timestamp": datetime.now().isoformat()
        }
        
        tasks = []
        if self.telegram_bot_token:
            tasks.append(self.send_telegram(message))
        if self.discord_webhook_url:
            tasks.append(self.send_discord(message, discord_embed))
        
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
    
    async def notify_whale_cluster(self, token_data: Dict, whale_count: int):
        """Notifica quando múltiplas baleias entram no mesmo token"""
        if not self.enabled:
            return
        
        token_symbol = token_data.get('symbol', 'N/A')
        token_mint = token_data.get('mint', 'N/A')
        
        message = f"""
🐋🐋🐋 <b>CLUSTER DE BALEIAS DETECTADO!</b>

🪙 <b>Token:</b> ${token_symbol}
📍 <b>Mint:</b> <code>{token_mint[:16]}...</code>
🐋 <b>Baleias:</b> {whale_count} baleias conhecidas

⚠️ <b>ALTA PROBABILIDADE DE PUMP!</b>

⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
        """.strip()
        
        discord_embed = {
            "title": "🐋🐋🐋 Cluster de Baleias!",
            "color": 0xff0000,
            "description": f"**{whale_count} baleias** detectadas no token ${token_symbol}",
            "fields": [
                {"name": "Token", "value": f"${token_symbol}", "inline": True},
                {"name": "Baleias", "value": str(whale_count), "inline": True},
            ],
            "timestamp": datetime.now().isoformat()
        }
        
        tasks = []
        if self.telegram_bot_token:
            tasks.append(self.send_telegram(message))
        if self.discord_webhook_url:
            tasks.append(self.send_discord(message, discord_embed))
        
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
            logger.warning(f"🚨 ALERTA: {whale_count} baleias no mesmo token!")


# Instância global (pode ser importada)
notifier = Notifier()


# Função helper para uso fácil
async def notify_if_opportunity(opportunity: Dict, min_score: int = 70):
    """Notifica apenas se score >= min_score"""
    score = opportunity.get('opportunity_score', 0)
    if score >= min_score:
        await notifier.notify_opportunity(opportunity)


if __name__ == "__main__":
    # Teste do sistema
    async def test():
        test_opp = {
            'token_name': 'Test Token',
            'token_symbol': 'TEST',
            'token_mint': '11111111111111111111111111111111',
            'opportunity_score': 85,
            'creator': '22222222222222222222222222222222',
            'creator_success_rate': 0.75,
            'initial_liquidity': 50000
        }
        
        await notifier.notify_opportunity(test_opp)
        print("✅ Teste de notificação enviado")
    
    asyncio.run(test())
