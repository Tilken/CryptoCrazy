# Econofisica — Review Adversarial de Rentabilidade

**Data:** 2026-09-28
**Escopo:** diagnóstico técnico e estatístico do Econofisica v2 (clean-slate 2026-05-25/27), com foco na pergunta do Felipe: *o projeto pode ficar rentável, e a tese de "carteira com diversos robôs" resolve o problema de risco?*
**Método:** leitura do código, dos JSONs de resultado, do banco, do paper interno; re-cálculo independente das métricas; suíte de testes executada.
**Nenhum código foi alterado nesta rodada.**

---

## 0. Resumo executivo — os 10 achados que mudam a decisão

| # | Achado | Evidência |
|---|---|---|
| 1 | **Não existe holdout.** WFM/MC/SPP rodam nos MESMOS 730 dias da evolução. Zero dado reservado. | `run_multi_coin.py:148` passa `days=DAYS` (730) para `run_validation_pipeline`, o mesmo `DAYS` da evolução |
| 2 | **13 de 15 genomas v2 têm Sortino walk-forward NEGATIVO.** Sinal-teste binomial p = 0,0037. | tabela §2.1 |
| 3 | **Sharpe/Sortino inflados ~2,36× por erro de unidade.** Anualiza retornos *por trade* com `sqrt(252)` quando a taxa real é 24–94 trades/ano. | `fitness.py:138,173` |
| 4 | **DSR é um gate falso.** Recalculado com unidades consistentes: **0,0000 para os 15 genomas** (reportado: 0,80–1,00). | §2.3 |
| 5 | **CPCV-alt — a "contribuição central da v2" — nunca rodou.** Implementado e testado, chamado por nenhum pipeline. | `grep cpcv_alt` → só `tests/` |
| 6 | **PBO não existe no código.** Nunca foi implementado. | `grep -i pbo` → 0 hits |
| 7 | **Fee drag deixou de ser o assassino.** v1: 378 trades/mês → 20,8 %/mês. v2: **4,2 trades/mês → 5,6–10,8 %/ANO**. Migrar Bybit→Hyperliquid vale **~0,14 p.p./ano**. | §2.5 |
| 8 | **Os 15 genomas são o MESMO robô.** 6 dos 15 pesos de feature têm consenso de sinal 100 %/0 %. Concordância média de sinais: 0,728 (aleatório = 0,50). | §4.1 |
| 9 | **Backtest e paper executor têm contabilidade incompatível.** Backtest limita notional a 1,0× do capital; no paper real rodou até **11,05×**. | §2.6 |
| 10 | **O HEAD do git não compila.** Clean checkout quebra em `combined.py:43` (`NameError: Optional`). O sistema que funciona existe só na working tree suja, 30 commits não-pushados. | §1.2 |

**Veredito de uma linha:** a evidência de edge que existe hoje é **indistinguível de ruído de seleção**, e o edge negativo out-of-sample é estatisticamente significativo. A tese da carteira de múltiplos robôs, como está formulada, **não resolve o problema** — diversificação reduz variância, nunca converte média negativa em positiva, e os robôs atuais não são descorrelacionados. Há um caminho honesto para rentabilidade, mas ele passa por **destruir 90 % da complexidade atual**, não por empilhar robôs.

---

## 1. Estado atual

### 1.1 Localização e branches

Projeto em `CryptoCrazy/Econofisica/` — 82 arquivos Python, 26.967 linhas no backend.

Último commit que toca Econofisica: **`d26c66c` `feat(v2-physics): switch physics timeframe to 1h`**, de **2026-05-25**. Presente em `main` e em todas as feature branches (`feat/personal-portfolio-tracker-2026-05-25`, `feat/felipool-v2-2026-05-25`, `feat/morpho-pendle-2026-05-25`). Ou seja: **não há branch com trabalho Econofisica mais recente que 25/05** — o trabalho dos dias 26 e 27 (portfolio optimizer, criação dos 4 robôs paper, paper trading real, investigação do freeze) **nunca foi commitado**.

`feat/hyperliquid-client` tem 1 commit extra: `8566d56`, esqueleto de 214 linhas com 9 `TODO`/`NotImplementedError`. ~40 % implementado, parado.

### 1.2 Committed vs pendente — e por que isso importa

```
Econofisica/:  45 modificados   18 deletados   78 não-rastreados
diffstat:      63 arquivos, +6.705 / −4.182
HEAD vs origin/main: 30 commits à frente, 0 pushados
```

A reorganização de 2026-05-08 (que criou `evolution/core/`, `evolution/validation/`, `evolution/portfolio/`) **nunca foi commitada**. Resultado: o HEAD é um híbrido. Ele contém `evolution/validation/cpcv_alt.py` e `evolution/core/engine.py` (caminhos novos) mas ainda tem `evolution/walk_forward.py` no caminho antigo, e **não tem** `validation/walk_forward.py`, `validation/reality_check.py`, `validation/__init__.py`, `core/vectorized_engine.py`, `production_pipeline.py`, `portfolio/optimizer.py`, `core/decay_detector.py`, `core/telegram_bot.py` — 22 arquivos `.py` do núcleo estão apenas na working tree.

Testei: exportei o tree do HEAD e tentei importar.

```
FAIL  backend.evolution.validation.walk_forward -> NameError: name 'Optional' is not defined
FAIL  backend.evolution.core.engine             -> NameError: name 'Optional' is not defined
FAIL  backend.core.telegram_bot                 -> ModuleNotFoundError
```

Origem: `backend/core/strategies/combined.py:43` usa `Optional[...]` sem `from typing import Optional`. A versão corrigida está na working tree, não no commit.

**Consequência prática:** o paper interno (§14) afirma *"a auditoria por terceiro é facilitada: clone do repositório, `pip install`, `pytest` → 313 passing"*. Isso é **falso**. Um clone do HEAD não importa o pacote de evolução. Todo o sistema funcional depende de uma working tree suja, em um disco, sincronizada por OneDrive, com 30 commits não-pushados. **Este é o maior risco operacional do projeto e não é um risco de trading.**

### 1.3 Suíte de testes — executada

```
$ .venv/Scripts/python.exe -m pytest backend/tests/ -q
313 passed, 2 skipped, 1 xfailed, 1 warning in 14.27s
```

Verde, e o número bate com o documentado. **Mas:** 14 segundos para 313 testes significa que são todos unitários rápidos, sobre lógica isolada (contabilidade do paper executor, geração de folds CPCV, defaults de settings, kill-switch). **Nenhum teste valida que a estratégia tem edge**, nenhum roda o pipeline end-to-end com dados reais, e nenhum compara backtest vs paper executor na mesma configuração — que é exatamente onde está o bug do achado #9.

### 1.4 Módulos core do pipeline

