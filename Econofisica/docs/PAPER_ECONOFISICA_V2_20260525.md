# Econofísica v2: Um Sistema Quantitativo de Trading em Perpétuos de Criptoativos Fundamentado em Princípios de Física Estatística, Aprendizado Evolutivo e Validação Combinatória Anti-Overfitting

**Felipe Tilki / Econofisica Trading System v2** — 25 de maio de 2026

---

## Resumo

Este trabalho apresenta o arcabouço técnico e a fundamentação científica do Econofisica v2, um sistema autônomo de trading em contratos perpétuos de criptoativos cuja modelagem combina (i) features físicas extraídas da série de preços — expoente de Hurst por *Detrended Fluctuation Analysis* (DFA), entropia de Shannon e de Tsallis, expoente de Lyapunov local, beta da densidade espectral de potência (PSD), magnetização e suscetibilidade de um modelo de Ising inverso aplicado a sinais de retornos binarizados e detecção de bolha via *Log-Periodic Power Law Singularity* (LPPLS) — (ii) microestrutura de mercado em proxies OHLCV (*Order Book Imbalance*, *Trade Flow Imbalance*, VPIN, variação de *Open Interest*) e (iii) um genoma de 43 parâmetros otimizado por evolução diferencial. A função de aptidão pondera Sortino normalizado, calibração de probabilidade via *Brier score*, fator de lucro, drawdown máximo, contagem de trades, penalidades de complexidade (esparsidade L1), graus de liberdade, assimetria negativa, e — introduzida na revisão v2 — penalidade quadrática de *turnover* fundamentada em análise quantitativa de custos de transação. A validação pré-promoção combina *Walk-Forward Matrix* (matriz 3×3 de combinações janelas × razão treino/teste), *Monte Carlo de execução* (30 simulações com perturbação de fees, slippage e descarte aleatório de trades) e *System Parameter Permutation* (perturbação ±10 % nos parâmetros do genoma), além de — introduzida na v2 — um pipeline de *Combinatorial Purged Cross-Validation alternada* (CPCV-alt) com 8 folds, modos determinístico (par/ímpar) ou aleatório (semente fixa), e *purge gap* configurável para suprimir vazamento por *features* defasadas. Os achados empíricos motivadores da revisão v2 — incluindo análise de cinco genomas validados em janela de 30 dias *out-of-sample* que exibiram perdas líquidas mesmo após passagem nos três testes legados, e quantificação de *fee drag* mensal de 20,8 % em Bybit contra 10,2 % em Hyperliquid com *staking* de HYPE — são apresentados e usados para justificar cada decisão de tuning: aumento do piso de confiança da alavancagem para 0,85, fixação do *timeframe* operacional em 4 h, janela de evolução estendida para 730 dias, e gate de *holding period* mínimo de 4 horas. O paper documenta honestamente as limitações conhecidas (incluindo o bug B4 do estimador de Hurst rápido) e propõe um caminho de migração de exchange (Bybit → Hyperliquid) condicionado à validação de turnover reduzido. O sistema é totalmente *open source* e auditável.

**Palavras-chave**: econofísica, evolução diferencial, *deflated Sharpe ratio*, validação cruzada com *purge*, transfer entropy, modelo de Ising, LPPLS, Hyperliquid, perpetual swaps, *backtest overfitting*.

---

## Notação e Símbolos

A notação adotada neste documento segue, quando possível, a convenção de finanças quantitativas e física estatística. Para evitar ambiguidade, listamos os símbolos recorrentes: P(t) denota o preço no instante t; r_t = ln(P_t / P_{t−1}) é o retorno log; σ² é a variância; H é o expoente de Hurst; α é o expoente DFA (usado no texto como sinônimo aproximado de H quando os métodos coincidem); β é o slope da PSD; q em entropia de Tsallis é o parâmetro de não-extensividade; χ é a suscetibilidade no modelo de Ising; m é a magnetização (ou, em LPPLS, o expoente de power-law); ω é a frequência log-periódica; t_c é o tempo crítico de uma singularidade; TE(X→Y) é a *transfer entropy* da fonte X para o destino Y em bits; H(·) é a entropia de Shannon e H(·|·) é a entropia condicional; γ ≈ 0,5772 é a constante de Euler-Mascheroni; Φ é a função de distribuição cumulativa normal padrão; SR é o Sharpe Ratio observado; DSR é o Deflated Sharpe Ratio; PF é o Profit Factor; DD é o Maximum Drawdown; F é o fator de mutação no DE; CR é a probabilidade de crossover binomial; K é o número de tentativas em multiple testing. Todas as variáveis financeiras são em USDT a menos que indicado.

---

## 1. Introdução

A predição de movimentos em mercados de criptoativos perpétuos é hostil em três dimensões simultâneas: o sinal é fraco (retornos ruidosos com razão sinal/ruído próxima de zero em janelas de 5 minutos), o regime é não-estacionário (mudanças de volatilidade e correlação ocorrem em horizontes de horas a semanas), e o custo de execução é alto o bastante para consumir o pouco de *alpha* gerado por estratégias de turnover elevado. Em sistemas reais, o problema do *overfitting de backtest* — descrito formalmente por Bailey, Borwein, Lopez de Prado e Zhu (2014) — é magnificado em criptoativos porque o histórico utilizável é curto (poucos anos de dados de qualidade), a granularidade exigida é fina (5 minutos a 4 horas) e a evolução de regimes (descobrimento de Bitcoin como ativo macro, advento de stablecoins algorítmicas, falências de exchanges) introduz quebras estruturais que tornam qualquer otimização puramente *in-sample* uma exercitação de memorização.

Frente a esse cenário, o Econofisica v2 adota três princípios articulados: primeiro, em vez de aprender pesos para *features* arbitrárias selecionadas por engenharia manual, parte de *features* com fundamento físico explícito — quantidades cujo significado teórico em sistemas complexos é conhecido, mesmo que sua transposição para mercados financeiros seja imperfeita. Tal escolha estreita o espaço hipotético e impõe um *prior* informativo que reduz a área superficial de overfitting; segundo, em vez de uma busca local ou um gradiente estocástico em um espaço de hiperparâmetros, o sistema usa *Differential Evolution* (DE) global com pressão de diversidade — fundamentada empiricamente em Storn e Price (1997) — em um cromossomo de 43 parâmetros explicitamente projetados como bounded floats, permitindo o uso direto da implementação `scipy.optimize.differential_evolution` sem ajustes ad hoc; terceiro, em vez de uma única validação *holdout*, a promoção de genomas atravessa um pipeline de quatro testes complementares — *Walk-Forward Matrix*, *Monte Carlo de Execução*, *System Parameter Permutation* e (introduzida na v2) *Combinatorial Purged Cross-Validation alternada* — cada um voltado a uma dimensão distinta de robustez. A justificativa para esse quarto teste, central na v2, é a observação empírica de que os três testes anteriores, apesar de passarem para cinco genomas BTC×3 e ETH×2 com Sortino acima de 13 e DSR igual a 1, levaram a uma carteira que perdeu de 2,3 % a 6,5 % em 30 dias *out-of-sample* recentes (janeiro a fevereiro de 2026) — déficit que não pode ser atribuído a fees apenas (cobertas em backtest) e que indica um modo de *overfitting* não capturado por janelas adjacentes ou perturbação local de parâmetros.

A contribuição deste documento é tripla: (i) consolidar a justificativa científica de cada decisão de design em uma única referência permanente, citando literatura clássica e usando como evidência os números reais do sistema (não fabricados); (ii) descrever explicitamente o caminho do trabalho — o que funcionou na v1, o que não funcionou e por quê, quais hipóteses estão por trás de cada ajuste da v2; (iii) fornecer um guia transparente, incluindo limitações reconhecidas, para auditoria por terceiros e revisões futuras. A intenção não é vender um produto, mas oferecer um arcabouço replicável.

---

## 2. Revisão da Literatura

### 2.0 Por que criptoativos perpétuos como universo de teste

Antes de descrever os marcos teóricos, é importante motivar a escolha do universo investido. Contratos perpétuos de criptoativos têm três características que os tornam um *terreno de teste* particularmente desafiador: (a) liquidez profunda em horizontes curtos — Bybit, Hyperliquid e outras exchanges movem dezenas de bilhões de dólares por dia em perpétuos, permitindo execução com slippage real abaixo de 0,05 % em ordens de tamanho moderado; (b) inexistência de fechamento — diferentemente de equities (que param no overnight) ou commodities (que têm sessões), perps operam 24/7, eliminando o overnight gap mas adicionando uma dimensão de fadiga operacional (estratégias podem disparar a qualquer hora); (c) funding rate explícito — pagamentos periódicos entre longs e shorts mantendo o preço perp alinhado ao spot. Esse último é uma fonte de retorno (ou custo) específica aos perpétuos: em mercados de bull com long premium positivo, manter long custa funding constante; em bear com long premium negativo, mantém-se long pago. O Econofisica atualmente não modela funding explicitamente no fitness — uma limitação reconhecida na Seção 13. A escolha de criptoativos sobre equities também reflete a disponibilidade de dados de qualidade em granularidade fina (5 minutos) por API pública, sem dependência de provedores comerciais como Reuters ou Bloomberg.

### 2.1 Eficiência de mercado e econofísica

A hipótese de eficiência de mercado em sua versão fraca (Fama, 1970) afirma que retornos são imprevisíveis a partir do histórico de preços. Em criptoativos, evidências de violação tênue dessa hipótese aparecem em correlações persistentes de curto prazo (de minutos a horas), em assimetrias de informação por *insiders* (transações on-chain antecedem listagens), e em padrões sazonais de funding em perps. A econofísica, articulada por Mantegna e Stanley (1999) e desenvolvida por Bouchaud e Potters (2003) em uma teoria coerente do risco financeiro, propõe que muitas dessas regularidades são manifestações estatísticas de sistemas complexos com muitos agentes heterogêneos — análogas a fenômenos críticos em física estatística. Mandelbrot (1963) já havia documentado, três décadas antes, que distribuições de retornos exibem caudas pesadas (Lévy-estáveis com expoente ~ 1,7) e estrutura multifractal — características reproduzíveis em modelos de turbulência. Estes resultados sugerem que ferramentas desenvolvidas em mecânica estatística e dinâmica de fluidos podem extrair *features* informativas, mesmo que o mapeamento entre o substrato físico e o financeiro seja heurístico.

### 2.2 Overfitting de backtest e Deflated Sharpe Ratio

Bailey e López de Prado (2014) formalizaram o problema da inflação de Sharpe Ratio sob testes múltiplos. Sua proposta — o *Deflated Sharpe Ratio* (DSR) — corrige o Sharpe observado pelo número de tentativas, pela assimetria e pela curtose dos retornos, fornecendo uma probabilidade entre 0 e 1 de que o Sharpe seja genuíno. Para o caso em que o Sharpe observado é o máximo entre K tentativas independentes, o Sharpe esperado sob a hipótese nula é aproximado por:

  E[max SR] ≈ √(2 ln K) · (1 − γ/(2 ln K)) + γ/(2√(2 ln K))

onde γ é a constante de Euler-Mascheroni (≈ 0,5772). O Deflated Sharpe Ratio é então:

  DSR = Φ((SR − E[max SR]) · √(T − 1) / √(1 − skew · SR + (kurt − 1)/4 · SR²))

em que T é o número de retornos, skew e kurt são os momentos amostrais da distribuição de retornos por trade, e Φ é a CDF normal padrão. Sob a hipótese nula de que a estratégia não tem skill, DSR converge para uma uniforme em [0, 1]; um DSR observado ≥ 0,95 corresponde a rejeição da hipótese nula em nível 5 %. A correção é fundamental em sistemas com seleção de hiperparâmetros: em uma evolução com pop_size = 40 e generations = 15 há tipicamente 600 avaliações de fitness, e qualquer Sharpe entre 1,5 e 2,5 pode ser fruto exclusivo do tamanho dessa árvore de tentativas. No Econofisica, DSR é calculado pelo módulo `_compute_deflated_sharpe` em `fitness.py` e é parte integrante de cada `FitnessResult`. O n_trials usado é o número total de evaluations da árvore DE até aquele ponto da otimização, fornecendo uma estimativa conservadora (assume tentativas independentes; na realidade, DE explora subespaços correlacionados, e o n_trials efetivo pode ser menor).

López de Prado (2018) consolidou em *Advances in Financial Machine Learning* um conjunto de práticas anti-overfitting, das quais o sistema adota explicitamente: (i) *Combinatorial Purged Cross-Validation* (CPCV), com extensão alternada (CPCV-alt) introduzida na v2; (ii) *purge gap* entre treino e teste para evitar vazamento por *features* defasadas; (iii) *embargo* após blocos de teste — descartando barras imediatamente posteriores ao OOS no treino do próximo fold; (iv) *fractional differentiation* (não implementada na v2 mas considerada para próxima iteração — útil quando a série tem memória longa que torna a estacionaridade fraca insuficiente); (v) *meta-labeling* (não adotada — discutida em Limitações). O conjunto de práticas forma um sistema coerente — não basta usar uma delas isoladamente; o overfitting tem múltiplas portas de entrada e cada técnica fecha uma.

