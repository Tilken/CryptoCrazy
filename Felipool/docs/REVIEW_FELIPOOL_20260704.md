# Review Felipool — Ferramenta Pessoal (2026-07-04)

**Escopo**: estado do código à luz do plano acordado — Felipool como ferramenta pessoal (dashboard das 9 posições, calculadora IL+hedge, alertas de rebalanceamento), não produto. Branch: `feat/personal-portfolio-tracker-2026-05-25` (árvore limpa, 5 commits à frente de `main` — **o tracker ainda não está em main**).

**Testes hoje**: 69/70 passando (1 falha por test rot — data hardcoded de 25/05 saiu da janela de 30 dias).

---

## Veredito executivo

A estimativa "~60% pronto" está correta para o *esqueleto* (arquitetura limpa, 6 detectors, REST, SQLite, testes, frontend funcional), mas os três pilares do plano estão, respectivamente:

| Pilar do plano | Estado real |
|---|---|
| **Dashboard das 9 posições** | Funciona, mas lento (15–40s por load, faz 2 scans on-chain duplicados) e a posição Gamma ($200, a maior) está **triplamente quebrada** — nunca exibiu valor real |
| **Calculadora IL + hedge** | **Não existe.** O Monte Carlo antigo calcula IL de full-range (errado p/ range concentrado), o Oracle é Arbitrum/Uniswap-only (sem cbBTC/Base), e não há uma linha de código de hedge no projeto |
| **Alertas de rebalanceamento** | Detectados e salvos no SQLite, mas **nenhum alerta chega ao celular** — não existe integração Telegram Bot API no Felipool, o scheduler nunca é instanciado, e `send_alert_fn` nunca é injetado |

O problema mais perigoso não é feature faltando — é que **falha de API externa vira número plausível-mas-falso**: RPC caiu → posição mostra -100% de "prejuízo"; DeFiLlama caiu → sUSDe (~$1.18) é precificado a $1.00 → "queda" de 15% falsa; APYs de 3 posições são constantes hardcoded de maio/2026 exibidas como se fossem live. Numa ferramenta cuja função é **confiança em 10min/dia**, isso é o que precisa ser consertado primeiro.

A boa notícia: as peças que faltam já existem no repo. O `run_snapshot_cycle()` é one-shot-ready, o endpoint rápido `GET /latest` existe (o frontend só não o usa), e o Econofisica tem um bot Telegram completo (`Econofisica/backend/core/telegram_bot.py`, polling + whitelist, wired via `start_polling()` no startup) pronto para copiar. 1–2 fins de semana é uma estimativa realista.

---

## 1. Bugs críticos (correctness)

### C1 — Gamma ($200) nunca funcionou: três bugs empilhados
1. **Selector errado**: `base.py:96` usa `0xf2faa8b4` para `getTotalAmounts()`; o keccak correto é **`0xc4a7761e`** (verificado computacionalmente). Todo `eth_call` do detector reverte → `_empty()` → -100%.
2. **Address placeholder**: `positions_config.py:106` ainda é `0x000...0` — `balanceOf` no address zero retorna 0.
3. **cbBTC precificado a $0**: `gamma_position.py:79-80` — `token0_addr`/`token1_addr` default `None` e o aggregator (`aggregator.py:57-59`) nunca os passa → metade cbBTC da posição vale $0 mesmo com os dois fixes acima.

### C2 — Falha de leitura é reportada como perda total
Todos os `_empty()` dos 6 detectors setam `current_value_usd=0`, `pnl_pct=-100`. `compute_summary` (`aggregator.py:112-115`) soma isso no total sem distinguir "API caiu" de "perdi tudo". Uma queda transitória do RPC da Arbitrum mostra -$450 de "prejuízo" (3 Pendle + spot) e `compute_alerts` (`alerts.py:79-88`) dispara `position_disappeared`/`capital_drop` CRITICAL falsos — o check só isenta status `EXPIRED`, não `UNKNOWN` (`alerts.py:81`). Com RPC pública, isso **vai** spammar.

### C3 — Fallback de preço $1.00 para tokens que não valem $1
`pendle_position.py:248,254` e `ondo_position.py:36,44`: se DeFiLlama falhar, retorna `1.0`. sUSDe ≈ $1.15–1.20, USDY ≈ $1.09 → falha silenciosa vira "queda" de 8–15% + alerta CRITICAL falso. Fallback deveria propagar `None`/UNKNOWN ou usar último preço do SQLite.

### C4 — Equity curve infla 2–3x
`storage.py:117-124`: `GROUP BY hora` com `SUM(current_value_usd)` — dois snapshots na mesma hora (scheduler + botão "Force snapshot") mostram $2000 em vez de $1000. Agrupar pelo **último** snapshot da hora.

### C5 — `assert` em import pode derrubar o backend
`positions_config.py:137`: `assert TOTAL == 1000.0` (float `==`!). Se você aportar +$50 e ajustar um `principal_usd`, a API inteira não sobe. Trocar por `logger.warning`.

## 2. Pipeline de alertas — quebrado em 3 elos

