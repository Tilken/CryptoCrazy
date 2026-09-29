# Semana 2 — Busca larga por família, validada no holdout trancado

**Data:** 2026-09-29
**Dados:** `results/week2_search_20260929_161038.json` · log `logs/w2_full.log`
**Holdout:** 181 dias, 2026-04-01 → 2026-09-29, trancado em `HOLDOUT_LOCK.md`. Leitura única.

---

## Resumo

**O carry sobrevive. As direcionais não.** A expectativa está confirmada, e com margem clara.

| família | finalistas c/ retorno positivo no holdout | Sharpe mediano | APR mediano |
|---|---|---|---|
| **carry** | **9 de 10 símbolos** | **+7,30** | **+2,61 %** |
| breakout | 2 de 3 | +0,21 | +1,90 % |
| momentum | 1 de 3 | −1,94 | −45,51 % |
| meanrev_z | 0 de 3 | −0,01 | −0,60 % |
| ma_cross | 0 de 3 | −4,85 | −92,88 % |
| cross-sectional | 3 de 6 (mas ver §4b) | −0,24 | −35,71 % |
| **direcionais (agregado)** | **3 de 12** | **−0,85** | **−9,03 %** (mediana de retorno) |

Teste de sinal: carry **p = 0,0107** (9/10 positivos). Direcionais **p = 0,981** — indistinguível de, ou pior que, sortear.

---

## 1. O run

| | |
|---|---|
| avaliações direcionais | **8.400** (4 famílias × 10 símbolos × 2 tfs × configs) |
| avaliações de carry | **800** (10 símbolos × 80 configs) |
| avaliações cross-sectional | **192** (96 configs × 2 tfs, run separado) |
| **n_trials TOTAL** | **9.392** |
| tempo de busca | 141,6 s em 12 processos (~59 aval/s), **zero erros** |
| tempo total | 255,1 s |
| universo | BTC, ETH, SOL, BNB, XRP, ADA, DOGE, AVAX, LINK, DOT |
| timeframes | 4h, 1h |

**Envelope de ruído do run** (n_trials = 9.200, n_obs = 1.087 barras de 4h):

```
E[max Sharpe | H0] anualizado   = 5,968
Sharpe minimo p/ passar DSR 95% = 8,323
```

Ou seja: com 9.200 hipóteses testadas, a melhor estratégia **sem edge nenhum** entrega Sharpe anualizado ~6 por puro acaso numa janela de 181 dias. Qualquer número abaixo disso não é evidência de nada. É exatamente o mecanismo que faltava antes.

---

## 2. Holdout por família — números crus

Líquido de fee 0,055 %/lado + slippage 0,05 %/lado + funding real.

| família | sym | tf | IS Sharpe | **HO Sharpe** | HO ret % | HO APR % | HO trd | HO PF |
|---|---|---|---|---|---|---|---|---|
| **carry** | BTC | 8h | 21,96 | **+7,31** | **+1,22** | **+2,44** | 1 | — |
| **carry** | BTC | 8h | 21,87 | **+7,26** | **+1,21** | **+2,43** | 1 | — |
| **carry** | BTC | 8h | 21,83 | **+7,53** | **+1,22** | **+2,45** | 1 | — |
| breakout | XRP | 4h | 1,48 | +0,21 | +0,94 | +1,90 | 12 | 1,22 |
| breakout | DOGE | 4h | 1,25 | **+1,06** | **+10,16** | **+20,49** | 30 | 1,82 |
| breakout | AVAX | 1h | 1,22 | −1,48 | −16,82 | −33,91 | 37 | 0,62 |
| momentum | DOGE | 4h | 1,25 | +0,67 | +2,54 | +5,13 | 23 | 1,47 |
| momentum | AVAX | 4h | 1,17 | −3,68 | −28,81 | −58,10 | 150 | 0,56 |
| momentum | DOGE | 4h | 1,16 | −1,94 | −22,57 | −45,51 | 169 | 0,71 |
| meanrev_z | XRP | 4h | 1,22 | −0,01 | −0,30 | −0,60 | 3 | 1,01 |
| meanrev_z | XRP | 4h | 1,22 | −0,01 | −0,30 | −0,60 | 3 | 1,01 |
| meanrev_z | XRP | 4h | 1,21 | −0,21 | −1,25 | −2,52 | 3 | 0,80 |
| ma_cross | AVAX | 1h | 1,66 | **−4,85** | **−46,06** | **−92,88** | 151 | 0,41 |
| ma_cross | AVAX | 1h | 1,61 | −4,36 | −40,13 | −80,92 | 151 | 0,43 |
| ma_cross | AVAX | 1h | 1,55 | −5,09 | −47,31 | −95,40 | 111 | 0,34 |