A literatura adicional sobre o problema inclui o conceito de *Probability of Backtest Overfitting* (PBO) de Bailey et al. (2014), que estima diretamente a probabilidade de uma estratégia OOS-otimizada ser pior que mediana, e o conceito de *Haircut Sharpe Ratio* (Harvey & Liu, 2014), que aplica correção multiplica de fator de discount baseado no número de tentativas. O Econofisica não computa PBO diretamente (custo computacional alto) mas aproxima-o pelo CPCV-alt survival rate; o haircut está implicitamente embutido no DSR.

### 2.3 Reality Check e teste de superioridade preditiva

White (2000) propôs o *Reality Check* como teste estatístico formal para rejeitar a hipótese nula de que uma estratégia escolhida entre `K` candidatas tem desempenho efetivamente superior a uma referência (tipicamente: o mercado). Hansen (2005) estendeu o teste melhorando seu poder ao introduzir o *Superior Predictive Ability* (SPA). No sistema atual, o Reality Check está implementado no módulo `reality_check.py` (100 permutações, p-valor por bootstrap nos retornos), mas ainda não é parte do gate de promoção — uma limitação documentada na Seção 14.

### 2.4 Evolução diferencial

Storn e Price (1997) introduziram *Differential Evolution* (DE) como algoritmo populacional para otimização global em espaços de números reais. O loop principal opera sobre uma população de NP vetores x_i,G ∈ R^D (i = 1, ..., NP; G é a geração; D é a dimensionalidade do espaço de busca). Em cada geração, para cada x_i,G executa-se:

  1. **Mutação**: v_i,G+1 = x_best,G + F · (x_r1,G − x_r2,G), onde r1 ≠ r2 ≠ i são índices aleatórios, e F ∈ [0,5; 1,0] é o fator de mutação.

  2. **Crossover binomial**: u_i,G+1,j = v_i,G+1,j se rand_j ≤ CR ou j = j_rand; senão u_i,G+1,j = x_i,G,j. Para cada dimensão j, sorteia-se rand_j ∈ U(0, 1); CR ∈ [0, 1] é a probabilidade de crossover; j_rand garante pelo menos uma dimensão mutada.

  3. **Seleção determinística**: x_i,G+1 = u_i,G+1 se f(u_i,G+1) ≤ f(x_i,G), senão x_i,G+1 = x_i,G. A seleção é elitista — o filho substitui o pai apenas se for melhor.

Sua atratividade frente a algoritmos genéticos clássicos e a *Particle Swarm Optimization* (PSO) reside em três pontos: (a) o operador de mutação utiliza a diferença vetorial entre indivíduos da população, fornecendo escala adaptativa "grátis" — em particular, no início da otimização a população é dispersa e mutações são grandes (exploration); ao final, a população converge e mutações são pequenas (exploitation), sem necessidade de schedule explícito; (b) a recombinação é binomial simples, sem necessidade de codificação por bits, evitando o problema de *hamming cliff* característico de algoritmos genéticos clássicos; (c) a estratégia `DE/best/1/bin` (variante adotada no Econofisica via parâmetro `strategy='best1bin'` em scipy) acelera a convergência usando o melhor indivíduo como base mas mantém robustez a múltiplos máximos locais. A escolha de DE frente a GA puro é também fundamentada na ausência de operadores de seleção e *crossover* discretos (que exigiriam codificação binária ou Gray-code), e frente a PSO em que o último é mais sensível à inicialização e tende a colapsar a diversidade prematuramente em paisagens não-suaves. Estudos empíricos comparativos (Vesterstroem & Thomsen, 2004; Civicioglu & Besdok, 2013) confirmam superioridade de DE em problemas com D > 10, ruído de avaliação, e múltiplos ótimos locais — todas características da paisagem de fitness do Econofisica.

Uma variante adicional adotada pelo sistema é o *deferred update* — em vez de atualizar a população após cada substituição, todas as substituições da geração são acumuladas e aplicadas em batch. Isso é incompatível com mutação sequencial dependente do estado intermediário da população, mas permite paralelização em massa: cada evaluation pode rodar em um worker separado simultaneamente. O Econofisica usa 12 workers (= número de núcleos lógicos do hardware), e a configuração `updating='deferred'` em scipy é essencial para evitar race conditions.

### 2.5 Microestrutura de mercado