1. **Zero integração Telegram** no Felipool (grep por `api.telegram.org`/`TELEGRAM_BOT_TOKEN`: nada). O handler `/portfolio` (`utils/telegram_portfolio_handler.py`) é pull, standalone, sem bot que o registre.
2. **`PortfolioScheduler` nunca instanciado** — `api/app.py` só registra routers, sem lifespan. Snapshot horário e resumo diário das 8h **não acontecem**; equity curve fica com buracos.
3. **`send_alert_fn` default `None`** (`scheduler.py:48,112`) e ninguém injeta — mesmo rodando, a mensagem formatada seria descartada.

**Regras de alerta**: existem 4 (apy_drop ≥30%, capital_drop_24h ≥5%, position_disappeared, status_flip). **Faltam exatamente as que o plano pede**:
- **Gamma out-of-range** — o docstring de `alerts.py:8` promete, mas a regra não existe; o detector nunca lê `baseLower`/`baseUpper`/tick do pool.
- **Pendle maturity próxima** — `maturity_iso` está na config mas não gera alerta. **PT-sUSDe e PT-aUSDC vencem 2026-09-25 (~83 dias)**; pós-maturity o market sai de `/markets/active` e o detector reporta falso "posição sumiu" em vez de "resgate seu PT".
- **Hyperliquid funding/APR real** — detector só lê equity; APR cai quase sempre no fallback 12% fixo, então `apy_drop` nunca dispara para HLP.
- **Dedup/cooldown** — sem coluna `sent`/`acked`; `capital_drop_24h` re-dispararia a cada ciclo horário (até 24 msgs pro mesmo evento).

## 3. Calculadora IL + hedge — gap-list

- `uniswap-math.ts` é plumbing de mint (tick↔price), zero IL. `monte_carlo.py:76-78` usa IL **full-range** (`2√r/(1+r)−1`); o boost de concentração é aplicado só às **fees** (`:88-95`) → superestima fees e subestima IL ao mesmo tempo. Bug extra: `valid_mask = in_range_fraction > 0.1` (`:123-124`) descarta os piores paths antes de calcular `profit_probability` (viés de sobrevivência).
- O Oracle é preso a pares Arbitrum/Uniswap (`oracle.py:44-51`) — sem cbBTC/USDC, sem Base. "IL Risk: Low/Med/High" derivado de Hurst não é um número de IL.
- **Hedge: zero código.** Mas o building block já existe: `gamma_position.py:136-140` já expõe `user_amt0` (exposição cbBTC) e `user_amt1` (USDC) em `raw_data` — o delta do hedge está calculado, só não é usado nem exibido.

O que construir (nesta ordem):
1. `lp_value(P, P_lower, P_upper, L)` com os 3 regimes em `uniswap_math.py`; IL = V_LP/V_hold − 1.
2. Ler `baseLower()/baseUpper()/limitLower()/limitUpper()` do hypervisor no detector Gamma (habilita IL concentrado **e** o alerta out-of-range).
3. Endpoint `GET /api/portfolio/hedge?position_id=...` → tamanho do short BTC (= `user_amt0`), notional USD, breakeven fees-vs-funding.
4. Corrigir o Monte Carlo (payoff concentrado + remover filtro enviesado) — opcional, só se quiser projeção.
5. Aba/painel no frontend mostrando range vs preço atual, IL projetado e short sugerido.

## 4. Frontend

- **Nunca usa `GET /latest`** (SQLite, <100ms) — cada load dispara `/positions` **e** `/summary`, ambos fazendo `scan_all_positions()` completo (2 scans duplicados, 15–40s), sem skeleton de loading (página em branco). Maior ganho de UX do projeto por ~1h de trabalho.
- Equity curve com baseline forçada em $0 (`page.tsx:202-204`) — variação de ±2% vira linha reta.
- Period selector refaz as 4 chamadas quando só `history` depende de `period` (`page.tsx:49-76`).
- **~50% do app é legado** para o objetivo novo: `web3/` (ConnectButton/TransactionButton/WalletGuard), 5 hooks de mint/tx, `abis.ts`, `wagmi.ts`, landing page de produto, fluxo de mint no Configurator (~1.150 linhas de legado duro + legado mole). `WalletGuard` ainda bloqueia o `/dashboard` atrás de wallet-connect sem necessidade. Remover ou ignorar; dá para tirar wagmi/viem do bundle.
- Qualidade TS boa: strict, zero `any`.
- `pools.py` provavelmente quebrado silencioso: subgraph do The Graph sem API key + hosted-service desligado → `tvl=0` sem aviso. Irrelevante se o Oracle for aposentado.

## 5. Operação (Windows pessoal, 10min/dia)

