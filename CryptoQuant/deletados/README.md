# Código removido do fluxo principal (deletados)

Estes módulos e scripts **não são usados** pela API nem pelo frontend atuais. Foram movidos para manter o projeto enxuto e evitar confusão.

## Conteúdo

- **workflow/** – Strategy Miner, Databank, Strategy Log (mineração contínua; não usado pela API).
- **production/** – Portfolio Manager, Strategy Executor, Monitor, Alertas (produção/live antiga).
- **risk/** – Position sizing (Kelly, Volatility Targeting); usado apenas por `production`.
- **seed_strategies.py** – Estratégias semente para evolução (exemplos/diagnóstico).
- **fitness_with_validation.py** – Avaliação de fitness com validação integrada (substituída pelo fluxo atual).
- **post_mining_validator.py** – Validador pós-mineração.
- **stress_testing.py** – Stress tester de estratégias.
- **examples/** e scripts de teste (app.py, app_v2.py, test_*.py) – exemplos e testes legados.

## Como rodar scripts em deletados

Os scripts aqui importam `CryptoQuant.*` (evolução, genome, simulation, etc.). Para executá-los:

1. Rode a partir da **raiz do repositório** (onde está a pasta `CryptoQuant`):
   ```bash
   cd /caminho/para/CryptoCrazy
   python -m CryptoQuant.deletados.examples.algum_script
   ```
2. Ou adicione a raiz ao `sys.path` no início do script e use imports absolutos `CryptoQuant.workflow` etc.  
   Como `workflow`, `production` e `risk` estão em `deletados/`, esses imports **CryptoQuant.workflow** deixarão de funcionar a menos que você adicione um stub em `CryptoQuant` que re-exporte a partir de `deletados`. Para uso eventual, prefira rodar como no item 1 ou ajustar os imports para apontar para `deletados.workflow`, `deletados.production`, `deletados.risk` (com a pasta `deletados` no path).

## Não remova

A pasta **deletados** pode ser útil para referência ou para reativar funcionalidades no futuro. Se for limpar o repositório, faça backup antes de apagar.