Agregado das 12 direcionais:

```
Sharpe holdout : positivo em 3/12 | mediana -0,847 | min -5,088 | max +1,062
Retorno holdout: positivo em 3/12 | mediana -9,03% | min -47,31% | max +10,16%
Sharpe IS      : mediana +1,234 (todos positivos, por construcao da selecao)
degradacao IS->HO : -2,974 pontos de Sharpe
corr(Sharpe IS, Sharpe HO) = -0,622
```

A correlação de **−0,622** é o dado mais duro sobre as direcionais: escolher pelo Sharpe in-sample **anti-prediz** o holdout. O pior caso é `ma_cross` em AVAX 1h — Sharpe in-sample 1,66 e −92,88 % de APR no holdout.

---

## 3. O carry em todos os 10 símbolos

Estrutura sempre montada (`lookback=1, threshold=0, persist`), holdout:

| sym | períodos | net ret % | **net APR %** | Sharpe | maxDD % |
|---|---|---|---|---|---|
| BNB | 546 | +1,778 | **+3,57** | 9,28 | 0,201 |
| LINK | 546 | +1,661 | **+3,33** | 9,31 | 0,202 |
| DOGE | 546 | +1,653 | **+3,32** | 9,42 | 0,202 |
| ADA | 546 | +1,418 | +2,84 | 7,22 | 0,218 |
| AVAX | 546 | +1,378 | +2,76 | 7,38 | 0,217 |
| BTC | 546 | +1,223 | +2,45 | 7,53 | 0,322 |
| ETH | 546 | +1,096 | +2,20 | 6,68 | 0,297 |
| XRP | 546 | +0,640 | +1,28 | 3,63 | 0,300 |
| SOL | 546 | +0,518 | +1,04 | 2,63 | 0,344 |
| **DOT** | 546 | **−0,330** | **−0,66** | −0,82 | 1,840 |

9 de 10 positivos, drawdown máximo de 0,20-0,34 % (exceto DOT, 1,84 %).

### O funding comprimiu — e isso importa

| sym | APR treino % | APR holdout % | frac>0 treino | frac>0 holdout |
|---|---|---|---|---|
| DOGE | 10,09 | **3,73** | 0,822 | 0,720 |
| XRP | 9,60 | **1,71** | 0,805 | 0,603 |
| LINK | 9,24 | 3,74 | 0,838 | 0,714 |
| ADA | 9,18 | 3,22 | 0,823 | 0,681 |
| BTC | 8,30 | **2,86** | 0,842 | 0,744 |
| ETH | 8,27 | 2,62 | 0,814 | 0,738 |
| SOL | 7,07 | 1,46 | 0,724 | 0,617 |
| AVAX | 6,98 | 3,19 | 0,734 | 0,700 |
| DOT | 5,12 | **−0,51** | 0,728 | 0,656 |
| BNB | 1,47 | **3,98** | 0,670 | 0,716 |

O funding no holdout foi **cerca de 1/3** do nível do treino. O carry não "falhou" — a matéria-prima encolheu. Projetar 8-10 % APR com base no treino seria errado; o número honesto para planejar é **1-4 % APR bruto de carry**, e ele varia com o regime.

---

## 4. A régua: DSR e PBO

### DSR — e uma questão metodológica que preciso expor

O DSR depende de `n_trials`, e **qual n_trials usar no holdout não é óbvio**:

| n_trials | o que representa | E[max Sharpe] | barra DSR 95 % | DSR do carry BTC |
|---|---|---|---|---|
| 9.200 | a busca inteira — correto para julgar o **in-sample** | 5,960 | 8,331 | **0,8636** |
| 15 | os finalistas efetivamente lidos no **holdout** | 3,123 | 5,473 | **0,9989** |

