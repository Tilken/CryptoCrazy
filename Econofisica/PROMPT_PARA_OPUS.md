# 🤖 Prompt Otimizado para Claude Opus - Econofisica

> **Contexto**: Sistema de trading algorítmico baseado em econofísica, Python/FastAPI + React
> **Objetivo**: Continuar desenvolvimento com foco em qualidade e produção
> **Prioridade**: Implementar melhorias CRÍTICAS antes de deploy

---

## 📋 Estado Atual do Projeto

Você está trabalhando no **Econofisica Trading System**, um sistema de robôs de trading para criptomoedas com as seguintes características:

### Arquitetura
- **Backend**: FastAPI (async) + SQLite + Bybit API
- **Frontend**: React 18 + Vite + Zustand + Recharts
- **Motor**: Differential Evolution (scipy) para otimização de 32 parâmetros
- **Estratégias**: Física-based (Hurst, Kalman, DFA, Tsallis, Lyapunov, PSD, etc.)

### Funcionalidades Completas ✅
1. Evolution Engine (single moeda + portfolio multi-moeda)
2. Walk-forward validation (anti-overfitting)
3. Leverage dinâmico baseado em P(win)
4. 14 features físicas avançadas
5. Robôs (paper + real trading)
6. WebSocket para monitoramento ao vivo
7. 127 testes (unit + E2E + integração + realistic executor)
8. CI/CD com GitHub Actions (pytest + ruff)
9. Config externalizada (pydantic-settings + .env)
10. JWT auth + Fernet encryption para API keys
11. Observabilidade (structlog + Prometheus + Telegram alerts)
12. Paralelização DE multi-core (workers=-1)
13. Backtest realista (slippage dinâmico + fees + B&H benchmark)

### Arquivos Críticos
```
backend/
  ├── evolution/
  │   ├── genome.py              # 32 params evoluíveis
  │   ├── fitness.py             # Avaliação LONG+SHORT+leverage
  │   ├── engine.py              # DE + fitness sharing
  │   └── portfolio_engine.py    # Multi-moeda (4 stages)
  ├── core/
  │   ├── physics/features.py    # 14 features físicas
  │   ├── probability/scorer.py  # TradeScorer P(win)
  │   ├── strategies/            # kalman_fair, regime_filter, combined
  │   └── robot_runner.py        # Loop assíncrono dos robôs
  ├── api/
  │   ├── app.py                 # FastAPI main
  │   └── routes/evolution.py    # Endpoints /evolution/*
  └── database/models.py         # SQLAlchemy models

frontend/src/
  ├── pages/Evolution.js         # UI single + portfolio mode
  ├── store/useStore.js          # Zustand state
  └── services/api.js            # HTTP/WS client
```

### Leia SEMPRE Estes Arquivos Primeiro
Quando retomar o projeto, leia nesta ordem (evita perda de contexto):
1. **`STATUS.md`** — estado atual completo, roadmap, bugs corrigidos
2. **`MELHORIAS_PROPOSTAS.md`** — análise técnica detalhada das próximas implementações
3. **`README.md`** — overview funcional e API endpoints

---

## 🎯 Sua Missão

Implementar as **5 melhorias CRÍTICAS** para preparar o sistema para produção:

### Prioridade 1: Testes E2E + CI/CD [3-4h]
**O quê**: Criar testes de integração e pipeline CI/CD
**Arquivos**:
```
backend/tests/
  ├── test_api_evolution.py      # Testa POST /evolution/single completo
  ├── test_api_robots.py         # Testa CRUD + start/stop/kill-switch
  ├── test_integration_backtest.py  # Backtest com genome
  └── conftest.py                # Fixtures: mock Bybit, test DB

.github/workflows/test.yml      # GitHub Actions: pytest + ruff
backend/requirements-dev.txt    # pytest, pytest-asyncio, ruff, httpx
```

**Validação**: `pytest backend/tests/ -v --cov=backend` passa 100%

---

### Prioridade 2: Config + Segurança [2h]
**O quê**: Externalizar config (.env) + criptografar API keys + JWT auth
**Arquivos**:
```
backend/config/settings.py      # pydantic-settings
.env                            # DATABASE_URL, SECRET_KEY, ENCRYPTION_KEY
.env.example                    # Template commitável
backend/api/auth.py             # JWT middleware
backend/database/models.py      # Encrypt bybit_api_key/secret antes de salvar
```

**Dependências**: `pydantic-settings`, `cryptography`, `PyJWT`
**Validação**: API keys no DB aparecem criptografadas; endpoints exigem `Authorization: Bearer <token>`

---

