# quant_core

Motor quant modular, determinístico e anti-overfitting, construído sob quatro princípios:

1. **IA apenas como Pesquisadora Quant:** propõe hipóteses e gera código Python determinístico; **zero chamadas de LLM** no caminho de sinal, risco ou execução.
2. **Validação Anti-Overfitting como núcleo:** separação estrita IS/OOS (`HoldoutVault`), Walk-Forward real, CPCV, PBO, DSR com contador global de trials, custos realistas (maker/taker, slippage penalizado, funding histórico real) e análise por regime.
3. **Carteira Multi-Estratégia:** avaliação pela correlação real de retornos, contribuição marginal ao risco e *volatility targeting*.
4. **Arquitetura desacoplada de mercado:** Fase 1 focada em **Cripto (1h, 4h, 1D)** via Binance e Bybit (spot + perpétuos + funding + Open Interest); Fase 2 preparada para plugar **B3 Swing/Diário+** via `B3Base`.

## Estrutura

```text
quant_core/
├── configs/
│   ├── universe_crypto_phase1.yaml   # Universo líquido Cripto Fase 1
│   ├── holdout_registry.yaml         # Registro imutável de janelas de holdout
│   └── validation_policy.yaml        # Política e thresholds anti-overfitting
├── src/quant_core/
│   ├── domain/                       # Contratos puros independentes de exchange/mercado
│   └── data/                         # Adaptadores (Binance/Bybit), ParquetDataStore, qualidade e HoldoutVault
└── tests/                            # Suíte offline + testes opcionais de rede (-m network)
```

## Uso rápido (Marco 1 — Pipeline de Dados)

```powershell
# Rodar testes offline
pytest

# Definir PYTHONPATH (ou instalar com pip install -e .)
$env:PYTHONPATH = "src"

# Verificar saúde das fontes (Binance + Bybit)
python -m quant_core.data.cli health

# Baixar histórico (1h, 4h, 1d — perp + spot + funding + OI)
# Nota PowerShell: sempre coloque listas com vírgula entre aspas ("1h,4h,1d")
python -m quant_core.data.cli sync --symbols "BTC,ETH,SOL" --timeframes "1h,4h,1d" --days 730 --include-spot --include-funding --include-oi

# Auditar qualidade e reconciliar Binance vs Bybit
python -m quant_core.data.cli audit --symbols "BTC,ETH,SOL" --timeframes "4h,1d"
python -m quant_core.data.cli reconcile --symbols "BTC,ETH,SOL" --timeframe 4h --funding

# Verificar status do HoldoutVault
python -m quant_core.data.cli holdout-status
```