A leitura defensável: a seleção aconteceu no treino, então a correção de 9.200 se aplica aos números **in-sample**. No holdout foram lidas 15 estratégias, não 9.200 — aplicar a barra de 9.200 ali é **excessivamente conservador**.

Reporto os dois porque a diferença muda o veredito formal do carry: **passa folgado a 15 trials (0,9989) e quase passa mesmo na barra brutal de 9.200 (0,8636)**. As direcionais dão **DSR = 0,0000 nas duas contagens** — nenhuma chega perto.

### PBO

O PBO calculado pelo pipeline usa os 3 finalistas por família, e para o carry esses 3 são **configs quase idênticas de BTC** — PBO com N=3 clones é ruído, não evidência. Recalculei com alternativas genuínas (os 10 símbolos como configs concorrentes):

```
PBO do carry no TREINO  (N=10, T=2853): 0,2738  passa
PBO do carry no HOLDOUT (N=10, T=545) : 0,4921  falha
```

O PBO de 0,49 no holdout diz que escolher **qual símbolo** carregar pelo desempenho passado não generaliza — o ranking entre símbolos embaralha. Isso é consistente com a tabela acima: BNB foi o pior no treino (1,47 %) e o melhor no holdout (3,98 %).

**Leitura prática:** o carry funciona como **classe**, não como seleção de símbolo. Isso empurra para carregar uma cesta equal-weight em vez de escolher o "melhor" — que é justamente o baseline que a review de 2026-09-28 recomendou para o portfólio.


---

## 4b. Cross-sectional — a família que faltava, rodada depois

A família cross-sectional não entrou no run principal: o contrato dela é
diferente (recebe vários painéis alinhados e devolve posição por ativo), então
não cabia no `run_search`, que avalia um (símbolo, tf) por vez. Rodei separado
em `run_cross_sectional.py`: 96 configs × 2 timeframes = **192 trials**,
10 símbolos alinhados.

| tf | config | IS Sharpe | HO Sharpe | HO ret % | HO APR % | HO trd | **HO maxDD %** | DSR |
|---|---|---|---|---|---|---|---|---|
| 4h | k=2, lb=100, long-only | **−0,038** | +0,517 | +6,81 | **+13,72** | 158 | **37,91** | 0,0026 |
| 4h | k=2, lb=100, long-only | −0,038 | +0,517 | +6,81 | +13,72 | 158 | 37,91 | 0,0026 |
| 4h | k=2, lb=100, long-only | −0,057 | +0,487 | +6,00 | +12,08 | 158 | 37,00 | 0,0025 |
| 1h | k=1, lb=50, long-only | **−1,640** | −0,995 | −42,24 | **−85,14** | 621 | **72,99** | 0,0001 |
| 1h | k=1, lb=50, long-only | −1,640 | −0,995 | −42,24 | −85,14 | 621 | 72,99 | 0,0001 |
| 1h | k=1, lb=50, long-only | −1,640 | −0,995 | −42,24 | −85,14 | 621 | 72,99 | 0,0001 |

```
PBO holdout (4h) = 1,0000   falha
PBO holdout (1h) = 1,0000   falha
envelope (n_trials=192): E[max Sharpe|H0] = 4,48   barra DSR 95% = 6,82
```

Três coisas que tornam este resultado pior do que a coluna de APR sugere:

1. **O melhor config in-sample tem Sharpe NEGATIVO** (−0,038 em 4h, −1,640 em
   1h). A família não ajusta nem no treino — não há o que validar. Os
   +13,72 % de APR no holdout de 4h vêm de um config que o treino reprovou, o
   que é a definição de ruído.
2. **Drawdown de 37,9 % (4h) e 73,0 % (1h).** Ininvestível em qualquer
   alocação, independentemente do retorno.
3. **Os finalistas são todos long-only** (`allow_short=False`). Isso destrói a
   premissa da família: sem a perna short não é market-neutral, é exposição
   direcional disfarçada de cross-sectional. As configurações genuinamente
   neutras ficaram abaixo no ranking in-sample.

