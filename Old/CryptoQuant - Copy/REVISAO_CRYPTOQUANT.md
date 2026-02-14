# Revisão da pasta CryptoQuant

Revisão feita para conferir se a estrutura, código e documentação estão alinhados com o objetivo do projeto: **Quant Factory** — sistema de trading algorítmico com programação genética, econofísica e validação estatística.

---

## 1. Objetivo do projeto (o que pretendemos)

- **Fase 1**: Data Engine (Polars, reamostragem, Bybit).
- **Fase 2**: Physics Lab (Shannon, Hurst) + Genetic Engine (DEAP, genome, Numba).
- **Fase 3**: Validação (CPCV, DSR).
- **Fase 4**: Portfólio (HRP, RMT).
- **Fase 5**: Produção (executor, monitor, alertas).
- **Fase 6 / Workflow**: Mineração contínua de estratégias com interface NiceGUI (configuração, mineração, portfólio).

Tudo isso está descrito em `RESUMO_COMPLETO.md` e `ESTRUTURA_FINAL.md`.

---

## 2. Estrutura atual — em acordo

| Módulo        | Descrição                    | Status |
|---------------|------------------------------|--------|
| `data_engine/`| DataLoader, BybitDataFetcher, cache, resampler | OK |
| `physics_lab/`| Entropia, Hurst (fractal)     | OK |
| `genome/`     | DEAP, primitives, compiler, indicators | OK |
| `simulation/` | VectorBT, fast_backtester, fitness | OK |
| `validation/` | CPCV, DSR, walk_forward, validator | OK |
| `portfolio/`  | HRP, RMT, optimizer          | OK |
| `production/` | executor, monitor, alerts, manager | OK |
| `evolution/`  | GeneticEvolver, filters, Monte Carlo | OK |
| `workflow/`   | StrategyMiner, MiningConfig, Databank | OK |
| `app.py`      | Interface NiceGUI (Config, Mineração, Portfólio) | OK |

O `workflow/miner.py` usa corretamente `GeneticEvolver` e `EvolutionConfig` e monta o funil IS/OOS → filtros → validação → databank. A app usa `MiningConfig` na UI e o miner converte para `EvolutionConfig` internamente.

---

## 3. Inconsistências encontradas e correções

### 3.1 Documentação desatualizada

| Arquivo | Problema | Correção |
|---------|----------|----------|
| **README.md** | Cita `test_imports.py` (arquivo não existe; o correto é `test_all.py`) | Atualizar para `test_all.py` |
| **README.md** | Link para `README_FASE2.md` (arquivo não existe) | Remover link ou apontar para `RESUMO_COMPLETO.md` / `README_FASE3.md` |
| **README.md** | Status: Fases 3 e 4 como "próximas" | Atualizar: todas as fases implementadas (ver `RESUMO_COMPLETO.md`) |
| **QUICK_SETUP.md** | Cita `test_imports.py` | Trocar para `test_all.py` |
| **QUICK_SETUP.md** | Cita `install_package.bat` e `install_package.sh` (removidos) | Usar `pip install -e .` e `setup_env.bat` / `setup_env.sh` |
| **COMO_EXECUTAR_APP.md** | Descreve **Streamlit** (porta 8501, `streamlit run`) | A app é **NiceGUI** (porta 8080, `python app.py` ou `run_app.bat`) | Reescrever para NiceGUI |

### 3.2 Arquivos de teste

- **test_imports.py**: não existe (foi substituído por `test_all.py`, conforme `LIMPEZA_ARQUIVOS.md`).
- **test_all.py**: existe e testa CryptoQuant, data_engine, physics_lab, genome, simulation, validation, portfolio, evolution, workflow. É o script correto para “testar imports” e smoke tests.

### 3.3 Execução da aplicação

- **run_app.bat**: correto — inicia NiceGUI com `python app.py`, porta 8080.
- **COMO_EXECUTAR_APP.md**: estava inteiro em cima de Streamlit; precisa refletir NiceGUI e `run_app.bat`.

---

## 4. Checklist de conformidade

| Item | Estado |
|------|--------|
| Estrutura de módulos (Fases 1–6) | OK |
| workflow/miner integra evolution + genome + simulation | OK |
| app.py usa MiningConfig, BybitDataFetcher, StrategyMiner, databank, portfolio | OK |
| Timer da UI no contexto da página (evitar "parent slot deleted") | OK (já corrigido) |
| requirements.txt com nicegui, plotly, numpy &lt; 2, vectorbt | OK |
| setup.py e pip install -e . | OK |
| README e QUICK_SETUP referenciam script de teste existente | Corrigir → test_all.py |
| README sem link quebrado (README_FASE2) e status atualizado | Corrigir |
| Documento “como executar a app” descreve NiceGUI | Corrigir → COMO_EXECUTAR_APP.md |
| QUICK_SETUP não referencia scripts removidos (install_package.*) | Corrigir |

---

## 5. Resumo

- **Código e arquitetura**: em linha com o que se pretende — Data Engine, Physics, Genome, Simulation, Validation, Portfolio, Production, Evolution e Workflow (miner + app NiceGUI) estão presentes e integrados.
- **Documentação**: havia inconsistências (test_imports vs test_all, README_FASE2 inexistente, status das fases, COMO_EXECUTAR descrevendo Streamlit, QUICK_SETUP citando install_package). As correções indicadas acima deixam a pasta **de acordo com o que pretendemos** do ponto de vista de estrutura, uso e documentação.

As alterações foram aplicadas nos arquivos:
- **README.md**: `test_imports.py` → `test_all.py`; status das Fases 1–6 atualizado; link para `README_FASE2.md` substituído por referências a README_FASE3/4/5/6 e `RESUMO_COMPLETO.md`.
- **QUICK_SETUP.md**: `test_imports.py` → `test_all.py`; remoção de referências a `install_package.bat`/`.sh`; uso de `setup_env.bat` / `setup_env.sh`.
- **COMO_EXECUTAR_APP.md**: conteúdo reescrito para NiceGUI (porta 8080, `python app.py`, `run_app.bat`), substituindo a descrição antiga em cima de Streamlit.
