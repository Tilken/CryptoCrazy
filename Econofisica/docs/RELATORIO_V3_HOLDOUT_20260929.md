# Leva v3 — Primeiro teste de edge com régua corrigida e holdout trancado

**Data:** 2026-09-29
**Escopo:** resultado da Fase 0 (régua) + Parte 4 (nova leva de genomas) em BTC e ETH.
**Holdout:** 181 dias, 2026-04-01 → 2026-09-29, trancado em `HOLDOUT_LOCK.md`. Leitura única.
**Relatório de dados:** `results/v3_holdout_report_20260929_121039.json`

---

## Resumo em uma linha

**0 de 7 genomas passam a régua corrigida. 0 de 7 têm retorno positivo no holdout. 0 de 7 têm Sharpe positivo.** O teste de sinal dá p = 0,0078. A previsão da review de 2026-09-28 — *"zero passam"* — está **confirmada**, e agora com um teste que vale: a busca tinha gradiente, os genomas negociam, e o holdout nunca foi tocado pela otimização.

---

## 1. O que precisou ser consertado antes de o teste valer

Os runs 1, 2 e 3 foram inválidos. Todos produziram `fitness = −1.0000` **exato** em todos os genomas — a DE estava otimizando uma constante. Quatro causas, todas encontradas e corrigidas nesta sessão:

| # | bug | efeito |
|---|---|---|
| 1 | `_normalize_vec` com bounds de 44 dims recebendo vetores de 8 | crash, mascarado pela mensagem do scipy sobre *map-like callable* |
| 2 | `hurst_filter_threshold` entre os genes evoluíveis, mas é **live-only** (0 ocorrências em `fitness.py`/`scorer.py`) | 1 das 8 dimensões era ruído puro |
| 3 | walk-forward de 5 janelas → floors **por janela** (hard reject 3) com 2-5 trades/janela | plateau |
| 4 | split 70/30 interno do `evaluate_genome` → avaliava 231 dias (~12 trades) | plateau |
| 5 | cap `fitness = min(fitness, −1.0)` entre `hard_reject` e `soft_floor` | plateau em ~2/3 do espaço |

Prova do gradiente restaurado, 20 genomas aleatórios por símbolo:

```
BTC: 20/20 fitness distintos, 0/20 no plateau, trades 10-103, fitness -0.3255 a +0.0852
ETH: 20/20 fitness distintos, 0/20 no plateau, trades 19-141, fitness -0.3666 a -0.0604
```

Antes: 1/14 distintos, 14/14 no plateau.

**Diagnóstico estrutural:** as causas 3, 4 e 5 são a mesma patologia. O maquinário de fitness pressupõe um turnover muito maior do que o design v2 produz. **A v2 cortou turnover para reduzir fees e, ao fazer isso, quebrou o próprio otimizador e a própria validação.**

---

## 2. Configuração do run 4

| | |
|---|---|
| genes evoluíveis | 8 (`EVOLVABLE_KEYS_V3`) + 36 congelados |
| treino | 770 dias, até 2026-03-31 23:59:59 UTC |
| holdout | 181 dias, 2026-04-01 → 2026-09-29 |
| busca | pop 40 × gen 10 = **440 avaliações** (a v2 fazia ~3.520) |
| timeframe | 4h |
| custos no backtest | fee 0,1 %/lado + slippage 0,05 %/lado + **funding 0,01 %/8h** |
| leverage | semântica de margem unificada backtest↔paper |

---

## 3. In-sample vs holdout, genoma por genoma

| sym | genoma | IS Sharpe | IS Sortino | IS trades | IS PF | HO Sharpe | HO Sortino | HO trades | HO PF | Δ Sharpe |
|---|---|---|---|---|---|---|---|---|---|---|
| BTC | `f8e1b5a2` | **+1,215** | +4,896 | 22 | 3,585 | **−3,171** | −2,365 | 8 | 0,194 | **−4,386** |
| BTC | `a2eae743` | +0,853 | +3,920 | 21 | 2,796 | **−4,729** | −3,086 | 8 | 0,120 | **−5,582** |
| ETH | `9c668dda` | +0,028 | +0,035 | 76 | 1,009 | −1,817 | −2,011 | 20 | 0,513 | −1,845 |
| ETH | `a07c959b` | −0,360 | −0,530 | 82 | 0,869 | −0,547 | −0,795 | 22 | 0,817 | −0,187 |
| ETH | `e121a917` | −0,590 | −0,858 | 72 | 0,798 | −1,386 | −1,944 | 27 | 0,658 | −0,796 |
| ETH | `f17cd99f` | −0,396 | −0,550 | 40 | 0,818 | −5,592 | −4,972 | 23 | 0,198 | −5,196 |
| ETH | `5e8b71ed` | −0,584 | −1,108 | 66 | 0,763 | −5,747 | −5,797 | 26 | 0,165 | −5,163 |