- **Não precisa de uvicorn 24/7**: `run_snapshot_cycle()` (`scheduler.py:46-73`) é autocontido. Um script one-shot (~15 linhas) + **Windows Task Scheduler** horário + segunda task às 08:00 para o resumo diário fecha o pipeline. A janela ±2h do capital_drop_24h tolera o jitter do Task Scheduler.
- **SQLite dentro do OneDrive** (`Felipool/backend/portfolio_tracker.db` em pasta sincronizada) — risco real de lock/corrupção no Windows. `PORTFOLIO_TRACKER_DB` já é suportado (`storage.py:20-22`); apontar para `%LOCALAPPDATA%`.
- **Sem retention**: ~79k rows/ano (~40–160 MB) com `raw_json`. `DELETE ... < now-90d` no fim do ciclo resolve.
- Sem WAL/timeout no SQLite (2 linhas); dedup de alerta em ciclos concorrentes ausente.
- APYs hardcoded sem sinalização: sUSDe spot 12% fixo (`pendle_position.py:234`), USDY 5% fixo (`ondo_position.py:25`), fallbacks 12%/8%/7% (HLP/Gamma/Revert) — adicionar `apy_source: "live"|"fallback"` no `raw_data` e exibir na UI, senão o APR ponderado do summary mistura dado live com chute de maio.
- Duplicação a extrair quando conveniente: `_empty()` copiado 6x, bloco pnl/status 6x, fetch DeFiLlama 3x com fallbacks divergentes, payload inteiro de `yields.llama.fi/pools` baixado 2x por ciclo sem cache.

## 6. Placeholders na config

| Posição | Address | Risco |
|---|---|---|
| Pendle PT-sUSDe set/26 ($150) | `0x0` | Mitigado — detector resolve via API |
| Pendle PT-aUSDC set/26 ($100) | `0x0` | Mitigado — idem |
| Pendle YT-sUSDe dez/26 ($100) | `0x0` | Mitigado — idem |
| **Gamma cbBTC/USDC ($200)** | `0x0` | **NÃO mitigado — posição morta até preencher** |
| Morpho Gauntlet Prime ($100) | comentário "placeholder" | Verificar no explorer antes de confiar |
| Revert Lend ($100) | comentário "placeholder; ajustar" | Idem |

---

## Priorização — próximos 1–2 fins de semana

### Fim de semana 1 — "a ferramenta não mente e o alerta chega no celular" (~6–8h)

1. **Consertar Gamma** (~2h): selector `0xc4a7761e` em `base.py:96`; preencher hypervisor address real; ler `token0()`/`token1()` on-chain (selectors já existem em `base.py`) e passar ao price fetch; de quebra ler `baseLower/baseUpper` (prepara o item 6).
2. **Falha ≠ prejuízo** (~2h): status UNKNOWN excluído dos totais do summary e de todas as regras de alerta; fallback de preço → `None`/último preço salvo (nunca $1.00); `apy_source: live|fallback` no `raw_data`.
3. **Telegram push + Task Scheduler** (~1,5h): `utils/telegram_sender.py` (~30 linhas, `sendMessage` com `TELEGRAM_BOT_TOKEN`/`TELEGRAM_CHAT_ID` via env — copiar padrão do `Econofisica/backend/core/telegram_bot.py`); `scripts/run_snapshot_once.py` chamando `run_snapshot_cycle(wallet, send_alert_fn=...)`; Task Scheduler horário + daily 08:00.
4. **Higiene rápida** (~1,5h): equity SUM→último-da-hora (`storage.py:117`); `assert`→warning (`positions_config.py:137`); DB fora do OneDrive; fix do teste com data hardcoded; confirmar addresses Morpho/Revert no explorer; frontend usar `/latest` primeiro + skeleton.

**Critério de pronto**: abrir o dashboard em <2s com dados do último snapshot; derrubar o Wi-Fi no meio de um scan e NÃO ver -100%; receber um alerta de teste no Telegram.

### Fim de semana 2 — "alertas de rebalanceamento + IL/hedge" (~7–10h)

5. **Regras de alerta que faltam** (~3h): maturity Pendle (<14d warning, <3d critical — PTs vencem 25/set); out-of-range Gamma (tick atual vs baseLower/baseUpper, habilitado pelo item 1); dedup 24h por (position_id, kind); alerta "APY em fallback há >48h".
6. **IL concentrado + hedge** (~3–4h): `lp_value()` 3 regimes; IL vs hold; endpoint hedge com short BTC = `user_amt0` + funding breakeven; painel simples no card da Gamma (range vs preço, IL, short sugerido).
7. **Polish do frontend** (~1,5h): baseline real da equity curve; period selector só refaz `history`; `/` → redirect `/portfolio`; exibir composição cbBTC/USDC no card Gamma (dado já vem na API).
8. **Se sobrar tempo**: deletar legado wagmi (~1h, -1.150 linhas), retention 90d, merge da branch em `main`.

### Explicitamente NÃO fazer (alinhado ao plano)
- Não reformar o Oracle/Monte Carlo para produto — só o mínimo do item 6.
- Não adicionar wallet-connect, multi-usuário, deploy Vercel/Sentry (Phases 11 do ROADMAP antigo são de produto, não de ferramenta pessoal).
- Não perseguir 100% de cobertura — os 70 testes atuais + testes das novas regras de alerta bastam.

---

*Baseado em revisão linha-a-linha por 3 agentes (backend tracker, frontend/IL, alertas/operação) + verificação independente do selector keccak e execução da suíte de testes (69/70 pass).*