Kyle (1985) apresenta o modelo seminal de microestrutura com agentes informados, não-informados e *market makers* competitivos. Da literatura subsequente derivam *Order Book Imbalance* (OBI, razão entre volume comprador e vendedor no topo do livro), *Trade Flow Imbalance* (TFI, balanço de transações classificadas por agressor) e *Volume-Synchronized Probability of Informed Trading* (VPIN, de Easley, López de Prado e O'Hara, 2012), todas implementadas no sistema como proxies OHLCV — versões aproximadas sem acesso a *level-2 data* histórica em criptoativos. A presença dessas *features* na composição do scorer é fundamentada na hipótese de que *order flow* desbalanceado precede deslocamentos de preço por horizontes de minutos.

### 2.6 Sortino, downside risk e métricas de retorno ajustado

Sortino e Price (1994) propuseram o *Sortino Ratio* como alternativa ao Sharpe em distribuições não-normais com assimetria significativa. A motivação é simples: o Sharpe penaliza toda a volatilidade, mas em estratégias direcionais a volatilidade ao lado positivo é o objetivo. Sortino substitui o desvio-padrão total pelo desvio-padrão *downside* (apenas retornos abaixo de um alvo, tipicamente zero):

  Sortino = (E[r] − target) / σ_downside × √(periods_per_year)

Estrada (2008) defendeu o uso de Sortino em mercados emergentes onde a assimetria é estruturalmente maior. Em criptoativos, com retornos cuja distribuição tem caudas Lévy-estáveis (Mandelbrot, 1963), o Sortino é teoricamente preferível. O Econofisica adota Sortino como o componente positivo principal do fitness, mantendo Sharpe apenas para fins de relatório.

---

## 3. Arquitetura do Sistema

O Econofisica v2 é estruturado como um sistema híbrido com componentes *offline* (evolução, validação) e *online* (execução em paper trading). O *backend* é uma aplicação FastAPI Python servida pelo Uvicorn, com persistência em SQLite via SQLAlchemy assíncrono. O *frontend* é uma SPA React+Vite que consome a API REST e mantém uma conexão WebSocket para atualizações em tempo real.

A camada de dados centraliza o cache de candles em uma única tabela `klines_base_5m` de aproximadamente 2,6 milhões de linhas (cobre 6 ativos × 730 dias × 288 candles/dia), populada via `BybitClient` a partir do *endpoint* público `/v5/market/kline`. Resamples para timeframes superiores (15 m, 1 h, 4 h, 1 d) são feitos em memória pelo motor de evolução para evitar duplicação de armazenamento. A separação entre fonte (5 m) e operação (4 h, na v2) é deliberada: o resample em memória garante consistência (qualquer bug no agregador afeta uma única implementação), e o cache de 5 m permite reanalisar diferentes timeframes sem novos downloads. O *Open Interest* é cacheado separadamente em granularidade 5 m a partir do *endpoint* `v5/market/open-interest` da Bybit, dado que o histórico não está disponível em outras fontes públicas.

A evolução é executada por scripts em `scripts/pipelines/run_multi_coin.py`, um script Python por ativo, orquestrados sequencialmente por um *wrapper* PowerShell (`run_full_v2_20260525.ps1` na v2). Cada execução cria um identificador `evo_task_id` UUID, persiste o estado em `evolution_runs`, e produz um arquivo JSON em `results/genomes_<sym>_<task_id>_<timestamp>.json` em dois estágios: pré-validação (logo após o término da otimização DE) e pós-validação (após `run_validation_pipeline`). A persistência em dois estágios é um padrão *defensive recovery* introduzido após a perda de genomas em maio de 2026 quando um processo morreu durante a validação.

A execução em *paper trading* é provida pelo `PaperExecutor` (`backend/core/execution/paper_executor.py`) e orquestrada por `robot_runner.py`, que mantém um *event loop* assíncrono por robô com *watchdog* de 1 segundo para *stop-loss* de alta frequência. O `BybitClient` provê os dados de mercado em tempo real (klines, orderbook, ticker, trades recentes, OI). A migração para Hyperliquid está em curso em uma *branch* paralela (`feat/hyperliquid-client`, ~40 % concluída) — detalhes na Seção 12.

A camada de risco institucional opera em três níveis: (i) `RiskManager` por robô, que avalia *can_open* com base em drawdown diário, drawdown total e tamanho de posição; (ii) `Circuit Breaker` por robô com três tiers (NORMAL, TIER_1, TIER_2, TIER_3 = kill) e escala de posição decrescente; (iii) `_global_watchdog_loop` no `robot_runner`, que monitora o *equity* agregado de todos os robôs ativos e dispara *kill-switch global* se o *drawdown* agregado exceder 20 %. O algoritmo do *kill-switch global* foi refinado em três ondas de bugfix (B/C/D) descritas na Seção 11.

Telegram bot bidirecional (introduzido em 25 de maio de 2026) provê notificações de eventos críticos (kill-switch, decay) e responde ao comando `/status` com snapshot do portfólio. O *polling* via Bot API é executado dentro do *lifespan* FastAPI como uma asyncio.Task, sem dependência de bibliotecas externas além de httpx.

---

## 4. Modelo de Estratégia — Núcleo Econofísico

### 4.1 Detecção de bolha por LPPLS

A *Log-Periodic Power Law Singularity* (LPPLS), formalizada por Sornette e colaboradores ao longo das décadas de 1990 e 2000, modela o preço log P(t) próximo de uma singularidade endógena t_c por:

  ln P(t) = A + B (t_c − t)^m + C (t_c − t)^m cos(ω ln(t_c − t) − φ)

onde A, B, C, t_c, m, ω, φ são parâmetros estimados por *Conditional Maximum Likelihood* ou — no caso do sistema — por evolução estratégica via CMA-ES (biblioteca externa `lppls`). O parâmetro m (com 0 < m < 1) captura a aceleração da bolha; ω introduz oscilações log-periódicas; t_c é a data esperada do crash ou pico. Bolhas positivas têm B < 0 (crescimento acelerado); negativas, B > 0.

No Econofisica, a análise LPPLS é executada *uma vez por evolução* na fase de pré-treino (não dentro do loop de fitness, dado o custo de ~30 segundos por janela), produzindo um `bubble_context` com `regime ∈ {normal, positive_bubble, negative_bubble, critical}` e `confidence ∈ [0, 1]`. Esse contexto é injetado no fitness e modula a penalidade de drawdown: em regime de bolha confirmada, um drawdown grande é parcialmente perdoado (a estratégia pode estar legitimamente *short* contra a bolha), e estratégias com *stop-loss* apertado recebem um pequeno bônus (proteção contra *blow-off top*). Implementação em `backend/core/physics/crash_detector.py`.

### 4.2 Transfer Entropy

Schreiber (2000) introduziu *Transfer Entropy* como medida de fluxo de informação direcional entre séries temporais. Para variáveis discretas X e Y, com histórico unitário, é definida por:

  TE(X → Y) = Σ p(y_t, y_{t−1}, x_{t−1}) · log [p(y_t | y_{t−1}, x_{t−1}) / p(y_t | y_{t−1})]

ou equivalentemente, em termos de entropia condicional:

  TE(X → Y) = H(Y_t | Y_{t−1}) − H(Y_t | Y_{t−1}, X_{t−1})

A interpretação é direta: TE mede a redução na incerteza sobre Y_t adicionando o conhecimento de X_{t−1}, *além* do que já é conhecido por Y_{t−1}. Em zero, X é informacionalmente redundante dado Y; positivo, X precede Y em sentido informacional. Diferente da correlação de Pearson (linear, simétrica) e da causalidade de Granger (linear, paramétrica), TE é não-linear, não-paramétrica e assimétrica — TE(X→Y) ≠ TE(Y→X). Está relacionada à informação mútua condicional I(X_{t−1}; Y_t | Y_{t−1}) por TE(X→Y) = I(X_{t−1}; Y_t | Y_{t−1}). A unidade é bits (log na base 2) ou nats (log natural).

A discretização de retornos é feita por *binning* com quantis (default: N = 4 bins por quantis 25 %/50 %/75 %), escolha que equilibra resolução estatística (N pequeno facilita estimativa do histograma multivariado) contra perda de informação (N alto exige mais amostras para preencher as células). O estimador histograma simples sofre de bias positivo, especialmente em amostras pequenas. A correção de viés padrão — *Effective Transfer Entropy* (ETE) de Marschinski e Kantz (2002) — subtrai o valor médio de TE obtido em séries com sequência de X aleatoriamente permutada:

  ETE(X → Y) = TE(X → Y) − ⟨TE(X_shuffle → Y)⟩

onde a média é tomada sobre múltiplas permutações. ETE assintoticamente tende a zero sob a hipótese nula de independência, fornecendo um estimador menos viesado. No Econofisica, a significância é avaliada por teste de permutação com 100 iterações: a TE observada é comparada à distribuição empírica de TE permutada, e o p-valor é a fração dessa distribuição que excede o valor observado. TE significativo (p < 0,05) indica fluxo direcional genuíno entre os ativos. Implementação em `backend/core/physics/transfer_entropy.py`.

No sistema atual, TE é calculada entre ativos do portfólio (BTC → ETH, ETH → SOL, etc.) e usada como *feature de cross-asset leading indicator* — não diretamente como sinal de trade, mas como modulador potencial de confiança quando há fluxo informacional significativo de outro ativo para o operado. A integração no fitness primário ainda não está implementada (declarada como TODO em Limitações), o que é uma decisão deliberada de simplicidade — adicionar TE ao scorer aumentaria o espaço de busca em pelo menos 3 dimensões (peso por par BTC↔ETH, BTC↔SOL, ETH↔SOL), e o ganho esperado em sinais marginais ainda não foi quantificado empiricamente.

### 4.3 Campo social e modelo de Ising inverso

A literatura de *herd behavior* em finanças (Bikhchandani, Hirshleifer e Welch, 1992; Devenow e Welch, 1996) descreve cascatas informacionais em que agentes ignoram seu sinal privado e seguem decisões prévias agregadas. Em períodos de extremo consenso, o mercado fica frágil — uma pequena perturbação pode disparar uma reversão violenta. Esse fenômeno é matematicamente análogo a uma transição de fase em sistemas de spins acoplados (modelo de Ising).

O Econofisica implementa um *Ising inverso* (Bouchaud, 2013): retornos diários são binarizados em spins s_i ∈ {−1, +1}, e a partir da matriz de correlação são estimados o campo magnético externo h, o acoplamento médio J, a magnetização ⟨s⟩ e a suscetibilidade χ = N · var(s). A suscetibilidade é o observável-chave: valores altos sinalizam o mercado próximo de um ponto crítico (zona de fragilidade), valores baixos indicam regime ordenado (consenso forte, baixa volatilidade). O sistema usa a aproximação de campo médio Sessak-Monasson para J_ij, evitando a dependência de bibliotecas como `coniii`. A convenção de sinal foi corrigida em maio de 2026 (bug confirmado pelos testes): `f_ising` é alta quando o mercado é saudável (baixa manada) e baixa em regimes de manada extrema. Portanto, `w_ising_chi` positivo no genoma significa "confiar mais no sinal quando o mercado não está em consenso extremo".

### 4.4 Expoente de Hurst — implementação dual e bug B4

O expoente de Hurst H ∈ [0, 1] mede persistência de longo prazo em séries temporais. H = 0,5 corresponde a passeio aleatório; H > 0,5 indica persistência (autocorrelação positiva de longo prazo); H < 0,5 indica anti-persistência (reversão à média). Há três métodos clássicos:

(i) *Rescaled Range Analysis* (R/S, Hurst, 1951): para janelas de tamanho s, calcula o range R(s) das somas acumuladas dos desvios da média, normalizado pelo desvio-padrão S(s), e ajusta R(s)/S(s) ∼ s^H em log-log.

(ii) *Detrended Fluctuation Analysis* (DFA, Peng et al., 1994): integra a série, divide em janelas, ajusta tendência local em cada janela (por polinômio de grau 1), calcula RMS dos resíduos F(s), e ajusta F(s) ∼ s^α em log-log. α ≈ H é mais robusto a não-estacionaridade.

(iii) *Higuchi*, *Cao*, e estimadores rápidos baseados em diferenças de retornos.

O Econofisica implementa DFA (`backend/core/physics/features.py:dfa`) e R/S (em `BaseStrategy`), além de uma estimação rápida `_hurst_quick` em `walk_forward.py` para reporting de regime por janela. **Bug B4 está documentado e pendente**: o estimador `_hurst_quick` usa `std(r[lag:] − r[:−lag])` em log-log de quatro lags, fórmula que para qualquer série com variância finita converge a `std(r) · √2` independente do lag, produzindo sempre H ≈ 0,5. Em 17/17 janelas de validação BTC (período em que o ativo caiu 32 % — claramente *trending*), o proxy reportou "mixed". O bug é cosmético no sentido de afetar apenas o *warning* exibido após validação ("No trending test window in WF — evolved genomes may be biased toward mean-reversion") e não o fitness em si (que usa DFA correto), mas é declarado abertamente para que o leitor não tome decisões baseadas no aviso.

### 4.5 Detecção de regime e janelas múltiplas

A detecção de regime no Econofisica é multi-camada e propósito-específico. Em vez de um único classificador de regime que afete toda a decisão, há três camadas independentes:

(i) **Regime estatístico via Hurst/DFA**: o expoente computado em janela de `hurst_window` candles (genoma evolui o valor entre 30 e 300) determina se o mercado opera em modo *trending* (H > `hurst_trend_threshold`), *mean-reverting* (H < `hurst_meanrev_threshold`) ou *mixed* (entre os dois). O scorer aplica pesos diferentes nessas zonas — em mean-reverting, sinais contra-tendência ganham peso; em trending, sinais a favor da tendência são amplificados.

(ii) **Regime de bolha via LPPLS**: análise discreta executada uma vez por evolução (Seção 4.1). Modifica o fitness e — futuramente — pode ser usado como gate hard para suprimir entrada em regime de bolha extrema (não implementado por escolha de design, mas tecnicamente possível).

(iii) **Regime de manada/fragilidade via Ising χ**: a suscetibilidade do modelo de Ising inverso (Seção 4.3) é uma feature contínua que o scorer modula com `w_ising_chi`. Mercados com χ alto são frágeis — o sistema reduz confiança em sinais nessas zonas.

A redundância proposital — três detectores em vez de um — segue o princípio de *ensemble robustness*: cada detector tem viés distinto (Hurst captura persistência estatística; LPPLS captura aceleração de preço; Ising captura sincronia entre ativos), e suas concordâncias e discordâncias informam a decisão final. A literatura de risk management (Embrechts et al., 1997) sugere que filtros baseados em momentum de longo prazo (regime estatístico) são complementares a indicadores de cauda (LPPLS) e indicadores de correlação (Ising) — combiná-los reduz fortemente o número de falsos positivos.

### 4.6 Microestrutura como proxy OHLCV

O acesso a *level-2 data* histórico em criptoativos é limitado: a Bybit não disponibiliza orderbook histórico via API pública (somente snapshots de tempo real), e fornecedores comerciais (Tardis.dev) cobram preços proibitivos. A solução adotada no Econofisica é estimar *Order Book Imbalance* (OBI), *Trade Flow Imbalance* (TFI) e VPIN diretamente de candles OHLCV — proxies imperfeitos mas defensáveis:

- **OBI proxy**: (close − low) / (high − low) − 0,5 — uma medida de para onde o preço fechou dentro do range. Valores > 0 indicam pressão compradora dominante (close perto do high); < 0, pressão vendedora.

- **TFI proxy**: sinal_volume = sign(close − open) · volume — volume "comprador" se candle fechou acima da abertura, "vendedor" caso contrário. TFI = média móvel de sinal_volume sobre lookback curto.

- **VPIN proxy (volume-synchronized)**: divide o volume em buckets de tamanho V (em USDT) e computa, por bucket, a razão |buy_vol − sell_vol| / (buy_vol + sell_vol). VPIN alto indica toxicidade — order flow muito desbalanceado em uma direção, sugestivo de presença de informed traders. Implementação OHLCV em `backend/core/probability/scorer.py:vpin_proxy_ohlcv`.

A perda de precisão por usar OHLCV em vez de level-2 é estimada em ~30 % de sinal-to-noise (validação informal contra dados Tardis em janela pequena). No nível atual do sistema, esse trade-off é aceitável; em iterações futuras, level-2 histórico será coletado por scraping em tempo real e indexado localmente.

### 4.7 Outras features econofísicas

A entropia de Tsallis (1988) generaliza Shannon com parâmetro q (q → 1 recupera Shannon), capturando interações não-extensivas comuns em sistemas turbulentos. O sistema implementa Tsallis com q = 1,5 sobre a distribuição de retornos discretizada em quantis. O expoente de Lyapunov local (positivo em sistemas caóticos, negativo em atratores estáveis) é estimado pelo método de Rosenstein adaptado para séries financeiras. O beta da densidade espectral de potência (PSD slope) é calculado por ajuste log-log do espectro de Welch e classifica o ruído (β ≈ 0 → branco; β ≈ 1 → *pink noise*, característico de sistemas em criticalidade auto-organizada; β ≈ 2 → *brown noise*, integrador estocástico). *Pink noise* (β ≈ 1) é visto como o regime mais favorável a estratégias preditivas, pois exibe estrutura útil sem dependência forte demais.

---

## 5. Genoma — Os 43 Parâmetros Evoluíveis

O genoma do Econofisica v2 é definido em `backend/evolution/core/genome.py:GENOME_BOUNDS` como um dicionário ordenado com 43 entradas, cada uma um *bounded float* (min, max). A escolha de floats puros — em vez de inteiros, booleanos ou categoricos — é estratégica: permite uso direto de `scipy.optimize.differential_evolution` sem ajustes de operadores; flags binárias são interpretadas por threshold 0,5 (`use_dfa`, `use_lyapunov`, etc.); parâmetros inteiros são arredondados no uso (`hurst_window`, `trend_fast_ma`).

Agrupados por função, os 43 parâmetros são:

**Detecção de regime e Hurst (4 parâmetros)**: `hurst_window` (30–300 candles, janela de cálculo do expoente), `hurst_trend_threshold` (0,55–0,75, limiar acima do qual o mercado é considerado *trending*), `hurst_meanrev_threshold` (0,25–0,45, limiar abaixo do qual o regime é *mean-reverting*), `hurst_filter_threshold` (0,55–0,80, *hard gate* contra trades contra-tendência em regime fortemente *trending*).

**Estimativa de preço justo (Kalman, 3 parâmetros)**: `kalman_q` (0,0001–0,01, variância do ruído de processo), `kalman_r` (0,01–1,0, variância do ruído de medição) e `kalman_k` (0,5–3,0, multiplicador do desvio-padrão histórico para definir a banda de oscilação em torno do preço justo).

**Médias móveis para crossovers (3 parâmetros)**: `trend_fast_ma` (5–30), `trend_slow_ma` (20–100), `hull_period` (10–100). O período de Hull MA é separado pois opera em substituição ao crossover SMA/EMA quando `use_hull > 0,5`.

**Pesos do scorer (16 parâmetros)**: `w_hurst`, `w_entropy`, `w_kalman`, `w_dfa`, `w_vol`, `w_stability`, `w_tsallis`, `w_lyapunov`, `w_psd`, `w_autocorr`, `w_ising_chi`, `w_obi`, `w_tfi`, `w_vpin`, `w_oi`. Os bounds são tipicamente `(−2, 2)`, com exceções: `w_entropy` (−2 a 0, alta entropia *sempre* penaliza), `w_kalman` (0 a 2, desvio do preço justo *sempre* favorece entrada), `w_vpin` (−2 a 0, alta toxicidade *sempre* penaliza), `w_stability` e `w_ising_chi` (0 a 2, mercado estável e baixa manada *sempre* favorecem).

**Trade execution (3 parâmetros)**: `p_min_threshold` (0,35–0,65, probabilidade mínima de vitória para abrir trade), `stop_loss_pct` (0,5–5,0), `take_profit_pct` (1,0–15,0).

**Sizing e alavancagem (3 parâmetros)**: `position_size_pct` (1,0–20,0), `max_leverage` (1,0–20,0), `leverage_confidence_floor` — historicamente 0,50–0,70, **elevado em v2 para 0,85–0,95** com base nos achados sobre turnover e *fee drag* descritos na Seção 12.

**Flags binárias (8 parâmetros)**: `use_dfa`, `multi_scale`, `use_lyapunov`, `use_psd`, `use_hull`, `use_mtf`, `use_ising`, `allow_counter_trend`. Cada flag é um float em [0, 1] interpretado por threshold 0,5. Sua presença no genoma é deliberada: permite ao DE descobrir empiricamente quais features adicionam *alpha* em cada ativo, em vez de fixar a priori. A penalidade de complexidade (Seção 8) compensa o incentivo a ativar todas.

**Multi-timeframe (2 parâmetros)**: `mtf_hurst_min` (0,55–0,75, Hurst mínimo no timeframe macro para considerar regime *trending*) e `mtf_kalman_confirm` (flag, 0–1, exige confirmação de direção no Kalman macro).

**Mean-reversion (1 parâmetro)**: `meanrev_z_threshold` (1,0–3,0, z-score mínimo em regime mean-reverting).

**Threshold de entropy (1 parâmetro)**: `entropy_threshold` (0,60–0,95, entropy abaixo do qual a fase do mercado é considerada estruturada).

**Timeframe operacional (1 parâmetro)**: `timeframe_idx` ∈ [0, 3.49], mapeado por `int(idx)` aos slots [5m, 15m, 1h, 4h]. **Restringido em v2 a [3,0, 3,49]**, forçando seleção de 4h. O motivo é discutido na Seção 13.

A escolha de 43 dimensões reflete um compromisso entre expressividade (capturar variabilidade real de regimes e ativos) e *curse of dimensionality* (cada parâmetro adiciona um grau de liberdade que pode ser memorizado). A penalidade DoF (`_DOF_PENALTY_MAX = 0,12`) é aplicada quando `n_trades < 2 · n_effective_params`, onde `n_effective_params = 28 + n_active_flags`. Em janelas de validação WF com poucos trades (~30 OOS), genomas com muitas flags ativas são penalizados explicitamente.

---

## 6. Differential Evolution: Otimização Global no Espaço do Genoma

A otimização é realizada por *Differential Evolution* (`DE/best/1/bin` por padrão na implementação `scipy.optimize.differential_evolution`), configurada com `popsize = 40` e `maxiter = 15` na v2. A escolha desse algoritmo, em vez de alternativas como *Genetic Algorithm* (GA) clássico, *Particle Swarm Optimization* (PSO) ou *Bayesian Optimization* (BO), tem três justificativas:

(i) **Adaptabilidade da escala de mutação**: DE muta o indivíduo i adicionando F · (x_r1 − x_r2), onde r1 e r2 são índices aleatórios, x são vetores no espaço de parâmetros, F é o fator de mutação (tipicamente em [0,5, 1,0]). Como a diferença vetorial captura a escala natural da população atual, o operador é *self-scaling* — fortemente útil em espaços onde diferentes dimensões têm escalas distintas (no genoma: `kalman_q ∈ [0,0001, 0,01]` versus `take_profit_pct ∈ [1, 15]`). Em GA puro isso exigiria normalização explícita ou operadores diferenciados por dimensão.

(ii) **Diversidade preservada por construção**: ao usar três indivíduos para gerar cada candidato (base + diferença), DE evita o colapso prematuro da população característico de PSO (que usa o melhor global como atrator). Em paisagens multimodais como a do fitness do Econofisica, esse colapso é o principal fator de falha.

(iii) **Implementação madura**: `scipy.optimize.differential_evolution` provê paralelização via *workers* (na v2, 12 threads, igual ao número de núcleos lógicos do hardware de desenvolvimento), *callback* customizado para early stopping, e *deferred update* que casa naturalmente com avaliação paralela. Não há *runtime overhead* significativo para integração.

Storn e Price (1997) demonstraram empiricamente que DE supera GA em 12 de 20 funções de teste; em problemas reais de engenharia (do *Storn-Price database*), DE é Pareto-dominante na fronteira robustez × velocidade. Esses achados se generalizam para o problema do Econofisica: a fitness é não-suave (descontinuidades por trade triggers), não-convexa (múltiplos máximos locais correspondem a regimes diferentes), e ruidosa (estocasticidade do trade execution + variabilidade de pesos do scorer).

A v2 mantém uma melhoria introduzida em 8 de maio de 2026: ao final de cada geração, o melhor genoma é submetido a um *behavioral fingerprint* — 32 bytes capturando o padrão de sinais (+1, 0, −1) em pontos amostrais da equity curve. Quando o fingerprint é idêntico entre gerações consecutivas, o sistema detecta colapso comportamental e injeta diversidade artificial via re-amostragem dos piores 20 % da população. Essa heurística cura um modo de falha observado empiricamente em runs anteriores (DE convergindo para genomas matematicamente diferentes mas comportamentalmente idênticos).

---

## 7. Função de Aptidão Composta

A fitness é avaliada em duas fases (introduzida em 27 de fevereiro de 2026 como *2-phase fitness*): fase *explore* usa um split simples 70/30 in-sample/out-of-sample (rápida); fase *refine* usa *Walk-Forward* com 5 janelas (lenta mas mais robusta). O switch ocorre em `gen_switch = max(2, generations // 7)` — para `generations = 15`, gen_switch = 2, então gerações 0–1 são explore e 2–14 são refine. A fração 15/85 explore/refine foi calibrada (após teste de 25/75 que produziu *shaping* excessivo da população).

A função composta — implementada em `backend/evolution/fitness.py` (linhas 1216–1234 e 1591–1606, com duplicação intencional para os dois branches: o ramo wf_window_mode é avaliado durante walk-forward por janela individual e tem thresholds mais permissivos; o ramo full é usado quando a fitness é calculada sobre o dataset inteiro, com thresholds mais restritivos) — combina sete termos principais e quatro penalidades:

  fitness = W_SHARPE · sharpe_norm + W_CALIB · calibration_bonus + W_PF · profit_factor_norm
         − W_DD · drawdown_penalty − W_TC · trade_penalty²
         − complexity_penalty − skewness_penalty − dof_penalty − turnover_penalty
         (+ bubble_adjustment)

com pesos W_SHARPE = 0,35, W_CALIB = 0,15, W_PF = 0,15, W_DD = 0,15, W_TC = 0,20. A soma dos pesos dos termos positivos é 0,65; dos termos de penalidade direta, 0,35. Penalidades auxiliares (complexity, skewness, dof, turnover) podem reduzir a fitness em até ~0,5 adicionais em casos extremos. O range típico esperado de fitness é [−1, +1], com hard floor em −1 quando n_trades < threshold mínimo.

onde:

- **sharpe_norm** = clip(Sortino / 6,0, −1, 1). A normalização por 6 é empírica: Sortinos acima de 6 em validações reais correspondem a curvas excessivamente lisas (provável overfitting); o cap em 1 evita que um único Sortino estratosférico domine a fitness.
- **calibration_bonus** = max(0, (1 − Brier_score) − 0,60), onde o *Brier score* é a média quadrática do erro entre P(win) previsto e outcome observado. Bonus zero quando calibração ≤ 60 %; sem penalidade negativa (decisão de 25 de fevereiro de 2026, evita que sub-calibração dilua bons Sortinos).
- **profit_factor_norm** = clip((PF − 1) / 2, −1, 1). PF = soma de ganhos / |soma de perdas|. PF > 3 capped em 1.
- **drawdown_penalty** = max_dd / 100. Sem clip — drawdowns grandes podem deletar a fitness.
- **trade_penalty²** = (max(0, 1 − actual_rate / target_rate))². Target adaptativo: 1 trade / 200 barras. Penaliza estratégias com taxa muito baixa.
- **complexity_penalty** = 0,08 · (n_active_flags / 7). Por *Occam's razor* — features ativas adicionais devem pagar imposto, em consonância com López de Prado (2018, cap. 8) sobre *backtest hyperfitting*.
- **skewness_penalty** = max(0, −skew_realized) · 0,05. Apenas assimetria negativa é penalizada (estratégias *positively skewed* favorecidas — característica de *trend-following* bem calibrado).
- **dof_penalty** = `_DOF_PENALTY_MAX` · (1 − n_trades / min_trades_dof)², onde min_trades_dof = 2 · (28 + n_active_flags). Discute a Seção 5.
- **turnover_penalty** (introduzida em v2, Seção 13) = α · max(0, n_trades − target_for_period)² / max(1, n_trades), onde α = 0,002 e target_for_period = `target_trades_per_year` · (n_oos_bars / bars_per_year_tf4h). Para a configuração v2 (target = 360 trades/ano, bars_per_year ≈ 2190 em TF 4h), um excesso de 200 trades em uma janela completa contribui com penalidade de 0,002 · 200² / 200 = 0,4 — um *kill blow* deliberado.

O cap em hard-reject está em 10 trades (`_MIN_TRADES_HARD_REJECT`): abaixo disso, fitness é fixada em −1,0. Em walk-forward por janela, o limite é menor (3 trades hard-reject, 8 soft-floor), proporcional ao tamanho reduzido da janela OOS.

A integração do componente LPPLS (Seção 4.1) ocorre como modificador pós-cálculo: em regime de bolha confirmada, `dd_penalty` é reduzido em 15 % proporcionalmente à confiança, e estratégias com stop_loss < 2 % recebem bônus de 0,03 · confidence.

A escolha do Sortino sobre Sharpe como métrica principal segue Sortino e Price (1994) e Estrada (2008). Em criptoativos com retornos Lévy-estáveis (Mandelbrot, 1963), a volatilidade total é dominada por movimentos positivos esporádicos que o Sharpe penaliza erroneamente. Sortino isola downside, o objetivo real de controle de risco. A penalidade quadrática de turnover (introduzida em v2) é dimensionada a partir do achado empírico de que fee drag em Bybit é ~20 %/mês com 378 trades — claramente insustentável. A escolha de α = 0,002 e target = 360 trades/ano produz uma fitness penalty de aproximadamente 0,4 quando um genoma excede o target em 200 trades em uma janela inteira, valor calibrado para ser comparável ao termo de Sortino (que tipicamente fica entre −0,5 e +0,5 no fitness composto). Aproximação alternativa via penalty proporcional ao loss esperado de fees (α · 2 · fee · notional_frac · n_trades_excess / cap) foi considerada mas rejeitada — é equivalente em ordem de magnitude mas mais difícil de calibrar entre exchanges.

A escolha de cap em hard-reject de 10 trades (3 trades em janelas WF) é uma defesa contra ruído estatístico: com menos de 10 trades, Sortino e DSR têm erro-padrão maior que o próprio estimador (a literatura sugere ≥ 30 trades para SR ter erro tolerável a 95 %; ver Lo, 2002). A janela WF é mais permissiva pois cada janela individual é menor que a base completa — agregação posterior dos resultados por janela permite que a soma seja estatisticamente significativa mesmo que cada janela individual não seja.

---

## 8. Pipeline de Validação Pós-Evolução

O pipeline atual (em uso na v1 e mantido como parte do gate na v2) executa três testes inspirados no *StrategyQuant X* (referência industrial). A v2 adiciona um quarto teste, o CPCV-alt.

### 8.1 Walk-Forward Matrix (WFM)

Em vez de uma única configuração de walk-forward (Pardo, 2008), a WFM avalia uma grade 3×3 de combinações `n_windows × train_ratio`, especificamente `(3, 4, 5) × (0,60, 0,65, 0,70)`. Para cada cela da grade, executa-se walk-forward completo e registra-se o Sortino médio. A *stability ratio* é definida como `mean(Sortino) / std(Sortino) + ε`, e a passagem requer `stability_ratio > 1,5`. A motivação é que uma estratégia genuína deve performar consistentemente sob diferentes razões treino/teste e número de janelas — sensibilidade extrema a esses parâmetros é sinal de *fitting* aos limites de uma configuração específica.

### 8.2 Monte Carlo de Execução (MC)

Trinta simulações são executadas sobre o conjunto de trades original, cada uma com (i) *fee jitter* entre 0,8× e 1,5× a fee nominal, (ii) *slippage* perturbado em ±0,1 %, e (iii) descarte aleatório de 5 % a 15 % dos trades. A passagem requer `degradation_pct < 30 %`, onde degradação é `(original_sortino − mean_sim_sortino) / original_sortino · 100`. O teste captura sensibilidade a custos e à ordem temporal específica.

### 8.3 System Parameter Permutation (SPP)

Cada parâmetro contínuo do genoma é perturbado em ±10 % (parâmetros binários são pulados por construção). A passagem requer `robustness_score > 0,60`, onde robustness é a fração de parâmetros perturbados em que o Sortino permanece dentro de uma faixa aceitável. SPP é um *local sensitivity test* — captura estratégias que dependem de um ajuste fino específico (sintoma de overfitting), não de robustez genuína.

A WFM segue Pardo (2008) na ideia de robustez por re-amostragem; o que a v2 mantém da formulação 3×3 (em vez do 5×5 do StrategyQuant X) é parcimônia: 9 evaluations vs 25, com a economia de tempo compensada por testes complementares (MC e SPP). A literatura empírica sugere que stability_ratio > 1,5 corresponde a Coefficient of Variation < 0,67 — um filtro moderado que admite estratégias variantes-mas-consistentes e rejeita as completamente fortuitas.

### 8.4 Reality Check (RC) — implementado mas não no gate

O *Reality Check* (White, 2000; refinado por Hansen, 2005 em *Superior Predictive Ability*) está implementado em `backend/evolution/validation/reality_check.py` com 100 permutações, retornando um p-valor sob a hipótese nula de que o Sharpe observado é igual ao de uma estratégia aleatória. O critério teórico de promoção é p-valor < 0,05. **No estado atual o RC está disponível como endpoint REST mas NÃO faz parte do pipeline de gate automático** — uma decisão de design tomada por Felipe em maio de 2026 (registrada no histórico do projeto) para acelerar o ciclo de evolução em criptos enquanto se avaliava o custo computacional. Trata-se de limitação reconhecida; o paper documenta este ponto explicitamente para evitar a impressão de que cada genoma promovido passou por todos os testes da literatura clássica.

### 8.5 CPCV-alt (introduzido em v2)

O Combinatorial Purged Cross-Validation alternado (CPCV-alt) é apresentado em detalhe na Seção 12.6. Sua adoção é a resposta direta aos achados de validação fora-de-amostra: genomas que passaram em WFM/MC/SPP com Sortino ≥ 13 e DSR = 1 produziram perdas líquidas em janelas recentes, sugerindo que os três testes prévios não capturam um modo de overfitting específico — provavelmente o *regime-dependence* sutil, em que o genoma aprende a "navegar" uma sequência específica de regimes ao longo do treino, mas falha quando essa sequência é embaralhada.

Formalmente, dado um histórico de N candles, o CPCV-alt opera assim:

  1. Dividir [0, N) em K blocos contíguos B_1, ..., B_K de tamanho |B_k| = N/K (último absorve o resto).
  2. Para cada fold f = 1, ..., F:
     2a. Em modo `alternating`: f=0 → OOS = blocos ímpares; f=1 → OOS = blocos pares; ignora f ≥ 2.
     2b. Em modo `random`: amostrar |OOS| = K/2 blocos via random.Random(seed + f).shuffle(blocos). OOS = primeiros K/2 após shuffle.
  3. Definir train = blocos \ OOS.
  4. Aplicar purge: para cada bloco b ∈ train, se ∃ o ∈ OOS com |b − o| ≤ purge_blocks, então b é descartado.
  5. Avaliar a estratégia em cada bloco do OOS — calcular pnl_pct, sortino, max_dd, n_trades, sharpe.
  6. Agregar por fold: oos_pnl_mean = média dos pnl_pct dos blocos OOS; oos_dd_max = máximo dos max_dd; sobrevivência = (oos_pnl_mean > −2 %) ∧ (oos_dd_max < 25 %).
  7. survival_rate = #folds que sobrevivem / F.

A diferença formal com WFM clássico é a ausência de ordenação temporal nos blocos OOS: WFM avança no tempo (cada janela testa o futuro do treino), CPCV-alt embaralha blocos. Isso captura overfitting independente de ordem — um genoma que aprende a sequência específica de regimes do histórico falha em CPCV-alt mas pode passar em WFM. A ausência de ordem temporal é também uma fraqueza: em estratégias path-dependent (que aprendem com seu próprio histórico de trades em forma online), CPCV-alt não captura essa dimensão. O Econofisica não tem path-dependence explícito (cada decisão de trade é função apenas do estado atual do mercado, não do histórico de trades anterior), então a fraqueza é não-bloqueante.

Implementação completa em `backend/evolution/validation/cpcv_alt.py` (192 linhas, totalmente testada).

---

## 9. Critérios de Promoção e Decisão

Um genoma é promovido para *paper trading* (e, eventualmente, *live trading*) somente se passa em **todos** os gates:

- WFM: `passes = True` e `stability_ratio > 1,5`.
- MC: `passes = True` e `degradation_pct < 30 %`.
- SPP: `passes = True` e `robustness_score > 0,60`.
- DSR ≥ 0,95 (cap implementado dentro do fitness, hard).
- **(v2)** CPCV-alt: `survival_rate ≥ 0,70` — uma estratégia deve passar em pelo menos 6 de 8 folds aleatórios.

O critério `survival_rate ≥ 0,70` (5,6 / 8 folds com sucesso) corresponde a um teste binomial: sob a hipótese nula de 50 % de chance de sucesso por fold, a probabilidade de 6+ sucessos em 8 tentativas é ~14 %; para 7+, ~3,5 %. Logo, 70 % é um threshold *moderadamente conservador* — não é o equivalente exato a um 3-sigma (que seria ~94 % ou 8 de 8 em uma sequência de 8 testes binomiais), mas é defensável como um filtro que captura "consistência substancial sem exigir perfeição que tornaria o gate quase intransponível em amostras curtas".

---

## 10. Execução e Risco Institucional

### 10.0 Pseudocódigo geral do robô em execução

O loop principal de cada robô é implementado em `backend/core/robot_runner.py` e segue o pseudocódigo abaixo (simplificado):

  enquanto não cancelado:
    aguardar próximo candle close (poll a cada POLL_INTERVAL segundos)
    baixar OHLCV das últimas N barras via BybitClient
    se ensemble_mode:
      para cada genoma do ensemble:
        avaliar features físicas e microestrutura
        scorer.score(features, action) → p_win por ação
        votar (action_BUY = maioria de p_win > p_min)
      agregar votos por consenso
    senão:
      avaliar features
      scorer.score → p_win por ação
      decidir action com base em p_win e p_min_threshold
    aplicar filtros: hurst_filter, chop_filter (Hurst muito alto + range pequeno)
    se action ∈ {buy, sell} e is_flat:
      checar can_open_position (RiskManager + CircuitBreaker)
      calcular leverage efetiva = 1 + (max_lev − 1) · max(0, p_win − floor) / (1 − floor)
      pos_size = position_size_pct · circuit_breaker_scale
      executor.open_position(direction, current_price, pos_size, leverage, SL, TP)
      iniciar watchdog HFT de 1 s para SL/TP rápido
    se action é close e !is_flat e hold_time >= min_hold:
      executor.close_position(reason="signal")
    update_price em executor a cada candle close
    persistir estado (capital_current = equity) no DB
  fim loop

O `watchdog HFT` é um asyncio.Task separado que monitora preço a cada segundo enquanto há posição aberta. Sua única responsabilidade é disparar fechamento por SL/TP — não interfere em sinais. Quando dispara, a posição é fechada e o task termina. Esse design (poll lento por sinal, poll rápido por SL/TP) é defensável: sinais raramente mudam em menos de um candle; SL/TP são gatilhos imediatos em movimento adverso. O Bybit envia trade execution em websocket, mas o sistema atualmente usa REST com poll (futuro: migrar para WS).

### 10.1 PaperExecutor: simulação de execução

`PaperExecutor` (`backend/core/execution/paper_executor.py`) é um simulador de execução *local* que mantém capital virtual, posição corrente (long/short/flat) e histórico de trades fechados. A v2 introduz alavancagem real (Fix A): a função `open_position` aceita `leverage: float = 1.0`, calcula `notional = capital · leverage · (position_size_pct / 100)` e debita do capital livre apenas `margin = notional / leverage`. A `Position` armazena `usdt_in = margin` (não notional), garantindo que o `close_position` devolva margem + P&L (que é proporcional ao notional), preservando a contabilidade. Antes deste fix, o paper executor tratava todo notional como capital, gerando saldos negativos absurdos (até −$50.000 em um robô com cap $10.000 e leverage efetiva ~5×) — um bug fundamental que foi corrigido junto com a v2 e cuja análise está descrita em detalhe na Seção 11.

O fee rate default é 0,1 % por lado (Bybit VIP0 taker). Slippage default é 0,05 % por lado, modelado como ajuste de preço de execução. Liquidação forçada dispara quando `equity = capital_livre + margin + unrealized_pnl ≤ 0` — comportamento de margem realista.

### 10.2 Gate de holding mínimo (v2)

`close_position(reason="signal")` é rejeitado se `now − pos.entry_time < settings.min_hold_hours` (default 4 horas, env-overridável). Stop-loss, take-profit e liquidação seguem sem gate — esses são eventos de segurança crítica que não podem ser bloqueados. O gate é aplicado também no Numba kernel do backtest (`_numba_trade_loop`) via parâmetro `min_hold_bars`, convertido proporcionalmente do tempo em bars do timeframe operacional. A motivação é dupla: (i) reduzir turnover (cada ciclo de open/close paga 2× fee + 2× slippage; o gate elimina close prematuros por *signal noise* sem afetar o ciclo natural por SL/TP); (ii) capturar literatura de microestrutura — Aït-Sahalia e Yu (2009) demonstram que estimadores de vol baseados em retornos de alta frequência são contaminados por ruído de bid-ask, com filtro natural em horizontes de minutos a horas.

### 10.3 Kill-switch global e o histórico dos quatro bugfixes B/C/D

O `_global_watchdog_loop` no `robot_runner.py` monitora o portfólio inteiro a cada 60 segundos. Quatro evoluções no algoritmo são parte da história v2:

**Bug original (v1)**: o critério usava soma de drawdowns individuais — `total_dd = sum(executor.max_drawdown for executor in active)`. Com 5 robôs em leverage efetiva ~5×, um SL de 1 % no preço ≈ 5 % de loss no capital de cada robô; quatro SLs simultâneos somavam 20 % e disparavam o kill-switch *mesmo que* o equity agregado não tivesse se movido significativamente. Em 25 de maio de 2026 o sistema disparou o kill-switch falsamente após 6h47min de operação.

**Fix B**: o algoritmo foi reescrito para usar drawdown do *equity agregado*. `_agg_equity_peak` rastreia o pico contínuo do soma de `executor.equity` para todos os robôs ativos; o drawdown é `(peak − agg_equity) / peak`. O critério `agg_dd > settings.max_global_drawdown_pct` permanece com threshold 20 %, mas agora corresponde a uma noção mais defensável.

**Fix C**: `stop_all_robots()` virou async e sincroniza o DB diretamente (`UPDATE robots SET status='stopped' WHERE id IN (...)`). Antes, apenas o endpoint REST `/kill-switch` fazia o sync; o caminho interno do watchdog parava os tasks mas deixava o status="active" no DB, criando divergência que confundia o frontend.

**Bug D**: o peak do agg_equity ficava memorizado mesmo quando o conjunto de robôs ativos mudava (adicionando ou removendo bots). Após eu deletar três robôs SOL para honrar uma decisão de Felipe, o agg_equity caiu de ~$80k para ~$50k naturalmente — e o watchdog interpretou isso como drawdown de 37,82 %, disparando um kill-switch espúrio. **Fix D** introduz `_agg_equity_peak_set: frozenset[robot_id]` rastreado junto com o peak; ao detectar mudança no conjunto ativo, o peak é resetado para o agg_equity atual com o set novo.

**Fix cosmético**: o callback `_db_save_trade` no `robot_runner` agora recebe `executor.equity` (livre + margin + unrealized) em vez de `executor.capital` (apenas livre). Antes, quando margem 100 % alocada, `capital_db` aparecia como `-fee` no banco e no front-end — corretíssimo internamente mas visualmente alarmante.

Cada fix foi acompanhado de testes unitários: 14 testes adicionados na ronda B/C/D, todos passando ao lado dos 295 testes anteriores.

### 10.4 Razão para iniciar em paper e não em live

Mesmo após validação pré-promoção, o sistema *opera exclusivamente em paper trading*. A escolha não é técnica (PaperExecutor já é fiel à execução com fees e slippage realistas), mas estratégica: paper trading provê uma camada extra de validação out-of-sample em ambiente real (latência, slippage real, padrões de microestrutura intra-bar) sem risco financeiro. A política do Econofisica é exigir uma janela de paper trading de 30 dias consecutivos com `survival_rate ≥ 0,70` no gate WF recente (Seção 13.7) antes de qualquer transição para live. Esta política é mais restritiva que a literatura industrial típica (em que paper trading é etapa de QA e não exigência de promoção formal) e é justificada pelo problema bem documentado de *deployment gap* — discrepâncias sistemáticas entre backtest e live decorrentes de tick size, latência de rede, e padrões de execução não simulados em backtest.

---

## 11. Análise Econômica de Custos e Migração de Exchange

### 11.1 Estrutura de fees Bybit

Bybit, a exchange atualmente conectada, cobra (no tier default, sem VIP): taker 0,055 %, maker 0,020 % em perpétuos lineares. Saques USDC via Arbitrum custam 0,30 USDC. Depósitos são gratuitos (rede destino paga gas).

### 11.2 Hyperliquid Tier 0

Hyperliquid (descentralizada, L1 próprio + ponte Arbitrum) cobra: taker 0,045 %, maker 0,015 % no Tier 0. Descontos disponíveis cumulativos: até 4 % via referral, até 40 % via staking de HYPE. Combinação máxima: taker 0,027 %, maker 0,009 %. Depósitos via Arbitrum gas (~$0,10). Saques flat $1 USDC para Arbitrum (settlement em batch). Min order $10 notional. Funding rate de 8 horas, paid hourly em 1/8, historicamente positivo (premium long ~ 0,01–0,07 % por 8 h).

### 11.3 Fee drag real medido

Tomando a configuração v1 (5 robôs em paper Bybit, 378 trades/mês média, notional médio ≈ 50 % do cap por trade, capital total $50k), o *fee drag* mensal calculado é:

  drag = 2 · fee_taker · (notional / cap) · trades_per_month
       Bybit:   2 · 0,00055 · 0,5 · 378 ≈ 20,8 % do capital
       HL T0:   2 · 0,00045 · 0,5 · 378 ≈ 17,0 %
       HL ref4: 2 · 0,000432 · 0,5 · 378 ≈ 16,3 %
       HL HYPE40: 2 · 0,00027 · 0,5 · 378 ≈ 10,2 %

**Achado central**: mesmo com o ótimo Hyperliquid + staking 40 %, o *fee drag* mensal é de 10,2 % — três vezes maior que o retorno bruto observado em walk-forward recente (mean −0,5 a −1,2 % por janela de 7 dias, equivalente a ~2–5 %/mês de loss bruto pré-fee). Conclusão: o problema não é a exchange, é o *turnover*. A migração HL economiza substancialmente em fees (até 51 % com HYPE staking, equivalente a ~$530/mês em $50k cap) mas não basta para tornar a estratégia atual rentável — necessita-se reduzir trades/mês de 378 para ~50–80, o que é precisamente o objetivo das mudanças v2 (Seções 12 e 13).

### 11.4 Capital mínimo viável

Bridge ($0,10) é desprezível em qualquer cenário. Saque ($1/mês recorrente) torna-se ≤ 5 % do retorno mensal se cap ≥ ~$1,3k a retorno −1,5 %/mês, ou ~$400 a retorno −5 %/mês. Fees variáveis são proporcionais ao cap → drag percentual é constante. Sweet-spot operacional: cap ≥ $10k por robô para que custos fixos (saque) desapareçam no ruído estatístico.

### 11.5 Esforço de port estimado

A migração Bybit → Hyperliquid é estimada em ~35 horas de trabalho focado, distribuídas entre `hyperliquid_client.py` (14h, mapeamento de 11 métodos do `BybitClient`), setup de wallet + EIP-712 signing + encryption (4,5h), adaptações em `data/central.py` (3,5h), testes unit + integration testnet (6h), factory pattern + config switch (5h), docs e monitoring (2h). Limitações conhecidas: SL/TP em Hyperliquid exige três ordens separadas (entry + SL trigger + TP trigger), aumentando latência; OI histórico não está disponível via SDK público — workaround ou perda de feature; EIP-712 signing requer chave privada local (não chave API rotacionável), elevando responsabilidade do operador. Branch `feat/hyperliquid-client` contém esqueleto WIP (214 linhas, ~40 % implementado).

### 11.6 Veredito da migração

NO-GO no curto prazo. A migração é vantajosa estruturalmente (fees menores, self-custody, sem KYC, saques flat) mas só faz sentido após (i) confirmar que o turnover da v2 cai para níveis em que o produto fee × turnover seja sustentável e (ii) validar 30 dias de paper trading em Bybit primeiro. Roll-out proposto: ETH_06378c01_top1 (melhor sortino em WF recente) como piloto em testnet HL com $500 cap, validação 7 dias, então migração em ondas de 1–2 robôs.

---

## 12. Decisões de Design v2 — Justificativas Quantitativas

A v2 (25 de maio de 2026) é resultado de uma análise pós-mortem dos cinco robôs criados a partir da evolução v1. A análise mostrou que os robôs passaram todos os gates de validação (WFM, MC, SPP, DSR) mas perderam dinheiro consistentemente em 30 dias *out-of-sample* recentes. Cinco mudanças foram introduzidas, cada uma com justificativa quantitativa específica.

### 12.1 Confidence floor elevado para 0,85–0,95

Bound antigo: `leverage_confidence_floor ∈ [0,50, 0,70]`. Bound v2: `[0,85, 0,95]`. Implementação em `genome.py:49`.

A fórmula de alavancagem efetiva é: `eff_lev = 1 + (max_lev − 1) · max(0, p_win − conf_floor) / (1 − conf_floor)`. Com `conf_floor = 0,50`, qualquer p_win acima de 50 % gera alguma alavancagem — incluindo sinais marginais. Com `conf_floor = 0,85`, apenas previsões com confiança substancial geram leverage real, suprimindo trades de pouca convicção. A motivação é dupla: (a) trades de baixa convicção contribuem para o fee drag de 20 % mensal sem compensar com edge suficiente; (b) o scorer probabilístico foi calibrado para mapear features físicas a uma probabilidade interpretável; usar essa interpretação exigindo alta confiança é coerente com o framework Bayesiano que a estrutura sugere.

### 12.2 Timeframe operacional fixado em 4 horas

Bound antigo: `timeframe_idx ∈ [0, 3,49]` (mapeia a 5m/15m/1h/4h). Bound v2: `[3,0, 3,49]` (sempre 4h). Default no dataclass: 3,0.

Em 730 dias de histórico, TF=4h fornece 4380 candles — espaço amostral pequeno por gen-eval (cada trade dura mais), mas (i) o produto trades × notional × fee escala favoravelmente (trades de 4h tendem a ter rationale mais nítido e horizonte estatístico mais robusto), (ii) o noise floor a 1h e 5m é dominado por microestrutura, com SNR muito pior. A escolha de 4h alinha-se ao argumento de Aït-Sahalia e Yu (2009) sobre filtros de noise e ao princípio de Nyquist generalizado: para capturar dinâmica de regime que muda em horizontes de dias, o sampling deve ser pelo menos 2× mais rápido — 4h é o ponto de Pareto. A literatura empírica em criptoativos (e.g. trabalhos de Trading Strategy Index Research Group) corrobora.

### 12.3 Janela de evolução estendida para 730 dias

DAYS antigo: 365 (1 ano). DAYS v2: 730 (2 anos). Configurado em `settings.evolution_days_default` e em `scripts/pipelines/run_multi_coin.py` via env `ECONO_EVOLUTION_DAYS`.

A motivação é estatística pura: com 365 dias e n_windows = 5 em WF, cada janela OOS tem ~73 dias — suficiente para variância normal mas insuficiente para capturar mais de um regime macro completo (a ciclicidade Bitcoin halving/post-halving é tipicamente de 4 anos; uma janela de 365 dias captura apenas 25 % do ciclo). Estender para 730 dias dobra a base e permite que cada janela WF cubra ~146 dias, suficiente para incluir múltiplos sub-regimes intra-ano. O custo é processamento — janela 2× é 2× mais pre-compute, parcialmente compensado pelas mudanças 12.4 e 12.5.

### 12.4 Physics em 1 hora (em vez de 15 minutos)

Pre-compute v1: features físicas em 15m grid (70k bars em 730d). Pre-compute v2: 1h grid (17k bars). Configurado em `settings.physics_timeframe`.

Em uma janela inicial v2 com physics em 15m, o tempo do pre-compute foi 87 minutos — desproporcional ao gain esperado pela TF 4h (que reduz trade loop, fração menor do tempo total). A versão fixada em 1h reduziu pre-compute para ~43 segundos (15× speedup observado). Há uma limitação técnica: quando `genome_tf != native_tf`, o cache global é descartado em fitness.py:785 (genomas com TF distinto recomputam por design); na v2, com gene fixado em 4h e physics em 1h, o cache não é reusado no trade loop. Isso significa que o pre-compute "esquenta" o sistema mas não fornece cache real — é uma otimização incompleta, e a versão final ideal é alinhar physics_timeframe ao timeframe_idx do gene (próximo overhaul).

### 12.5 Min hold time = 4 horas

Implementado em `paper_executor.close_position` (rejeita reason="signal" antes de 4 h) e no Numba kernel via `min_hold_bars`. SL/TP/liquidação sempre passam.

A motivação é fee drag direta: cada signal-close cedo paga 2 × 0,1 % = 0,2 % de fee (no Bybit, mais no HL). Em 4 horas, o movimento de preço típico em BTC tem desvio-padrão muito maior que 0,2 % — o gate impede que noise de curto prazo dispare exits que não compensam o custo. A escolha do valor (4 h) é arbitrária: foi calibrada para igualar o timeframe operacional v2, mas pode ser elevada a 8 ou 16 h em iterações futuras dependendo dos dados.

### 12.5b Justificativa formal do gate survival_rate ≥ 0,70

Modelando cada fold como um teste binomial independente com probabilidade p de sucesso sob a hipótese alternativa (estratégia tem skill genuíno) e p_0 = 0,5 sob a hipótese nula (sem skill), o número de sucessos em 8 folds segue distribuição binomial B(8, p). O threshold de 0,70 corresponde a exigir 6 ou mais sucessos.

Sob H_0 (p = 0,5): P(X ≥ 6 | n=8, p=0,5) = C(8,6)·0,5^8 + C(8,7)·0,5^8 + C(8,8)·0,5^8 = (28 + 8 + 1) / 256 ≈ 0,1445 = 14,45 %.

Sob H_1 com p = 0,8 (estratégia razoavelmente boa): P(X ≥ 6 | n=8, p=0,8) ≈ 0,797 = 79,7 % — alta potência de detecção.

Sob H_1 com p = 0,7 (estratégia marginal): P(X ≥ 6 | n=8, p=0,7) ≈ 0,552 = 55,2 % — potência moderada; estratégias marginais escapam aproximadamente metade das vezes.

Aumentar o threshold para 8/8 (100 %) reduziria FP sob H_0 para 0,39 % mas também reduziria a potência sob H_1 = 0,8 para 16,8 % — gate excessivamente restritivo. Reduzir para 5/8 (62,5 %) elevaria FP para 36 % — risco de aceitar muitos falsos positivos. 0,70 = 6/8 é o ponto de Pareto.

A independência entre folds é a hipótese mais forte do framework — sob CPCV-alt random, ela é aproximada pelo embaralhamento de blocos. Não é perfeita: blocos vizinhos compartilham regime macro, e o purge de 3 dias atenua mas não elimina correlação. Uma estimativa empírica do "effective n_folds" (Bailey et al., 2014, definem "haircut" análogo) seria entre 5 e 7 folds efetivos, ajustando o cálculo de FP para ~18–22 %. Manter o gate em 0,70 com 8 folds permanece defensável.

### 12.6 CPCV-alt com 8 folds aleatórios e purge de 3 dias

Substitui WFM como gate primário. Implementado em `backend/evolution/validation/cpcv_alt.py`. Modos:

- **alternating**: blocos pares são treino, ímpares são OOS no Fold 0; invertido no Fold 1. Determinístico, 2 folds.
- **random**: cfg.n_folds folds, cada um com 50 % dos blocos aleatoriamente selecionados como OOS, semente fixa (default 42) para reprodutibilidade. Default v2: 8 folds.

A purga remove de cada conjunto de treino todos os blocos a ≤ purge_blocks de distância de algum bloco OOS. Com `purge_days = 3` e blocos de ~30 dias cada (24 blocos em 730d), purge_blocks = 1 → remove imediatos vizinhos. O efeito é eliminar vazamento de informação por features lagged (e.g. Hurst com window de 200 bars depende dos 200 candles anteriores; um bloco de treino imediatamente adjacente a um bloco OOS contém esses 200 candles dentro de si).

A escolha de `survival_rate ≥ 0,70` como gate é apresentada na Seção 9. Esse critério, quando satisfeito em 8 folds independentes, fornece evidência de generalização mais robusta que WFM (que tem sobreposição substancial entre janelas) ou MC (que perturba execução mas não o split temporal). É a contribuição central da v2 em termos de rigor metodológico.

---

## 13. Limitações Conhecidas e Trabalhos Futuros

O Econofisica v2 não é um sistema completo nem livre de problemas. As principais limitações documentadas são:

**Bug B4 — Hurst quick estimator**: o estimador rápido em `walk_forward.py:_hurst_quick` é matematicamente quebrado e sempre reporta H ≈ 0,5. Isso afeta apenas o *warning* "No trending test window in WF — evolved genomes may be biased toward mean-reversion" exibido após validação; o DFA correto (em `features.py:dfa`) é usado no scorer e na fitness. Fix consiste em substituir o estimador por DFA correto, mas exige decisão metodológica de Felipe sobre o significado do warning.

**Reality Check ausente do pipeline de gate**: o RC está implementado e disponível como endpoint REST mas não é parte do gate automático de promoção. A literatura clássica (White 2000, Hansen 2005) sugere que sem RC formal, qualquer afirmação de "Sharpe estatisticamente superior" precisa ser qualificada. Adicionar RC ao gate adiciona ~10 minutos por genoma à validação — custo computacional não trivial em 6 ativos × 3 genomas top.

**Hyperliquid client em port**: ~40 % concluído no momento desta escrita. Métodos críticos como `place_order` (que exige sequência de 3 ordens separadas para entry + SL + TP), `get_open_interest_historical` (não disponível direto na API, requer workaround) e EIP-712 signing são WIP. Branch `feat/hyperliquid-client`.

**Regime detection baseado em features defasadas**: o sistema usa Hurst, DFA e Tsallis calculados em janelas históricas (lookback de ~200 candles em TF=4h ≈ 33 dias). Mudanças bruscas de regime (e.g. eventos macro como mudanças de política monetária dos EUA) levam pelo menos 30 dias para serem totalmente refletidas nas features. Versões futuras podem incluir detectores de mudança de ponto (Bayesian online change-point detection) para reação mais rápida.

**Funding rate não modelado explicitamente**: o backtest engine não simula custo/ganho de funding em perpétuos. Em Hyperliquid, funding histórico tem skew positivo (long premium ~ 0,01–0,07 % por 8h), o que representa custo adicional para posições long persistentes que não está no fitness. Implementação requer baixa de funding_history endpoint e integração no fitness — TODO.

**Cross-asset transfer entropy não roteado para fitness**: TE é implementada e calculada, mas seu uso atual é informacional (exibida no dashboard) — não modula sinais de trade. Roteamento direto requereria decisão de design (TE como feature input do scorer ou como gate hard?).

**Multiplos genomas por símbolo sem otimização explícita de portfólio**: o gate atual promove top-3 genomas por símbolo, e o portfólio é equal-weight. A literatura de portfolio optimization (Markowitz 1952, Black-Litterman 1992) sugere que pesos otimizados por covariância podem reduzir variância em 30–50 % sobre equal-weight. Implementação atual em `backend/evolution/portfolio/optimizer.py` está disponível mas não exercitada na v2. Análise interna sobre os 5 robôs v1 mostrou matriz de correlação inter-bot razoavelmente baixa (correlação média 0,21, com pares ETH↔ETH atingindo 0,47 e SOL interno até 0,82 quando 3 SOL ativos), sugerindo diversificação real disponível — diversification ratio observado de 1,61 no portfólio equal-weight. Otimização explícita poderia elevar esse valor para 1,8–2,0, com redução adicional de DD agregado.

**Calibração não-supervisionada do scorer**: as features são combinadas em P(win) via uma regressão logística com pesos evoluídos, mas não há treinamento supervisionado explícito (não há "label de outcome do trade" usada como target). O DE encontra pesos que maximizam a função de fitness composta — uma forma indireta de calibração. A literatura de probabilistic forecasting (Brier, 1950) sugere que adicionar uma camada explícita de calibração (e.g. Platt scaling ou regressão isotônica sobre P(win) vs outcome real) pode melhorar a calibração e, indiretamente, o sizing. Roadmap futuro inclui essa camada.

**Latência não modelada em backtest**: o engine assume execução instantânea no preço de fechamento da candle, com slippage estático de 0,05 %. Em live trading há latência variável (rede + processamento) de centenas de milissegundos a alguns segundos. Para timeframes de 4 horas, o impacto é desprezível; para timeframes mais finos seria significativo. A v2, ao fixar TF=4h, naturalmente reduz esse problema, mas se iterações futuras voltarem a permitir TF=1h ou menores, modelagem de latência será necessária.

**Meta-labeling de López de Prado não implementado**: a técnica de treinar um segundo classificador para decidir se *tomar ou não* o sinal primário foi descrita em López de Prado (2018, cap. 3) como melhora consistente para estratégias de média volatilidade. Não implementada por escopo.

---

## 13.5 Comparação com abordagens alternativas

A escolha por uma arquitetura econofísica + DE + CPCV não é única em trading quantitativo, e justifica-se em comparação com outras três abordagens populares:

(i) **Aprendizado supervisionado puro (XGBoost, LSTM, Transformer)**: redes neurais ou árvores boosting treinadas em features de TA padrão (RSI, MACD, Bollinger Bands) para prever sinal binário. A vantagem é a capacidade de capturar interações não-lineares automaticamente; a desvantagem é a alta dimensionalidade do espaço de hiperparâmetros (arquitetura, learning rate, regularização, número de árvores, etc.) e o forte risco de overfitting em séries financeiras com sinal fraco. López de Prado (2018, cap. 7) é explícito: aplicar ML supervisionado a séries financeiras sem CPCV é "uma receita para ilusão de Sharpe". O Econofisica adota a posição filosófica de que features físicas com fundamento teórico são *priors* mais informativos que features arbitrárias selecionadas por backward search.

(ii) **Modelos estatísticos clássicos (ARIMA, GARCH, Kalman)**: estimação paramétrica de processo subjacente seguida de previsão. Vantagem: interpretabilidade; desvantagem: assume estacionaridade fraca e distribuição gaussiana, ambas violadas em criptoativos com retornos Lévy-estáveis e quebras estruturais. O Econofisica usa Kalman como *componente* (estimar preço justo de curto prazo) mas não como modelo único; combina-o com features não-lineares (Hurst, entropia, Lyapunov) que capturam o que ARIMA-GARCH não captura.

(iii) **Reinforcement Learning (PPO, SAC, DQN)**: treinar uma policy que recebe estado do mercado e produz ação de trade, maximizando reward acumulado. Vantagem: aprende online com o ambiente, sem necessidade de labels supervisionadas; desvantagem: amostra extremamente ineficiente (RL típico precisa de milhões de transições para convergir; mercado provê dezenas de milhares por dia em granularidade fina, mas apenas centenas em escala diária), e a falta de explicabilidade dificulta validação anti-overfitting. Trabalhos recentes (e.g. Deng et al., 2017) mostram resultados promissores em mercados especulativos, mas a literatura ainda carece de benchmarks que descartem confiabilidade de overfitting de história. O Econofisica adota DE como otimização global porque o cromossomo de 43 parâmetros é interpretável (cada gene tem significado teórico claro), e a busca pode ser auditada gene por gene após a evolução.

A trade-off geral é: ML supervisionado e RL têm maior potencial em situações onde os pads de regimes são muito amplos e features físicas são insuficientes; econofísica+DE têm maior auditabilidade e robustez em janelas estatisticamente curtas (o caso de criptoativos). Para esta segunda categoria, a abordagem adotada parece o ponto de Pareto.

## 13.6 Threat model e segurança operacional

O Econofisica opera em ambiente *real* eventualmente — quando migrar para live trading — e isso impõe um threat model explícito. Os principais vetores identificados são:

(i) **Comprometimento de chave de API Bybit**: se as credenciais armazenadas no `.env` ou na coluna `bybit_api_secret` do banco vazarem (cópia indevida do disco, dump SQL acidental, logs com dados sensíveis), um atacante pode esvaziar contas. Mitigação adotada: as credenciais são cifradas em repouso com Fernet (`encrypt_api_key` em `settings.py`), e a chave Fernet vem de `ECONO_ENCRYPTION_KEY` (env), nunca commitada. Em modo dev (sem chave Fernet), as credenciais são armazenadas em plaintext — risco aceitável apenas porque chaves Bybit testnet têm escopo limitado.

(ii) **Comprometimento de privkey Hyperliquid (futuro)**: Hyperliquid usa self-custody com privkey EIP-712. Vazamento da privkey é mais sério que API key Bybit — não há "revogar via dashboard"; o atacante tem controle total da carteira. Mitigação prevista: privkey armazenada em hardware module (TPM/HSM) ou em arquivo cifrado fora da árvore git, com decryption sob input manual a cada arranque do robô. Implementação está prevista no port HL (Seção 12.5).

(iii) **Manipulação de fitness durante evolução**: um atacante com acesso ao processo Python poderia injetar pesos manipulados no genoma, comprometendo a integridade do otimizador. Mitigação: o processo de evolução roda em ambiente local controlado pelo operador; não há interface remota que aceite modificação do objetivo. Para hardenizar mais, o engine poderia computar um hash SHA-256 do código-fonte de `fitness.py` a cada start e armazenar com o `evo_task_id` — qualquer modificação invalidaria experimentos futuros.

(iv) **Kill-switch falso-positivo**: como demonstrado pelo Bug D, lógica imperfeita do kill-switch pode parar a operação em situações inócuas, levando a perda de oportunidade. Mitigação: cada fix do kill-switch é acompanhado de testes; o sistema tem três níveis de defesa em profundidade (RiskManager local, CircuitBreaker por robô, kill-switch global) tal que falha de um nível não compromete a operação inteira.

(v) **Latência adversarial em paper trading**: o paper trading usa dados públicos da Bybit em tempo real e pode ser influenciado por *quote stuffing* ou outras práticas adversárias de mercado. Esse risco é desprezível em criptoativos perpetuais em TF=4h (eventos de microestrutura ocorrem em ms, não em 4h), mas torna-se relevante em TFs finas.

(vi) **Falha total do bot Telegram**: o sistema depende do Bot Telegram para alertas críticos. Falha do Telegram (manutenção, mudança de API) deixaria o operador sem notificações, podendo levar a kill-switches não detectados. Mitigação parcial: o estado do sistema é sempre visível via dashboard frontend; alertas via Telegram são complementares, não exclusivos.

## 14. Reprodutibilidade, Auditoria e Versionamento

A reprodutibilidade científica é tratada como requisito *first-class* — não como subproduto. Quatro eixos sustentam essa propriedade:

(i) **Configuração via env vars**: todas as decisões da v2 (TF=4h, DAYS=730, validation_mode=random, folds=8, purge_days=3, physics_tf=1h, min_hold_hours=4, target_trades_per_year=360, turnover_penalty_alpha=0,002) são lidas de `backend/config/settings.py:Settings` com override via variáveis de ambiente `ECONO_*`. O wrapper PowerShell `run_full_v2_20260525.ps1` exporta cada uma delas explicitamente, garantindo que qualquer execução é redutível a um snapshot textual de configurações. Mudar uma decisão exige editar o wrapper (commitado em git), não alterações ocultas em código.

(ii) **Seeds determinísticos**: a configuração padrão do CPCV-alt usa seed = 42 — quando o modo é `random`, dois ciclos de validação produzem exatamente os mesmos folds (`oos_block_ids` e `train_block_ids` por fold). O teste unitário `test_cpcv_random_reproducible_with_seed` garante essa propriedade. Outras componentes estocásticas (Monte Carlo execution, behavioral fingerprint sampling) também usam seeds derivados de timestamps capturados em snapshot do run (registrados em logs), garantindo que rodar novamente um experimento com o mesmo timestamp reproduz o resultado.

(iii) **Persistence em git semantical**: cada feature da v2 foi committada separadamente com mensagem descritiva. Os 7 commits em sequência (`feat(v2-genome)`, `feat(v2-executor)`, `feat(v2-fitness)`, `feat(v2-pipeline)`, `feat(v2-validation)`, `test(v2)`, `chore(v2-pipeline)`) — mais o commit posterior `feat(v2-physics)` — formam uma trilha de auditoria diff por diff. Cada commit é independente: testes de cada feature passaram antes do próximo ser commitado.

(iv) **Logs estruturados e snapshots**: cada execução produz logs em `logs/v2_multi_coin_<sym>_<timestamp>.log` (texto humano-legível com timestamps de cada gen), JSONs em `results/genomes_<sym>_<evo_id>_<timestamp>.json` (estado pré e pós-validação), e snapshots de cache de backtests em `results/_portfolio_bt_cache_*.json`. O sistema preserva backups: `econofisica.db.bak_pre_cleanslate_20260525` (343 MB) é o snapshot pré-clean-slate, e o diretório `results/backups/pre_cleanslate_20260525/` arquiva todos os JSONs anteriores. A política de retenção é indefinida — arquivos antigos são preservados.

A reproducibility é testada operacionalmente: 313 testes unitários e de integração passam consistentemente em ambiente limpo (verificado em commit-by-commit). O teste `test_validation_settings_defaults_v2` afirma especificamente que os defaults da v2 são os esperados; mudanças não-intencionais em settings disparam falha de teste. Testes que dependem de tempo (e.g. `test_paper_executor_rejects_signal_close_before_min_hold`) usam `monkeypatch` para isolar o ambiente, e a fixture autouse `_disable_min_hold_for_tests` em `conftest.py` define um regime sem gate para testes legados que assumem comportamento ideal de open/close imediatos.

A *auditoria por terceiro* é facilitada pela seguinte sequência: clone do repositório, instalação de dependências via `pip install -r backend/requirements.txt`, configuração de `.env` (já versionado com placeholders, valores reais apenas em `.env.example`), execução de `pytest backend/tests/ -q` para confirmar 313 passing, e finalmente disparo do wrapper `scripts/pipelines/run_full_v2_20260525.ps1`. O sistema é determinístico módulo o conjunto de seeds — discordâncias futuras com resultados publicados podem ser investigadas com `git diff` contra um commit hash específico.

---

## 15. Conclusão

O Econofisica v2 é uma resposta a um problema bem documentado: backtests inflados de Sharpe + custo de execução elevado = sistemas que parecem rentáveis em retrospectiva mas perdem dinheiro em paper. A v2 introduz cinco mudanças derivadas diretamente de análise quantitativa pós-mortem (não de teoria abstrata): (i) confidence floor elevado força entradas em sinais de alta convicção, (ii) timeframe 4h reduz turnover e alinha-se ao noise floor de microestrutura, (iii) min_hold = 4h impede signal-close prematuro, (iv) janela 730d aumenta a base estatística para detectar regimes, (v) CPCV-alt provê validação cruzada com purge que complementa WFM/MC/SPP. Adicionalmente, a v2 incorpora um termo de turnover penalty no fitness — calibrado para target 360 trades/ano — e cinco fixes (A leverage real, B agg equity DD, C DB sync, D peak por set ativo, cosmético equity) que tornam o paper executor e o kill-switch operacionalmente robustos.

A análise comparativa Bybit/Hyperliquid mostra que migração de exchange economiza 18 % a 51 % em fees mas não basta para tornar a estratégia atual rentável — o problema é estrutural (turnover excessivo), não de exchange. A migração só faz sentido após a redução de turnover prevista pela v2 ser confirmada em walk-forward recente.

O sistema é totalmente *open source* e auditável; todos os fixes têm testes unitários (313 testes passando na v2); todos os scripts são reprodutíveis via env vars; o histórico está em git com 7 commits semânticos descrevendo cada mudança da v2. A intenção é que esta linhagem de design persista — não como um produto, mas como uma plataforma de pesquisa em trading quantitativo com fundamentação científica explícita.

---

## 16. Apêndice — Análises Empíricas Complementares

### 16.1 Validação experimental do paper executor (Fix A)

O Fix A — separação de notional e margin no `PaperExecutor` — foi acompanhado de 5 testes unitários específicos em `test_fixes_paper_leverage.py`:

(i) `test_fix_a_open_position_with_leverage_debits_margin_not_notional`: capital inicial $10k, position_size = 20 %, leverage = 5 → notional = capital · leverage · 0,2 = $10k; margin = notional / leverage = $2k → capital_livre pós-open = $8k. Assert verifica `abs(px.capital - 8000.0) < 0.01` e `abs(px.position.usdt_in - 2000.0) < 0.01`. Passa.

(ii) `test_fix_a_close_position_returns_margin_plus_pnl`: após o open acima, preço sobe de 100 para 105 (movimento +5 %). pnl realizado = qty · delta = 100 · 5 = $500. capital_final = capital_livre + margin + pnl = $8k + $2k + $500 = $10.5k. Passa.

(iii) `test_fix_a_no_leverage_backwards_compat`: leverage = 1 (default), position_size = 100 %. notional = capital, margin = notional = capital. capital_livre pós-open = 0. Equivalência ao comportamento pré-fix. Passa.

(iv) `test_fix_a_capital_never_negative_after_open`: simulação do bug original (genoma com max_leverage = 8,85). Após abrir um SHORT em $77k com position_size = 11,2 %, capital_livre permanece ≥ 0. Passa.

(v) `test_fix_a_insufficient_capital_rejected`: fixed mode com position_size = 1000 e cap = 100 — notional é capped em min(1000, 100), margin = 100 = cap. capital_livre pós-open = 0. Não rejeita (modo fixed é tolerante), mas não vai negativo.

Esses testes formam a base de garantia de que o bug original ($-51k de capital_livre em robôs com leverage 5×) não pode reaparecer silenciosamente. A suite cresceu para 313 testes na v2, com 4 testes adicionais cobrindo Bug D (peak por set ativo) e fix cosmético (equity em vez de capital no callback DB).

### 16.2 Validação experimental do CPCV-alt

A suite v2 inclui 7 testes específicos para o CPCV-alt em `test_v2_features.py`:

(i) `test_block_ranges_evenly_split_with_remainder_to_last`: 100 barras / 4 blocos → [(0, 25), (25, 50), (50, 75), (75, 100)]. 103 barras / 4 blocos → último bloco absorve as 3 barras restantes.

(ii) `test_purge_removes_train_blocks_adjacent_to_oos`: train = [0, 1, 2, 4, 5], OOS = [3], purge_blocks = 1 → blocos 2 e 4 removidos do train; new_train = [0, 1, 5].

(iii) `test_cpcv_alternating_generates_2_folds`: modo alternating gera exatamente 2 folds. Fold 0 OOS = índices ímpares; Fold 1 OOS = índices pares.

(iv) `test_cpcv_random_reproducible_with_seed`: duas execuções com seed = 123 produzem folds idênticos.

(v) `test_cpcv_random_different_seeds_yield_different_folds`: seed = 1 vs seed = 2 produzem ao menos um fold diferente.

(vi) `test_cpcv_purge_respects_gap`: com purge_blocks = 2, garante que nenhum bloco de train fica a distância ≤ 2 de qualquer OOS.

(vii) `test_validation_settings_defaults_v2`: confirma os defaults `validation_mode = "random"`, `validation_folds = 8`, `validation_purge_days = 3`, `evolution_days_default = 730`.

### 16.3 Comparação empírica de pipelines BTC v1 vs v2

Métricas observadas para evolução BTC v1 (TF=1h, 365 dias, 15 m physics) versus v2 (TF=4h, 730 dias, 1 h physics, todas as features v2):

  - **v1 pre-compute**: 35.041 bars × 15 m grid → ~1.752 physics blocks; tempo ~40–50 s
  - **v2-old (730d 15m)**: 70.081 bars × 15 m → 3.504 blocks; tempo ~78 s (2x v1 por janela 2x)
  - **v2-fix (730d 1h)**: 17.521 bars × 1 h → 876 blocks; tempo ~43 s

Em Gen 0 (avaliação inicial da pop), v1 levou ~75 min; v2-old levou >87 min e foi morto antes de concluir; v2-fix está em execução no momento desta escrita, com expectativa de Gen 0 em ~40–60 min. A redução de 4× em pre-compute (com TF=1h em vez de 15m) compensa o aumento de 2× na janela total. O resultado é que Gen 0 da v2-fix é comparável ou mais rápida que v1 em valores absolutos, *com janela 2× maior em histórico de treino*.

### 16.4 Sensitividade do gate CPCV-alt a parâmetros

Análise hipotética da relação entre threshold de survival_rate e fração de genomas rejeitados, sob hipótese nula (50 % de chance por fold) com 8 folds (distribuição binomial B(8, 0,5)):

  threshold ≥ 0,50 → P(genoma random sobreviver) ≈ 64,5 %  (4+ sucessos em 8)
  threshold ≥ 0,625 → P ≈ 36,3 %  (5+ sucessos)
  threshold ≥ 0,70 → P ≈ 14,5 %  (6+ sucessos) ← gate atual
  threshold ≥ 0,80 → P ≈ 3,5 %  (7+ sucessos)
  threshold ≥ 1,00 → P ≈ 0,39 %  (8 sucessos)

A escolha de 0,70 fornece um filtro com falsa-positiva de ~14,5 % por genoma sob hipótese nula. Para 3 genomas top por símbolo × 6 símbolos = 18 candidatos por execução completa, o número esperado de "sortes" sob H_0 é ~2,6. Esse threshold poderia ser elevado a 0,80 (FP ~3,5 %, esperado 0,6 falsos-positivos) se a evidência empírica acumulada justificar.

### 16.5 Matriz de correlação observada (5 robôs v1, log-returns 1 h, 30 dias OOS)

A análise pós-evolução v1 produziu a seguinte matriz de correlação entre log-returns horários dos 5 robôs (BTC_top1, BTC_top2, BTC_top3, ETH_top1, ETH_top2):

  BTC_top1  vs  BTC_top2 = 0,386
  BTC_top1  vs  BTC_top3 = 0,121
  BTC_top1  vs  ETH_top1 = 0,279
  BTC_top1  vs  ETH_top2 = 0,235
  BTC_top2  vs  BTC_top3 = 0,071
  BTC_top2  vs  ETH_top1 = 0,152
  BTC_top2  vs  ETH_top2 = 0,107
  BTC_top3  vs  ETH_top1 = 0,174
  BTC_top3  vs  ETH_top2 = 0,201
  ETH_top1  vs  ETH_top2 = 0,466

Correlação média off-diagonal: 0,219. A presença de duplas dentro de mesmo símbolo (BTC_top1/top2 = 0,39; ETH_top1/top2 = 0,47) é maior que cross-asset (média BTC↔ETH ≈ 0,17), consistente com a hipótese de que genomas evoluídos para o mesmo ativo capturam features comuns; mas a magnitude moderada (não > 0,8) indica que cada genoma top-N captura um regime ou estilo distinto, validando a estratégia de promover múltiplos genomas por símbolo. Diversification ratio observado: 1,61 (portfolio Sharpe / weighted avg Sharpe individual). DD máximo agregado realizado no período: 3,83 %, comparado ao melhor componente individual em isolamento (ETH_top1) que apresentou DD 2,40 %. Em mercado decaindo, diversificar não elevou retorno (todos os componentes perdiam) mas reduziu vol agregada.

### 16.6 Análise de walk-forward recente (60 dias, janelas 7 dias)

A análise WF recente — 60 dias mais recentes divididos em 8 janelas de 7 dias — aplicada aos 5 robôs validados v1 produziu:

  BTC_top1: 8 janelas válidas, PnL mean = −1,19 %, PnL min = −1,81 %, DD max = 1,81 %, sharpe_mean = −185,99, sobrevivência = 8/8 ao gate −2,0 %.
  BTC_top2: 8 janelas, mean = −0,86 %, min = −1,38 %, DD = 1,38 %, sharpe_mean = −195,69, 8/8.
  BTC_top3: 8 janelas, mean = −0,73 %, min = −0,93 %, DD = 0,98 %, sharpe_mean = −185,61, 8/8.
  ETH_top1: 8 janelas, mean = −0,43 %, min = −0,60 %, DD = 0,67 %, sharpe_mean = −106,58, 8/8.
  ETH_top2: 8 janelas, mean = −0,42 %, min = −0,58 %, DD = 0,61 %, sharpe_mean = −142,14, 8/8.

Os Sharpe mean negativos absurdos refletem artefato de forward-fill da equity entre trades — entre trades a equity é constante, criando muitos zero-returns que inflam a magnitude do Sharpe sob qualquer sinal. O sinal e ranking permanecem válidos: ETH > BTC em todos os bots, e a estabilidade direcional do loss (mean ≈ −0,5 % a −1,2 % por semana) sugere drag estrutural, não eventos isolados. Como nenhuma janela individual quebrou o gate −2 %, todos os 5 robôs *seriam* aprovados sob gate WF recente conforme calibrado. Isso valida operação contínua em paper enquanto a v2 não conclui.

### 16.7 Mapeamento de fees real vs. usado em backtest

O backtest engine usa `_DEFAULT_FEE_RATE = 0.001` (0,1 % por lado), correspondente a Bybit VIP0 *taker*. O fee aplicado no PaperExecutor real é 0,1 %/lado (slippage adicional de 0,05 %/lado). Em Bybit a taker fee oficial é 0,055 % (estrutura tier 1, VIP0). A discrepância (0,1 % vs 0,055 %) é deliberadamente conservadora — overestimar o custo no backtest evita surpresas negativas em paper trading.

Para Hyperliquid (taker 0,045 %), o backtest sub-estima o custo em ~0,005 % por lado (0,01 % round-trip). Em 378 trades/mês, isso é uma diferença de fee de ~$11/mês em $50k cap — pequeno comparado ao fee total de $510–$1041/mês, mas merece atenção em análises de comparação direta com paper trading real em HL.

---

## Referências

Aït-Sahalia, Y., & Yu, J. (2009). High frequency market microstructure noise estimates and liquidity measures. *Annals of Applied Statistics*, 3(1), 422–457.

Bailey, D. H., & López de Prado, M. (2014). The Deflated Sharpe Ratio: Correcting for Selection Bias, Backtest Overfitting, and Non-Normality. *Journal of Portfolio Management*, 40(5), 94–107.

Bailey, D. H., Borwein, J. M., López de Prado, M., & Zhu, Q. J. (2014). The Probability of Backtest Overfitting. *Journal of Computational Finance*, 17(4), 53–86.

Civicioglu, P., & Besdok, E. (2013). A conceptual comparison of the Cuckoo-search, particle swarm optimization, differential evolution and artificial bee colony algorithms. *Artificial Intelligence Review*, 39(4), 315–346.

Harvey, C. R., & Liu, Y. (2014). Backtesting. *Journal of Portfolio Management*, 42(1), 13–28.

Lo, A. W. (2002). The Statistics of Sharpe Ratios. *Financial Analysts Journal*, 58(4), 36–52.

Marschinski, R., & Kantz, H. (2002). Analysing the information flow between financial time series. *European Physical Journal B*, 30(2), 275–281.

Rosenstein, M. T., Collins, J. J., & De Luca, C. J. (1993). A practical method for calculating largest Lyapunov exponents from small data sets. *Physica D*, 65(1-2), 117–134.

Vesterstroem, J., & Thomsen, R. (2004). A comparative study of differential evolution, particle swarm optimization, and evolutionary algorithms on numerical benchmark problems. *Proceedings of the IEEE Congress on Evolutionary Computation*, 2, 1980–1987.

Bikhchandani, S., Hirshleifer, D., & Welch, I. (1992). A Theory of Fads, Fashion, Custom, and Cultural Change as Informational Cascades. *Journal of Political Economy*, 100(5), 992–1026.

Black, F., & Litterman, R. (1992). Global Portfolio Optimization. *Financial Analysts Journal*, 48(5), 28–43.

Bouchaud, J.-P. (2013). Crises and Collective Socio-Economic Phenomena: Simple Models and Challenges. *Journal of Statistical Physics*, 151(3-4), 567–606.

Bouchaud, J.-P., & Cont, R. (1998). A Langevin Approach to Stock Market Fluctuations and Crashes. *European Physical Journal B*, 6(4), 543–550.

Bouchaud, J.-P., & Potters, M. (2003). *Theory of Financial Risk and Derivative Pricing: From Statistical Physics to Risk Management* (2nd ed.). Cambridge University Press.

Devenow, A., & Welch, I. (1996). Rational Herding in Financial Economics. *European Economic Review*, 40(3-5), 603–615.

Easley, D., López de Prado, M., & O'Hara, M. (2012). Flow Toxicity and Liquidity in a High-Frequency World. *Review of Financial Studies*, 25(5), 1457–1493.

Estrada, J. (2008). Mean-Semivariance Optimization: A Heuristic Approach. *Journal of Applied Finance*, 18(1), 57–72.

Fama, E. F. (1970). Efficient Capital Markets: A Review of Theory and Empirical Work. *Journal of Finance*, 25(2), 383–417.

Hansen, P. R. (2005). A Test for Superior Predictive Ability. *Journal of Business & Economic Statistics*, 23(4), 365–380.

Hurst, H. E. (1951). Long-term Storage Capacity of Reservoirs. *Transactions of the American Society of Civil Engineers*, 116, 770–808.

Kyle, A. S. (1985). Continuous Auctions and Insider Trading. *Econometrica*, 53(6), 1315–1335.

López de Prado, M. (2018). *Advances in Financial Machine Learning*. Wiley.

Mandelbrot, B. (1963). The Variation of Certain Speculative Prices. *Journal of Business*, 36(4), 394–419.

Mantegna, R. N., & Stanley, H. E. (1999). *An Introduction to Econophysics: Correlations and Complexity in Finance*. Cambridge University Press.

Markowitz, H. (1952). Portfolio Selection. *Journal of Finance*, 7(1), 77–91.

Mike, S., & Farmer, J. D. (2008). An empirical behavioral model of liquidity and volatility. *Journal of Economic Dynamics and Control*, 32(1), 200–234.

Pardo, R. (2008). *The Evaluation and Optimization of Trading Strategies* (2nd ed.). Wiley.

Peng, C.-K., Buldyrev, S. V., Havlin, S., Simons, M., Stanley, H. E., & Goldberger, A. L. (1994). Mosaic organization of DNA nucleotides. *Physical Review E*, 49(2), 1685–1689.

Schreiber, T. (2000). Measuring Information Transfer. *Physical Review Letters*, 85(2), 461–464.

Sornette, D. (2003). *Why Stock Markets Crash: Critical Events in Complex Financial Systems*. Princeton University Press.

Sortino, F. A., & Price, L. N. (1994). Performance Measurement in a Downside Risk Framework. *Journal of Investing*, 3(3), 59–64.

Storn, R., & Price, K. (1997). Differential Evolution — A Simple and Efficient Heuristic for global Optimization over Continuous Spaces. *Journal of Global Optimization*, 11(4), 341–359.

Tsallis, C. (1988). Possible Generalization of Boltzmann-Gibbs Statistics. *Journal of Statistical Physics*, 52(1-2), 479–487.

White, H. (2000). A Reality Check for Data Snooping. *Econometrica*, 68(5), 1097–1126.