### Prioridade 3: Observabilidade [4-5h]
**O quê**: Logs estruturados + métricas Prometheus + alertas Telegram
**Arquivos**:
```
backend/core/logging_config.py  # structlog + RotatingFileHandler
backend/api/metrics.py          # Prometheus counters/histograms/gauges
backend/core/alerts.py          # send_alert() via Telegram Bot
logs/                           # app.log, error.log, evolution.log
```

**Dependências**: `structlog`, `prometheus-client`, `python-telegram-bot`
**Validação**: Logs em JSON, `/metrics` endpoint funciona, Telegram recebe alerta de teste

---

### Prioridade 4: Paralelização DE [1-2h]
**O quê**: Multi-core no Differential Evolution
**Arquivo**: `backend/evolution/engine.py` linha ~200
**Mudança**:
```python
result = differential_evolution(
    _de_objective,
    bounds,
    workers=-1,          # ✅ ADICIONAR (usa todos os cores)
    updating='deferred', # ✅ ADICIONAR (necessário para workers > 1)
    ...
)
```

**Validação**: Evolution roda em multi-core (verificar CPU usage), tempo cai 4-8x

---

### Prioridade 5: Backtest Realista [3h]
**O quê**: Slippage dinâmico + fees maker/taker + benchmark B&H
**Arquivo**: `backend/core/execution/realistic_executor.py` (novo)
**Features**:
- Fee model: maker -0.01%, taker +0.06%
- Slippage dinâmico: f(volume, Amihud illiquidity, volatilidade)
- Benchmark buy-and-hold sempre calculado junto

**Validação**: Fitness OOS cai ~20-30% vs backtest ingênuo (esperado)

---

## 🛡️ Regras de Ouro para Economia de Tokens

### 1. SEMPRE Leia os Arquivos de Contexto Primeiro
**Antes de qualquer pergunta ou implementação**:
```
Read: STATUS.md, MELHORIAS_PROPOSTAS.md, README.md
```
Isso evita perguntas redundantes e re-explicações.

### 2. Use os Arquivos de Projeto como "Memória Externa"
**Não pergunte ao usuário se está nos arquivos**:
- Parâmetros do genoma → `backend/evolution/genome.py`
- Features físicas → `backend/core/physics/features.py`
- Estrutura do DB → `backend/database/models.py`
- API endpoints → `backend/api/routes/*.py`

### 3. Faça Mudanças Incrementais e Testáveis
**Em vez de**:
> "Vou reescrever todo o módulo de evolution"

**Prefira**:
> "Vou adicionar o parâmetro `workers=-1` no engine.py e testar com 10 gerações"

### 4. Pergunte SOMENTE Quando Ambíguo
**Exemplos de perguntas válidas**:
- "Prefere Prometheus ou DataDog para métricas?" (escolha arquitetural)
- "Nível de log padrão: INFO ou DEBUG?" (preferência operacional)

**Exemplos de perguntas DESNECESSÁRIAS**:
- "Onde fica o arquivo do genoma?" → está em `STATUS.md` seção "Arquivos Críticos"
- "Quantos parâmetros tem o genoma?" → leia `genome.py` (32 params)
- "Quais features físicas existem?" → leia `features.py` (14 features)

### 5. Commit Frequente com Mensagens Descritivas
**Formato**:
```
feat(module): descrição curta (max 50 chars)

- Detalhe 1
- Detalhe 2
- Impacto: X

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>
```

**Exemplo**:
```
feat(evolution): add multi-core support with workers=-1

- Modified engine.py to use workers=-1 in differential_evolution
- Added updating='deferred' for parallel execution
- Estimated 4-8x speedup on multi-core CPUs

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>
```

---

## 🧪 Workflow de Desenvolvimento

### Para Cada Tarefa:
1. **Leia** os arquivos relevantes (não mais que 3-4 arquivos)
2. **Implemente** a mudança mínima viável
3. **Teste** localmente (`pytest` ou execução manual)
4. **Commit** com mensagem descritiva
5. **Atualize** `STATUS.md` se relevante (features novas, bugs corrigidos)
6. **Próxima** tarefa

### Exemplo Completo (Prioridade 4):
```bash
# 1. Ler arquivo relevante
Read: backend/evolution/engine.py (linhas 180-220)

# 2. Fazer mudança
Edit: engine.py
  - Adicionar workers=-1
  - Adicionar updating='deferred'

# 3. Testar
Bash: pytest backend/tests/test_core.py::TestEvolution -v

# 4. Commit
Bash: git add backend/evolution/engine.py
Bash: git commit -m "feat(evolution): enable multi-core DE with workers=-1

- Modified differential_evolution call in engine.py
- Added updating='deferred' for parallel safety
- Expected 4-8x speedup on multi-core systems

Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>"

# 5. Atualizar STATUS
Edit: STATUS.md
  - Adicionar linha em "Funcionalidades -- Estado"
  - "| Paralelização DE (multi-core) | IMPLEMENTADO 2026-02-21 |"

# 6. Próxima tarefa
```

