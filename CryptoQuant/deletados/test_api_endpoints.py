"""
Testa se os endpoints da API estao respondendo.
IMPORTANTE: Execute o backend primeiro (backend/run_api.bat)
"""

import requests
import json

API_URL = "http://localhost:8000"

print("="*60)
print("TESTE DOS ENDPOINTS DA API")
print("="*60)

# Test 1: Health check
print("\n[1/4] Testando /health...")
try:
    response = requests.get(f"{API_URL}/health", timeout=5)
    print(f"Status: {response.status_code}")
    print(f"Response: {response.json()}")
    if response.status_code == 200:
        print("[OK] Health check passou")
    else:
        print("[ERRO] Health check falhou")
except Exception as e:
    print(f"[ERRO] Nao conseguiu conectar: {e}")
    print("CERTIFIQUE-SE QUE O BACKEND ESTA RODANDO!")
    exit(1)

# Test 2: Lista jobs de evolution
print("\n[2/4] Testando /api/v1/evolution/jobs...")
try:
    response = requests.get(f"{API_URL}/api/v1/evolution/jobs", timeout=5)
    print(f"Status: {response.status_code}")
    print(f"Response: {response.json()}")
    if response.status_code == 200:
        print("[OK] Evolution jobs endpoint OK")
    else:
        print("[ERRO] Evolution jobs falhou")
except Exception as e:
    print(f"[ERRO] {e}")

# Test 3: Start evolution (teste real!)
print("\n[3/4] Testando POST /api/v1/evolution/start...")
try:
    payload = {
        "symbol": "BTCUSDT",
        "interval": "1h",
        "days": 30,
        "population_size": 5,
        "n_generations": 2,
        "train_split": 0.7,
        "use_filters": False,
        "validate_best": False,
        "use_monte_carlo": False
    }
    response = requests.post(
        f"{API_URL}/api/v1/evolution/start",
        json=payload,
        timeout=30  # Aumentado para 30 segundos
    )
    print(f"Status: {response.status_code}")
    print(f"Response: {response.json()}")
    if response.status_code == 200:
        print("[OK] Evolution start endpoint OK")
        task_id = response.json().get("task_id")
        print(f"Task ID: {task_id}")

        # Test 4: Check status
        print(f"\n[4/4] Testando GET /api/v1/evolution/status/{task_id}...")
        import time
        time.sleep(2)
        status_response = requests.get(
            f"{API_URL}/api/v1/evolution/status/{task_id}",
            timeout=5
        )
        print(f"Status: {status_response.status_code}")
        print(f"Response: {status_response.json()}")
        if status_response.status_code == 200:
            print("[OK] Status endpoint OK")
        else:
            print("[ERRO] Status endpoint falhou")
    else:
        print("[ERRO] Evolution start falhou")
except Exception as e:
    print(f"[ERRO] {e}")

print("\n" + "="*60)
print("TESTE COMPLETO")
print("="*60)