**Veredito: reprovada, e pelo motivo mais básico — não funciona nem in-sample.**

---

## 5. Veredito por família

**CARRY — sobrevive, e é o núcleo.**
- 9/10 símbolos positivos no holdout, teste de sinal p = 0,0107
- APR 1,04-3,57 % (mediana 2,61 %), drawdown 0,20-0,34 %
- DSR 0,9989 na contagem defensável, 0,8636 na brutal
- É a única família cuja fonte de retorno é um **fluxo de caixa** e não uma previsão de direção

**CROSS-SECTIONAL — reprovada** (§4b): melhor Sharpe in-sample negativo,
drawdown de 38-73 %, PBO = 1,0, e os finalistas viraram long-only, perdendo a
neutralidade que justificava a família.

**DIRECIONAIS — não sobrevivem.**
- 3/12 positivos (teste de sinal p = 0,981)
- `corr(Sharpe IS, Sharpe HO) = −0,622` — a seleção anti-prediz
- degradação média de −2,974 pontos de Sharpe
- DSR = 0,0000 em todas, em qualquer contagem de n_trials
- `ma_cross` em AVAX 1h: IS Sharpe 1,66 → **−92,88 % APR**

As duas exceções direcionais (`breakout` DOGE 4h com +20,49 % APR e `momentum` DOGE 4h com +5,13 %) são **2 de 12** e ambas no mesmo ativo. Com `E[max Sharpe | H0] = 5,97` e Sharpe observado de 1,06, não há caso a defender.

---

## 6. Limitações — o que estes números NÃO provam

1. **O carry é uma aposta, não 546.** `n_changes = 1`: a estrutura ficou montada os 181 dias inteiros. Os 546 períodos de funding não são 546 decisões independentes — são um regime observado uma vez. O Sharpe de 7,3 reflete a baixa variância do fluxo, não 546 acertos.
2. **Basis risk não modelado.** Assume-se perp ≈ spot e P&L de preço zero na perna neutra. Em alts o basis oscila mais.
3. **Custo de capital da perna spot ausente.** Long spot exige capital ou empréstimo; num setup com margem cruzada a conta muda.
4. **Risco de liquidação da perna short** numa alta forte não simulado.
5. **Backtest direcional sem SL/TP intrabar** — otimista para estratégias que dependem de stop apertado.
6. **Uma única janela de holdout** (abr-set/2026), um regime. O funding comprimir para 1/3 nessa janela mostra exatamente quanto o regime importa.
7. **Correção de um número meu:** a constante de funding de 0,01 %/8h (11 %/ano) usada na Fase 0 **superestimava** o real (1,5-10 %/ano) em 1,3-5,8×. As direcionais da leva v3 foram penalizadas com custo de funding maior que o verdadeiro.

---

## 7. O que muda no plano

O carry passa a ser o **núcleo do portfólio**, não uma perna entre iguais — é a única com sobrevivência out-of-sample demonstrada. Mas com expectativa calibrada: **1-4 % APR bruto**, não 8-10 %, e como **cesta equal-weight** e não seleção de símbolo (PBO 0,49 no holdout).

Isso conversa diretamente com o portfólio DeFi que já roda a 15-16 % APR: o carry de perp é a mesma família de retorno (fluxo estrutural), com número menor. A pergunta de alocação passa a ser se 1-4 % com drawdown de 0,3 % adiciona algo a um portfólio que já captura 15 % — e não se o Econofisica "funciona".

As famílias direcionais deste run estão reprovadas. Ampliar largura ainda faz sentido (mais famílias, outros instrumentos), mas com a barra do n_trials visível desde o início: cada nova hipótese testada **sobe** o Sharpe necessário para qualquer coisa passar.

---

## Apêndice — reprodução

```
results/week2_search_20260929_161038.json   relatorio completo do run
logs/w2_full.log                             log da busca
python scripts/data/download_funding.py      baixa funding_history da Bybit
python scripts/pipelines/run_week2_search.py busca + validacao no holdout
```

Infra: `backend/search/{backtest,stats,features,engine,carry}.py`,
famílias em `backend/search/families/`. Testes: `test_search_infra.py` (20),
`test_carry.py` (14).