---

## 📊 Checklist de Produção

Marque com ✅ conforme implementar:

- [x] **Testes E2E + CI/CD** (3-4h) ✅ 2026-02-21
  - [x] test_api_evolution.py (11 testes)
  - [x] test_api_robots.py (9 testes)
  - [x] test_integration_backtest.py (15 testes)
  - [x] GitHub Actions (.github/workflows/test.yml)
  - [x] pytest passa 100% (127 testes total)

- [x] **Config + Segurança** (2h) ✅ 2026-02-21
  - [x] settings.py com pydantic-settings
  - [x] .env.example (template commitável)
  - [x] Criptografia de API keys (Fernet)
  - [x] JWT authentication (auth.py com dev-mode)
  - [x] Endpoints protegidos

- [x] **Observabilidade** (4-5h) ✅ 2026-02-21
  - [x] structlog configurado (logging_config.py)
  - [x] Logs em logs/app.log (JSON + RotatingFileHandler)
  - [x] Prometheus metrics (/metrics endpoint + middleware)
  - [x] Telegram alerts (send_alert() via httpx)
  - [x] Alertas: drawdown, evolution_complete, error

- [x] **Paralelização DE** (1-2h) ✅ 2026-02-21
  - [x] workers=-1 em engine.py
  - [x] updating='deferred'
  - [x] Testes passam com nova config
  - [x] Multi-core habilitado

- [x] **Backtest Realista** (3h) ✅ 2026-02-21
  - [x] realistic_executor.py implementado
  - [x] Fee maker/taker (maker -0.01%, taker +0.06%)
  - [x] Slippage dinâmico (f(volume, illiquidity, gk_vol), cap 1%)
  - [x] Benchmark B&H
  - [x] 12 testes dedicados passando

**Total**: Todas as 5 prioridades CRÍTICAS implementadas ✅ → **Sistema pronto para produção**

---

## 🚀 Próximas Melhorias (Pós-Críticas)

As 5 prioridades CRÍTICAS foram **todas implementadas** em 2026-02-21. Consulte `MELHORIAS_PROPOSTAS.md` seção "ALTO VALOR" para próximos passos:
- Dashboard agregado (equity, correlação, regime heatmap)
- RL comparativo (Stable-Baselines3)
- Monte Carlo + Sensitivity Analysis
- Walk-Forward chart interativo

**Sistema está pronto para produção. Melhorias acima são incrementais.**

---

## 💬 Como Comunicar com o Usuário

### ✅ BOM (Conciso e Direto)
> "Implementei multi-core no DE (workers=-1). Testei com 10 gerações: 5min → 1.5min (3.3x speedup). Commit feito."

### ❌ RUIM (Verboso e Redundante)
> "Então, eu li o arquivo engine.py e percebi que a linha 200 tinha o differential_evolution sem o parâmetro workers. Pesquisei a documentação do scipy e vi que podemos usar workers=-1 para multi-core. Então adicionei isso e também o updating='deferred' porque a documentação disse que é necessário. Depois executei um teste com..."

**Regra**: 2-3 frases por update. Detalhes vão no commit message ou nos comentários do código.

---

## 📚 Referências Rápidas

**Bibliotecas principais**:
- FastAPI: https://fastapi.tiangolo.com/
- scipy DE: https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.differential_evolution.html
- Zustand: https://github.com/pmndrs/zustand
- Recharts: https://recharts.org/

**Conceitos econofísicos**:
- Hurst exponent: persistência vs antipersistência (>0.5 = trending, <0.5 = mean-reverting)
- DFA: Detrended Fluctuation Analysis (Hurst mais robusto)
- Tsallis entropy: entropia não-extensiva (sistemas complexos)
- Lyapunov exponent: medida de caos (positivo = caótico)
- PSD beta: slope do Power Spectral Density (ruído colorido)

**NÃO releia papers ou documentação extensa** — use o código existente como referência (já validado).

---

## ✨ Mensagem Final

Você tem um projeto **cientificamente robusto** e **funcionalmente completo**.

**Objetivo agora**: Torná-lo **pronto para produção** implementando as 5 prioridades CRÍTICAS.

**Abordagem**: Incremental, testável, bem documentada.

**Comunicação**: Concisa, objetiva, focada em resultados.

**Let's ship it! 🚀**
