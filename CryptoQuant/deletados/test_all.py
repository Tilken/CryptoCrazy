"""
Script de teste completo para verificar todos os módulos do CryptoQuant.
Execute este script para diagnosticar problemas de importação.
"""

import sys
from pathlib import Path

# Adiciona diretório pai ao path se necessário
current_dir = Path.cwd()
if current_dir.name == "CryptoQuant":
    parent_dir = current_dir.parent
    parent_str = str(parent_dir)
    if parent_str not in sys.path:
        sys.path.insert(0, parent_str)
        print(f"[INFO] Adicionado ao PYTHONPATH: {parent_dir}")
else:
    # Se não está em CryptoQuant, adiciona o diretório atual
    current_str = str(current_dir)
    if current_str not in sys.path:
        sys.path.insert(0, current_str)
        print(f"[INFO] Adicionado ao PYTHONPATH: {current_dir}")

print("=" * 60)
print("TESTE COMPLETO - CryptoQuant")
print("=" * 60)

errors = []
success = []

# Teste 1: Import do pacote raiz
print("\n[1] Testando import do pacote raiz...")
try:
    import CryptoQuant
    print(f"    [OK] CryptoQuant importado de: {CryptoQuant.__file__}")
    success.append("CryptoQuant")
except Exception as e:
    print(f"    [ERRO] {e}")
    errors.append(f"CryptoQuant: {e}")

# Teste 2: Data Engine
print("\n[2] Testando Data Engine...")
try:
    from CryptoQuant.data_engine import DataLoader
    print(f"    [OK] DataLoader importado")
    success.append("DataLoader")
except Exception as e:
    print(f"    [ERRO] {e}")
    errors.append(f"DataLoader: {e}")

# Teste 3: Physics Lab
print("\n[3] Testando Physics Lab...")
try:
    from CryptoQuant.physics_lab import (
        calculate_shannon_entropy,
        calculate_hurst_exponent,
        detect_low_entropy_regime,
        classify_market_regime
    )
    print(f"    [OK] Physics Lab importado")
    success.append("Physics Lab")
except Exception as e:
    print(f"    [ERRO] {e}")
    errors.append(f"Physics Lab: {e}")

# Teste 4: Genome
print("\n[4] Testando Genome...")
try:
    from CryptoQuant.genome import create_toolbox, create_primitive_set
    print(f"    [OK] Genome importado")
    success.append("Genome")
except Exception as e:
    print(f"    [ERRO] {e}")
    errors.append(f"Genome: {e}")

# Teste 5: Simulation
print("\n[5] Testando Simulation...")
try:
    from CryptoQuant.simulation import VectorBTBacktester
    print(f"    [OK] Simulation importado")
    success.append("Simulation")
except Exception as e:
    print(f"    [ERRO] {e}")
    errors.append(f"Simulation: {e}")

# Teste 6: Validation
print("\n[6] Testando Validation...")
try:
    from CryptoQuant.validation import validate_strategy, calculate_dsr
    print(f"    [OK] Validation importado")
    success.append("Validation")
except Exception as e:
    print(f"    [ERRO] {e}")
    errors.append(f"Validation: {e}")

# Teste 7: Portfolio
print("\n[7] Testando Portfolio...")
try:
    from CryptoQuant.portfolio import optimize_strategies_portfolio, clean_correlation_matrix_rmt
    print(f"    [OK] Portfolio importado")
    success.append("Portfolio")
except Exception as e:
    print(f"    [ERRO] {e}")
    errors.append(f"Portfolio: {e}")

# Teste 8: Production
print("\n[8] Testando Production...")
try:
    from CryptoQuant.production import PortfolioManager, StrategyExecutor, AlertManager
    print(f"    [OK] Production importado")
    success.append("Production")
except Exception as e:
    print(f"    [ERRO] {e}")
    errors.append(f"Production: {e}")

# Teste 9: Workflow
print("\n[9] Testando Workflow...")
try:
    from CryptoQuant.workflow import StrategyMiner, MiningConfig, StrategyDatabank
    print(f"    [OK] Workflow importado")
    success.append("Workflow")
except Exception as e:
    print(f"    [ERRO] {e}")
    errors.append(f"Workflow: {e}")

# Resumo
print("\n" + "=" * 60)
print("RESUMO")
print("=" * 60)
print(f"Sucessos: {len(success)}/{9}")
print(f"Erros: {len(errors)}/{9}")

if errors:
    print("\n[ERRO] Problemas encontrados:")
    for error in errors:
        print(f"  - {error}")
    print("\nSolucao:")
    print("  1. Certifique-se de estar no diretorio correto")
    print("  2. Execute: pip install -e .")
    print("  3. Verifique se todas as dependencias estao instaladas")
    sys.exit(1)
else:
    print("\n[OK] TODOS OS MODULOS FUNCIONANDO CORRETAMENTE!")
    print("=" * 60)
