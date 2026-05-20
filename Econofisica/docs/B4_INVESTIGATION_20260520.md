# B4 — Investigação Hurst sempre "mixed" no WF warning (2026-05-20)

> **Status: DOCUMENTADO, SEM MUDANÇA DE CÓDIGO.** Requer decisão de metodologia do Felipe.
> Re-evolução pode prosseguir — o warning é noisy mas inofensivo.

## Sintoma original

Todos os runs de validação (BTC, ETH, XRP nos dias 14–16 maio) imprimiram:

```
[WalkForward] Window 1: bars [...] Hurst=0.503 → mixed
[WalkForward] Window 2: bars [...] Hurst=0.507 → mixed
[WalkForward] Window 3: bars [...] Hurst=0.503 → mixed
[WalkForward] Window 4: bars [...] Hurst=0.501 → mixed
[WalkForward] Window 5: bars [...] Hurst=0.492 → mixed
[WalkForward] WARNING No trending test window in WF — evolved genomes may be biased toward mean-reversion.
```

## Investigação empírica (dados reais BTC 365d, 5m cache)

### Realidade do mercado:
- BTC caiu **32.6%** no ano (de $96.4k → $65.0k)
- Drawdown intra-período: **-51.5%**
- Chunk 4 (~recente): **-19.6%**
- Chunk 5 (mais recente, o que WF vê): **-29.4%**

Isto é claramente **trending market (downtrend forte)**, não "mixed".

### O que `_hurst_quick` reporta:

Tabela completa (janelas de 2000 bars, não-overlap, BTC 15m):

| Bars [start:end) | Hurst proxy | Regime reportado | Realidade |
|---|---|---|---|
| [0:2000) | 0.497 | mixed | trending |
| [2000:4000) | 0.499 | mixed | trending |
| [...] | ~0.50 ± 0.01 | mixed (todos) | trending |
| [32000:34000) | 0.497 | mixed | trending |

**17/17 janelas reportam Hurst ≈ 0.5 (mixed).** Zero detecções de trending.

### Diagnose do `_hurst_quick`

Em `backend/evolution/validation/walk_forward.py:57-76`:

```python
def _hurst_quick(prices) -> float:
    p = np.asarray(prices, dtype=float)
    r = np.diff(np.log(p + 1e-12))
    lags = [2, 4, 8, 16]
    tau = []
    for lag in lags:
        diff = r[lag:] - r[:-lag]   # diferença de retornos
        s = float(np.std(diff))
        tau.append(max(s, 1e-12))
    poly = np.polyfit(np.log(lags), np.log(tau), 1)
    return float(np.clip(poly[0] / 2.0 + 0.5, 0.0, 1.0))
```

**Bug matemático**: a fórmula calcula `std(r[lag:] - r[:-lag])` (variância de diferença de retornos). Para qualquer série de retornos com variância finita, isso converge a `std(r) * sqrt(2)` independente do `lag` → `poly[0] ≈ 0` → `Hurst ≈ 0.5`.

Isto **não é R/S analysis**. É uma medida diferente que não tem informação de persistência. O proxy é estruturalmente incapaz de detectar trending vs mean-reverting.

### O que o R/S real (`BaseStrategy.hurst_exponent`) reporta

A mesma análise usando `backend/core/strategies/base.py:150-193`:

| Janela | Hurst R/S real | Regime |
|---|---|---|
| Window 1 | 0.950 (capped) | trending |
| Window 2 | 0.950 (capped) | trending |
| Window 3 | 0.950 (capped) | trending |
| Window 4 | 0.950 (capped) | trending |
| Window 5 | 0.864 | trending |

**17/17 janelas saturam ≈ 0.95.** Esse é o cap que Felipe adicionou no Bug A fix (2026-05-15) para evitar saturação em 1.0.

Análise: `hurst_exponent` usa `ts[-lag:]` (só os últimos `lag` pontos) com `lags = [2, 4, 8, 16, 32]`. Com lag=2, você tem 2 pontos → R/S enorme → log(R/S) extremo → slope dominado por outliers → satura em 0.95.

Resultado: o R/S "verdadeiro" também não distingue regimes — só satura.

## Por que isto não bloqueia a re-evolução

Apesar de o WF warning estar **incorreto**, ele é **inofensivo**:

1. **Não afeta a decisão de promoção.** O warning é apenas log/aviso.
2. **A evolução em si usa `BaseStrategy.hurst_exponent`** (não `_hurst_quick`). Os genomas são treinados com `Hurst ≈ 0.95` reportado durante o trade → estratégias preferem "trending" mode → razoável para o período BTC -29.4%.
3. **A inconsistência entre os dois Hurst** (proxy 0.5 vs R/S 0.95) é confusa mas semanticamente o sistema "real" do scorer não usa o proxy.

**Risco:** se o regime futuro for diferente (ex: BTC sobe a partir de aqui), os genomas treinados em downtrend forte podem não generalizar. Esse é o risco de qualquer otimização, não específico de B4.

## Por que NÃO mexer agora

Felipe disse explicitamente: *"Se achar que precisa de discussão com Felipe antes de mexer, documente e siga sem mudança"*.

Mudanças necessárias para fix completo de B4:

1. **Substituir `_hurst_quick`** por R/S real (afeta apenas o warning, baixo risco)
2. **Refatorar `BaseStrategy.hurst_exponent`** para não usar `ts[-lag:]` mas sim a série completa com várias subdivisões de tamanho `lag`. ESTE FIX MUDA O VALOR DO HURST EM PRODUÇÃO → todos os genomas evoluídos verão Hurst diferente → comportamento de trading muda → **decisão de metodologia, não bug fix**.
3. **Alternativa**: usar regime indicator mais simples (slope-of-close em window) em vez de Hurst — também mudança de metodologia.

Mudar `hurst_exponent` sem aprovação do Felipe seria irresponsável. O sistema inteiro foi calibrado com o comportamento atual.

## Recomendação ao Felipe

Após a re-evolução completar:

1. Decidir se quer Hurst refatorado:
   - **Opção A**: deixar como está. Aceitar limitação. Pro: estabilidade. Contra: warning fica noisy, genomas podem ser frágeis.
   - **Opção B**: substituir só `_hurst_quick` por R/S real (warning fica útil, scorer inalterado). Mudança baixo risco.
   - **Opção C**: refatorar Hurst inteiro com implementação canônica DFA/R/S → re-evoluir tudo do zero. Maior trabalho mas potencialmente melhor generalização.

2. Considerar regime detection alternativo: slope/MACD/ADX são mais simples e empiricamente úteis para timing.

3. Considerar window stratification: amostrar windows de períodos com regimes DIFERENTES (e.g., 50% trending + 50% sideways) para reduzir bias.

## Decisão tomada hoje (2026-05-20)

**B4 fica ABERTO.** Re-evolução prossegue com:
- Warning continuará firing (`_hurst_quick` retorna ~0.5)
- Scorer continuará usando `hurst_exponent` real (retorna ~0.95)
- Genomas serão otimizados no regime atual (downtrend forte)

Re-investigar B4 quando Felipe quiser revisar metodologia de regime detection.