| Camada | Arquivo | Linhas | Estado |
|---|---|---|---|
| **Dados** | `core/data/central.py` | 508 | OK. 2,65 M candles 5m no SQLite (322 MB), 12 símbolos com ~208 k barras cada, cobertura fev/2024 → mai/2026 |
| | `core/data/klines_cache.py` | 130 | OK |
| **Physics/Features** | `core/physics/features.py` | 958 | DFA, Hurst, entropia Shannon/Tsallis, Lyapunov, PSD beta, Ising |
| | `core/physics/vector_features.py` | 758 | não-rastreado no git |
| | `core/physics/transfer_entropy.py` | 256 | calculada, **não roteada para o fitness** (só dashboard) |
| | `core/physics/crash_detector.py` | 194 | LPPLS |
| | `core/physics/social_field.py` | 235 | Ising inverso |
| **Scorer** | `core/probability/scorer.py` | 369 | regressão logística com pesos evoluídos; **sem calibração supervisionada** |
| | `core/probability/tensor_scorer.py` | 627 | não-rastreado |
| **Genoma/DE** | `evolution/core/genome.py` | 348 | **44 params evoluíveis** (docs dizem 41 e 43 — ambos errados) |
| | `evolution/core/engine.py` | 1.181 | DE, pop=40, gen=15 → **600 avaliações** |
| | `evolution/core/vectorized_engine.py` | 2.171 | Numba |
| | `evolution/fitness.py` | 1.911 | função composta de 12 termos |
| **Validação** | `evolution/validation/robustness.py` | 673 | WFM + MC + SPP — **o único gate que roda** |
| | `evolution/validation/walk_forward.py` | 289 | WFM. Bug B4: `_hurst_quick` sempre retorna H≈0,5 |
| | `evolution/validation/cpcv_alt.py` | 192 | **implementado, testado, nunca chamado** |
| | `evolution/validation/reality_check.py` | 154 | White 2000. Só via REST, fora do gate |
| | PBO | — | **não existe** |
| **Portfolio** | `evolution/portfolio/optimizer.py` | 365 | Markowitz/risk-parity. Correlações **hardcoded por par de símbolo** |
| **Execução** | `core/execution/paper_executor.py` | 484 | leverage = margem (notional/lev) |
| | `core/execution/bybit_client.py` | 405 | REST com poll |
| | `core/execution/realistic_executor.py` | 317 | |
| | `core/execution/circuit_breaker.py` | 118 | |
| **Risco** | `core/risk/manager.py` | 264 | |
| | `core/robot_runner.py` | 1.171 | kill-switch global, watchdog HFT 1s, tick loop |
| | `core/decay_detector.py` | 401 | ligado ao robot_runner |
| **Ops** | `core/telegram_bot.py` | 301 | long-polling, whitelist por chat_id |

### 1.5 Estado de execução: parado há 4 meses

O banco (`econofisica.db`) tem `mtime` de **2026-05-27 18:44**. Conteúdo:

```
robots                4   (status='active' — divergência: nada roda desde 27/05)
trades                5
evolution_runs        0
strategy_genomes      0
robot_logs            0
portfolio_results     0
klines_base_5m  2.650.140
```

O backend congelou em 2026-05-26 ~22:06 UTC (documentado em `INVESTIGACAO_FREEZE_20260527.md`: HTTP 200 respondendo, tick loop morto por 9h15, `app.log` parado há 42h, handler de logging substituído, `except Exception: pass` no `chop_filter` engolindo o stacktrace). Foi reiniciado em 27/05 07:36, rodou ~11h, e parou. **O kill-switch não armou porque o kill-switch precisa do tick loop para avaliar** — defesa em profundidade com ponto único de falha.

---

## 2. Onde está (ou não está) o edge

### 2.1 Os resultados v2 completos — 15 genomas, 6 ativos

Evolução de 2026-05-25/26: TF=4h, 730 dias, pop=40, gen=15, por símbolo. Validação WFM→MC→SPP com eliminação progressiva.

| SYM | rk | genoma | IS Sortino | IS Sharpe | n_trades | PF | WR | **WF mean Sortino** | stab_ratio | passa |
|---|---|---|---|---|---|---|---|---|---|---|
| ADA | 1 | 8b7ec96a | 4,57 | 2,79 | 81 | 1,59 | 0,398 | **−2,12** | −25,59 | ✗ |
| ADA | 2 | 8ca64993 | 3,04 | 1,38 | 97 | 1,28 | 0,289 | **−2,60** | −39,74 | ✗ |
| ADA | 3 | 09f29149 | 3,54 | 1,37 | 52 | 1,26 | 0,232 | **−1,02** | −5,50 | ✗ |
| **BNB** | **1** | **67a88aa7** | **14,83** | **6,30** | **117** | **3,96** | **0,552** | **+12,68** | **+8,77** | **✓** |
| BTC | 1 | e1cdcb31 | 7,77 | 2,64 | 72 | 1,57 | 0,308 | **−5,48** | −15,87 | ✗ |
| BTC | 2 | 538fd426 | 3,93 | 2,24 | 49 | 1,44 | 0,432 | **−4,85** | −22,87 | ✗ |
| ETH | 1 | 95092dde | 7,04 | 2,59 | 98 | 1,61 | 0,304 | **−2,16** | −13,15 | ✗ |
| ETH | 2 | 5e939fae | 5,54 | 2,55 | 86 | 2,62 | 0,366 | **−2,49** | −26,38 | ✗ |
| ETH | 3 | 9784b33d | 5,25 | 1,85 | 113 | 1,38 | 0,243 | **−2,71** | −18,70 | ✗ |
| SOL | 1 | 31b94869 | 4,38 | 3,53 | 87 | 1,69 | 0,519 | **−1,45** | −17,61 | ✗ |
| SOL | 2 | 1903ea21 | 4,25 | 3,27 | 69 | 1,67 | 0,502 | **−0,08** | −0,23 | ✗ |
| SOL | 3 | fcb5ae2d | 3,10 | 3,63 | 92 | 1,56 | 0,653 | **−0,83** | −6,70 | ✗ |
| **XRP** | **1** | **39363c51** | **7,80** | **1,89** | **153** | **1,54** | **0,140** | **+14,90** | **+16,44** | **✓** |
| XRP | 2 | 779c69fb | 4,78 | 1,43 | 144 | 1,42 | 0,148 | **−2,14** | −13,28 | ✗ |
| XRP | 3 | acf2f3ea | 5,95 | 1,06 | 187 | 1,63 | 0,105 | **−3,53** | −16,85 | ✗ |

**Taxa de aprovação: 2/15 = 13 %.**

O ponto adversarial: **13 dos 15 têm Sortino walk-forward negativo.** Se não houvesse edge nem custo, você esperaria ~50 % positivos. Teste binomial:

```
P(≤2 positivos de 15 | p=0,5) = 0,0037
mediana WF mean Sortino = −2,137
média WF mean Sortino    = −0,259
```

Isto não é "edge fino". É **expectância negativa estatisticamente significativa**. E é pior do que parece: o genoma *top-1 por fitness in-sample* falha WF em BTC (7,77 → −5,48), ETH (7,04 → −2,16), SOL (4,38 → −1,45) e ADA (4,57 → −2,12). O fitness in-sample tem **poder preditivo negativo** para o resultado out-of-sample.

### 2.2 …mas o "walk-forward" não é out-of-sample

Achado #1, o mais grave. `run_multi_coin.py`:

```python
DAYS = int(os.environ.get("ECONO_EVOLUTION_DAYS", "730"))   # evolução
...
run_validation_pipeline(task_id=..., genomes=genome_dicts, symbol=symbol,
                        days=DAYS, ...)                      # validação — MESMO DAYS
```

A WFM re-particiona os mesmos 730 dias em que o genoma foi selecionado. A grade 3×3 (`n_windows ∈ {3,4,5}` × `train_ratio ∈ {0,60; 0,65; 0,70}`) produz 9 células **fortemente sobrepostas** — é uma reamostragem, não 9 testes independentes. O gate `stability_ratio = mean/std > 1,5` mede *consistência entre reamostragens quase idênticas*, o que é quase gratuito: veja que para BNB as 9 células vão de 11,07 a 15,47 (std 1,45) — variação de 40 % entre "testes" que usam 100 % dos mesmos dados.

**Não existe, em nenhum ponto do pipeline v2, um conjunto de dados que o genoma nunca viu.** O único teste genuinamente OOS que já aconteceu foi o paper trading — §2.6.

