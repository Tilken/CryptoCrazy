"""
Teste do Continuous Mining Mode
Inicia mining contínuo e monitora progresso
"""

import requests
import time
import json

API_URL = "http://localhost:8000"

print("="*60)
print("TESTE DE CONTINUOUS MINING")
print("="*60)

# Configuração do mining
mining_config = {
    "symbol": "BTCUSDT",
    "interval": "1h",
    "days": 180,

    # Evolution params (pequenos para teste)
    "population_size": 50,
    "n_generations": 20,
    "train_split": 0.7,

    # Filters (não muito rigorosos para teste)
    "use_filters": True,
    "min_sharpe": 0.3,
    "min_trades_per_week": 0.5,

    # Validation (desabilitado para teste rápido)
    "validate_best": False,
    "use_monte_carlo": False,

    # CONTINUOUS MINING
    "continuous_mode": True,
    "target_strategies": 5,  # Apenas 5 para teste rápido
    "auto_save": True,
}

print("\n[1] Iniciando Continuous Mining...")
print(f"   Target: {mining_config['target_strategies']} estratégias")
print(f"   Filtros: Sharpe ≥ {mining_config['min_sharpe']}, Trades/week ≥ {mining_config['min_trades_per_week']}")
print()

try:
    response = requests.post(
        f"{API_URL}/api/v1/evolution/start",
        json=mining_config,
        timeout=10
    )

    if response.status_code != 200:
        print(f"[ERRO] Falha ao iniciar mining: {response.status_code}")
        print(response.text)
        exit(1)

    data = response.json()
    task_id = data.get("task_id")
    print(f"[OK] Mining iniciado!")
    print(f"   Task ID: {task_id}")
    print()

except Exception as e:
    print(f"[ERRO] Não conseguiu conectar ao backend: {e}")
    print("\nCERTIFIQUE-SE QUE O BACKEND ESTÁ RODANDO!")
    print("Execute: cd backend && run_api.bat")
    exit(1)

# Monitora progresso
print("[2] Monitorando progresso...")
print("   (Pressione Ctrl+C para cancelar mining)")
print()
print("-"*60)

last_message = ""
approved_count = 0

try:
    while True:
        time.sleep(2)  # Polling a cada 2 segundos

        try:
            status_response = requests.get(
                f"{API_URL}/api/v1/evolution/status/{task_id}",
                timeout=5
            )

            if status_response.status_code != 200:
                print(f"[ERRO] Falha ao consultar status: {status_response.status_code}")
                break

            status = status_response.json()
            current_status = status.get("status")
            message = status.get("message", "")
            progress = status.get("progress", 0)

            # Mostra mensagem se mudou
            if message != last_message:
                print(f"[{current_status.upper()}] {message}")
                last_message = message

            # Se completou ou falhou, mostra resultado
            if current_status == "completed":
                print()
                print("-"*60)
                print("[CONCLUÍDO] Mining finalizado!")
                print()

                result = status.get("result", {})

                if "approved_count" in result:
                    # Continuous mining result
                    print(f"   Total runs: {result.get('total_runs')}")
                    print(f"   Estratégias aprovadas: {result.get('approved_count')}")
                    print(f"   Taxa de aprovação: {result.get('approval_rate', 0):.1f}%")
                    print(f"   Melhor fitness: {result.get('best_fitness_overall', 0):.4f}")
                    print()
                    print(f"   IDs salvos: {result.get('saved_strategy_ids', [])}")
                else:
                    # Single run result
                    print(f"   Train fitness: {result.get('best_train_fitness', 0):.4f}")
                    print(f"   Test fitness: {result.get('best_test_fitness', 0):.4f}")
                    print(f"   Passou filtros: {result.get('passed_filters', False)}")
                    print(f"   Aprovada: {result.get('approved', False)}")

                print()
                break

            elif current_status == "failed":
                print()
                print("-"*60)
                print("[FALHOU] Mining encontrou erro!")
                print(f"   Erro: {message}")
                print()
                break

        except Exception as e:
            print(f"[ERRO] Erro ao consultar status: {e}")
            break

except KeyboardInterrupt:
    print()
    print()
    print("[CANCELADO] Usuário interrompeu o monitoramento")
    print(f"   O mining continua rodando no backend")
    print(f"   Para cancelar: DELETE {API_URL}/api/v1/evolution/cancel/{task_id}")
    print()

print("="*60)
print("TESTE COMPLETO")
print("="*60)
