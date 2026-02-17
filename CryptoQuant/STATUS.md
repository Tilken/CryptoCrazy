# Status do Projeto – CryptoQuant

**Última atualização:** Janeiro 2026  
**Versão API:** 0.2.0

---

## Estado geral

| Aspecto | Status | Notas |
|--------|--------|--------|
| **Backend (FastAPI)** | ✅ Estável | Health, Data, Cache, Evolution, Backtest, Portfolio, Validation, Analytics, Live (opcional) |
| **Evolução genética** | ✅ Funcional | Thread em background, filtros com _param(), rejeições logadas, multi-timeframe com freq correta |
| **Cache de dados** | ✅ Funcional | SQLite, download por timeframe, “1m + build” (5m/15m/1h/4h/1d), validação de qualidade |
| **Frontend (React)** | ✅ Funcional | Data Manager (agrupado por símbolo), Evolution Lab, Backtest, Portfolio, Validation, Analytics |
| **Persistência** | ✅ OK | evolutionTasks não persistidos no localStorage (evita QuotaExceeded); activeEvolutionIds persistidos |
| **Celery** | ⚠️ Desligado | USE_CELERY=False; se ativar, falta import de celery_app no endpoint de status |
| **Unificação de cache / cache 1m** | 🔄 Em andamento | Claude ajustando cache 1m e unificação (backtest/validation → SQLite) para análises mais detalhadas |
| **Testes automatizados** | ❌ Inexistente | Nenhum pytest/CI; recomendado para evolution e cache |

---

## Funcionalidades entregues

- Evolução genética com DEAP (GP), filtros (Hurst, entropia, min trades, min Sharpe, max drawdown, min win rate, CPCV, DSR, data quality), validação OOS e Monte Carlo opcional.
- Multi-timeframe: teste do melhor indivíduo em vários intervalos (1m, 5m, 15m, 1h, 4h, 1d) com freq correta no VectorBT.
- Data Manager: stats do cache, “Baixar 1m e gerar timeframes”, download por símbolo/intervalo/dias, tabela agrupada por símbolo, delete por símbolo/intervalo.
- Rejeições: estatísticas por motivo no frontend; log em arquivo (rejection_analyzer) em `CryptoQuant/logs/rejections/`.
- Backtest de estratégias evoluídas (por strategy_id) e templates (SMA, RSI, MACD, Bollinger).
- Walk-Forward e otimização de portfólio (HRP, RMT, etc.) via API.
- Código não usado movido para `deletados/` (workflow, production, risk, seed_strategies, fitness_with_validation, post_mining_validator, stress_testing).

---

## Problemas conhecidos (resumo)

1. **Celery:** uso de `celery_app` em `get_evolution_status` sem import quando USE_CELERY=True.
2. **Dois caches:** SQLite (evolution + data_cache API) vs DataCache em memória (backtest, validation).
3. **Path:** analytics usa `parents[3]`, demais rotas usam `parents[4]` para raiz do projeto.
4. **Timeout:** 30s no frontend pode ser pouco para download 1m (4 anos) ou evoluções longas.
5. **Log de rejeições:** garantir um único diretório (ex.: `CryptoQuant/logs/rejections/`) em todo o código.

Detalhes e ações sugeridas: ver **HANDOFF_DEV.md**.

---

## Próximos passos sugeridos

1. **Em andamento (Claude):** Cache de 1m e unificação de fonte de dados (backtest/validation → SQLite).
2. Corrigir ou remover dependência de Celery no endpoint de status.
3. Padronizar raiz do projeto (sys.path) em todas as rotas.
4. Adicionar testes de integração (evolution, download-1m-build).
5. Ajustar timeout e/ou fluxo de long-running requests no frontend.
6. Garantir um único diretório para log de rejeições (CryptoQuant/logs/rejections/) em todo o código.

---

*Este arquivo deve ser atualizado sempre que o estado geral do projeto ou as prioridades mudarem.*
