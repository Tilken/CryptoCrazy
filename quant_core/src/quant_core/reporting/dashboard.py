"""Self-contained Interactive HTML Dashboard (IS/OOS Equity, Trade Markers, Monte Carlo, Gates, Portfolio).

Generates a single zero-build HTML file opening directly in any browser with
interactive Plotly charts:
* Strategy selector with PASS/FAIL badges and key OOS KPIs
* In-Sample vs Stitched Walk-Forward OOS equity curve + Drawdown + Trade markers
* Monte Carlo Fan Chart (P5/P25/P50/P75/P95 + simulated trajectories) & terminal return histogram
* Anti-Overfitting Gate Matrix (Causality, WFA, CPCV, PBO, Stability, Cost Stress, DSR, Bootstrap, MC, Regimes)
* Bull / Bear / Sideways OOS regime chart
* Searchable Trade Log table
* Multi-Strategy Portfolio tab: Equity curves (Equal/Inv-Vol/Risk Parity/HRP), Real Correlation Heatmap,
  Weight vs Marginal Risk Contribution (MRC), and Portfolio Monte Carlo.
"""

from __future__ import annotations

import json
from typing import Any

from .paper_view import load_paper_trading_payload


def render_dashboard_html(payload: dict[str, Any]) -> str:
    enriched = dict(payload)
    if "paper_trading" not in enriched or enriched["paper_trading"] is None:
        enriched["paper_trading"] = load_paper_trading_payload()
    data_json = json.dumps(enriched, default=str).replace("</", "<\\/")
    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>quant_core — Painel de Pesquisa & Robustez ({payload.get('run_id', '')})</title>
  <script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
  <style>
    :root {{
      --bg: #0b0f17;
      --panel: #131926;
      --panel-2: #192132;
      --border: #253047;
      --text: #e6edf7;
      --muted: #8fa1bf;
      --green: #10b981;
      --red: #ef4444;
      --amber: #f59e0b;
      --blue: #3b82f6;
      --purple: #8b5cf6;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, sans-serif;
      background: var(--bg); color: var(--text); line-height: 1.45;
    }}
    header {{
      background: var(--panel); border-bottom: 1px solid var(--border);
      padding: 16px 24px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;
    }}
    .brand {{ font-size: 1.2rem; font-weight: 700; letter-spacing: 0.3px; }}
    .brand span {{ color: var(--green); }}
    .lock-badge {{
      background: rgba(16,185,129,0.14); border: 1px solid rgba(16,185,129,0.45);
      color: #6ee7b7; padding: 5px 11px; border-radius: 999px; font-size: 0.82rem; font-weight: 600;
    }}
    .hdr-actions {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
    .btn-primary {{
      background: linear-gradient(135deg, #2563eb, #10b981); color: #fff; border: none;
      padding: 8px 15px; border-radius: 8px; font-size: 0.86rem; font-weight: 700;
      cursor: pointer; transition: opacity 0.15s, transform 0.1s;
    }}
    .btn-primary:hover {{ opacity: 0.92; }}
    .btn-primary:disabled {{ opacity: 0.5; cursor: not-allowed; }}
    .btn-ghost {{
      background: var(--panel-2); color: var(--text); border: 1px solid var(--border);
      padding: 7px 12px; border-radius: 8px; font-size: 0.82rem; font-weight: 600; cursor: pointer;
    }}
    .runner-drawer {{
      background: #101726; border: 1px solid #2b3b5c; border-radius: 10px;
      padding: 16px 18px; margin-bottom: 16px;
    }}
    .runner-row {{ display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-end; }}
    .field {{ display: flex; flex-direction: column; gap: 4px; font-size: 0.78rem; color: var(--muted); }}
    .field select, .field input {{
      background: var(--panel-2); color: var(--text); border: 1px solid var(--border);
      border-radius: 6px; padding: 6px 10px; font-size: 0.84rem;
    }}
    pre.live-log {{
      margin: 12px 0 0; padding: 10px 12px; background: #070a10; border: 1px solid var(--border);
      border-radius: 8px; color: #a7f3d0; font-size: 0.77rem; max-height: 220px; overflow-y: auto;
      white-space: pre-wrap; font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
    }}
    .tabs {{
      display: flex; gap: 8px; padding: 12px 24px 0; border-bottom: 1px solid var(--border);
      background: var(--panel);
    }}
    .tab-btn {{
      background: transparent; border: none; color: var(--muted); padding: 10px 18px;
      font-size: 0.92rem; font-weight: 600; cursor: pointer; border-bottom: 2px solid transparent;
    }}
    .tab-btn.active {{ color: var(--text); border-bottom-color: var(--blue); }}
    .container {{ max-width: 1520px; margin: 0 auto; padding: 18px 24px 48px; }}
    .kpi-grid {{
      display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 12px; margin-bottom: 18px;
    }}
    .kpi {{
      background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px;
    }}
    .kpi .lbl {{ font-size: 0.76rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.5px; }}
    .kpi .val {{ font-size: 1.45rem; font-weight: 700; margin-top: 4px; }}
    .kpi .sub {{ font-size: 0.78rem; color: var(--muted); margin-top: 2px; }}
    .layout {{ display: grid; grid-template-columns: 330px 1fr; gap: 18px; align-items: start; }}
    @media (max-width: 1020px) {{ .layout {{ grid-template-columns: 1fr; }} }}
    .sidebar {{
      background: var(--panel); border: 1px solid var(--border); border-radius: 10px;
      overflow: hidden; max-height: calc(100vh - 160px); overflow-y: auto; position: sticky; top: 14px;
    }}
    .sidebar-head {{
      padding: 12px 14px; font-size: 0.82rem; font-weight: 700; color: var(--muted);
      border-bottom: 1px solid var(--border); text-transform: uppercase; letter-spacing: 0.5px;
    }}
    .strat-item {{
      padding: 11px 14px; border-bottom: 1px solid rgba(37,48,71,0.6); cursor: pointer;
      transition: background 0.12s;
    }}
    .strat-item:hover {{ background: var(--panel-2); }}
    .strat-item.active {{ background: #1d2a44; border-left: 3px solid var(--blue); }}
    .strat-top {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
    .strat-name {{ font-weight: 600; font-size: 0.88rem; word-break: break-word; }}
    .strat-meta {{ font-size: 0.76rem; color: var(--muted); margin-top: 4px; display: flex; justify-content: space-between; }}
    .pill {{
      font-size: 0.7rem; font-weight: 700; padding: 2px 8px; border-radius: 999px; text-transform: uppercase;
    }}
    .pill.pass {{ background: rgba(16,185,129,0.18); color: #6ee7b7; border: 1px solid rgba(16,185,129,0.4); }}
    .pill.alpha {{ background: rgba(59,130,246,0.20); color: #93c5fd; border: 1px solid rgba(59,130,246,0.5); }}
    .pill.fail {{ background: rgba(239,68,68,0.15); color: #fca5a5; border: 1px solid rgba(239,68,68,0.35); }}
    .btn-danger {{
      background: rgba(239,68,68,0.22); color: #fecaca; border: 1px solid rgba(239,68,68,0.55);
      padding: 8px 14px; border-radius: 8px; font-size: 0.84rem; font-weight: 700; cursor: pointer;
    }}
    .btn-danger:hover {{ background: rgba(239,68,68,0.35); }}
    .card {{
      background: var(--panel); border: 1px solid var(--border); border-radius: 10px;
      padding: 16px 18px; margin-bottom: 16px;
    }}
    .card h3 {{ margin: 0 0 10px; font-size: 1rem; font-weight: 650; display: flex; justify-content: space-between; align-items: center; }}
    .card h3 small {{ font-weight: 400; color: var(--muted); font-size: 0.8rem; }}
    .two-col {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
    @media (max-width: 1180px) {{ .two-col {{ grid-template-columns: 1fr; }} }}
    .gates-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(175px, 1fr)); gap: 8px; }}
    .gate-box {{
      padding: 8px 10px; border-radius: 8px; font-size: 0.8rem; display: flex; justify-content: space-between; align-items: center;
      border: 1px solid var(--border); background: var(--panel-2);
    }}
    .gate-box.ok {{ border-color: rgba(16,185,129,0.45); }}
    .gate-box.bad {{ border-color: rgba(239,68,68,0.45); }}
    .reasons {{ margin-top: 10px; padding: 10px 12px; background: rgba(239,68,68,0.08); border: 1px solid rgba(239,68,68,0.25); border-radius: 8px; font-size: 0.82rem; color: #fecaca; }}
    .reasons ul {{ margin: 4px 0 0; padding-left: 18px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.82rem; }}
    th, td {{ padding: 8px 10px; border-bottom: 1px solid var(--border); text-align: left; }}
    th {{ color: var(--muted); font-weight: 600; background: var(--panel-2); position: sticky; top: 0; }}
    .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
    .pos {{ color: var(--green); }}
    .neg {{ color: var(--red); }}
    .table-wrap {{ max-height: 360px; overflow-y: auto; border: 1px solid var(--border); border-radius: 8px; }}
    .filter-bar {{ display: flex; gap: 10px; margin-bottom: 10px; align-items: center; }}
    input.search {{
      background: var(--panel-2); border: 1px solid var(--border); color: var(--text);
      padding: 6px 10px; border-radius: 6px; font-size: 0.84rem; width: 220px;
    }}
    .hidden {{ display: none; }}
    .chart {{ width: 100%; min-height: 360px; }}
    .chart-sm {{ width: 100%; min-height: 290px; }}
  </style>
</head>
<body>
  <header>
    <div>
      <div class="brand">quant<span>_core</span> · Painel de Validação Anti-Overfitting</div>
      <div style="font-size:0.8rem;color:var(--muted)" id="subtitle"></div>
    </div>
    <div class="hdr-actions">
      <div class="lock-badge" id="lock-badge">Holdout Virgem LOCKED</div>
      <select id="run-switcher" class="btn-ghost hidden" onchange="if(this.value) window.location.href='/' + this.value" title="Trocar relatório"></select>
      <button class="btn-primary" id="btn-open-runner" onclick="toggleRunnerDrawer()">▶ Gerar Novas Estratégias</button>
    </div>
  </header>

  <div class="tabs">
    <button class="tab-btn active" onclick="switchTab('strategies', this)">1. Estratégias (IS/OOS, Trades &amp; Monte Carlo)</button>
    <button class="tab-btn" onclick="switchTab('portfolio', this)">2. Carteira Multi-Estratégia (Correlação, HRP &amp; MRC)</button>
    <button class="tab-btn" onclick="switchTab('paper', this)">3. Paper Trading &amp; Holdout Virgem</button>
  </div>

  <div class="container">
    <div id="runner-drawer" class="runner-drawer hidden">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
        <strong>Motor de Pesquisa &amp; Geração de Estratégias (100% RESEARCH — Holdout Virgem Trancado)</strong>
        <span id="job-status-pill" class="pill pass">IDLE</span>
      </div>
      <div class="runner-row">
        <label class="field">Campanha
          <select id="run-mode" onchange="onRunModeChange()">
            <option value="gpu_factory" selected>🏭 Fábrica Composicional GPU (35 Moedas · 10.000+ Combinações · Tempo ou Contínuo)</option>
            <option value="discovery_gpu">🚀 Catálogo GPU Rápido — 14 Famílias Base (~2 min)</option>
            <option value="round4">Rodada 4 — 6 Anos (2020–2026) Fatores 1d + Carry PM Diário</option>
            <option value="round5">Rodada 5 — Vol-Targeting Ex-Ante 1d + Carry PM Diário</option>
            <option value="overnight">Overnight Legado — 15 moedas individuais</option>
          </select>
        </label>
        <label class="field" id="dur-mode-wrap">Modo de Duração
          <select id="run-continuous-mode" onchange="onContinuousToggle()">
            <option value="timed" selected>⏱️ Tempo Definido (Minutos)</option>
            <option value="continuous">♾️ Contínuo (até clicar em Parar)</option>
          </select>
        </label>
        <label class="field" id="dur-input-wrap">Duração (minutos)
          <div style="display:flex;gap:4px;align-items:center;">
            <input id="run-duration" type="number" value="30" min="1" max="2880" step="5" style="width:78px" />
            <button type="button" class="btn-ghost" style="padding:5px 7px;font-size:0.74rem;" onclick="setDurPreset(15)">15m</button>
            <button type="button" class="btn-ghost" style="padding:5px 7px;font-size:0.74rem;" onclick="setDurPreset(60)">1h</button>
            <button type="button" class="btn-ghost" style="padding:5px 7px;font-size:0.74rem;" onclick="setDurPreset(240)">4h</button>
            <button type="button" class="btn-ghost" style="padding:5px 7px;font-size:0.74rem;" onclick="setDurPreset(480)">8h</button>
          </div>
        </label>
        <label class="field">Timeframes
          <select id="run-tfs">
            <option value="1d,4h" selected>1d + 4h (Recomendado)</option>
            <option value="1d">Apenas 1d</option>
            <option value="4h">Apenas 4h</option>
          </select>
        </label>
        <label class="field">Exchange
          <select id="run-exchange">
            <option value="binance" selected>Binance (35 pares Perp+Spot+Funding)</option>
            <option value="bybit">Bybit (Perp+Funding+OI)</option>
          </select>
        </label>
        <label class="field">Bootstrap / MC
          <input id="run-bootstrap" type="number" value="500" min="100" max="2000" step="100" style="width:85px" />
        </label>
        <label class="field" style="flex-direction:row;align-items:center;gap:6px;padding-bottom:6px;cursor:pointer;">
          <input id="run-sync" type="checkbox" /> Sync 30d
        </label>
        <label class="field" id="reset-wrap" style="flex-direction:row;align-items:center;gap:6px;padding-bottom:6px;cursor:pointer;" title="Limpa o ranking acumulado anterior">
          <input id="run-reset" type="checkbox" /> Resetar fila
        </label>
        <button class="btn-primary" id="btn-launch-run" onclick="launchResearch()">▶ Iniciar Pesquisa</button>
        <button class="btn-danger hidden" id="btn-stop-run" onclick="stopResearch()">⏹ Parar (Salvar Parciais)</button>
        <button class="btn-ghost" onclick="window.location.href='/dashboard_latest.html?t='+Date.now()" title="Recarregar último checkpoint salvo">🔄 Ver Parciais</button>
        <button class="btn-ghost" onclick="toggleRunnerDrawer()">Fechar</button>
      </div>
      <div id="runner-notice" style="font-size:0.8rem;color:var(--amber);margin-top:8px;" class="hidden"></div>
      <pre id="live-log" class="live-log hidden"></pre>
    </div>

    <div class="kpi-grid" id="top-kpis"></div>

    <!-- TAB 1: STRATEGIES -->
    <div id="tab-strategies">
      <div class="layout">
        <div class="sidebar">
          <div class="sidebar-head">Estratégias Avaliadas (filtrar por Capital / Status)</div>
          <div style="padding:10px 12px;border-bottom:1px solid var(--border);display:flex;flex-direction:column;gap:8px;">
            <select id="cap-tier-filter" onchange="renderSidebar()" style="background:var(--panel-2);color:var(--text);border:1px solid var(--border);border-radius:6px;padding:6px 8px;font-size:0.82rem;">
              <option value="ALL">Todas as faixas e perfis</option>
              <option value="APPROVED_ALL">🟢+🔵 Todas Aprovadas (Ouro + Alfa)</option>
              <option value="GOLD">🟢 Apenas Ouro (100% Gates — Arbitragem)</option>
              <option value="ALPHA">🔵 Apenas Alfa (Direcional / Long-Short)</option>
              <option value="$100_APPROVED">💵✅ Aprovadas (Ouro/Alfa) Viáveis p/ $100</option>
              <option value="$100">💵 Todas Viáveis p/ $100 (Micro/Seed)</option>
              <option value="$1000">💰 Viáveis p/ $1.000</option>
              <option value="$10000">🏦 Viáveis p/ $10.000</option>
              <option value="$100000">🏛️ Viáveis p/ $100.000</option>
            </select>
            <input type="text" id="strat-search" placeholder="Buscar família, moeda ou nome..." oninput="renderSidebar()" style="background:var(--panel-2);color:var(--text);border:1px solid var(--border);border-radius:6px;padding:6px 8px;font-size:0.82rem;width:100%;" />
          </div>
          <div id="strat-list"></div>
        </div>
        <div>
          <div class="card">
            <h3><span id="sel-title">-</span> <small id="sel-params"></small></h3>
            <div class="kpi-grid" id="sel-kpis" style="margin-bottom:0"></div>
          </div>

          <div class="card" id="cap-tiers-card">
            <h3>Viabilidade por Faixa de Capital ($100 · $1.000 · $10.000 · $100.000) <small>Lote mínimo Binance, quantização e impacto</small></h3>
            <div class="table-wrap" id="cap-tiers-wrap"></div>
          </div>

          <div class="card">
            <h3>Curva de Equity: In-Sample vs. Walk-Forward OOS + Trades <small>linha tracejada = início do WFA OOS</small></h3>
            <div id="chart-equity" class="chart"></div>
            <div id="chart-dd" style="width:100%;min-height:170px;margin-top:6px;"></div>
          </div>

          <div class="two-col">
            <div class="card">
              <h3>Teste de Monte Carlo (OOS — Jitter de Custo + 5% Trade Skip) <small id="mc-meta"></small></h3>
              <div id="chart-mc-fan" class="chart-sm"></div>
            </div>
            <div class="card">
              <h3>Distribuição de Retorno Terminal (Monte Carlo) <small id="mc-stats"></small></h3>
              <div id="chart-mc-hist" class="chart-sm"></div>
            </div>
          </div>

          <div class="two-col">
            <div class="card">
              <h3>Gates Anti-Overfitting &amp; Estresse de Custos <small id="cost-stress-meta"></small></h3>
              <div class="gates-grid" id="gates-grid"></div>
              <div class="reasons hidden" id="rejection-box"></div>
            </div>
            <div class="card">
              <h3>Desempenho OOS por Regime Causal (Alta / Baixa / Lateral)</h3>
              <div id="chart-regimes" class="chart-sm"></div>
            </div>
          </div>

          <div class="card">
            <h3>Log de Trades da Configuração Selecionada <small id="trades-count"></small></h3>
            <div class="filter-bar">
              <input type="text" class="search" id="trade-filter" placeholder="Filtrar ativo ou lado (ex: BTC, long)..." oninput="renderTradesTable()" />
            </div>
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Ativo</th><th>Lado</th><th>Entrada (UTC)</th><th>Saída (UTC)</th>
                    <th class="num">Preço In</th><th class="num">Preço Out</th><th class="num">Barras</th><th class="num">Retorno Líq %</th>
                  </tr>
                </thead>
                <tbody id="trades-tbody"></tbody>
              </table>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- TAB 2: PORTFOLIO -->
    <div id="tab-portfolio" class="hidden">
      <div class="card">
        <h3>Comparativo de Carteira Multi-Estratégia (Vol Target 15%) <small id="port-mode-label"></small></h3>
        <div id="port-table-wrap"></div>
      </div>
      <div class="card">
        <h3>Curvas de Equity OOS da Carteira (Equal vs. Inv-Vol vs. Risk Parity vs. HRP)</h3>
        <div id="chart-port-eq" class="chart"></div>
      </div>
      <div class="two-col">
        <div class="card">
          <h3>Matriz de Correlação Real (Retornos Diários OOS)</h3>
          <div id="chart-port-corr" class="chart-sm"></div>
        </div>
        <div class="card">
          <h3>Alocação HRP: Peso % vs. Contribuição Marginal ao Risco (MRC %)</h3>
          <div id="chart-port-mrc" class="chart-sm"></div>
        </div>
      </div>
      <div class="card">
        <h3>Monte Carlo da Carteira HRP Combinada (500 simulações) <small id="port-mc-meta"></small></h3>
        <div id="chart-port-mc" class="chart-sm"></div>
      </div>
    </div>

    <!-- TAB 3: PAPER TRADING & VIRGIN HOLDOUT -->
    <div id="tab-paper" class="hidden">
      <div class="card">
        <h3>
          <span>Execução Determinística — Paper Trading Ao Vivo (Zero LLM no Caminho Crítico)</span>
          <small id="paper-last-updated"></small>
        </h3>
        <div class="runner-row" style="margin-bottom:12px;">
          <label class="field">Livro de Paper Trading
            <select id="paper-book-select" onchange="selectPaperBook(this.value)"></select>
          </label>
          <label class="field" style="flex-direction:row;align-items:center;gap:6px;padding-bottom:6px;cursor:pointer;">
            <input id="paper-sync-check" type="checkbox" checked /> Sync 7d Binance antes
          </label>
          <button class="btn-primary" id="btn-paper-step" onclick="runPaperStep()">▶ Executar Step Diário (Approved Carry PM)</button>
          <button class="btn-ghost" onclick="refreshPaperTrading(true)">↻ Atualizar</button>
        </div>
        <div id="paper-notice" style="font-size:0.82rem;color:var(--amber);margin-bottom:10px;" class="hidden"></div>
        <div class="kpi-grid" id="paper-kpis" style="margin-bottom:0"></div>
      </div>

      <div class="card">
        <h3>Curva de Equity &amp; Drawdown HWM (Paper Trading) <small id="paper-curve-meta"></small></h3>
        <div id="chart-paper-eq" class="chart"></div>
        <div id="chart-paper-dd" style="width:100%;min-height:165px;margin-top:6px;"></div>
      </div>

      <div class="two-col">
        <div class="card">
          <h3>Posições Abertas <small id="paper-pos-count"></small></h3>
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Ativo</th><th>Mercado</th><th class="num">Qtd</th><th class="num">Preço Médio</th>
                  <th class="num">Mark</th><th class="num">Notional $</th><th class="num">PnL Aberto $</th>
                </tr>
              </thead>
              <tbody id="paper-pos-tbody"></tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <h3>Histórico de Fills / Ordens Executadas <small id="paper-fills-count"></small></h3>
          <div class="filter-bar">
            <input type="text" class="search" id="paper-fill-filter" placeholder="Filtrar ativo, mercado ou lado..." oninput="renderPaperFillsTable()" />
          </div>
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Data (UTC)</th><th>Ativo</th><th>Mkt</th><th>Lado</th><th class="num">Qtd</th>
                  <th class="num">Preço</th><th class="num">Notional $</th><th class="num">Taxa $</th><th class="num">PnL Real $</th>
                </tr>
              </thead>
              <tbody id="paper-fills-tbody"></tbody>
            </table>
          </div>
        </div>
      </div>

      <div class="card">
        <h3>Veredito do Holdout Virgem &amp; Governança do HoldoutVault <small id="holdout-eval-meta"></small></h3>
        <div id="holdout-eval-wrap"></div>
      </div>
    </div>
  </div>

<script>
const DATA = {data_json};
const REPORTS = (DATA.reports || []).slice().sort((a, b) => {{
  const rankOf = r => r.passed ? 2 : (r.passed_alpha ? 1 : 0);
  if (rankOf(a) !== rankOf(b)) return rankOf(b) - rankOf(a);
  const sa = (a.wfa && a.wfa.stitched_oos_sharpe) || -999;
  const sb = (b.wfa && b.wfa.stitched_oos_sharpe) || -999;
  return sb - sa;
}});

let CURRENT = REPORTS[0] || null;
const PLOT_BG = "#131926";
const GRID_COL = "#243047";
const FONT_COL = "#dbe4f3";

function fmtPct(v, d=2) {{ return (v === null || v === undefined || isNaN(v)) ? "-" : (v >= 0 ? "+" : "") + Number(v).toFixed(d) + "%"; }}
function fmtNum(v, d=2) {{ return (v === null || v === undefined || isNaN(v)) ? "-" : Number(v).toFixed(d); }}

function switchTab(tab, btn) {{
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  document.getElementById('tab-strategies').classList.toggle('hidden', tab !== 'strategies');
  document.getElementById('tab-portfolio').classList.toggle('hidden', tab !== 'portfolio');
  document.getElementById('tab-paper').classList.toggle('hidden', tab !== 'paper');
  if (tab === 'portfolio') renderPortfolio();
  if (tab === 'paper') {{ renderPaperTrading(); refreshPaperTrading(false); }}
}}

function initHeader() {{
  document.getElementById('subtitle').textContent =
    `Run ${{DATA.run_id}} · Gerado em ${{DATA.generated_at_utc}} · Exchange: ${{DATA.exchange}} · Tempo: ${{DATA.elapsed_s}}s`;
  document.getElementById('lock-badge').textContent =
    `RESEARCH <= ${{DATA.train_end_utc}} · Holdout Virgem LOCKED`;

  const bestWfa = REPORTS.length ? Math.max(...REPORTS.map(r => (r.wfa && r.wfa.stitched_oos_sharpe) || -99)) : 0;
  const hw = DATA.hardware_backend || {{}};
  const cts = DATA.capital_tier_summary || {{}};
  const nGold = DATA.n_passed ?? REPORTS.filter(r => r.passed).length;
  const nAlpha = DATA.n_passed_alpha ?? REPORTS.filter(r => r.passed_alpha && !r.passed).length;
  const c100Count = (cts["$100"] && cts["$100"].viable_total) ?? REPORTS.filter(r => r.capital_tiers && r.capital_tiers["$100"] && r.capital_tiers["$100"].viable).length;
  const c100Pass = (cts["$100"] && cts["$100"].passed_and_viable) ?? REPORTS.filter(r => (r.passed || r.passed_alpha) && r.capital_tiers && r.capital_tiers["$100"] && r.capital_tiers["$100"].viable).length;
  document.getElementById('top-kpis').innerHTML = `
    <div class="kpi"><div class="lbl">Aprovadas (Ouro + Alfa)</div><div class="val ${{(nGold+nAlpha)>0?'pos':''}}">${{nGold + nAlpha}} <span style="font-size:0.9rem;color:var(--muted)">(${{nGold}} Ouro · ${{nAlpha}} Alfa)</span></div><div class="sub">De ${{DATA.n_total}} avaliadas no ranking</div></div>
    <div class="kpi"><div class="lbl">Viáveis p/ $100 USD</div><div class="val ${{c100Count>0?'pos':''}}">${{c100Count}} <span style="font-size:0.88rem;color:#93c5fd">(${{c100Pass}} aprov.)</span></div><div class="sub">Respeita MIN_NOTIONAL Binance</div></div>
    <div class="kpi"><div class="lbl">Trials da Sessão</div><div class="val">${{DATA.round2_trials}}</div><div class="sub">Acumulado global: ${{DATA.cumulative_trials}}</div></div>
    <div class="kpi"><div class="lbl">Melhor WFA OOS Sharpe</div><div class="val pos">${{fmtNum(bestWfa, 2)}}</div><div class="sub">${{(DATA.symbols||[]).length}} moedas · TFs: ${{(DATA.timeframes||[]).join(', ')}}</div></div>
    <div class="kpi"><div class="lbl">Aceleração Hardware</div><div class="val" style="font-size:1.02rem">${{hw.gpu_available ? '🚀 ' + hw.gpu_name : '⚡ Multi-Core CPU'}}</div><div class="sub">${{DATA.factory_mode || hw.active_backend || ''}}</div></div>
  `;
}}

function renderSidebar() {{
  const el = document.getElementById('strat-list');
  const tierFilter = (document.getElementById('cap-tier-filter') && document.getElementById('cap-tier-filter').value) || 'ALL';
  const q = ((document.getElementById('strat-search') && document.getElementById('strat-search').value) || '').trim().toLowerCase();

  const items = REPORTS.map((r, i) => ({{ r, i }})).filter(({{ r }}) => {{
    const isGold = !!r.passed;
    const isAlpha = !!(r.passed_alpha && !r.passed);
    if (tierFilter === 'APPROVED_ALL' && !(isGold || isAlpha)) return false;
    if (tierFilter === 'GOLD' && !isGold) return false;
    if (tierFilter === 'ALPHA' && !isAlpha) return false;
    if (tierFilter === '$100_APPROVED') {{
      const ct = r.capital_tiers && r.capital_tiers["$100"];
      if (!(isGold || isAlpha) || !ct || !ct.viable) return false;
    }} else if (tierFilter.startsWith('$')) {{
      const ct = r.capital_tiers && r.capital_tiers[tierFilter];
      if (!ct || !ct.viable) return false;
    }}
    if (q) {{
      const hay = `${{r.strategy_name}} ${{r.family || ''}} ${{r.symbol || ''}} ${{r.timeframe || ''}} ${{r.approval_tier || ''}}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }}
    return true;
  }});

  if (!items.length) {{
    el.innerHTML = '<div style="padding:16px;color:var(--muted);font-size:0.84rem;">Nenhuma estratégia atende ao filtro atual.</div>';
    return;
  }}

  el.innerHTML = items.map(({{ r, i }}) => {{
    const sr = (r.wfa && r.wfa.stitched_oos_sharpe) ?? 0;
    const ret = (r.wfa && r.wfa.stitched_oos_return_pct) ?? 0;
    const cls = (CURRENT === r) ? 'strat-item active' : 'strat-item';
    const ok100 = r.capital_tiers && r.capital_tiers["$100"] && r.capital_tiers["$100"].viable;
    const tag100 = ok100 ? '<span class="pill pass" style="font-size:0.65rem;margin-right:4px;">$100</span>' : '';
    let statusBadge = '<span class="pill fail">FAIL</span>';
    if (r.passed) statusBadge = '<span class="pill pass">OURO</span>';
    else if (r.passed_alpha) statusBadge = '<span class="pill alpha">ALFA</span>';
    return `<div class="${{cls}}" onclick="selectStrategy(${{i}})">
      <div class="strat-top">
        <span class="strat-name">${{r.strategy_name}}</span>
        <div style="white-space:nowrap">${{tag100}}${{statusBadge}}</div>
      </div>
      <div class="strat-meta">
        <span>${{r.family || ''}} · ${{r.symbol}} · ${{r.timeframe}}</span>
        <span class="${{sr>=0?'pos':'neg'}}">SR ${{fmtNum(sr,2)}} (${{fmtPct(ret,1)}})</span>
      </div>
    </div>`;
  }}).join('');
}}

function selectStrategy(idx) {{
  CURRENT = REPORTS[idx];
  renderSidebar();
  renderStrategyDetail();
}}

function renderStrategyDetail() {{
  if (!CURRENT) return;
  const r = CURRENT;
  const w = r.wfa || {{}};
  const mc = r.monte_carlo || {{}};
  const pbo = r.pbo || {{}};
  const boot = r.bootstrap || {{}};
  const vis = r.visual_payload || {{}};

  document.getElementById('sel-title').textContent = `${{r.strategy_name}} (${{r.symbol}} · ${{r.timeframe}})`;
  document.getElementById('sel-params').textContent = JSON.stringify(r.best_params || {{}});

  document.getElementById('sel-kpis').innerHTML = `
    <div class="kpi"><div class="lbl">WFA OOS Sharpe</div><div class="val ${{(w.stitched_oos_sharpe||0)>=0?'pos':'neg'}}">${{fmtNum(w.stitched_oos_sharpe,2)}}</div><div class="sub">Janelas+: ${{fmtNum((w.positive_windows_ratio||0)*100,0)}}%</div></div>
    <div class="kpi"><div class="lbl">WFA OOS Retorno</div><div class="val ${{(w.stitched_oos_return_pct||0)>=0?'pos':'neg'}}">${{fmtPct(w.stitched_oos_return_pct,2)}}</div><div class="sub">MaxDD OOS: ${{fmtNum(w.stitched_oos_max_dd_pct,2)}}%</div></div>
    <div class="kpi"><div class="lbl">DSR / PBO</div><div class="val">${{fmtNum(r.dsr_oos,3)}} / ${{fmtNum(pbo.pbo,3)}}</div><div class="sub">Meta: DSR≥0.95 · PBO<0.30</div></div>
    <div class="kpi"><div class="lbl">Bootstrap p-val</div><div class="val ${{boot.passes?'pos':'neg'}}">${{fmtNum(boot.p_value,4)}}</div><div class="sub">CPCV+: ${{fmtNum(((r.cpcv||{{}}).positive_paths_ratio||0)*100,0)}}%</div></div>
    <div class="kpi"><div class="lbl">Monte Carlo Prob+</div><div class="val ${{mc.passes?'pos':'neg'}}">${{fmtNum((mc.prob_positive||0)*100,1)}}%</div><div class="sub">P95 DD: ${{fmtNum(mc.p95_max_dd_pct,1)}}%</div></div>
    <div class="kpi"><div class="lbl">Trades Totais</div><div class="val">${{(r.best_sim && r.best_sim.n_trades) || vis.trades_total || 0}}</div><div class="sub">PF: ${{fmtNum(r.best_sim && r.best_sim.profit_factor, 2)}}</div></div>
  `;

  // Capital-Tier Table ($100, $1k, $10k, $100k)
  const ctMap = r.capital_tiers || {{}};
  const ctCard = document.getElementById('cap-tiers-card');
  const ctWrap = document.getElementById('cap-tiers-wrap');
  const ctKeys = ["$100", "$1000", "$10000", "$100000"].filter(k => ctMap[k]);
  if (ctKeys.length) {{
    ctCard.classList.remove('hidden');
    ctWrap.innerHTML = `<table><thead><tr>
      <th>Capital Inicial</th><th>Viável?</th><th class="num">Saldo Final OOS</th><th class="num">Lucro Líq</th>
      <th class="num">Sharpe Líq</th><th class="num">MaxDD</th><th class="num">$/Perna</th><th class="num">Pernas Bloq</th><th>Diagnóstico de Execução</th>
    </tr></thead><tbody>` + ctKeys.map(k => {{
      const c = ctMap[k];
      return `<tr>
        <td><strong>${{fmtUsd(c.capital_usd)}}</strong></td>
        <td><span class="pill ${{c.viable?'pass':'fail'}}">${{c.viable?'VIÁVEL':'INVIÁVEL'}}</span></td>
        <td class="num">${{fmtUsd(c.final_equity_usd)}}</td>
        <td class="num ${{c.net_profit_usd>=0?'pos':'neg'}}"><strong>${{fmtUsd(c.net_profit_usd, true)}} (${{fmtPct(c.net_return_pct, 1)}})</strong></td>
        <td class="num ${{c.oos_sharpe>=0?'pos':'neg'}}">${{fmtNum(c.oos_sharpe, 2)}}</td>
        <td class="num">${{fmtNum(c.max_drawdown_pct, 2)}}%</td>
        <td class="num">${{fmtUsd(c.avg_leg_notional_usd)}}</td>
        <td class="num">${{fmtNum(c.blocked_legs_pct, 0)}}%</td>
        <td style="font-size:0.78rem;color:var(--muted)">${{c.verdict_note || ''}}</td>
      </tr>`;
    }}).join('') + '</tbody></table>';
  }} else {{
    ctCard.classList.add('hidden');
  }}

  // 1. Equity Curve IS vs OOS + Trade Markers
  const traces = [];
  if (vis.is_dates && vis.is_dates.length) {{
    traces.push({{
      x: vis.is_dates, y: vis.is_equity, name: "In-Sample (Treino)", mode: "lines",
      line: {{ color: "#3b82f6", width: 2.2 }}
    }});
  }}
  if (vis.oos_dates && vis.oos_dates.length) {{
    const xOos = (vis.is_dates && vis.is_dates.length) ? [vis.is_dates[vis.is_dates.length-1], ...vis.oos_dates] : vis.oos_dates;
    const yOos = (vis.is_equity && vis.is_equity.length) ? [vis.is_equity[vis.is_equity.length-1], ...vis.oos_equity] : vis.oos_equity;
    traces.push({{
      x: xOos, y: yOos, name: "Walk-Forward OOS (Fora da Amostra)", mode: "lines",
      line: {{ color: "#10b981", width: 2.6 }}
    }});
  }}

  // Map trades onto daily equity curve for markers
  const eqLookup = {{}};
  (vis.is_dates || []).forEach((d, i) => eqLookup[d] = vis.is_equity[i]);
  (vis.oos_dates || []).forEach((d, i) => eqLookup[d] = vis.oos_equity[i]);
  const winX=[], winY=[], winT=[], lossX=[], lossY=[], lossT=[];
  (vis.trades || []).forEach(tr => {{
    const day = (tr.exit_time || "").slice(0, 10);
    const yv = eqLookup[day];
    if (yv === undefined) return;
    const label = `${{tr.symbol}} ${{tr.side.toUpperCase()}}<br>In: ${{tr.entry_time}}<br>Out: ${{tr.exit_time}}<br>Ret: ${{fmtPct(tr.net_return_pct,2)}}`;
    if (tr.net_return_pct >= 0) {{ winX.push(day); winY.push(yv); winT.push(label); }}
    else {{ lossX.push(day); lossY.push(yv); lossT.push(label); }}
  }});
  if (winX.length) traces.push({{
    x: winX, y: winY, text: winT, hoverinfo: "text", name: "Trades Lucro", mode: "markers",
    marker: {{ color: "#34d399", size: 6, symbol: "triangle-up", opacity: 0.8 }}
  }});
  if (lossX.length) traces.push({{
    x: lossX, y: lossY, text: lossT, hoverinfo: "text", name: "Trades Prejuízo", mode: "markers",
    marker: {{ color: "#f87171", size: 6, symbol: "triangle-down", opacity: 0.8 }}
  }});

  const shapes = [];
  if (vis.split_date && vis.oos_dates && vis.oos_dates.length) {{
    shapes.push({{
      type: "line", x0: vis.split_date, x1: vis.split_date, y0: 0, y1: 1, yref: "paper",
      line: {{ color: "#f59e0b", width: 1.8, dash: "dash" }}
    }});
    shapes.push({{
      type: "rect", x0: vis.split_date, x1: vis.oos_dates[vis.oos_dates.length-1], y0: 0, y1: 1, yref: "paper",
      fillcolor: "rgba(16,185,129,0.06)", line: {{ width: 0 }}
    }});
  }}

  Plotly.newPlot('chart-equity', traces, {{
    paper_bgcolor: PLOT_BG, plot_bgcolor: PLOT_BG, font: {{ color: FONT_COL }},
    margin: {{ t: 18, r: 20, b: 36, l: 55 }},
    xaxis: {{ gridcolor: GRID_COL }}, yaxis: {{ gridcolor: GRID_COL, title: "Equity (base 1.0)" }},
    legend: {{ orientation: "h", y: 1.08 }}, shapes
  }}, {{ responsive: true }});

  // Drawdown subchart
  const ddDates = [...(vis.is_dates||[]), ...(vis.oos_dates||[])];
  const ddVals = [...(vis.is_dd||[]), ...(vis.oos_dd||[])];
  Plotly.newPlot('chart-dd', [{{
    x: ddDates, y: ddVals, type: "scatter", mode: "lines", fill: "tozeroy",
    name: "Drawdown %", line: {{ color: "#ef4444", width: 1.5 }}, fillcolor: "rgba(239,68,68,0.18)"
  }}], {{
    paper_bgcolor: PLOT_BG, plot_bgcolor: PLOT_BG, font: {{ color: FONT_COL }},
    margin: {{ t: 6, r: 20, b: 30, l: 55 }},
    xaxis: {{ gridcolor: GRID_COL }}, yaxis: {{ gridcolor: GRID_COL, title: "DD %" }}, shapes
  }}, {{ responsive: true }});

  // 2. Monte Carlo Fan Chart & Histogram
  document.getElementById('mc-meta').textContent = mc.n_simulations ? `${{mc.n_simulations}} sims · P5=${{fmtPct(mc.p5_return_pct,1)}} · P50=${{fmtPct(mc.p50_return_pct,1)}} · P95=${{fmtPct(mc.p95_return_pct,1)}}` : "sem dados";
  document.getElementById('mc-stats').textContent = mc.n_simulations ? `Prob>0: ${{fmtNum((mc.prob_positive||0)*100,1)}}% · P95 DD: ${{fmtNum(mc.p95_max_dd_pct,1)}}%` : "";
  const mcTraces = [];
  if (mc.fan_x && mc.fan_x.length) {{
    (mc.sample_paths || []).slice(0, 20).forEach((p, idx) => {{
      mcTraces.push({{
        x: mc.fan_x, y: p, mode: "lines", showlegend: false, hoverinfo: "skip",
        line: {{ color: "rgba(148,163,184,0.16)", width: 1 }}
      }});
    }});
    mcTraces.push({{ x: mc.fan_x, y: mc.fan_p95, name: "P95", mode: "lines", line: {{ color: "#10b981", dash: "dot", width: 1.5 }} }});
    mcTraces.push({{ x: mc.fan_x, y: mc.fan_p50, name: "Mediana (P50)", mode: "lines", line: {{ color: "#3b82f6", width: 2.5 }} }});
    mcTraces.push({{ x: mc.fan_x, y: mc.fan_p5, name: "P5 (Pior 5%)", mode: "lines", line: {{ color: "#ef4444", dash: "dot", width: 1.8 }} }});
  }}
  Plotly.newPlot('chart-mc-fan', mcTraces, {{
    paper_bgcolor: PLOT_BG, plot_bgcolor: PLOT_BG, font: {{ color: FONT_COL }},
    margin: {{ t: 10, r: 16, b: 36, l: 50 }},
    xaxis: {{ gridcolor: GRID_COL, title: "Dias OOS simulados" }},
    yaxis: {{ gridcolor: GRID_COL, title: "Equity (base 1.0)" }},
    legend: {{ orientation: "h", y: 1.12 }}
  }}, {{ responsive: true }});

  Plotly.newPlot('chart-mc-hist', [{{
    x: mc.terminal_returns_hist || [], type: "histogram", nbinsx: 35,
    marker: {{ color: "#6366f1", line: {{ color: "#0b0f17", width: 0.6 }} }}
  }}], {{
    paper_bgcolor: PLOT_BG, plot_bgcolor: PLOT_BG, font: {{ color: FONT_COL }},
    margin: {{ t: 10, r: 16, b: 36, l: 45 }},
    xaxis: {{ gridcolor: GRID_COL, title: "Retorno Terminal OOS (%)" }},
    yaxis: {{ gridcolor: GRID_COL, title: "Simulações" }},
    shapes: [{{ type: "line", x0: 0, x1: 0, y0: 0, y1: 1, yref: "paper", line: {{ color: "#ef4444", width: 2, dash: "dash" }} }}]
  }}, {{ responsive: true }});

  // 3. Gates & Cost Stress
  const cs = (r.cost_stress && r.cost_stress.sharpe_by_multiplier) || {{}};
  document.getElementById('cost-stress-meta').textContent =
    Object.keys(cs).length ? `Sharpe custos: 1.0x=${{fmtNum(cs['1.0x'],2)}} · 1.5x=${{fmtNum(cs['1.5x'],2)}} · 2.0x=${{fmtNum(cs['2.0x'],2)}}` : "";
  const gates = r.gates || {{}};
  const agates = r.alpha_gates || {{}};
  let gatesHtml = Object.entries(gates).map(([k, ok]) => `
    <div class="gate-box ${{ok ? 'ok' : 'bad'}}">
      <span>${{k}}</span>
      <span class="pill ${{ok ? 'pass' : 'fail'}}">${{ok ? 'PASS' : 'FAIL'}}</span>
    </div>
  `).join('');
  if (Object.keys(agates).length) {{
    gatesHtml += `<div style="grid-column: 1 / -1; margin-top: 8px; font-size: 0.78rem; color: #93c5fd; font-weight: 700;">
      Perfil 2 — Alfa Direcional / Long-Short (${{r.passed_alpha ? 'APROVADA ALFA' : 'REJEITADA'}})
    </div>` + Object.entries(agates).map(([k, ok]) => `
      <div class="gate-box ${{ok ? 'ok' : 'bad'}}">
        <span>${{k}}</span>
        <span class="pill ${{ok ? 'alpha' : 'fail'}}">${{ok ? 'ALFA OK' : 'FAIL'}}</span>
      </div>
    `).join('');
  }}
  document.getElementById('gates-grid').innerHTML = gatesHtml;

  const rejBox = document.getElementById('rejection-box');
  if (r.rejection_reasons && r.rejection_reasons.length) {{
    rejBox.classList.remove('hidden');
    const hdr = r.passed_alpha && !r.passed
      ? '<strong>Nota (Aprovada no Perfil ALFA; diferença para Perfil OURO de arbitragem):</strong>'
      : '<strong>Motivos de rejeição (Perfil Ouro):</strong>';
    rejBox.innerHTML = `${{hdr}}<ul>${{r.rejection_reasons.map(x => `<li>${{x}}</li>`).join('')}}</ul>`;
  }} else {{
    rejBox.classList.add('hidden');
  }}

  // 4. Regimes Bull/Bear/Sideways
  const regs = r.oos_regime_metrics || {{}};
  const rLabels = ["bull", "bear", "sideways"];
  const rRets = rLabels.map(k => (regs[k] && regs[k].total_return_pct) || 0);
  const rSrs = rLabels.map(k => (regs[k] && regs[k].sharpe) || 0);
  Plotly.newPlot('chart-regimes', [
    {{ x: ["Alta (Bull)", "Baixa (Bear)", "Lateral (Sideways)"], y: rRets, name: "Retorno OOS %", type: "bar", marker: {{ color: "#3b82f6" }} }},
    {{ x: ["Alta (Bull)", "Baixa (Bear)", "Lateral (Sideways)"], y: rSrs, name: "Sharpe OOS", type: "bar", marker: {{ color: "#10b981" }} }}
  ], {{
    barmode: "group", paper_bgcolor: PLOT_BG, plot_bgcolor: PLOT_BG, font: {{ color: FONT_COL }},
    margin: {{ t: 10, r: 16, b: 36, l: 45 }},
    xaxis: {{ gridcolor: GRID_COL }}, yaxis: {{ gridcolor: GRID_COL }},
    legend: {{ orientation: "h", y: 1.12 }}
  }}, {{ responsive: true }});

  renderTradesTable();
}}

function renderTradesTable() {{
  if (!CURRENT) return;
  const vis = CURRENT.visual_payload || {{}};
  const all = vis.trades || [];
  const q = (document.getElementById('trade-filter').value || "").trim().toLowerCase();
  const filtered = q ? all.filter(t => (t.symbol + " " + t.side).toLowerCase().includes(q)) : all;
  document.getElementById('trades-count').textContent = `exibindo ${{filtered.length}} de ${{vis.trades_total || all.length}} trades`;
  document.getElementById('trades-tbody').innerHTML = filtered.slice().reverse().map(t => `
    <tr>
      <td><strong>${{t.symbol}}</strong></td>
      <td><span class="pill ${{t.side==='long'?'pass':'fail'}}">${{t.side}}</span></td>
      <td>${{t.entry_time}}</td>
      <td>${{t.exit_time}}</td>
      <td class="num">${{fmtNum(t.entry_price, 4)}}</td>
      <td class="num">${{fmtNum(t.exit_price, 4)}}</td>
      <td class="num">${{t.bars_held}}</td>
      <td class="num ${{t.net_return_pct>=0?'pos':'neg'}}"><strong>${{fmtPct(t.net_return_pct, 2)}}</strong></td>
    </tr>
  `).join('') || '<tr><td colspan="8" style="text-align:center;color:var(--muted)">Sem trades individuais listados (ex.: cesta de carry).</td></tr>';
}}

function renderPortfolio() {{
  const p = DATA.portfolio_passed || DATA.portfolio_diagnostic;
  const isOfficial = !!DATA.portfolio_passed;
  document.getElementById('port-mode-label').textContent = p
    ? (isOfficial ? "Carteira Oficial (Apenas Aprovadas)" : "Carteira Diagnóstica (Pesquisa — WFA OOS >= 0.40)")
    : "Sem portfólio elegível";
  if (!p) {{
    document.getElementById('port-table-wrap').innerHTML = "<p style='color:var(--muted)'>Menos de 2 estratégias elegíveis para portfólio.</p>";
    return;
  }}

  const rows = Object.entries(p.methods || {{}}).map(([m, v]) => `
    <tr>
      <td><strong>${{m}}</strong></td>
      <td class="num ${{v.cagr_pct>=0?'pos':'neg'}}">${{fmtPct(v.cagr_pct,2)}}</td>
      <td class="num">${{fmtNum(v.annual_vol_pct,2)}}%</td>
      <td class="num pos"><strong>${{fmtNum(v.sharpe,2)}}</strong></td>
      <td class="num">${{fmtNum(v.sortino,2)}}</td>
      <td class="num neg">${{fmtNum(v.max_drawdown_pct,2)}}%</td>
      <td class="num">${{fmtNum(v.calmar,2)}}</td>
      <td class="num">${{fmtNum(v.mean_pairwise_corr,3)}}</td>
      <td class="num">${{fmtNum(v.diversification_ratio,2)}}x</td>
    </tr>
  `).join('');
  document.getElementById('port-table-wrap').innerHTML = `
    <table><thead><tr>
      <th>Método</th><th class="num">CAGR</th><th class="num">Vol Anual</th><th class="num">Sharpe</th>
      <th class="num">Sortino</th><th class="num">MaxDD</th><th class="num">Calmar</th><th class="num">Corr Média</th><th class="num">Div Ratio</th>
    </tr></thead><tbody>${{rows}}</tbody></table>
  `;

  const c = p.curves || {{}};
  const colors = {{ equal: "#94a3b8", inverse_vol: "#f59e0b", risk_parity: "#3b82f6", hrp: "#10b981" }};
  const eqTraces = ["equal", "inverse_vol", "risk_parity", "hrp"]
    .filter(m => c[m + "_equity"])
    .map(m => ({{ x: c.dates, y: c[m + "_equity"], name: m.toUpperCase(), mode: "lines", line: {{ color: colors[m], width: m==='hrp'?2.8:1.8 }} }}));
  Plotly.newPlot('chart-port-eq', eqTraces, {{
    paper_bgcolor: PLOT_BG, plot_bgcolor: PLOT_BG, font: {{ color: FONT_COL }},
    margin: {{ t: 16, r: 20, b: 36, l: 55 }},
    xaxis: {{ gridcolor: GRID_COL }}, yaxis: {{ gridcolor: GRID_COL, title: "Equity OOS (base 1.0)" }},
    legend: {{ orientation: "h", y: 1.08 }}
  }}, {{ responsive: true }});

  const hrp = p.methods.hrp || {{}};
  const syms = p.selected || [];
  const z = syms.map(r => syms.map(col => (hrp.correlation_matrix && hrp.correlation_matrix[r]) ? hrp.correlation_matrix[r][col] : 0));
  Plotly.newPlot('chart-port-corr', [{{
    z, x: syms, y: syms, type: "heatmap", zmin: -1, zmax: 1,
    colorscale: [[0, "#ef4444"], [0.5, "#1e293b"], [1, "#10b981"]],
    text: z.map(row => row.map(v => v.toFixed(2))), texttemplate: "%{{text}}"
  }}], {{
    paper_bgcolor: PLOT_BG, plot_bgcolor: PLOT_BG, font: {{ color: FONT_COL, size: 11 }},
    margin: {{ t: 10, r: 10, b: 90, l: 160 }}
  }}, {{ responsive: true }});

  const wMap = hrp.weights || {{}};
  const mrcMap = hrp.marginal_risk_contrib_pct || {{}};
  Plotly.newPlot('chart-port-mrc', [
    {{ x: syms, y: syms.map(s => (wMap[s]||0)*100), name: "Peso HRP %", type: "bar", marker: {{ color: "#3b82f6" }} }},
    {{ x: syms, y: syms.map(s => mrcMap[s]||0), name: "Risco Marginal (MRC %)", type: "bar", marker: {{ color: "#8b5cf6" }} }}
  ], {{
    barmode: "group", paper_bgcolor: PLOT_BG, plot_bgcolor: PLOT_BG, font: {{ color: FONT_COL, size: 11 }},
    margin: {{ t: 10, r: 16, b: 90, l: 45 }}, yaxis: {{ gridcolor: GRID_COL, title: "%" }},
    legend: {{ orientation: "h", y: 1.12 }}
  }}, {{ responsive: true }});

  const pmc = p.monte_carlo_hrp || {{}};
  document.getElementById('port-mc-meta').textContent = pmc.n_simulations
    ? `Prob>0: ${{fmtNum((pmc.prob_positive||0)*100,1)}}% · P5 Ret: ${{fmtPct(pmc.p5_return_pct,1)}} · P50 Ret: ${{fmtPct(pmc.p50_return_pct,1)}} · P95 DD: ${{fmtNum(pmc.p95_max_dd_pct,1)}}%`
    : "";
  const pmcTraces = [];
  if (pmc.fan_x && pmc.fan_x.length) {{
    (pmc.sample_paths || []).slice(0, 20).forEach(path => {{
      pmcTraces.push({{ x: pmc.fan_x, y: path, mode: "lines", showlegend: false, hoverinfo: "skip", line: {{ color: "rgba(148,163,184,0.16)", width: 1 }} }});
    }});
    pmcTraces.push({{ x: pmc.fan_x, y: pmc.fan_p95, name: "P95", mode: "lines", line: {{ color: "#10b981", dash: "dot" }} }});
    pmcTraces.push({{ x: pmc.fan_x, y: pmc.fan_p50, name: "Mediana P50", mode: "lines", line: {{ color: "#3b82f6", width: 2.5 }} }});
    pmcTraces.push({{ x: pmc.fan_x, y: pmc.fan_p5, name: "P5", mode: "lines", line: {{ color: "#ef4444", dash: "dot" }} }});
  }}
  Plotly.newPlot('chart-port-mc', pmcTraces, {{
    paper_bgcolor: PLOT_BG, plot_bgcolor: PLOT_BG, font: {{ color: FONT_COL }},
    margin: {{ t: 10, r: 20, b: 36, l: 55 }},
    xaxis: {{ gridcolor: GRID_COL, title: "Dias OOS" }}, yaxis: {{ gridcolor: GRID_COL, title: "Equity (base 1.0)" }},
    legend: {{ orientation: "h", y: 1.12 }}
  }}, {{ responsive: true }});
}}

let POLL_TIMER = null;
let WAS_RUNNING = false;
let PAPER_DATA = DATA.paper_trading || {{ books: [], holdout_eval: null, holdout_vault_windows: [] }};
let SELECTED_PAPER_BOOK = null;

function fmtUsd(v, sign=false) {{
  if (v === null || v === undefined || isNaN(v)) return "-";
  const n = Number(v);
  const s = sign && n >= 0 ? "+" : (n < 0 ? "-" : "");
  return s + "$" + Math.abs(n).toLocaleString('en-US', {{ minimumFractionDigits: 2, maximumFractionDigits: 2 }});
}}

function selectPaperBook(name) {{
  SELECTED_PAPER_BOOK = name;
  renderPaperTrading();
}}

function getCurrentPaperBook() {{
  const books = (PAPER_DATA && PAPER_DATA.books) || [];
  if (!books.length) return null;
  if (SELECTED_PAPER_BOOK) {{
    const found = books.find(b => b.run_name === SELECTED_PAPER_BOOK);
    if (found) return found;
  }}
  SELECTED_PAPER_BOOK = books[0].run_name;
  return books[0];
}}

function renderPaperTrading() {{
  const books = (PAPER_DATA && PAPER_DATA.books) || [];
  const sel = document.getElementById('paper-book-select');
  if (sel) {{
    sel.innerHTML = books.length
      ? books.map(b => `<option value="${{b.run_name}}" ${{b.run_name === (SELECTED_PAPER_BOOK || books[0].run_name) ? 'selected' : ''}}>${{b.run_name}} (${{fmtUsd(b.equity_usd)}} · ${{fmtPct(b.return_pct, 2)}})</option>`).join('')
      : '<option value="live_paper_carry_pm">live_paper_carry_pm (sem execuções ainda)</option>';
  }}

  const book = getCurrentPaperBook();
  if (!book) {{
    document.getElementById('paper-kpis').innerHTML =
      '<div class="kpi"><div class="lbl">Status</div><div class="val">Sem livros</div><div class="sub">Clique em "Executar Step Diário" para iniciar</div></div>';
    document.getElementById('paper-pos-tbody').innerHTML = '<tr><td colspan="7" style="text-align:center;color:var(--muted)">Nenhuma posição aberta.</td></tr>';
    document.getElementById('paper-fills-tbody').innerHTML = '<tr><td colspan="9" style="text-align:center;color:var(--muted)">Nenhuma ordem executada.</td></tr>';
    renderHoldoutSection();
    return;
  }}

  document.getElementById('paper-last-updated').textContent =
    `Último passo: ${{book.last_updated_utc || '-'}} · Capital Inicial: ${{fmtUsd(book.initial_capital_usd)}}`;

  const tierCls = book.risk_tier === 'NORMAL' ? 'pos' : 'neg';
  document.getElementById('paper-kpis').innerHTML = `
    <div class="kpi"><div class="lbl">Equity Atual</div><div class="val">${{fmtUsd(book.equity_usd)}}</div><div class="sub">Caixa: ${{fmtUsd(book.cash_usd)}}</div></div>
    <div class="kpi"><div class="lbl">PnL Líquido</div><div class="val ${{book.net_pnl_usd>=0?'pos':'neg'}}">${{fmtUsd(book.net_pnl_usd, true)}}</div><div class="sub">Retorno: ${{fmtPct(book.return_pct, 2)}}</div></div>
    <div class="kpi"><div class="lbl">Drawdown HWM</div><div class="val ${{book.hwm_drawdown_pct<5?'pos':'neg'}}">${{fmtNum(book.hwm_drawdown_pct, 2)}}%</div><div class="sub">Pico: ${{fmtUsd(book.peak_equity_usd)}}</div></div>
    <div class="kpi"><div class="lbl">Funding Coletado</div><div class="val ${{book.cumulative_funding_usd>=0?'pos':'neg'}}">${{fmtUsd(book.cumulative_funding_usd, true)}}</div><div class="sub">Taxas+Slip: ${{fmtUsd(book.cumulative_fees_usd + book.cumulative_slippage_usd)}}</div></div>
    <div class="kpi"><div class="lbl">Exposição Bruta / Líq</div><div class="val">${{fmtNum(book.gross_exposure, 2)}}x / ${{fmtNum(book.net_exposure, 2)}}x</div><div class="sub">${{book.n_positions}} posições · ${{book.n_fills_total}} fills</div></div>
    <div class="kpi"><div class="lbl">Risk Engine</div><div class="val ${{tierCls}}">${{book.risk_tier}}</div><div class="sub">100% determinístico</div></div>
  `;

  // Equity & Drawdown charts
  const ec = book.equity_curve || {{ dates: [], equity_usd: [], drawdown_pct: [] }};
  document.getElementById('paper-curve-meta').textContent =
    ec.dates && ec.dates.length ? `${{ec.dates.length}} snapshots (${{ec.dates[0]}} → ${{ec.dates[ec.dates.length-1]}})` : "1 snapshot inicial";

  Plotly.newPlot('chart-paper-eq', [{{
    x: ec.dates || [], y: ec.equity_usd || [], mode: (ec.dates||[]).length <= 2 ? "lines+markers" : "lines",
    name: book.run_name, line: {{ color: "#10b981", width: 2.5 }}
  }}], {{
    paper_bgcolor: PLOT_BG, plot_bgcolor: PLOT_BG, font: {{ color: FONT_COL }},
    margin: {{ t: 14, r: 20, b: 36, l: 65 }},
    xaxis: {{ gridcolor: GRID_COL }}, yaxis: {{ gridcolor: GRID_COL, title: "Equity (USD)" }}
  }}, {{ responsive: true }});

  Plotly.newPlot('chart-paper-dd', [{{
    x: ec.dates || [], y: ec.drawdown_pct || [], type: "scatter", mode: "lines", fill: "tozeroy",
    name: "HWM Drawdown %", line: {{ color: "#ef4444", width: 1.5 }}, fillcolor: "rgba(239,68,68,0.18)"
  }}], {{
    paper_bgcolor: PLOT_BG, plot_bgcolor: PLOT_BG, font: {{ color: FONT_COL }},
    margin: {{ t: 6, r: 20, b: 30, l: 65 }},
    xaxis: {{ gridcolor: GRID_COL }}, yaxis: {{ gridcolor: GRID_COL, title: "DD %" }}
  }}, {{ responsive: true }});

  // Open Positions
  const posList = book.positions || [];
  document.getElementById('paper-pos-count').textContent = `${{posList.length}} posições abertas`;
  document.getElementById('paper-pos-tbody').innerHTML = posList.map(p => `
    <tr>
      <td><strong>${{p.symbol}}</strong></td>
      <td><span class="pill ${{p.market_type==='spot'?'pass':'fail'}}">${{p.market_type}}</span></td>
      <td class="num">${{fmtNum(p.quantity, 5)}}</td>
      <td class="num">${{fmtNum(p.avg_entry_price, 4)}}</td>
      <td class="num">${{fmtNum(p.mark_price, 4)}}</td>
      <td class="num">${{fmtUsd(p.notional_usd)}}</td>
      <td class="num ${{p.unrealized_pnl_usd>=0?'pos':'neg'}}">${{fmtUsd(p.unrealized_pnl_usd, true)}}</td>
    </tr>
  `).join('') || '<tr><td colspan="7" style="text-align:center;color:var(--muted)">Nenhuma posição aberta neste livro.</td></tr>';

  renderPaperFillsTable();
  renderHoldoutSection();
}}

function renderPaperFillsTable() {{
  const book = getCurrentPaperBook();
  if (!book) return;
  const all = book.fills || [];
  const q = (document.getElementById('paper-fill-filter').value || "").trim().toLowerCase();
  const filtered = q ? all.filter(f => (`${{f.symbol}} ${{f.market_type}} ${{f.side}}`).toLowerCase().includes(q)) : all;
  document.getElementById('paper-fills-count').textContent = `exibindo ${{filtered.length}} de ${{book.n_fills_total}} fills`;
  document.getElementById('paper-fills-tbody').innerHTML = filtered.slice().reverse().map(f => `
    <tr>
      <td>${{(f.timestamp_utc || '').replace('T', ' ').replace('Z', '')}}</td>
      <td><strong>${{f.symbol}}</strong></td>
      <td>${{f.market_type}}</td>
      <td><span class="pill ${{f.side==='BUY'?'pass':'fail'}}">${{f.side}}</span></td>
      <td class="num">${{fmtNum(f.quantity, 5)}}</td>
      <td class="num">${{fmtNum(f.exec_price, 4)}}</td>
      <td class="num">${{fmtUsd(f.notional_usd)}}</td>
      <td class="num">${{fmtUsd(f.fee_usd)}}</td>
      <td class="num ${{(f.realized_pnl_usd||0)>=0?'pos':'neg'}}">${{fmtUsd(f.realized_pnl_usd || 0, true)}}</td>
    </tr>
  `).join('') || '<tr><td colspan="9" style="text-align:center;color:var(--muted)">Nenhum fill registrado.</td></tr>';
}}

function renderHoldoutSection() {{
  const he = PAPER_DATA && PAPER_DATA.holdout_eval;
  const wins = (PAPER_DATA && PAPER_DATA.holdout_vault_windows) || [];
  const metaEl = document.getElementById('holdout-eval-meta');
  const wrapEl = document.getElementById('holdout-eval-wrap');

  let html = '';
  if (he && he.holdout_results) {{
    metaEl.textContent = `Avaliação única: ${{he.window_id}} · ${{he.evaluated_at_utc}}`;
    const hr = he.holdout_results;
    const rows = [
      ['funding_carry_pm_basket_1d_6y', 'APROVADA (9/9)', hr.approved_funding_carry_pm_1d],
      ['xs_carry_momentum_v4 (Shadow)', 'REJEITADA (11/13 — DSR/Boot)', hr.shadow_xs_carry_momentum_v4_1d],
      ['Blend 70% Carry / 30% XS', 'Diagnóstico', hr.blend_70_30],
      ['Blend 50% Carry / 50% XS', 'Diagnóstico', hr.blend_50_50],
    ].filter(x => x[2]);
    html += `<table><thead><tr>
      <th>Estratégia Congelada</th><th>Veredito na Pesquisa</th><th>Janela Holdout</th>
      <th class="num">Retorno</th><th class="num">Sharpe</th><th class="num">MaxDD</th><th class="num">Dias+</th>
    </tr></thead><tbody>` + rows.map(([name, st, m]) => `
      <tr>
        <td><strong>${{name}}</strong></td>
        <td><span class="pill ${{st.startsWith('APROVADA')?'pass':'fail'}}">${{st}}</span></td>
        <td>${{m.start_utc || '-'}} → ${{m.end_utc || '-'}} (${{m.n_days || 0}}d)</td>
        <td class="num ${{(m.total_return_pct||0)>=0?'pos':'neg'}}"><strong>${{fmtPct(m.total_return_pct, 2)}}</strong></td>
        <td class="num ${{(m.sharpe||0)>=0?'pos':'neg'}}"><strong>${{fmtNum(m.sharpe, 2)}}</strong></td>
        <td class="num">${{fmtNum(m.max_drawdown_pct, 2)}}%</td>
        <td class="num">${{fmtNum((m.positive_days_ratio||0)*100, 1)}}%</td>
      </tr>
    `).join('') + '</tbody></table>';
  }} else {{
    metaEl.textContent = 'Nenhuma avaliação final executada ainda';
  }}

  if (wins.length) {{
    html += `<div style="margin-top:14px"><strong style="font-size:0.84rem;color:var(--muted)">Status do HoldoutVault (configs/holdout_registry.yaml)</strong>
      <table style="margin-top:6px"><thead><tr><th>Janela</th><th>Status</th><th>Período</th><th class="num">Hashes SHA-256</th></tr></thead><tbody>` +
      wins.map(w => `
        <tr>
          <td><strong>${{w.id}}</strong></td>
          <td><span class="pill ${{w.status==='locked'?'pass':'fail'}}">${{(w.status||'').toUpperCase()}}</span></td>
          <td>${{(w.start_utc||'').slice(0,10)}} → ${{w.end_utc ? w.end_utc.slice(0,10) : 'ABERTO'}}</td>
          <td class="num">${{w.n_hashes || 0}}</td>
        </tr>
      `).join('') + '</tbody></table></div>';
  }}
  wrapEl.innerHTML = html || '<p style="color:var(--muted)">Sem dados de holdout.</p>';
}}

async function refreshPaperTrading(showMsg) {{
  if (window.location.protocol === 'file:') return;
  try {{
    const res = await fetch('/api/paper/books');
    if (!res.ok) return;
    PAPER_DATA = await res.json();
    renderPaperTrading();
    if (showMsg) {{
      const n = document.getElementById('paper-notice');
      n.style.color = '#6ee7b7';
      n.textContent = 'Dados de Paper Trading atualizados.';
      n.classList.remove('hidden');
      setTimeout(() => n.classList.add('hidden'), 2500);
    }}
  }} catch (e) {{}}
}}

async function runPaperStep() {{
  const notice = document.getElementById('paper-notice');
  if (window.location.protocol === 'file:') {{
    notice.style.color = 'var(--amber)';
    notice.textContent = 'Abra via start_dashboard.bat (http://127.0.0.1:8050) para executar Paper Trading direto pelo botão.';
    notice.classList.remove('hidden');
    return;
  }}
  const btn = document.getElementById('btn-paper-step');
  const selBook = document.getElementById('paper-book-select').value || 'live_paper_carry_pm';
  const targetBook = selBook.includes('holdout') ? 'live_paper_carry_pm' : selBook;
  const syncData = document.getElementById('paper-sync-check').checked;
  btn.disabled = true;
  btn.textContent = '⏳ Executando step...';
  notice.classList.add('hidden');
  try {{
    const res = await fetch('/api/paper/step', {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify({{ run_name: targetBook, capital: 10000, sync_data: syncData, blend: false }})
    }});
    const out = await res.json();
    if (!res.ok) {{
      notice.style.color = '#fca5a5';
      notice.textContent = out.error || 'Falha ao executar step de paper trading.';
      notice.classList.remove('hidden');
    }} else {{
      if (out.paper) PAPER_DATA = out.paper;
      SELECTED_PAPER_BOOK = targetBook;
      renderPaperTrading();
      const sr = out.step_report || {{}};
      notice.style.color = '#6ee7b7';
      notice.textContent = `Step concluído em ${{targetBook}} (${{sr.timestamp_utc || ''}}): Equity ${{fmtUsd(sr.equity_usd)}}, Fills=${{sr.n_fills || 0}}, Risk=${{sr.risk_tier || 'NORMAL'}}.`;
      notice.classList.remove('hidden');
    }}
  }} catch (err) {{
    notice.style.color = '#fca5a5';
    notice.textContent = 'Erro de conexão com o servidor local: ' + err;
    notice.classList.remove('hidden');
  }} finally {{
    btn.disabled = false;
    btn.textContent = '▶ Executar Step Diário (Approved Carry PM)';
  }}
}}

function toggleRunnerDrawer() {{
  const d = document.getElementById('runner-drawer');
  d.classList.toggle('hidden');
  if (!d.classList.contains('hidden')) pollStatus();
}}

async function initServerFeatures() {{
  if (window.location.protocol === 'file:') return;
  try {{
    const r = await fetch('/api/runs');
    if (r.ok) {{
      const j = await r.json();
      const sw = document.getElementById('run-switcher');
      if (j.dashboards && j.dashboards.length > 0) {{
        sw.innerHTML = '<option value="dashboard_latest.html">Último relatório</option>' +
          j.dashboards.map(f => `<option value="${{f}}">${{f.replace('dashboard_','').replace('.html','')}}</option>`).join('');
        sw.classList.remove('hidden');
      }}
    }}
    pollStatus();
  }} catch (e) {{}}
}}

function onRunModeChange() {{
  const isFactory = document.getElementById('run-mode').value === 'gpu_factory';
  document.getElementById('dur-mode-wrap').classList.toggle('hidden', !isFactory);
  document.getElementById('reset-wrap').classList.toggle('hidden', !isFactory);
  onContinuousToggle();
}}

function onContinuousToggle() {{
  const isFactory = document.getElementById('run-mode').value === 'gpu_factory';
  const isCont = document.getElementById('run-continuous-mode').value === 'continuous';
  document.getElementById('dur-input-wrap').classList.toggle('hidden', (!isFactory) || isCont);
}}

function setDurPreset(mins) {{
  document.getElementById('run-continuous-mode').value = 'timed';
  document.getElementById('run-duration').value = String(mins);
  onContinuousToggle();
}}

async function stopResearch() {{
  const notice = document.getElementById('runner-notice');
  const stopBtn = document.getElementById('btn-stop-run');
  stopBtn.disabled = true;
  stopBtn.textContent = '⏳ Salvando checkpoint e parando...';
  try {{
    const res = await fetch('/api/stop-research', {{ method: 'POST', headers: {{ 'Content-Type': 'application/json' }}, body: '{{}}' }});
    const out = await res.json();
    notice.style.color = '#93c5fd';
    notice.textContent = res.ok
      ? 'Sinal de parada enviado! A fábrica finalizará o lote atual (~10s), salvará o dashboard e encerrará.'
      : (out.error || 'Falha ao enviar parada.');
    notice.classList.remove('hidden');
  }} catch (e) {{
    notice.style.color = '#fca5a5';
    notice.textContent = 'Erro ao enviar parada: ' + e;
    notice.classList.remove('hidden');
  }} finally {{
    setTimeout(() => {{ stopBtn.disabled = false; stopBtn.textContent = '⏹ Parar (Salvar Parciais)'; }}, 3000);
  }}
}}

async function launchResearch() {{
  const notice = document.getElementById('runner-notice');
  if (window.location.protocol === 'file:') {{
    notice.textContent = "Este arquivo foi aberto via file://. Execute start_dashboard.bat na pasta quant_core para habilitar o botão de geração em http://127.0.0.1:8050.";
    notice.classList.remove('hidden');
    return;
  }}
  notice.classList.add('hidden');
  const btn = document.getElementById('btn-launch-run');
  btn.disabled = true;
  const isCont = document.getElementById('run-continuous-mode').value === 'continuous';
  const durVal = Number(document.getElementById('run-duration').value || 30);
  try {{
    const res = await fetch('/api/run-research', {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify({{
        mode: document.getElementById('run-mode').value,
        timeframes: document.getElementById('run-tfs').value,
        exchange: document.getElementById('run-exchange').value,
        bootstrap: Number(document.getElementById('run-bootstrap').value || 500),
        sync_data: document.getElementById('run-sync').checked,
        continuous: isCont,
        duration_minutes: isCont ? 0 : durVal,
        reset_history: document.getElementById('run-reset').checked
      }})
    }});
    const info = await res.json();
    if (!res.ok) {{
      notice.textContent = info.error || "Não foi possível iniciar a pesquisa.";
      notice.classList.remove('hidden');
      btn.disabled = false;
      return;
    }}
    WAS_RUNNING = true;
    startPolling();
  }} catch (err) {{
    notice.textContent = "Erro ao conectar ao servidor local: " + err;
    notice.classList.remove('hidden');
    btn.disabled = false;
  }}
}}

function startPolling() {{
  if (POLL_TIMER) clearInterval(POLL_TIMER);
  pollStatus();
  POLL_TIMER = setInterval(pollStatus, 2000);
}}

async function pollStatus() {{
  if (window.location.protocol === 'file:') return;
  try {{
    const res = await fetch('/api/status');
    if (!res.ok) return;
    const st = await res.json();
    const pill = document.getElementById('job-status-pill');
    const logEl = document.getElementById('live-log');
    const launchBtn = document.getElementById('btn-launch-run');
    const topBtn = document.getElementById('btn-open-runner');

    pill.textContent = (st.status || 'idle').toUpperCase() + (st.mode ? ' · ' + st.mode : '');
    pill.className = 'pill ' + (st.status === 'error' ? 'fail' : 'pass');
    if (st.log_tail) {{
      logEl.textContent = st.log_tail;
      logEl.classList.remove('hidden');
      logEl.scrollTop = logEl.scrollHeight;
    }}
    if (st.status === 'running') {{
      WAS_RUNNING = true;
      launchBtn.disabled = true;
      document.getElementById('btn-stop-run').classList.remove('hidden');
      topBtn.textContent = '⏳ Rodando ' + (st.mode || 'pesquisa') + '...';
      document.getElementById('runner-drawer').classList.remove('hidden');
      if (!POLL_TIMER) POLL_TIMER = setInterval(pollStatus, 2000);
    }} else {{
      launchBtn.disabled = false;
      document.getElementById('btn-stop-run').classList.add('hidden');
      topBtn.textContent = '▶ Gerar Novas Estratégias';
      if (POLL_TIMER) {{ clearInterval(POLL_TIMER); POLL_TIMER = null; }}
      if (WAS_RUNNING && st.status === 'done') {{
        WAS_RUNNING = false;
        const notice = document.getElementById('runner-notice');
        notice.style.color = '#6ee7b7';
        notice.innerHTML = 'Pesquisa concluída! Recarregando painel em 2 segundos... <button class="btn-ghost" onclick="window.location.href=\\'/dashboard_latest.html?t=\\'+Date.now()">Atualizar agora</button>';
        notice.classList.remove('hidden');
        setTimeout(() => {{ window.location.href = '/dashboard_latest.html?t=' + Date.now(); }}, 2000);
      }}
    }}
  }} catch (e) {{}}
}}

initHeader();
renderSidebar();
renderStrategyDetail();
initServerFeatures();
</script>
</body>
</html>
"""
