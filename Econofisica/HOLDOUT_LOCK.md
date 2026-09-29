# HOLDOUT_LOCK — Econofisica

> Gerado em 2026-09-28 pela Fase 0. **Este arquivo e um contrato.**

## A regra

O holdout e lido **UMA vez**, na avaliacao final, e o resultado e final.
Re-otimizar qualquer coisa depois de olhar o holdout **queima o holdout** —
a partir dai ele e apenas mais um conjunto de treino, e o numero que ele
produz nao significa mais nada.

Evolucao, fitness, WFM, MC, SPP, CPCV e qualquer tuning leem SOMENTE
`timestamp <= TRAIN_END_MS`. Isso e imposto em
`get_klines_central(include_holdout=False)` (default) e verificado por
`backend/config/holdout.assert_train_only()`.

Destrancar exige `ECONO_UNLOCK_HOLDOUT=1` explicito no ambiente. Nenhum
codigo de evolucao deve setar essa variavel.

## A fronteira

| | timestamp (ms) | data |
|---|---|---|
| ultimo instante de TREINO | `1775001599999` | 2026-03-31 23:59:59 UTC |
| primeiro instante do HOLDOUT | `1775001600000` | 2026-04-01 00:00:00 UTC |

Holdout nominal: **181 dias** (2026-04-01 -> 2026-09-29).

A fronteira e uma CONSTANTE, nao `now() - 180d`. Se fosse relativa, cada
execucao deslocaria a janela e o holdout iria vazando para o treino.

## Conteudo trancado (klines_base_5m)

| simbolo | treino (candles 5m) | holdout (candles 5m) | span total | sha256 do holdout |
|---|---|---|---|---|
| BTCUSDT | 221,852 (770d) | 52,148 (181d) | 2024-02-21 -> 2026-09-29 | `8696763d8b5c6cfc90a012435d01f4b9` |
| ETHUSDT | 221,852 (770d) | 52,148 (181d) | 2024-02-21 -> 2026-09-29 | `176485fd38347e687d0b490f94e6940e` |
| SOLUSDT | 218,852 (760d) | 52,148 (181d) | 2024-03-02 -> 2026-09-29 | `56d85bb786c7cb36179b32cc455be79e` |
| BNBUSDT | 222,301 (772d) | 52,149 (181d) | 2024-02-23 -> 2026-09-29 | `c389ca54bd8e712994dee502bf9f7758` |
| XRPUSDT | 218,851 (760d) | 52,149 (181d) | 2024-03-02 -> 2026-09-29 | `84b13dd8fa6ea45736647bbb0577d100` |
| ADAUSDT | 218,851 (760d) | 52,149 (181d) | 2024-03-02 -> 2026-09-29 | `efd0115d159c51e7b8c605db865b931e` |

O sha256 cobre `timestamp|open|high|low|close|volume` de cada candle do
holdout, em ordem crescente de timestamp, com 8 casas decimais. Se um
numero de holdout nao reproduzir, confira o hash antes de culpar o codigo.

Reproduzir: `python scripts/data/holdout_hash.py`

## Por que isso existe

O pipeline v2 (2026-05) nao tinha holdout. `run_multi_coin.py` passava o
mesmo `days=730` para a evolucao E para a validacao, entao WFM/MC/SPP eram
reamostragens dos dados em que o genoma foi selecionado. Resultado: 13 dos
15 genomas produzidos tinham Sortino walk-forward negativo (p=0,0037 no
teste de sinal) e o fitness in-sample tinha poder preditivo NEGATIVO
out-of-sample — o top-1 por fitness falhou WF em BTC (7,77 -> -5,48), ETH,
SOL e ADA.

Ver `docs/REVIEW_ECONOFISICA_20260928.md` secoes 2.1 e 2.2.