### 2.3 DSR e Reality Check: os dois gates estatísticos estão quebrados

**DSR.** `_compute_deflated_sharpe` (fitness.py:176) é a fórmula correta de Bailey & López de Prado. O problema é a unidade do argumento. O código passa o Sharpe **anualizado** (`sharpe`, já multiplicado por `sqrt(252)`) mas compara com `e_max_SR`, que é o máximo esperado de uma distribuição de Sharpes **por observação**. São escalas diferentes por um fator de ~16.

Recalculando com unidades consistentes (Sharpe por trade = `sharpe/sqrt(252)`, `n_trials=600`):

| SYM | rk | Sharpe anual | Sharpe/trade | **DSR reportado** | **DSR corrigido** |
|---|---|---|---|---|---|
| ADA | 1 | 2,789 | 0,1757 | 1,000 | **0,0000** |
| ADA | 2 | 1,380 | 0,0869 | 0,922 | **0,0000** |
| ADA | 3 | 1,366 | 0,0860 | 0,880 | **0,0000** |
| BNB | 1 | 6,298 | 0,3967 | 0,973 | **0,0000** |
| BTC | 1 | 2,640 | 0,1663 | 0,802 | **0,0000** |
| BTC | 2 | 2,243 | 0,1413 | 0,815 | **0,0000** |
| ETH | 1 | 2,587 | 0,1630 | 1,000 | **0,0000** |
| ETH | 2 | 2,546 | 0,1604 | 1,000 | **0,0000** |
| ETH | 3 | 1,855 | 0,1168 | 1,000 | **0,0000** |
| SOL | 1 | 3,529 | 0,2223 | 1,000 | **0,0000** |
| SOL | 2 | 3,272 | 0,2061 | 1,000 | **0,0000** |
| SOL | 3 | 3,633 | 0,2288 | 0,997 | **0,0000** |
| XRP | 1 | 1,885 | 0,1187 | 1,000 | **0,0000** |
| XRP | 2 | 1,430 | 0,0901 | 1,000 | **0,0000** |
| XRP | 3 | 1,060 | 0,0668 | 0,805 | **0,0000** |

O gate "DSR ≥ 0,95, hard" que 8 de 15 genomas passaram com 1,000 rejeitaria **todos os 15** se estivesse correto. Nos genomas v1 é ainda mais evidente: **DSR = 1,0 em 24 de 25** genomas do backup pré-clean-slate, incluindo os que perderam dinheiro em paper.

**Reality Check.** O RC de 2026-05-25 (7h40 de compute, 500 permutações/genoma) é o que motivou a leitura de "3 de 5 passaram com p<0,05". O número que ninguém olhou:

```json
"BTC_top1": { "observed_sortino": -4.83,  "null_mean": -6.51, "p_value": 0.012, "passes": true }
"BTC_top2": { "observed_sortino": -4.25,  "null_mean": -7.58, "p_value": 0.002, "passes": true }
"BTC_top3": { "observed_sortino": -6.96,  "null_mean": -5.83, "p_value": 0.934, "passes": false }
"ETH_top1": { "observed_sortino": -2.80,  "null_mean": -4.21, "p_value": 0.048, "passes": true }
"ETH_top2": { "observed_sortino": -1.47,  "null_mean": -2.88, "p_value": 0.074, "passes": false }
```

**Os cinco Sortinos observados são negativos.** O RC testa "a estratégia é melhor que uma permutação aleatória de si mesma?" e a resposta foi "sim — ela perde *menos* que o aleatório". `p = 0,002` em BTC_top2 significa: *é estatisticamente muito improvável que esta estratégia perca tão pouco por acaso*. Não é evidência de lucratividade. É evidência de **habilidade negativa não-aleatória** — provavelmente artefato: permutar retornos destrói o clustering de volatilidade que infla o denominador do Sortino.

Isto reescreve a premissa do projeto. Os 3 genomas "aprovados no RC" que foram colocados em produção paper (BTC_top1, BTC_top2, ETH_top1, com 68 % do capital) tinham, no próprio relatório de aprovação, **Sortino negativo**.

**PBO.** `grep -ri "pbo\|probability.of.backtest" backend/ scripts/` → zero hits. Nunca foi implementado. A crença de que a validação inclui PBO é infundada.

### 2.4 O erro de unidade que inflou tudo por 2,36×

`_compute_sharpe(returns, periods_per_year=252)` recebe `trade_returns` — uma lista de retornos **por trade** — e devolve `mean/std × sqrt(252)`. Isso só está correto se houver 252 trades por ano. A taxa real é 24 a 94.

Fator correto: `sqrt(trades_por_ano / 252)`.

| SYM | rk | n | trades/ano | Sharpe reportado | **Sharpe corrigido** | Sortino reportado | **Sortino corrigido** |
|---|---|---|---|---|---|---|---|
| ADA | 1 | 81 | 40,5 | 2,79 | **1,12** | 4,57 | **1,83** |
| ADA | 2 | 97 | 48,5 | 1,38 | **0,61** | 3,04 | **1,33** |
| ADA | 3 | 52 | 26,0 | 1,37 | **0,44** | 3,54 | **1,14** |
| BNB | 1 | 117 | 58,5 | 6,30 | **3,03** | 14,83 | **7,15** |
| BTC | 1 | 72 | 36,0 | 2,64 | **1,00** | 7,77 | **2,94** |
| BTC | 2 | 49 | 24,5 | 2,24 | **0,70** | 3,93 | **1,23** |
| ETH | 1 | 98 | 49,0 | 2,59 | **1,14** | 7,04 | **3,11** |
| ETH | 2 | 86 | 43,0 | 2,55 | **1,05** | 5,54 | **2,29** |
| ETH | 3 | 113 | 56,5 | 1,85 | **0,88** | 5,25 | **2,48** |
| SOL | 1 | 87 | 43,5 | 3,53 | **1,47** | 4,38 | **1,82** |
| SOL | 2 | 69 | 34,5 | 3,27 | **1,21** | 4,25 | **1,57** |
| SOL | 3 | 92 | 46,0 | 3,63 | **1,55** | 3,10 | **1,32** |
| XRP | 1 | 153 | 76,5 | 1,89 | **1,04** | 7,80 | **4,30** |
| XRP | 2 | 144 | 72,0 | 1,43 | **0,76** | 4,78 | **2,55** |
| XRP | 3 | 187 | 93,5 | 1,06 | **0,65** | 5,95 | **3,62** |

**Fator médio de inflação: 2,36×.** Depois da correção, o *melhor* genoma in-sample tem Sharpe 3,03 e a mediana tem **1,05**. E isso é in-sample, escolhido como melhor de 600 avaliações.

Validei o diagnóstico de forma independente com um modelo de dois pontos: de `PF` e `win_rate` deriva-se `R = avg_win/avg_loss`, e daí `mean/std = (WR·R − (1−WR)) / (sqrt(WR(1−WR))·(R+1))`, que é independente da escala. A correlação entre esse `mean/std` teórico e o `Sharpe_reportado/sqrt(252)` é **0,901** — confirma que o Sharpe reportado é `(por trade) × sqrt(252)`.

### 2.5 Fee drag: o assassino mudou de identidade

Os 20,8 %/mês do paper são reais **para o v1**: 378 trades/mês, notional 50 % do cap, taker Bybit 0,055 %. Mas o v2 não é isso. O v2 faz **4,2 trades/mês em média** (49–187 trades em 730 dias).

Recalculando o drag anual sobre capital, incluindo 0,05 %/lado de slippage, com o notional real de cada genoma:

| Cenário | taker/lado | **Drag % do capital / ANO** |
|---|---|---|
| Backtest (premissa atual) | 0,100 % | 10,82 % |
| Bybit VIP0 real | 0,055 % | **7,58 %** |
| Hyperliquid T0 | 0,045 % | 6,85 % |
| HL + 40 % HYPE staking | 0,027 % | 5,56 % |

*(usando notional = `position_size_pct × min(max_leverage,10)`, o teto do backtest. Como o `leverage_confidence_floor` evoluído ficou em 0,855–0,947, a leverage efetiva é ≈1× na quase totalidade dos trades, e o drag real fica ~5–10× menor que a tabela — na ordem de 0,5–1,5 %/ano.)*

Por trade, sobre o notional: custo round-trip Bybit = **0,110 %**, contra um *edge* bruto estimado de 0,45–5,8 % por trade. O custo consome **1,8 % a 20,7 % do bruto** — apertado nos piores casos, irrelevante nos melhores.

**Consequência direta para a decisão de migração:** o benefício de Bybit → Hyperliquid T0, medido nos genomas v2 reais, é de **0,14 p.p./ano** (mediana). As ~35 horas de port valem 0,14 ponto percentual. A migração HL é, hoje, **economicamente irrelevante** e deve sair do roadmap até existir edge.

E o retorno esperado, mesmo aceitando os números in-sample como verdade e operando a 1×:

```
MEDIANA sobre os 15 genomas:
  backtest (fee 0,1%/lado):   2,86 %/ano sobre capital
  Bybit real (0,055%/lado):   3,37 %/ano
  Hyperliquid T0:             3,51 %/ano
```

Ou seja: **o melhor cenário in-sample, sem leverage, rende menos que sUSDe.** Só fica interessante com alavancagem — que multiplica igualmente um edge que não se sustenta OOS.

### 2.6 O único teste verdadeiramente out-of-sample: −7,77 % em 11 horas

Em 2026-05-27, 4 robôs paper foram criados com US$ 45.000 a partir do `portfolio_optimizer_20260526.json`. Rodaram ~11h antes do backend parar.

| robô | genoma | cap inicial | cap final | retorno |
|---|---|---|---|---|
| BTC_v1rc_03377c0b_r1 | v1 (RC p=0,012) | 11.274,69 | 10.535,58 | **−6,56 %** |
| BTC_v1rc_0436fafe_r2 | v1 (RC p=0,002) | 8.725,31 | 8.224,72 | **−5,74 %** |
| ETH_v1rc_fcc245db_r3 | v1 (RC p=0,048) | 12.500,00 | 10.262,82 | **−17,90 %** |
| BNB_v2cpcv_67a88aa7_r4 | v2 (WFM/MC/SPP ✓) | 12.500,00 | 12.481,25 | −0,15 % |
| **TOTAL** | | **45.000,00** | **41.504,36** | **−7,77 %** |

Três dos cinco trades fecharam em stop-loss. Este é o registro OOS real do sistema: **−7,77 % em 11 horas**. Uma amostra de 5 trades não prova nada estatisticamente — mas é o **único** dado que nunca passou pelo otimizador, e ele é consistente com a expectância negativa da §2.1, não com os Sortinos de 14–25.

E revela dois bugs de configuração graves:

**(a) Os robôs rodaram em TF=5m, não 4h.** `scripts/paper_create_v2_portfolio.py:80` tem `"timeframe": "5m"` hardcoded. Os genomas v2 foram evoluídos e validados com `timeframe_idx = 3.0` (=4h). O paper trading **não testou o que foi validado** — testou os mesmos genomas num regime de amostragem 48× mais rápido. Os 5 trades em 11h (~130/mês/robô) confirmam: a redução de turnover da v2 foi anulada na execução.

**(b) O notional real chegou a 11× o capital — o backtest limita a 1×.** Derivando notional de `|pnl| / |pnl_pct|`:

| robô | dir | pnl $ | pnl_pct | notional $ | **notional/capital** | saída |
|---|---|---|---|---|---|---|
| BTC_r2 | short | −447,52 | −0,74 % | 60.272 | **6,91×** | sl |
| ETH_r3 | short | +84,07 | +0,77 % | 10.893 | 0,87× | signal |
| BTC_r1 | short | +91,20 | +0,24 % | 38.531 | **3,42×** | signal |
| BTC_r1 | long | −702,02 | −1,04 % | 67.580 | **5,99×** | sl |
| ETH_r3 | long | −2.178,70 | −1,58 % | 138.172 | **11,05×** | sl |

Causa raiz: **duas contabilidades de leverage incompatíveis.**

- Backtest (`fitness.py:1022`): `usdt = min(position_size × effective_leverage × risk_mult, cap)` e `cap -= usdt`. A leverage escala o notional **a partir de capital não-alavancado**, com teto duro em `cap`. `pnl_pct = pnl / notional` → retorno **não alavancado**.
- PaperExecutor (Fix A, v2): `notional = capital × leverage × position_size_pct`, `margin = notional/leverage`, debita só a margem. Sem teto em 1×.

Logo, um genoma com `position_size_pct=14,98 %` e `max_leverage=14,86` roda a ≤1,0× no backtest e a até 2,23× (e observado 11,05×) no paper. **Todos os Sortinos, max_drawdowns e DSRs foram medidos sobre uma estratégia que não é a que executa.** O `max_drawdown` de 1,55 % do BNB é o DD de uma versão desalavancada; o ETH_r3 perdeu 17,9 % do capital em duas operações.

### 2.7 O teste decisivo: os Sharpes in-sample cabem dentro do ruído de seleção?

Simulação: 600 estratégias aleatórias (= orçamento real do DE: pop 40 × gen 15), cada uma com `n` trades i.i.d. de média **exatamente zero**. Qual o Sharpe anualizado-pela-taxa-real da *melhor* das 600?

| SYM | rk | n | **Sharpe obs. (corrigido)** | E[max \| sem edge] | p95[max \| sem edge] | dentro do ruído? |
|---|---|---|---|---|---|---|
| ADA | 1 | 81 | 1,12 | 2,27 | 2,84 | **SIM** |
| ADA | 2 | 97 | 0,61 | 2,26 | 2,78 | **SIM** |
| ADA | 3 | 52 | 0,44 | 2,32 | 2,94 | **SIM** |
| BNB | 1 | 117 | **3,03** | 2,24 | 2,75 | *não* |
| BTC | 1 | 72 | 1,00 | 2,28 | 2,86 | **SIM** |
| BTC | 2 | 49 | 0,70 | 2,34 | 2,88 | **SIM** |
| ETH | 1 | 98 | 1,14 | 2,26 | 2,84 | **SIM** |
| ETH | 2 | 86 | 1,05 | 2,27 | 2,84 | **SIM** |
| ETH | 3 | 113 | 0,88 | 2,24 | 2,77 | **SIM** |
| SOL | 1 | 87 | 1,47 | 2,26 | 2,80 | **SIM** |
| SOL | 2 | 69 | 1,21 | 2,28 | 2,76 | **SIM** |
| SOL | 3 | 92 | 1,55 | 2,26 | 2,76 | **SIM** |
| XRP | 1 | 153 | 1,04 | 2,24 | 2,75 | **SIM** |
| XRP | 2 | 144 | 0,76 | 2,24 | 2,77 | **SIM** |
| XRP | 3 | 187 | 0,65 | 2,20 | 2,71 | **SIM** |

**14 de 15 ficam abaixo do percentil 95 do que uma busca SEM NENHUM EDGE produz.** O único que passa é o BNB, marginalmente — e com 15 genomas testados contra um limiar de 95 %, o número esperado de "sortudos" é 0,75. Observado: 1.

