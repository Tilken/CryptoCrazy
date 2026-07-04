# Validação por Backtest e Simulação — LP cbBTC/USDC + Hedge

**Data**: 2026-07-04 · **Pergunta**: o edge sobrevive a $100 de capital?
**Resposta curta**: o problema não é o tamanho — **a estratégia LP+hedge não tem edge robusto nos últimos 18 meses de dados reais**. Ela é estruturalmente *short volatilidade realizada*: só ficou positiva no ano de queda com o pool de fees mais alto (+11% a +16% a.a.), foi destruída no rally de 2025 (-34% a -76% a.a.) e perdeu no agregado de 18 meses. O custo extra de operar com $100 é de ~1 a 5 p.p./ano (granularidade do hedge na Hyperliquid, não gás). Com $100, **carry terceirizado (sUSDe/Morpho/HLP) domina esta estratégia em retorno ajustado a esforço e risco**.

---

## 1. Corretude da matemática V3 (bins/ticks/range/amounts)

Três validações independentes, todas contra referências externas:

| Validação | Referência | Resultado |
|---|---|---:|
| `lp_amounts()` (3 regimes) | Implementação **exata em inteiros** das fórmulas `LiquidityAmounts.sol` do Uniswap (sqrtPriceX96, Q96) | erro **0.00000%** |
| `tick_to_human_price()` | Hypervisor Gamma **real** on-chain (WETH-USDC Arbitrum, `0x20b5...4ea6`): tick atual -201599 → $1.758,35 vs preço DeFiLlama $1.757,02 | erro **0.075%** ✅ (inclui ticks negativos) |
| `il_vs_hold()` range largo | Fórmula clássica de IL full-range `2√r/(1+r)−1` | converge, erro <0.1% (teste automatizado) |
| Round-trip `liquidity_from_amounts` ↔ `lp_amounts` | auto-consistência | erro <1e-9 (teste automatizado) |

**Leitura on-chain real validada de ponta a ponta** (selectors keccak, decode uint/int24 com sign-extension, decimals lidos on-chain): composição do hypervisor 6.94 WETH + 6.721 USDC, range base [669..3.700], `in_range=True` — coerente com o estado real do vault.

**Limitação conhecida e tratada**: um hypervisor = posição base + posição limit + saldos ociosos. O fit de "range único" desvia da composição real (35.7% no caso testado). Por isso a projeção de IL é **ancorada pelo valor real** da posição (IL=0 no ponto zero por construção) e o **delta do hedge vem da composição real** (`user_amt0`), nunca do range teórico.

### 🔴 Bug real encontrado (e corrigido) durante a validação
Em **qualquer** pool cbBTC/USDC na Base, o USDC é `token0` e o cbBTC é `token1` (ordenação por address: `0x8335... < 0xcbb7...`). O endpoint `/hedge` assumia `delta = user_amt0` → teria sugerido **shortar USDC** e exibido preços de range invertidos. Corrigido: o detector agora identifica o lado volátil pelo preço (≠ $1), grava `volatile_qty/volatile_price_usd`, inverte os preços de range para exibição, e o `/hedge` deriva o short do lado volátil. Teste de regressão com ordem invertida adicionado (`test_gamma_reversed_token_order_volatile_is_token1`).

---

## 2. Corretude do hedge

**Setup**: LP $200 em range ±10% @ BTC $62.556 (preço real), short estático = delta do entry (0.00152 BTC ≈ $95).

| Move BTC | P&L LP | P&L short | **LP + hedge** | Δ residual |
|---:|---:|---:|---:|---:|
| -30% | -$56,03 | +$28,53 | **-$27,49** | +$77 long |
| -20% | -$35,46 | +$19,02 | **-$16,44** | +$88 long |
| -10% | -$14,89 | +$9,51 | **-$5,38** | +$100 long |
| -5% | -$6,07 | +$4,76 | **-$1,31** | +$50 long |
| 0% | $0 | $0 | **$0** | $0 |
| +5% | +$3,51 | -$4,76 | **-$1,25** | -$52 short |
| +10% | +$4,64 | -$9,51 | **-$4,87** | -$105 short |
| +20% | +$4,64 | -$19,02 | **-$14,38** | -$114 short |
| +30% | +$4,64 | -$28,53 | **-$23,89** | -$124 short |

![Hedge estático](img/hedge_sim.png)

