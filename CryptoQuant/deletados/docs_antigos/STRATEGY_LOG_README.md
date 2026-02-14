# Log de Estratégias (Strategy Log)

O miner grava um log em **JSON Lines** (uma linha JSON por evento) para você analisar rejeições, estratégias aprovadas e contexto de configuração. Use esse arquivo para enviar ao desenvolvedor ou para análise local.

## Onde fica o arquivo

- **Caminho:** `{databank_path}/strategy_log.jsonl`  
  Exemplo: `CryptoQuant/data/databank/strategy_log.jsonl` (se o databank for `data/databank`).

## Tipos de evento

Cada linha é um JSON com campo `"event"` e `"ts"` (timestamp ISO).

### 1. `run_start` – Início de uma tentativa de mineração

- **attempt_id:** número da tentativa (1, 2, 3, …)
- **config:** snapshot da configuração (population_size, n_generations, min_sharpe, use_monte_carlo, etc.)
- **data:** n_candles, source_timeframe, symbol (se houver)

Serve para: saber com quais parâmetros cada tentativa foi feita.

### 2. `rejection` – Estratégia rejeitada em algum estágio

- **attempt_id**, **stage:** `"IS"` | `"OOS"` | `"MC"` | `"validation"` | `"multi_tf"`
- **reason:** motivo (ex: `train_fitness_below_min_sharpe`, `test_fitness_below_min_sharpe_or_none`, `monte_carlo_not_robust`, etc.)
- **generation:** última geração da evolução
- **train_fitness**, **test_fitness:** valores no momento da rejeição
- **metrics**, **monte_carlo**, **validation:** detalhes quando aplicável

Serve para: ver onde a maioria falha (IS vs OOS vs MC vs validação) e ajustar filtros/limiares.

### 3. `strategy_saved` – Estratégia aprovada e salva no databank

- **strategy_id**, **attempt_id**
- **tree_repr:** árvore GP em texto (expressão da estratégia)
- **metrics:** sharpe_ratio, total_return, max_drawdown, win_rate, num_trades, train_fitness, test_fitness
- **generation**, **data:** n_candles, source_timeframe, symbol
- **config_snapshot:** parâmetros principais usados
- **validation_results**, **monte_carlo_results**, **filter_results:** quando existirem

Serve para: auditar o que passou, comparar árvores das melhores estratégias e repetir configurações que funcionam.

## Como usar

1. Rode a mineração normalmente (pela app ou pelo miner).
2. Envie o arquivo `strategy_log.jsonl` (ou um trecho relevante) para análise.
3. Para análise local: leia linha a linha, parse cada linha como JSON e filtre por `event`, `stage` ou `reason`.

Exemplo em Python:

```python
import json
with open("data/databank/strategy_log.jsonl", encoding="utf-8") as f:
    for line in f:
        if not line.strip():
            continue
        obj = json.loads(line)
        if obj.get("event") == "rejection":
            print(obj["stage"], obj["reason"], obj.get("train_fitness"), obj.get("test_fitness"))
        elif obj.get("event") == "strategy_saved":
            print("SAVED", obj["strategy_id"], obj["metrics"].get("sharpe_ratio"))
```

## Informações que ajudam a melhorar o projeto

- **Proporção de rejeições por stage:** muitos falhos em OOS sugerem overfitting; muitos em MC sugerem falta de robustez.
- **Valores de train_fitness vs test_fitness nas rejeições:** gap grande indica overfitting.
- **Árvores (tree_repr) das estratégias salvas:** padrões comuns (indicadores, profundidade) para guiar primitives e limites.
- **Configurações (config_snapshot) das estratégias salvas:** população, gerações e filtros que mais geram boas estratégias.
- **monte_carlo_results / validation_results:** detalhes para afinar limiares (pass_rate, confidence, etc.).