Complemento estrutural — graus de liberdade:

```
params evoluíveis do genoma: 44
trades por parâmetro: 1,11 a 4,25 (mediana 2,09)
_DOF_TRADES_PER_PARAM = 2.0   ← a penalidade de DoF está calibrada em 2 trades/parâmetro
prática padrão: 10-30 obs/param → precisaria de 440-1.320 trades
```

Ajustar 44 parâmetros livres com 49–187 observações, com uma penalidade de DoF que considera 2 obs/param suficiente, **garante** overfitting. Não é um risco; é uma consequência aritmética.

### 2.8 As penalidades anti-overfitting da v2 nunca dispararam

```python
_BARS_YEAR_TF4H = 2190.0
_period_frac = n_oos_bars / 2190          # 730d em 4h = 4380 barras → 2,0
_target_for_period = 360 × 2,0 = 720 trades
_excess = max(0, n_trades - 720)          # n_trades ∈ [49, 187]
turnover_penalty = 0.002 × _excess² / n   # → SEMPRE 0
```

A **turnover penalty da v2 é identicamente zero para os 15 genomas**. O mesmo vale para `trade_penalty` (alvo 1 trade/200 barras = 21,9 trades; todos acima → 0). A redução de turnover que a v2 alcançou veio do `leverage_confidence_floor ∈ [0,85; 0,95]`, do `min_hold = 4h` e do TF=4h — não do fitness. Os dois termos de turnover no fitness são código morto.

E o termo principal do fitness satura: `sharpe_norm = min(sortino/6, 1)` com `W_SHARPE = 0.35`. Qualquer Sortino ≥ 6 dá o mesmo valor; `pf_norm = min((PF−1)/2, 1)` satura em PF ≥ 3. Nos v1, com Sortinos de 11 a 45, **o objetivo não conseguia distinguir Sortino 11 de Sortino 45** — a diferenciação passou a ser feita pelas penalidades, não pelo retorno.

### 2.9 Veredito da seção

**Não há evidência de edge.** Precisamente:

1. Todo número in-sample está inflado ~2,36× por erro de unidade.
2. Corrigido, 14/15 caem dentro do envelope de ruído de seleção de uma busca sem edge.
3. Não existe holdout; o "walk-forward" é reamostragem in-sample.
4. Os dois gates estatísticos formais (DSR, RC) estão quebrados — DSR por unidade, RC por interpretar "perde menos que o aleatório" como "tem edge". PBO não existe. CPCV-alt não rodou.
5. 13/15 têm expectância OOS negativa (p = 0,0037).
6. O único teste OOS real perdeu 7,77 % em 11 horas, e rodou numa configuração que nunca foi validada.
7. Fees não são mais o problema: no turnover v2, fee drag é 0,5–7,6 %/ano e o benefício de trocar de exchange é 0,14 p.p./ano.

**O edge não sobrevive aos custos porque nunca existiu edge para sobreviver.** A narrativa "temos edge, mas as fees comem" era verdadeira como descrição do v1 e é falsa como diagnóstico: o v1 já perdia bruto.

---

## 3. Onde dá pra melhorar — priorizado por impacto

### P0 — Consertar a régua antes de consertar a estratégia

Não há como melhorar o que se mede errado. Nada abaixo deste bloco faz sentido antes.

| # | Ação | Onde | Impacto |
|---|---|---|---|
| **0.1** | **Criar holdout imutável.** Reservar os últimos ~180 dias (ou 2 blocos de 90d separados) e **nunca** usá-los na evolução nem na validação de gate. Uma leitura, no fim, e ela é final. | `run_multi_coin.py` | Sem isso, nenhum número tem significado |
| **0.2** | Anualizar por taxa real: `sqrt(n_trades / anos)`, não `sqrt(252)` | `fitness.py:138,173` | Remove o fator 2,36× |
| **0.3** | Passar Sharpe **por observação** ao DSR, ou anualizar `e_max_SR` na mesma escala | `fitness.py:1159,1540` | Transforma o gate de decorativo em real |
| **0.4** | Unificar a contabilidade de leverage entre backtest e PaperExecutor + **teste de paridade** que roda o mesmo genoma nos dois e exige P&L igual | `fitness.py:1022` vs `paper_executor.py` | Elimina o gap de 11× |
| **0.5** | Reinterpretar o RC: gate deve ser `p < 0,05 **E** observed_sortino > 0`. Adicionar assert que rejeita `passes=True` com Sortino negativo | `reality_check.py` | Impede repetir o erro de promover 3 genomas perdedores |
| **0.6** | Commitar a working tree e pushar. 22 arquivos core fora do git é risco existencial | git | Perda total do projeto se o disco morrer |
| **0.7** | Corrigir `combined.py:43` (`from typing import Optional`) para o HEAD voltar a importar | `core/strategies/combined.py` | Reprodutibilidade |

### P1 — Reduzir graus de liberdade (o problema real)

Este é o item de maior impacto sobre rentabilidade, e é contraintuitivo: **a melhoria vem de tirar, não de adicionar.**

| # | Ação | Justificativa quantitativa |
|---|---|---|
| **1.1** | **Cortar o genoma de 44 para ≤8 parâmetros.** Manter: 1–2 pesos de feature, `p_min_threshold`, `stop_loss_pct`, `take_profit_pct`, `position_size_pct`, `min_hold`. Fixar tudo o mais em valores teóricos, não evoluídos. | Com 44 params e 100 trades você tem 2,3 obs/param. Com 8 params, 12,5 — entra na faixa defensável. E o envelope de ruído E[max] cai de ~2,27 para ~1,6 |
| **1.2** | **Reduzir o orçamento de busca** ou penalizar explicitamente por `n_trials`. 600 avaliações × 44 dims é uma máquina de encontrar padrões inexistentes | `E[max Sharpe \| sem edge]` cresce com `sqrt(2·ln(n_trials))` |
| **1.3** | Aumentar o `_DOF_TRADES_PER_PARAM` de 2,0 para ≥10 e deixar a penalidade **morder** | Hoje a penalidade aprova 44 params com 88 trades |
| **1.4** | Desativar as features que não são roteadas para o sinal (Transfer Entropy) ou roteá-las de fato. Código que não afeta decisão é custo de manutenção puro | `transfer_entropy.py` 256 linhas informacional |

### P2 — Qualidade de sinal

| # | Ação | Justificativa |
|---|---|---|
| **2.1** | **Calibração supervisionada do scorer** (Platt ou isotônica sobre `p_win` vs outcome real). Hoje o `p_win` é a saída de uma logística com pesos evoluídos, sem nenhum target. O `brier_score` reportado é 0,26 — pior que prever 0,5 sempre (0,25) | O sizing e o `confidence_floor` dependem de `p_win` ser uma probabilidade real. Não é |
| **2.2** | Modelar **funding** explicitamente. Em perp com posições de dias, funding a 0,01–0,07 %/8h = 1–7 %/mês em posições long persistentes. Isso é maior que o fee drag e está **completamente fora** do backtest | Fee drag v2 ≈ 0,5–7,6 %/ano; funding pode ser 12–84 %/ano |
| **2.3** | Corrigir o bug B4 (`_hurst_quick` sempre H≈0,5) — hoje o warning de bias mean-reversion é ruído | `walk_forward.py` |

### P3 — Execução