**Conclusões:**
- O hedge ratio está **correto no entry** (delta-neutro: P&L ≈ 0 para movimentos pequenos; simétrico ±5%).
- A posição **não permanece** delta-neutral: LP concentrado tem **gamma negativo**. A -10% o residual já é +$100 long (a LP virou 100% BTC); a +10%, -$105 short (LP virou 100% USDC e o short sobra). O P&L combinado é o **IL** — o hedge remove a direção, não a convexidade.
- Rebalancear o hedge reduz o custo por trecho *suave* mas não elimina o custo total: verificação do engine contra teoria de opções — movimento monotônico +10% em 10 dias custa **-0,49%** (vol realizada baixa), ida-e-volta ±10% custa **-2,35%** (vol alta). Perda ∝ variância realizada (½Γσ²), exatamente como manda a teoria. **O engine está medindo a coisa certa.**
- Operacional em $100: ordem mínima da Hyperliquid é **$10 notional**. Com short de ~$40, ajustes de delta < $10 são impossíveis → no backtest, 55-105 ajustes/ano pulados em $100 vs 0-6 em $5k. É a principal penalidade de escala.

---

## 3. Backtest de rentabilidade (dados reais, custos completos)

**Dados** (todos reais, sem simulação de preço):
- BTC diário 730d (Bybit v5): **2025 foi +86% até o topo; o último ano foi -41,6%** ($107k → $62,6k)
- Funding BTC horário (Hyperliquid, 17.519 pontos): média 2y **+10,7% a.a.** (short recebe), 12,9% das horas negativo
- Fee APR diário: pool **Uniswap v3 USDC-cbBTC Base** ($8,3M TVL, apyBase médio 26,9%, no último ano 33,1%) e **Aerodrome Slipstream** ($9,1M TVL, apyBase médio 45,8%)

**Custos modelados**: pool fee+slippage 0,10% no entry; re-range 0,15% do LP + gás; taker HL 0,045%; gás Base $0,03/tx; ordem mínima HL $10; 80% LP / 20% margem; top-up de margem puxando da LP quando <15% do notional; liquidação se <5%.

### Resultado por regime (pool Uniswap v3; retorno anualizado líquido)

| Regime | BTC | ±5% | ±10% | ±20% |
|---|---:|---:|---:|---:|
| **ALTA** (set/24–jun/25)* | +86,2% | -76% a -82% | -57% a -59% | **-34% a -37%** |
| **QUEDA** (jun/25–jul/26) | -41,6% | -25% a -29% | -5% a -9% | **+4,1% ($100) / +5,3% ($1k)** |
| **FULL 18 meses** | +7,5% | -36% a -40% | -26% a -29% | **-10% a -12%** |

\* fee contrafactual de 33,1% (o pool não tinha volume no rally — o dado real era ~0, o que tornaria tudo ainda pior). Na ALTA, a margem do short exigiu top-up e chegou a flertar com liquidação (min margin -10%): **num rally, o short de 2x quebra sem gestão ativa**.

### Melhor caso realista: pool Aerodrome (fees 45,8%), ano de queda

| Capital | ±5% | ±10% | ±20% |
|---:|---:|---:|---:|
| $100 | — | -3,5% | **+11,0%** |
| $1.000 | -20,0% | -0,9% | **+15,8%** |

![Equity por regime](img/backtest_regimes.png)
![Retorno × capital](img/apr_vs_capital.png)
![Decomposição](img/cost_breakdown.png)

### Escala e breakeven

- **Gás não é o problema**: Base pós-4844 custa ~$0,50–4/ano no total (0,5–4% em $100, <0,1% em $1k).
- **O problema em $100 é a granularidade do hedge**: ajustes <$10 pulados degradam o IL em ~1–5 p.p./ano (ex.: Aerodrome ±20%: +11,0% em $100 vs +15,8% em $1k).
- **Breakeven de escala**: para o penalty cair abaixo de ~1 p.p., precisa de **≥ $500–1.000**. Mas note: escalar não conserta o sinal do retorno — em regime de tendência a estratégia perde em **qualquer** tamanho.
- LP **sem** hedge no ano de queda: -15% a -54% (o hedge salvou ~23 p.p. em ±10%) — o hedge funciona; o que falta é edge.

### Comparação com as alternativas de $100 (mesmo período, zero gamma)

| Alternativa | Retorno aprox. | Esforço | Risco de execução |
|---|---:|---|---|
| **LP+hedge (melhor caso: Aero ±20%, ano de queda)** | +11% | alto (re-range, margem, monitoring) | alto (liquidação, min-order, 2 protocolos) |
| **LP+hedge (18 meses, média dos regimes)** | negativo | alto | alto |
| sUSDe (Ethena) | ~4–12% (live hoje: 3,8%) | zero | baixo |
| Morpho USDC Base | ~4–6% | zero | baixo |
| HLP (Hyperliquid) | ~10–12% (APR não-auditado) | zero | médio |

---

## 4. Confiabilidade dos dados e gráficos

### Gráficos (auditoria adversarial linha a linha)
- **Corretos**: mapeamento Y do equity curve (inversão SVG, padding, labels reais), tabela de IL (unidades, sinais), summary (fração vs %, P&L $ vs %), timestamps (UTC com offset explícito → hora local certa), supressão de P&L em posições sem leitura, barra de range (proporção e clamp).
- **Corrigidos nesta rodada**:
  1. 🔴 (HIGH) hora com falha de RPC numa posição plotava mergulho falso do tamanho da posição na equity curve → agora **carry-forward do último valor conhecido** por posição (com teste);
  2. (MED) eixo X por índice comprimia buracos de dias em pixels → agora **proporcional ao tempo real**;
  3. (LOW) threshold de cor da tabela de IL (-0,05% pintava tudo de vermelho → -2%).
