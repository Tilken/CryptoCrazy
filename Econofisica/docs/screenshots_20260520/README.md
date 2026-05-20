# Screenshots do Dashboard — 2026-05-20 (turno noturno Claude)

**Capturados via Chrome MCP + html2canvas + receiver HTTP local.** Backend e frontend foram startados nesta sessão (estavam offline há 4 dias).

Os 10 PNGs neste diretório documentam o estado VAZIO do sistema após o reset total de 2026-05-15 18:36 e os 4 dias de paralisação que se seguiram.

## Resumo visual

| # | Arquivo | URL | O que mostra |
|---|---|---|---|
| 1 | `01_dashboard_home.png` | `/dashboard` | **Capital $0 · Robôs Ativos 0 · Posições 0**. Header: "Alertas de risco: Fragilidade Ising 65% — efeito manada detectado". Barras "FRAGILIDADE ISING (TEMPO REAL)" mostram BTC 67% / ETH 64% / SOL 64% / BNB 66% / XRP 64% / ADA 63% — **TODAS CRITICAL**. Painel "REGIME DOMINANTE: 65% — REGIME CRÍTICO, Proteja posições". Lista de robôs: "Nenhum robô criado ainda". Backend healthy (13ms ping, ROBÔS ATIVOS: 0). |
| 2 | `02_robots_empty.png` | `/robots` | "Gerenciar Robôs / Robôs de Trading". Centro: "Nenhum robô criado. Clique em '+ Novo Robô' para começar." Confirma DB vazio. |
| 3 | `03_evolution_idle.png` | `/evolution` | "Evolution Engine" form pronto. Defaults: BTCUSDT, MULTI-TF (15m/1h/4h), 365 dias, POP 80, GEN 60. Botão "Iniciar Evolução" disponível. Nenhuma evolução em andamento. |
| 4 | `04_portfolio_empty.png` | `/portfolio` | "Arquiteto de Portfolio · Portfolios Salvos (0). Nenhum portfolio salvo. Crie um novo portfolio na aba 'Criar Novo'." |
| 5 | `05_assets_sync_status.png` | `/assets` (viewport 1) | **PRINCIPAL ALEGRIA**: top 6 ativos sincronizados — BTCUSDT (211k candles / 732.6d), ETHUSDT (155k / 538.2d), SOLUSDT (208k / 722.2d), BNBUSDT (210.5k / 730.7d), XRPUSDT (208k / 722.2d), ADAUSDT (208k / 722.2d). **DADOS SUFICIENTES PARA RE-EVOLUÇÃO 365d** quando Felipe quiser disparar. DOGE/AVAX/DOT também visíveis no rodapé (SINCRONIZADO). |
| 5b | `05b_assets_FULL_with_all_coins.png` | `/assets` (full) | Mesma página renderizada full-height (911px). Mostra todos os 9 cards visíveis. |
| 6 | `06_strategies_library_empty.png` | `/library` | "Biblioteca de Estratégias · 0 GENOMAS SALVOS · Nenhuma estratégia encontrada com os filtros atuais." Confirma `strategy_genomes` table vazia. |
| 7 | `07_backtest_form.png` | `/backtest` | Form de backtest configurável (Sintético / Pré-evoluído). Form pronto, sem resultados. |
| 8 | `08_alpha_factory.png` | `/alpha-factory` | Tela inicial da Alpha Factory (placeholder). |
| 9 | `09_econophysics_lab_lppls.png` | `/econophysics` | "Econophysics Lab — LPPLS Bubble Detection". Documentação visível, instrução para selecionar ativo e analisar. |

## Observações cruciais que os screenshots evidenciam

**1. Dados de mercado ESTÃO em cache (screenshot 5/5b).** Os 6 alvos de re-evolução (BTC/ETH/SOL/BNB/XRP/ADA) têm 365+ dias de histórico 5m. ETHUSDT é o menor (155k candles ≈ 538d) — ainda suficiente. Esse é o material que falta puxar; só falta rodar evolução.

**2. Sistema literalmente vazio (screenshots 1, 2, 4, 6).** Capital $0, robôs 0, portfolios 0, genomas 0. Reset total de 2026-05-15 18:36 nunca foi seguido por uma evolução completa pós-fix.

**3. Alerta Ising crítico em TEMPO REAL (screenshot 1).** Todos os 6 ativos com `fragilidade Ising ≥ 63%` → manada generalizada. Em termos do scorer corrigido, isso significa `f_ising` muito negativo → `w_ising_chi` (positivo, evoluído ~0.5–1.9 nos genomas) penaliza a abertura de posições. **Conveniente:** se um robô fosse aberto agora, o filtro de regime + chop filter + ising bloqueariam a maioria dos sinais. Mas é também sinal de mercado tenso — bom motivo extra para Felipe não ligar paper trading sem deliberar.

**4. Backend healthy (badge inferior esquerdo do screenshot 1).** 13ms ping, WebSocket ativo. Não havia bug travando o sistema — só estava desligado.

## Recapturar / atualizar

Estes prints foram gerados via injeção JS de `html2canvas` na página em execução. Para recapturar:

```bash
# 1. Backend + frontend devem estar rodando (já estão; ver RELATORIO_NOITE_20260520.md)
# 2. Re-iniciar o receiver local:
cd C:/Users/tilke/OneDrive/Documents/CryptoCrazy/Econofisica
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe docs/screenshots_20260520/_receiver.py 8765

# 3. Abrir o dashboard no Chrome (login com SECRET_KEY do .env), e em DevTools console:
const s = document.createElement('script');
s.src = 'https://cdnjs.cloudflare.com/ajax/libs/html2canvas/1.4.1/html2canvas.min.js';
document.head.appendChild(s);
s.onload = async () => {
  const c = await html2canvas(document.body, {logging:false, scale:1});
  const b = await new Promise(r => c.toBlob(r, 'image/png'));
  const fd = new FormData(); fd.append('file', b, 'manual_capture.png');
  const r = await fetch('http://127.0.0.1:8765/upload', {method:'POST', body:fd});
  console.log(await r.text());
};
```

Os PNGs caem em `docs/screenshots_20260520/inbound/` por padrão (este script salvou via `mv` para o root do dir).
