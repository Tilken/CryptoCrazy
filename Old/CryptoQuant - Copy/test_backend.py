"""
Teste rapido para verificar se todos os imports funcionam.
"""

import sys
from pathlib import Path

# Add CryptoCrazy to path
sys.path.insert(0, str(Path(__file__).parent.parent))

print("="*60)
print("TESTE DE IMPORTS DO BACKEND")
print("="*60)

# Test 1: CryptoQuant modules
print("\n[1/5] Testando import de CryptoQuant.evolution...")
try:
    from CryptoQuant.evolution import GeneticEvolver, EvolutionConfig
    print("[OK] CryptoQuant.evolution")
except Exception as e:
    print(f"[ERRO] {e}")

print("\n[2/5] Testando import de CryptoQuant.data_engine...")
try:
    from CryptoQuant.data_engine import BybitDataFetcher
    print("[OK] CryptoQuant.data_engine")
except Exception as e:
    print(f"[ERRO] {e}")

print("\n[3/5] Testando import do database...")
try:
    sys.path.insert(0, str(Path(__file__).parent / "backend"))
    from database import init_db
    print("[OK] database")
except Exception as e:
    print(f"[ERRO] {e}")

print("\n[4/5] Testando import das rotas...")
try:
    sys.path.insert(0, str(Path(__file__).parent / "backend" / "api"))
    from routes import data, evolution, backtest, portfolio, live
    print("[OK] routes")
except Exception as e:
    print(f"[ERRO] {e}")

print("\n[5/5] Testando websocket...")
try:
    from websocket.events import ws_manager
    print("[OK] websocket")
except Exception as e:
    print(f"[ERRO] {e}")

print("\n" + "="*60)
print("TESTE COMPLETO")
print("="*60)
