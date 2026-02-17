# Roadmap: Metastratégia (Minerador + Piloto Adaptativo)

Visão de produto para evoluir o CryptoQuant de "motor que gera muitas estratégias" para "sistema que escolhe a estratégia certa para o regime atual". O minerador descobre especialistas; o piloto adapta qual usar.

Referências: STATUS.md, HANDOFF_DEV.md.

---

## Conceito

| Componente | Função | Base no projeto |
|------------|--------|------------------|
| **Minerador** | Gera e filtra muitas estratégias (evolução genética). Encontra "pepitas" por regime. | Evolution (evolver, filters), cache SQLite, backtest |
| **Sensor de pista** | Identifica o regime de mercado atual (bull, bear, sideways). | physics_lab (Hurst, entropia, classify_market_regime) |
| **Piloto (Maestro)** | Decide qual estratégia especialista ativar conforme o regime. | Novo módulo (orchestrator / regime_router); production/ em deletados não precisa ser reativado inteiro |

---

## Etapa 1: Garagem de especialistas

**Objetivo:** Usar a evolução atual para criar um portfólio de estratégias por tipo de mercado.

**Ações para o dev:**

1. **Evoluções temáticas**  
   Rodar evoluções separadas, cada uma treinada em um período que represente um regime:
   - **Bull:** dados de forte alta (ex.: 2020–2021). Salvar melhores com metadado `regime_specialty: 'BULL_TREND'`.
   - **Bear:** dados de forte baixa (ex.: 2022). `regime_specialty: 'BEAR_TREND'`.
   - **Lateral:** período de baixa volatilidade / range. `regime_specialty: 'SIDEWAYS'`.

2. **Metadados no banco**  
   Ao salvar estratégia aprovada (evolution → `save_strategy_to_db`), incluir em `metadata` o campo `regime_specialty` (ex.: a partir do intervalo ou do período de dados usados na evolução, ou de um parâmetro explícito na request).

3. **API/UI (opcional)**  
   Permitir escolher "regime alvo" ao iniciar evolução (ex.: bull/bear/sideways) e persistir no Strategy.metadata para consulta posterior pelo piloto.

**Entregável:** Estratégias no DB com `regime_specialty` preenchido, prontas para serem selecionadas pelo piloto.

---

## Etapa 2: Sensor de pista (detector de regime)

**Objetivo:** Módulo que analisa os dados recentes e retorna o regime atual.

**Ações para o dev:**

1. **Módulo MarketRegimeDetector**  
   Novo arquivo em `physics_lab/` ou `analysis/` (ex.: `physics_lab/regime_detector.py` ou estender o que já existe em `regime_detection.py`).

2. **Lógica de detecção**  
   - **v1 (simples):** Inclinação de EMA de longo período (ex.: 200). Positiva → BULL_TREND, negativa → BEAR_TREND, próxima de zero → SIDEWAYS.
   - **v2:** Incorporar Hurst (já em physics_lab) para distinguir tendência vs mean-reversion / aleatoriedade.

3. **Interface**  
   Função `get_current_regime(symbol, interval, lookback_bars)` que retorna um dos valores alinhados ao `regime_specialty` (ex.: `'BULL_TREND'`, `'BEAR_TREND'`, `'SIDEWAYS'`), usando dados do cache (SQLite) ou da API.

4. **Endpoint (opcional)**  
   GET `/api/v1/data/regime/{symbol}` ou similar, já usado pelo frontend para exibir regime; reutilizar ou expor o detector.

**Entregável:** `get_current_regime()` utilizável pelo orquestrador e, se desejado, pelo dashboard.

---

## Etapa 3: Maestro (piloto adaptativo)

**Objetivo:** Camada que conecta o sensor à garagem: a cada ciclo, detecta o regime, escolhe a estratégia especialista correspondente e ativa/desativa execução.

**Ações para o dev:**

1. **Módulo Orquestrador**  
   Novo módulo (ex.: `orchestrator/` ou `regime_router.py` em `backend/` ou `CryptoQuant/`):
   - Em loop (ex.: a cada 4h) ou sob demanda:
     - Chamar `get_current_regime(symbol, interval, lookback)`.
     - Buscar no DB estratégias com `regime_specialty` igual ao regime atual (e, se houver, melhor métrica histórica).
     - Definir qual estratégia está "ativa" para paper/live (ex.: flag em DB ou estado em memória).

2. **Integração com execução**  
   O módulo de live/paper (quando existir) consulta o orquestrador para saber qual estratégia executar; não é necessário reativar todo o `production/` em deletados, apenas a lógica de "quem está ativo".

3. **Dashboard**  
   Exibir regime atual e qual estratégia especialista está ativa (e opcionalmente PnL por estratégia/regime).

**Entregável:** Sistema que, em função do regime detectado, seleciona e ativa a estratégia especialista adequada.

---

## Ordem sugerida e dependências

1. Concluir melhorias atuais (cache 1m, unificação, Celery, path, testes, timeout) — ver STATUS.md e CLAUDE_LEIA_ISTO.md.
2. **Etapa 1** (garagem): evoluções temáticas + metadado `regime_specialty`.
3. **Etapa 2** (sensor): detector de regime em tempo (quase) real.
4. **Etapa 3** (maestro): orquestrador + integração com execução e dashboard.

---

*Documento de produto. Atualizar conforme decisões e implementação.*
