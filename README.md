# Quantitative Research & Statistical Validation Framework

Ecossistema modular de pesquisa quantitativa, backtesting determinístico e **validação estatística anti-overfitting** aplicado a séries temporais financeiras (mercados líquidos de criptoativos, com arquitetura desacoplada pronta para B3).

O foco central do repositório não é apenas gerar sinais, mas **submeter hipóteses a uma régua estatística rigorosa fora da amostra (*Out-of-Time*)** — controlando *data leakage*, viés de seleção por múltiplos testes (*multiple testing*) e custos reais de execução antes de aprovar qualquer modelo.

---

## Princípios Metodológicos

- **Separação estrita In-Sample / Out-of-Time (`HoldoutVault` & `HOLDOUT_LOCK.md`):** janela de holdout trancada para leitura única, sem vazamento de parâmetros ou seleção posterior.
- **Validação Anti-Overfitting:**
  - **CPCV** (*Combinatorial Purged Cross-Validation*) com *purging* de blocos temporais.
  - **PBO** (*Probability of Backtest Overfitting*) e **Walk-Forward** real.
  - **DSR** (*Deflated Sharpe Ratio*) com contador global de *trials* (`n_trials`) para corrigir o viés de múltiplas hipóteses.
  - **Reality Check (RC)** e teste de sinal binomial sobre resultados fora da amostra.
- **Custos Realistas:** simulação líquida de taxas *maker/taker*, *slippage* penalizado e *funding* histórico real.
- **Execução 100% Determinística:** código Python reproduzível e coberto por testes automatizados (`pytest`).

---

## Resultados Empíricos em Holdout Trancado (181 dias OOT)

Em uma busca sistemática de **9.392 hipóteses** em 10 ativos líquidos (`BTC, ETH, SOL, BNB, XRP, ADA, DOGE, AVAX, LINK, DOT`), avaliadas no holdout trancado (`2026-04-01 → 2026-09-29`, líquido de taxas, slippage e funding real):

| Família de Estratégia | Positivos no Holdout | Sharpe Mediano (OOT) | Conclusão Estatística |
|---|---:|---:|---|
| **Carry / Funding Arb** | **9 / 10 símbolos** | **+7,30** | Sobrevive fora da amostra ($p = 0{,}0107$) |
| **Direcionais (agregado)** | 3 / 12 finalistas | −0,85 | Reprovadas ($p = 0{,}981$; ruído estatístico) |
| **Genomas Evolutivos (v3)** | 0 / 7 finalistas | −3,17 | Reprovados na régua CPCV / PBO / DSR / RC |

**Achados principais:**
- **Envelope de ruído (*multiple testing*):** com `n_trials = 9.200`, o máximo Sharpe esperado sob $H_0$ na janela de 181 dias é ~5,97 (régua DSR 95% = 8,32) — evidenciando por que otimizações sem correção de múltiplos testes produzem falsos positivos.
- **Degradação IS → OOT:** entre as estratégias direcionais selecionadas pelo melhor desempenho in-sample, $\text{corr}(\text{Sharpe IS}, \text{Sharpe OOT}) = -0{,}622$ — selecionar pelo maior Sharpe in-sample **anti-prediz** o resultado fora da amostra.

Relatórios completos:
- [Relatório Semana 2 — Busca Larga & Holdout Trancado](Econofisica/docs/RELATORIO_SEMANA2_BUSCA_LARGA_20260929.md)
- [Relatório Leva v3 — Validação com Régua Corrigida](Econofisica/docs/RELATORIO_V3_HOLDOUT_20260929.md)

---

## Arquitetura do Repositório

```text
├── quant_core/       # Motor quant modular, determinístico e testado (HoldoutVault, CPCV, PBO, DSR)
├── Econofisica/      # Laboratório de pesquisa, features de microestrutura/econofísica e relatórios OOT
├── CryptoQuant/      # Backtester vetorizado, evolução diferencial, análise de rejeição e API/UI
└── Felipool/         # Otimizador de liquidez on-chain com simulação de Monte Carlo
```

### Destaques Técnicos

- **`quant_core/`**: pacote Python (`pyproject.toml`, `src/quant_core/`, `configs/`, `tests/`) com contratos de domínio desacoplados de exchange, `ParquetDataStore`, auditoria/reconciliação de séries históricas, `HoldoutVault` imutável e suíte de testes unitários offline.
- **`Econofisica/`**: pipeline de validação estatística (`CPCV`, `PBO`, `DSR`, `Reality Check`), controle de *degrees of freedom* e relatórios auditáveis de experimentos.
- **`CryptoQuant/`**: engine de simulação rápida, análise de motivos de rejeição estatística e painel de acompanhamento.

---

## Como Executar os Testes (`quant_core`)

```bash
cd quant_core
pip install -e .
pytest
```