**Retorno líquido no holdout (fees + slippage + funding inclusos):**

| sym | genoma | retorno 181d | anualizado | maxDD | DSR | RC |
|---|---|---|---|---|---|---|
| BTC | `f8e1b5a2` | **−0,52 %** | −1,05 % | 0,59 % | 0,067 | p=0,445 ✗ |
| BTC | `a2eae743` | **−0,46 %** | −0,94 % | 0,54 % | 0,090 | p=0,545 ✗ |
| ETH | `9c668dda` | **−0,78 %** | −1,57 % | 1,16 % | 0,141 | p=0,510 ✗ |
| ETH | `a07c959b` | **−0,59 %** | −1,19 % | 1,88 % | 0,360 | p=0,455 ✗ |
| ETH | `e121a917` | **−1,22 %** | −2,46 % | 1,65 % | 0,197 | p=0,700 ✗ |
| ETH | `f17cd99f` | **−0,40 %** | −0,81 % | 0,42 % | 0,040 | p=0,770 ✗ |
| ETH | `5e8b71ed` | **−0,79 %** | −1,59 % | 0,87 % | 0,085 | p=0,490 ✗ |

Agregados:

```
Sharpe in-sample : media +0,024   mediana -0,360   positivo em 3/7
Sharpe holdout   : media -3,284   mediana -3,171   positivo em 0/7
degradacao media : -3,308 pontos de Sharpe

retorno holdout  : mediana -0,59%   min -1,22%   max -0,40%
teste de sinal   : P(<=0 de 7 positivos | p=0,5) = 0,0078
```

---

## 4. Quantos passam a régua corrigida: **0 de 7**

| gate | BTC | ETH |
|---|---|---|
| WFM | 0/2 | 0/5 |
| MC | não executou | não executou |
| SPP | não executou | não executou |
| CPCV-alt | não executou | não executou |
| **PBO** | **0,3571** ✗ | **0,5952** ✗ |
| RC no holdout (`p<0,05 E sortino>0`) | 0/2 | 0/5 |
| retorno positivo no holdout | 0/2 | 0/5 |

O PBO do ETH em **0,5952** é especialmente informativo: acima de 0,50 significa que **escolher pelo backtest é pior que sortear**.

**Ressalva de método:** MC, SPP e CPCV não executaram porque a eliminação era estritamente progressiva e todos morreram no WFM. Um gate que nunca roda não é um gate — isso foi corrigido na Semana 1 (o CPCV passa a rodar nos finalistas), mas **ainda não foi exercitado num run real**.

---

## 5. O gate de treino tem poder preditivo?

**Não.**

```
corr(fitness in-sample, Sharpe holdout) = -0,070    (rank: +0,357)
corr(Sharpe in-sample,  Sharpe holdout) = -0,087    (rank: +0,036)

melhor por fitness IS: BTC f8e1b5a2 (fit +0,2863) -> holdout Sharpe -3,171
pior  por fitness IS: ETH 5e8b71ed (fit -0,1099) -> holdout Sharpe -5,747
```

Correlações essencialmente nulas, com sinal negativo nos níveis. O melhor genoma in-sample (Sharpe +1,215, Sortino +4,896, PF 3,585) entrega Sharpe −3,171 e PF 0,194 no holdout.

Com n=7 nada disso é estatisticamente forte isoladamente — mas é o mesmo padrão que a review mediu na leva v2 (13/15 com Sortino walk-forward negativo, p=0,0037), agora replicado com régua corrigida.

---

## 6. Veredito honesto

**É ruído, não edge.** Os fundamentos:

1. A busca **funcionou** — gradiente real (20/20 fitness distintos), fitness positivo alcançado (+0,2863 no BTC).
2. Os genomas **negociam** — 21-82 trades no treino, 8-27 no holdout.
3. In-sample o melhor parece bom: Sharpe 1,215, Sortino 4,896, PF 3,585, +3,3 %.
4. **No holdout, 0 de 7 são positivos**, com degradação média de −3,3 pontos de Sharpe.
5. O PBO reprova nos dois símbolos, e no ETH indica seleção **pior que aleatória**.
6. O ranking in-sample não prediz o holdout.

Isto é a **primeira evidência limpa** da história do projeto: antes, todo número estava contaminado por unidades erradas, DSR saturado, ausência de holdout, ou fitness plano.

### Limitações que impedem uma conclusão definitiva

- **n = 7 genomas, 2 ativos.** Amostra pequena.
- **8-27 trades no holdout.** Com 8 trades não se estima Sharpe; os valores de −3 a −5 são ruidosos em magnitude, ainda que o sinal seja consistente.
- **Uma única janela de holdout** (181 dias, abr-set/2026). Um regime.
- **O funding é uma constante** (0,01 %/8h), não a série histórica.
- **As correções da Semana 1 não entraram neste run** — a validação carregou o código do início do processo.

### O que isto NÃO autoriza concluir

Que "não há alfa em cripto" ou que o framework econofísico é inútil. O que está demonstrado é mais estreito e mais útil: **esta tese específica** — reversão ao valor justo de Kalman em regime calmo, 8 parâmetros, TF 4h, BTC/ETH — **não tem edge detectável neste holdout**. É um resultado negativo válido sobre uma hipótese concreta, que é exatamente o que a Fase 0 foi construída para produzir.

---

## 7. Semana 1 — o que mudou depois deste run

**Patologia do fitness, opção (b): redesenhar para ser válido em baixo turnover.**

Escolhi (b) em vez de (a) "permitir mais turnover" porque o problema não é o *nível* de turnover — é o fitness **pressupor** um nível fixo. Um piso absoluto continua errado em qualquer turnover: quebra na janela WF curta mesmo com muitos trades. Corrigir a régua é pré-requisito de qualquer decisão sobre turnover, e deixa (a) disponível depois sem refazer este trabalho.

`trade_floors(n_bars_window, bar_minutes, n_params, wf_window_mode)`:

```
soft_floor  = _DOF_TRADES_PER_PARAM * n_params * fracao_da_janela
hard_reject = soft_floor / 8, nunca abaixo de 3
```

| janela | (hard, soft) agora | antes (fixo) |
|---|---|---|
| cheia 770d/4h (4.616 barras) | (10, 80) | (10, 30) |
| WF 1/5 (923 barras) | (3, 17) | (3, 8) |
| 30 % (1.385 barras) | (3, 25) | (10, 30) |
| bloco CPCV ~32d/4h (192 barras) | (3, 4) | (3, 8) |

O `hard_reject` é só o mínimo numérico (abaixo dele um Sortino não significa nada, e o −1,0 é um penhasco por construção). O poder estatístico é trabalho do `soft_floor`, que alimenta a penalidade **contínua**. Calibrar `hard_reject = soft_floor/3` daria 27 na janela cheia — rejeitaria a mediana do espaço alcançável (~22 trades) e recriaria o plateau.

**CPCV exercitado.** Se ninguém sobrevive ao SPP, o CPCV roda nos top-3 por `mean_sortino` do WFM. `overall_passes` continua exigindo a cadeia completa `WFM→MC→SPP→CPCV`, então isso não afrouxa a promoção — só garante que a métrica seja medida em todo run.

---

## Apêndice — reprodução

```
results/v3_holdout_report_20260929_121039.json   relatorio consolidado
results/v3_btc_20260929_121039.json              BTC (treino + holdout + equity curves)
results/v3_eth_20260929_121039.json              ETH
logs/v3_run4.log                                  log completo do run
HOLDOUT_LOCK.md                                   fronteira + sha256 do holdout

python scripts/pipelines/run_v3_holdout.py BTCUSDT ETHUSDT
python scripts/analyze_v3_holdout.py
python scripts/data/holdout_hash.py               confere os sha256 do holdout
```

Runs inválidos preservados como registro: `v3_btc_20260929_084034.json` (run 2),
`v3_btc_20260929_1037*.json` (run 3).
