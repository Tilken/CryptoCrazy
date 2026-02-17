# ETAPAS – Guideline do Projeto CryptoQuant

Este arquivo é a **base de referência** para o que foi feito e o que falta. Use sempre como guia.

- **Fez algo listado aqui?** → Marque como concluído ou remova da lista de pendentes.
- **Precisa fazer algo novo?** → Adicione em "A fazer" ou na etapa correspondente.
- **Dúvida sobre prioridade?** → Siga a ordem das etapas.

---

## Estrutura do fluxo

1. **Evolution (mining)** → gera estratégias aprovadas e salva no DB.
2. **Estratégias salvas** → listadas em GET `/api/v1/portfolio/strategies`.
3. **Backtest Studio** → rodar backtest (templates OU estratégias salvas por ID).
4. **Portfolio Optimizer** → recebe `strategy_ids`, otimiza pesos (HRP, RMT, equal_weight, max_sharpe).
5. **Ver detalhes** → após evolução, usuário pode ver detalhes da estratégia e ir para Portfolio/Backtest.

---

## Concluído

- [x] **Portfolio API** – Corrigir import: usar `optimize_portfolio_hrp` de `CryptoQuant.portfolio`. HRP e RMT usam a mesma função com `use_rmt=True`.
- [x] **total_return ao salvar estratégia** – Evolution salva `total_return` (proxy) para o Portfolio não falhar.
- [x] **GET /portfolio/strategies** – Listar estratégias salvas; query `ids=11,12,13` para buscar por IDs.
- [x] **Fallback portfolio** – Se estratégia não tem backtest nem `total_return`, usar Sharpe como proxy.
- [x] **Evolution → Portfolio** – Botão "Otimizar portfólio com estas" com IDs preenchidos.
- [x] **Matriz de correlação** – Portfolio retorna correlação válida em [-1, 1] (não mais valores > 1).
- [x] **Resposta do optimize** – Inclui `strategies`: array com id, name, symbol, timeframe, sharpe_ratio, oos_sharpe, total_return, weight por estratégia.
- [x] **Ver detalhes (Evolution)** – Modal busca estratégias por IDs e mostra tabela: ID, Nome, Símbolo, TF, Sharpe, OOS Sharpe, Retorno.
- [x] **Portfolio Optimizer UI** – Resumo (método, retorno, Sharpe), tabela StrategyQuant (estratégias + peso), matriz de correlação explicada.
- [x] **Backtest Studio (backend)** – POST `/api/v1/backtest/run` aceita `strategy_id` opcional; carrega genome do DB, monta features com indicadores padrão, compila e roda backtest.
- [x] **Backtest Studio (frontend)** – Lista estratégias salvas (GET `/portfolio/strategies`), dropdown Template vs Estratégia salva; envia `strategy_id` quando selecionada; suporte a `initialStrategyIds` vindo do modal "Rodar Backtest".
- [x] **Ver detalhes completos** – Modal com best_train_fitness, best_test_fitness, generation, approved_count, saved_strategy_ids, tabela de desempenho por estratégia; botões "Otimizar portfólio com estas" e "Rodar Backtest" (leva ao Backtest Studio com IDs).
- [x] **Fitness composto** – `fast_evaluate_fitness(..., fitness_formula="sharpe_with_dd")` usa 0.7×Sharpe + 0.3×(1−|max_drawdown|); `sharpe_simple` mantém comportamento original. Parâmetro `fitness_formula` no payload de evolução e em EvolutionConfig (UI).
- [x] **Log de rejeição** – Rejeições usam `filter_type.name` e `message` do FilterResult; log explícito: "Rejection logged: MIN_SHARPE - Failed MIN_SHARPE: Sharpe: -0.54 (mínimo: 0.5)".
- [x] **Indicadores dinâmicos no backtest** – Ao salvar estratégia, `metadata.indicators_config` guarda a lista de indicadores usados na evolução; POST `/backtest/run` com `strategy_id` usa esses indicadores (fallback para default se vazio).
- [x] **Validação Walk-Forward** – POST `/api/v1/validation/walk-forward` (strategy_id, n_periods, is_ratio, etc.); usa `validation/walk_forward.run_walk_forward_matrix`; retorna métricas agregadas + `equity_curve_oos` + `total_oos_return_compound`.
- [x] **UI Walk-Forward** – No modal "Ver detalhes completos", botão "Rodar Validação Walk-Forward"; componente `WalkForwardResults` com curva de capital OOS e métricas (Sharpe OOS, retorno composto, consistência, overfit).

---

## A fazer (pendentes)

- (Nenhum item pendente deste ciclo; próximos ciclos podem acrescentar aqui.)

---

## Referência rápida

| Item | Onde | Status |
|------|------|--------|
| Portfolio HRP/RMT | `backend/api/routes/portfolio.py` | OK |
| Listar estratégias | GET `/api/v1/portfolio/strategies` | OK |
| Backtest por strategy_id | `backend/api/routes/backtest.py` + BacktestViewer | OK |
| Ver detalhes (Evolution) | `EvolutionResults.js` (modal + Rodar Backtest) | OK |
| Fitness (Sharpe + DD) | `simulation/fast_backtester.py` + `evolution/evolver.py` + EvolutionConfig | OK (`fitness_formula`) |
| Log rejeição | `backend/api/routes/evolution.py` (filter_type + message) | OK |
| Backtest indicadores | `save_strategy_to_db` (metadata.indicators_config) + `backtest/run` | OK |
| Walk-Forward | `backend/api/routes/validation.py` + `WalkForwardResults.js` | OK |

---

## Como usar este arquivo

1. Antes de implementar: leia a seção **A fazer** e a **Referência rápida**.
2. Ao terminar uma tarefa: marque em **Concluído** e remova ou atualize em **A fazer**.
3. Novas demandas: acrescente em **A fazer** com sub-itens claros (backend/front/doc).