| # | Ação | Justificativa |
|---|---|---|
| **3.1** | **Não migrar para Hyperliquid agora.** Benefício medido: 0,14 p.p./ano, custo ~35h | §2.5 |
| **3.2** | Se e quando houver edge, HL passa a valer — mas o driver será self-custody e ausência de KYC, não fee | |
| **3.3** | Watchdog externo (processo separado pollando `/api/robots`, mata+restart se `updated_at` stale >5min) + persistência write-through no DB. O freeze de 9h15 aconteceu com o kill-switch "armado" | `INVESTIGACAO_FREEZE_20260527.md` |
| **3.4** | Remover `except Exception: pass` do `chop_filter` e dos tick loops | Engoliu o stacktrace do freeze |

### P4 — Validação

| # | Ação |
|---|---|
| **4.1** | Rodar o CPCV-alt que já existe. Está implementado, testado por 7 unit tests, e nunca foi chamado. Wire em `robustness.run_validation_pipeline` |
| **4.2** | Implementar PBO (Bailey et al. 2014) — a métrica que responde "qual a probabilidade de que o rank in-sample não se preserve OOS?". É exatamente o que aconteceu aqui (rank in-sample anticorrelacionado com OOS) |
| **4.3** | Corrigir `purge_blocks = max(1, round(purge_days/30))` — para qualquer `purge_days` entre 1 e 44 o resultado é 1. O setting é inerte |
| **4.4** | Persistir **equity curves e timestamps de trade** nos JSONs. Hoje `equity_fingerprint: "b''"` está vazio, e por isso o portfolio optimizer teve que inventar correlações (§4.2) |

---

## 4. A tese da carteira de múltiplos robôs — avaliação crítica

> *"Construir uma carteira com diversos robôs de forma a minimizar risco e conseguir trades estatisticamente lucrativos."*

Vou separar em duas afirmações, porque uma é verdadeira e a outra não.

**"Minimizar risco"** — verdadeiro em princípio, e é o que diversificação faz.
**"Conseguir trades estatisticamente lucrativos"** — **falso por aritmética.** Diversificação atua sobre a *variância* do portfólio, nunca sobre a *média*. A média de um portfólio é a média ponderada das médias dos componentes:

```
E[R_portfolio] = Σ wᵢ · E[Rᵢ]
```

Se todos os `E[Rᵢ]` são negativos, nenhum vetor de pesos `w ≥ 0` produz `E[R] > 0`. Aplicado aos dados reais:

```
ensemble equal-weight dos 15 genomas v2:  mean WF Sortino = −0,259
ensemble dos 13 que falharam:             mean WF Sortino = −2,420
ensemble dos 2 que passaram:              mean WF Sortino = +13,790
```

Só funciona se você selecionar os 2 vencedores — mas a seleção foi feita **sobre os mesmos dados** usados para pontuá-los. É o mesmo overfitting, movido um nível para cima. Um ensemble não é um método de gerar edge; é um método de **estabilizar edge que já existe**.

### 4.1 Os robôs atuais NÃO são descorrelacionados — e a evidência do paper é um artefato

O Felipe levantou exatamente a preocupação certa: *"se são todos long-BTC-momentum, a diversificação é ilusória"*. Os dados dizem que ele está certo, com uma variação: não é momentum, é **reversão ao valor justo de Kalman em regime de baixa volatilidade**, e são todos ele.

**Evidência A — correlação dos vetores de genoma: enganosamente baixa.** Correlacionando os 15 vetores de 44 params z-scorados: média off-diagonal **−0,071** (min −0,48, max +0,33). Parece diversidade máxima. É ilusão de alta dimensionalidade: em 44 dimensões, pontos aleatórios são quase sempre quase-ortogonais.

**Evidência B — os sinais dos pesos decisivos são unânimes.** Olhando o que os pesos *fazem*:

| peso | fração positiva entre os 15 | média |
|---|---|---|
| `w_kalman` | **1,00** | +1,158 |
| `w_stability` | **1,00** | +1,275 |
| `w_ising_chi` | **1,00** | +1,220 |
| `w_entropy` | **0,00** | −1,055 |
| `w_vol` | **0,00** | −1,042 |
| `w_vpin` | **0,00** | −0,888 |
| `w_autocorr` | 0,27 | −0,640 |
| `w_tsallis` | 0,27 | −0,879 |
| `w_lyapunov` | 0,27 | −0,335 |
| `w_oi` | 0,20 | −0,301 |
| `w_psd` | 0,33 | −0,183 |
| `w_tfi` | 0,60 | +0,201 |
| `w_hurst` | 0,53 | +0,285 |
| `w_dfa` | 0,67 | +0,395 |
| `w_obi` | 0,67 | +0,355 |

**Seis dos quinze pesos têm consenso de sinal de 100 % ou 0 %.** Concordância média de sinais entre pares: **0,728** (aleatório = 0,50).

Traduzindo os seis unânimes: *entra quando o Kalman diz que o preço está barato relativo ao justo, o regime está estável, a entropia é baixa, a volatilidade é baixa, o fluxo não é tóxico, e a suscetibilidade de Ising é alta.* Os 15 genomas são **uma única tese de trade** — um fator de reversão-em-regime-calmo — expressa 15 vezes com hiperparâmetros diferentes, em 6 ativos que co-movem.

Isso não é um portfólio de 15 estratégias. É **1 estratégia com 15 configurações**. A correlação verdadeira dos retornos, quando dois desses robôs estão simultaneamente posicionados, deve ser 0,5–0,8, não 0,22.

**Evidência C — o 0,219 do paper é artefato de duty cycle.** O paper (§16.5) reporta correlação média off-diagonal de **0,219** entre log-returns horários dos 5 robôs v1, e conclui *"diversificação real disponível, diversification ratio 1,61"*. O problema: essas séries de equity são **constantes entre trades**. Simulei o viés — dois robôs movidos pelo **mesmo** fator de mercado, com posições abertas em momentos independentes:

| trades/mês | hold (h) | duty cycle | correlação VERDADEIRA | **correlação MEDIDA** |
|---|---|---|---|---|
| 76 | 4 | 42 % | 0,80 | **0,277** |
| 76 | 4 | 42 % | 0,50 | **0,173** |
| 40 | 8 | 44 % | 0,80 | **0,290** |
| 10 | 24 | 33 % | 0,80 | **0,233** |
| 5 | 48 | 33 % | 0,80 | **0,240** |
| 4 | 24 | 13 % | 0,80 | **0,101** |

**Uma correlação medida de 0,22 em séries com duty cycle de ~40 % é compatível com uma correlação verdadeira de 0,6–0,8.** O `diversification_ratio = 1,61` do paper é, portanto, inflado. E há um efeito perverso: **quanto mais você reduz turnover (que é a direção correta por outros motivos), mais ilusória fica a diversificação medida** — a 4 trades/mês o método mede 0,10 mesmo com correlação real de 0,80.

O paper, aliás, já registra o fato que importa, sem tirar a conclusão: *"Em mercado decaindo, diversificar não elevou retorno (todos os componentes perdiam) mas reduziu vol agregada."* Foi exatamente isso: um portfólio de perdedores com volatilidade menor.

### 4.2 O `portfolio_optimizer_v2.py` atual é garbage-in-garbage-out

O arquivo `results/portfolio_optimizer_20260526.json` reporta `expected_apr_pct: 37,02`, `expected_sharpe: 8,108`. De onde vêm esses números:

**Retorno esperado:**
```python
def expected_apr(self):
    vol_ann = max(self.max_dd_pct / 100.0 / 2.5, 0.05)
    return self.sharpe * vol_ann
```
Como todos os `max_dd_pct` são pequenos, `vol_ann` **bate no piso de 0,05 para todos os 5 candidatos**. Logo `μᵢ = Sharpeᵢ × 0,05` — o retorno esperado é uma **função monótona do Sharpe in-sample**, que é precisamente a métrica com poder preditivo negativo demonstrado na §2.1, e que está inflada 2,36× pela §2.4.