- **Restam (cosmético)**: marcador da barra de range não indica *quanto* fora do range; badge in-range do header vs barra podem divergir na borda (arredondamento).

### Fontes de dados — ranking de fragilidade

| Fonte | Uso | Confiabilidade | Risco |
|---|---|---|---|
| RPC públicas (eth_call) | composição/range on-chain | **Alta** (validado 0,075% vs mercado; 2 RPCs com fallback) | rate-limit ocasional → vira "sem leitura" (nunca número falso) |
| Pendle API v1 | preço PT/YT, APY | Média | shape não versionado; matching por nome+maturity (agora limitado a 30d) |
| DeFiLlama coins | preços spot | Média-alta | falha → posição "sem leitura" (nunca $1 inventado) |
| DeFiLlama yields/chart | fee APR (backtest e cards) | **Média-baixa** | apyBase do pool ≠ o que *sua* posição ganha; série do pool Uniswap tinha meses de zeros (pool sem volume); **o apyBase de 45,8% do Aerodrome precisa de verificação** (em slipstream, posição *staked* ganha AERO e abre mão das fees — o número pode não ser capturável por LP passivo) |
| Hyperliquid /info | equity HLP, funding | Alta (funding); Baixa (campo APR do vault — não-canônico, cai em fallback 12%) | |

### 🔴 Achado de dados mais importante: **a posição "Gamma cbBTC/USDC (Base)" não existe**
A API da própria Gamma lista **22 hypervisors na Base, top TVL $5.184, nenhum com cbBTC** (o protocolo definhou — no Arbitrum o maior tem $42k). O detector Gamma está correto, mas aponta para um produto que não está disponível. As opções reais para LP gerenciada cbBTC/USDC na Base são: **Beefy CLM** (TVL $1,1M, precisa de detector novo — ABI diferente), **Aerodrome Slipstream** direto (NFT, gauge) ou **Uniswap v3** direto. Antes de qualquer capital, a posição 7 do `positions_config.py` precisa ser re-especificada.

---

## 5. Veredito e recomendação

1. **Matemática: validada.** Bins/ticks/amounts batem com a implementação exata do Uniswap e com dados on-chain reais. Dois bugs reais foram achados e corrigidos nesta validação (lado volátil do hedge; equity curve com falha de RPC). Suíte: **106/106 testes**.
2. **Hedge: correto no entry, e o backtest confirma que ele remove direção** (+23 p.p. vs LP nua no ano de queda). Mas hedge não cria edge — só troca risco direcional por custo de gamma.
3. **Rentabilidade: o edge NÃO sobrevive — em nenhum capital.** A estratégia é short-vol; com as fees reais dos pools cbBTC/USDC da Base ela só pagou o gamma no melhor pool, no regime favorável (+11% a +16%). No rally de 2025 teria sido um desastre (-34% no range largo, com risco real de liquidação do short). $100 adiciona 1–5 p.p. de penalidade (min-order HL), mas o sinal do retorno não muda com escala.
4. **Recomendação para os $100 iniciais**: não alocar em LP+hedge. Usar carry sem gamma (sUSDe / Morpho / HLP — já monitorados pelo tracker). Se ainda quiser LP+hedge por aprendizado: (a) só com range largo (±20%+), (b) no pool de fees mais alto **após verificar** que as fees do Aerodrome são capturáveis, (c) com ≥$500, (d) ciente de que é uma aposta em regime lateral — e definir um kill-switch (ex.: 2 re-ranges no mesmo sentido em <30d = tendência = sair).
5. **Se quiser insistir na tese short-vol**, o caminho com melhor relação sinal/custo não é LP: é **vender vol explicitamente ou fazer só o carry de funding** (short perp + spot, sem LP) — o funding médio de +10,7% a.a. da HL foi o único componente consistentemente positivo nos 18 meses, e não tem gamma.

---
*Metodologia*: engine de backtest validado contra teoria (perda ∝ variância realizada); dados 100% reais (Bybit klines, Hyperliquid funding history 17.5k pontos, DeFiLlama apyBase diário); custos: entry 0,10%, re-range 0,15%, taker HL 0,045%, gás Base $0,03/tx, ordem mín. $10, margem 20% com top-up/liquidação. Scripts: `validate_onchain.py`, `backtest_lp_hedge.py`, `backtest_windows.py` (scratchpad da sessão). Limitações: granularidade diária (IL intradiário subestimado em ~10-20%), apyBase do pool como proxy das fees da posição, ALTA com fee contrafactual.
