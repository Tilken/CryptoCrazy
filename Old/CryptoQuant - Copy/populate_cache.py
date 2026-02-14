"""
Script para pré-popular o cache de dados históricos
Baixa 4 anos de dados das principais moedas

COMO USAR:
1. Certifique-se que o backend está parado
2. Execute: python populate_cache.py
3. Aguarde o download (pode demorar alguns minutos)
4. Inicie o backend novamente
"""

import sys
from pathlib import Path
import asyncio
import logging

# Add root to path
_root = Path(__file__).resolve().parent
sys.path.insert(0, str(_root))

from CryptoQuant.backend.database.market_data_cache import prepopulate_cache

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

async def main():
    """Pré-popula cache com principais moedas"""
    print("="*60)
    print("POPULATE CACHE - CryptoQuant")
    print("="*60)
    print()
    print("Baixando 4 anos de dados históricos (1h candles)")
    print("Moedas: BTCUSDT, ETHUSDT, BNBUSDT")
    print()
    print("Isso pode demorar alguns minutos...")
    print()

    try:
        await prepopulate_cache(
            symbols=["BTCUSDT", "ETHUSDT", "BNBUSDT"],
            days=1460  # 4 anos
        )

        print()
        print("="*60)
        print("✓ CACHE POPULADO COM SUCESSO!")
        print("="*60)
        print()
        print("Próximos passos:")
        print("1. Inicie o backend: cd backend && run_api.bat")
        print("2. Inicie o frontend: cd frontend && run_frontend.bat")
        print("3. Evolution Lab agora usará dados do cache (muito mais rápido!)")
        print()

    except Exception as e:
        print()
        print("="*60)
        print("✗ ERRO AO POPULAR CACHE")
        print("="*60)
        print(f"Erro: {e}")
        print()
        logging.error(f"Erro ao popular cache: {e}", exc_info=True)

if __name__ == "__main__":
    asyncio.run(main())