**Matriz de covariância:** o próprio JSON declara a premissa:
```json
"correlation_source": "proxy_by_symbol_pair (no equity curves persisted in JSONs)"
```
As correlações (BTC-ETH = 0,78, BTC-BNB = 0,74, BTC-XRP = 0,55…) são uma **tabela hardcoded de correlações de preço dos ativos subjacentes** (`_pair_corr`, linha 64), não correlações de retorno das estratégias. E como todas as vols batem no piso 0,05, `risk_parity_inverse_vol` degenera em equal-weight.

**Resultado:** Markowitz alocou 25,05 % + 19,39 % nos dois genomas BTC com correlação de proxy **0,97** entre si, e **0 %** no XRP — o único candidato com correlação de proxy mais baixa (0,50–0,55) e o único, além do BNB, que passou WFM/MC/SPP. O otimizador jogou fora o candidato mais diversificador e concentrou nos dois mais correlacionados, porque a função-objetivo é dominada por Sharpe in-sample inflado.

E foi executado: `paper_portfolio_v2_20260526.json` criou 4 robôs com US$ 45 k seguindo essa alocação. 68 % do capital em 3 genomas v1 cujo próprio Reality Check reportava Sortino negativo. Perderam 7,77 % em 11 horas.

Nota de rótulo: o slot BNB está marcado `source: "v2_cpcv", cpcv_pass: true`. **Nenhum CPCV rodou.** O BNB passou WFM/MC/SPP. O nome `v2cpcv` no robô é um rótulo falso que se propagou do script (`portfolio_optimizer_v2.py:145` seta `cpcv_pass=True` literalmente, sem consultar resultado nenhum).

### 4.3 Então a tese é wishful thinking?

**Como está formulada, sim.** Especificamente: "empilhar N robôs do pipeline atual e otimizar alocação" não pode funcionar, por quatro razões independentes e cada uma suficiente:

1. **Aritmética:** média ponderada de médias negativas é negativa.
2. **Correlação:** os robôs compartilham uma única tese de trade (6/15 pesos com consenso unânime); a diversificação disponível é muito menor que a medida.
3. **Medição:** as correlações usadas na alocação são inventadas (proxy por par de símbolo), e as reais são inobserváveis porque as equity curves não são persistidas.
4. **Seleção:** escolher os melhores robôs pelos mesmos dados que os pontuaram move o overfitting de nível, não o elimina. Otimizar pesos sobre 5 candidatos adiciona mais 4 graus de liberdade a um sistema que já tem 1–4 observações por parâmetro.

**Mas a intuição por trás da tese é correta e vale preservar.** Múltiplas fontes de retorno *genuinamente* independentes é a base de qualquer operação quantitativa séria. O erro é de ordem: **o ensemble é o passo 5, não o passo 1.** Você não pode diversificar o que ainda não existe.

### 4.4 Se e quando fizer sentido: como eu construiria

**Pré-condição obrigatória:** ≥2 estratégias com edge positivo demonstrado em **holdout que nunca foi tocado**, cada uma isoladamente. Sem isso, não se constrói portfólio.

**Robôs genuinamente descorrelacionados exigem fontes de retorno estruturalmente diferentes**, não hiperparâmetros diferentes da mesma tese. Candidatos, em ordem de descorrelação esperada com a tese atual:

| Robô | Fonte de retorno | Correlação esperada com "Kalman reversion" |
|---|---|---|
| **A. Funding carry** | Capturar funding em perp (short perp / long spot, delta-neutro). Retorno vem de um *fluxo de caixa*, não de previsão direcional | ~0,0–0,2. Estruturalmente diferente: não prevê preço |
| **B. Basis / cash-and-carry** | Spread futuro-spot. Também fluxo, não previsão | ~0,0–0,2 |
| **C. Cross-sectional momentum** | Long os k mais fortes / short os k mais fracos entre 10–20 alts. Market-neutral por construção | ~0,1–0,3. Direção oposta à reversão |
| **D. Volatility premium** | Short vol via straddles/strangles quando IV >> RV realizada | ~0,2–0,4 |
| **E. A tese atual** (Kalman reversion em regime calmo) | Previsão direcional | 1,0 consigo mesma, em qualquer ativo |

**Observação importante para a alocação de tempo do Felipe:** os candidatos A e B são *exatamente o tipo de retorno que ele já está capturando com sucesso no DeFi* (portfolio a ~15–16 % APR, posição Ethena sUSDe planejada). Funding carry e basis são o análogo CEX/perp da mesma lógica. Isso significa que **a diversificação de maior valor esperado pode ser entre Econofisica e Felipool, não dentro do Econofisica.**

**Método de alocação — o mais simples que funciona, nesta ordem:**

1. **Equal-weight por vol-target.** `wᵢ ∝ 1/σᵢ`, com σ medido **no holdout**. Zero parâmetros estimados a partir de retornos esperados.
2. **Se e só se** houver ≥12 meses de retornos diários reais por robô: risk parity com matriz de covariância **shrinked** (Ledoit-Wolf). Ainda zero parâmetros de retorno esperado.
3. **Nunca Markowitz max-Sharpe.** Ele é notoriamente instável: amplifica erros de estimativa em μ, e μ é a quantidade mais difícil de estimar em finanças. Com N=5 e 11 horas de dados, é aleatoriedade com aparência de matemática.
4. **Meta-labeling (López de Prado cap. 3)** é a ferramenta certa para "decidir se tomar o sinal", mas só depois de ter um sinal primário com edge. Hoje seria um segundo classificador aprendendo a filtrar ruído.
5. **Voting entre genomas do mesmo símbolo: não.** Com sign-agreement de 0,73, o voto concorda consigo mesmo; você reduz o número de trades sem reduzir o risco de modelo.

**Como validar o ensemble sem overfitar a alocação:**

- **Regra de ouro: os pesos do portfólio são escolhidos com dados anteriores ao holdout, e lidos uma vez no holdout.** Se você re-otimizar pesos após ver o resultado, o holdout está queimado.
- **Nested CV:** loop externo seleciona robôs, loop interno determina pesos, e nenhum dos dois toca o holdout final.
- **Baseline obrigatório: equal-weight.** Qualquer alocação sofisticada tem que **bater equal-weight no holdout**. Na literatura, tipicamente não bate (DeMiguel, Garlappi & Uppal 2009, "Optimal Versus Naive Diversification"). Se não bater, use equal-weight e economize a complexidade.
- **PBO no nível do portfólio,** não só dos componentes. É a métrica que mede exatamente o risco desta tese.
- **Teste de correlação honesto:** correlacionar retornos **diários** de equity (não horários), e reportar separadamente a correlação **condicional a ambos estarem posicionados**. É esse número que determina a diversificação real.

---

## 5. Veredito e plano

### 5.1 O projeto pode ficar rentável de verdade?

**Estado atual: não. E é importante ser preciso sobre o porquê, porque o diagnóstico anterior estava errado.**

A hipótese de trabalho era: *"temos edge fino, as fees comem, então reduz turnover + migra pra HL + ensemble".* Dessas quatro peças:

- **"temos edge fino"** — falso. Não há edge demonstrado. 14/15 Sharpes in-sample estão dentro do ruído de seleção; 13/15 têm expectância OOS negativa (p=0,0037); o único teste OOS real perdeu 7,77 % em 11h.
- **"as fees comem"** — verdadeiro no v1 (20,8 %/mês), **falso no v2** (5,6–10,8 %/ano no teto, provavelmente 0,5–1,5 % na prática). Isso já foi resolvido.
- **"migra pra HL"** — vale 0,14 p.p./ano. Irrelevante.
- **"ensemble"** — não gera edge, só estabiliza edge existente.

**A boa notícia:** o problema não é estrutural no sentido de "esse mercado não tem alfa". O problema é que **este pipeline específico não consegue distinguir alfa de ruído**, por razões concretas e todas corrigíveis: 44 params em 100 observações, zero holdout, dois gates estatísticos com bugs de unidade/interpretação, e um backtest que simula uma estratégia diferente da que executa.

**A má notícia honesta:** depois de corrigir tudo isso, o resultado mais provável é descobrir que os retornos verdadeiros são próximos de zero. Um sistema de previsão direcional em majors de crypto, em 4h, com features de física estatística, competindo com market makers e HFT — a prior deveria ser cética. E o que o Felipe já tem funcionando (DeFi a 15–16 % APR, com fonte de retorno estrutural em vez de preditiva) é um benchmark alto: **qualquer coisa que o Econofisica produza precisa bater 15 % ajustado ao risco para justificar o tempo.**

### 5.2 O caminho mais curto e honesto

Proponho reordenar o projeto em três fases com **gates de matar** explícitos. Cada fase só começa se a anterior passar.

#### Fase 0 — Consertar a régua (1 fim de semana)

Não produz retorno. Produz a capacidade de saber se há retorno.

1. **Commitar e pushar a working tree.** 22 arquivos core fora do git.
2. Corrigir `combined.py:43` para o HEAD importar.
3. Corrigir a anualização (`sqrt(n_trades/anos)`).
4. Corrigir o DSR (unidades consistentes).
5. Gate do RC: `p < 0,05 **E** sortino > 0`.
6. Unificar leverage backtest↔paper + **teste de paridade**.
7. **Separar um holdout de 180 dias e trancá-lo.** Escrever num arquivo `HOLDOUT_LOCK.md` as datas exatas e a regra: uma leitura, final.
8. Rodar o CPCV-alt que já existe.

**Saída da Fase 0:** re-rodar os mesmos 15 genomas v2 com a régua corrigida, e ver quantos passam. Minha previsão: **zero**.

#### Fase 1 — Teste de existência de edge, minimalista (2–3 fins de semana)

O objetivo não é fazer dinheiro. É responder **sim/não** para: *"existe alfa direcional detectável neste framework?"*

1. **Genoma de 6–8 parâmetros.** Uma única tese, explícita: a que os 15 genomas já convergiram (reversão ao Kalman fair value em regime de baixa entropia/vol). Fixar por teoria: janela do Hurst, períodos de MA, thresholds. Evoluir só: 2 pesos, `p_min`, SL, TP, size.
2. **Orçamento de busca pequeno:** pop 20 × gen 10 = 200 avaliações. E reportar `n_trials` no DSR.
3. **Um ativo só: BTC.** Mais líquido, mais dados, menos chance de sorte.
4. **Modelar funding.** Em posições de dias, é maior que fee.
5. **Gate de matar:** Sharpe no holdout > 0,5 com ≥100 trades, e PBO < 0,30.

**Se falhar:** o Econofisica vira o que o paper já diz que quer ser — *"não um produto, mas uma plataforma de pesquisa"* — e o capital e o tempo do Felipe vão para onde já estão rendendo. Esse é um desfecho legítimo, não um fracasso: você terá gasto 3 fins de semana para não gastar 2 anos.

**Se passar:** você tem a primeira evidência real de edge da história do projeto, e aí sim faz sentido escalar.

#### Fase 2 — Múltiplas fontes de retorno (só se a Fase 1 passar)

1. **Segunda estratégia estruturalmente diferente**, não outro genoma. Ordem de preferência: **funding carry** (delta-neutro, fluxo de caixa, correlação ~0 com previsão direcional, e reutiliza o conhecimento DeFi do Felipe), depois cross-sectional momentum.
2. **Persistir equity curves diárias e timestamps de trade.** Sem isso não há como medir correlação, e você recai no proxy inventado.
3. **Alocação: equal-weight por vol-target.** Markowitz max-Sharpe fica proibido até haver ≥12 meses de retornos reais.
4. **Validar o ensemble contra o baseline equal-weight, no holdout, uma vez.**
5. Só então: Hyperliquid (pelo self-custody, não pela fee), e paper trading de 30 dias **na configuração validada** (TF=4h, não 5m).

### 5.3 Números para fechar

| Métrica | Valor medido |
|---|---|
| Testes | **313 passed**, 2 skipped, 1 xfailed, 14,27 s |
| Último commit Econofisica | `d26c66c`, 2026-05-25 |
| Trabalho não commitado | 45 M + 18 D + 78 untracked; 63 arquivos, +6.705/−4.182 |
| Commits não pushados | 30 |
| HEAD compila? | **Não** (`combined.py:43`) |
| Sistema rodando? | Não, desde 2026-05-27 18:44 (4 meses) |
| Genomas v2 avaliados | 15 (6 ativos) |
| Aprovados no gate WFM/MC/SPP | 2 (13 %) |
| Com Sortino WF negativo | **13 (87 %)**, p = 0,0037 |
| Sharpe in-sample dentro do ruído de seleção | **14/15** |
| Fator de inflação do Sharpe/Sortino | **2,36×** |
| DSR recalculado corretamente | **0,0000 para os 15** |
| CPCV-alt executado | **0 vezes** |
| PBO implementado | **Não** |
| Holdout reservado | **Nenhum** |
| Params evoluíveis / trades por param | 44 / **1,11–4,25** |
| Turnover v1 → v2 | 378/mês → **4,2/mês** |
| Fee drag v1 → v2 | 20,8 %/mês → **5,6–10,8 %/ano** |
| Ganho de Bybit → Hyperliquid | **0,14 p.p./ano** |
| Retorno in-sample mediano, 1× lev | **2,86–3,51 %/ano** |
| Paper trading real (único OOS) | **−7,77 % em 11 h** (US$ 45.000 → 41.504) |
| Notional/capital no paper vs backtest | até **11,05×** vs teto de 1,0× |
| Consenso de sinal dos pesos | **6/15 unânimes**; concordância média 0,728 |
| Correlação medida vs verdadeira (duty 42 %) | 0,277 medida para **0,80 real** |

---

## Apêndice — reprodução das análises deste report

Todos os números vieram destas fontes:

- `results/genomes_{ada,bnb,btc,eth,sol,xrp}_*.json` — genomas v2 + resultados de validação
- `results/reality_check_v1_genomes_20260525.json` — RC com 500 permutações
- `results/portfolio_optimizer_20260526.json` — alocação (note `assumptions.correlation_source`)
- `results/paper_portfolio_v2_20260526.json` — os 4 robôs criados
- `econofisica.db` — tabelas `robots`, `trades`
- `results/backups/pre_cleanslate_20260525/genomes_*.json` — 25 genomas v1
- `docs/PAPER_ECONOFISICA_V2_20260525.md` §11, §13, §16.5, §16.6
- `docs/INVESTIGACAO_FREEZE_20260527.md`

Cálculos derivados (anualização, DSR corrigido, envelope de ruído por Monte Carlo com 600 trials × 400 réplicas, atenuação de correlação por duty cycle, modelo de dois pontos PF/WR, fee drag por genoma) foram feitos ad-hoc nesta sessão e podem ser reproduzidos a partir das formas fechadas descritas em cada seção.
