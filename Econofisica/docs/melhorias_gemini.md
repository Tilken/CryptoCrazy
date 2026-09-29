# Prompt para Gemini — Revisão e Correção do Econofísica Trading System

> Este arquivo contém um prompt detalhado para o Gemini corrigir bugs e inconsistências identificados no projeto.
> Projeto localizado em: `Econofisica/` (backend FastAPI + frontend React).

---

## CONTEXTO DO PROJETO

Você está trabalhando no **Econofísica Trading System**, um sistema de robôs de trading algorítmico para criptomoedas na Bybit, baseado em modelos de econofísica (Kalman, Hurst, Entropia de Shannon, DFA, Tsallis, Lévy, Lyapunov, PSD).

**Stack:**
- Backend: Python 3.11, FastAPI (async), SQLAlchemy 2.0 (aiosqlite), Pydantic v2, structlog
- Frontend: React 18, Zustand 4, Axios, Vite, Recharts, lightweight-charts

**Estrutura principal:**
```
backend/
  api/app.py                        ← FastAPI entry point
  api/routes/robots.py              ← CRUD + start/stop/pause endpoints
  core/robot_runner.py              ← Loop principal de cada robô (asyncio.Task)
  core/physics/features.py          ← Features físicas (DFA, Lévy, Tsallis, etc.)
  database/models.py                ← ORM SQLAlchemy (12 tabelas)
  config/settings.py                ← Pydantic-settings (.env)

frontend/src/
  store/useStore.js                 ← Estado global Zustand
  services/api.js                   ← Axios client + facades de API
  App.js                            ← Roteamento React
  components/Layout/Header.js       ← Header com ticker BTC
  components/Layout/Sidebar.js      ← Menu lateral + status WS/Evolution
  pages/Dashboard.js                ← Visão geral dos robôs
  pages/RobotDetail.js              ← Detalhe de um robô (chart, trades, logs)
  pages/Evolution.js                ← Interface da Evolution Engine
```

---

## LISTA DE PROBLEMAS A CORRIGIR

Corrija **todos** os problemas abaixo, arquivo por arquivo, respeitando o estilo e padrões existentes no projeto. Não refatore código além do escopo de cada correção.

---

### PROBLEMA 1 — BUG CRÍTICO: `NameError` em runtime no robot_runner
**Arquivo:** `backend/core/robot_runner.py`
**Linha aproximada:** 465 (dentro da função `_tick`)
**Descrição:** A variável `signal` é referenciada, mas não existe nesse escopo. O nome correto é `final_action` (string com a ação decidida por consenso).

**Código com erro:**
```python
stats["last_signal"] = signal.action   # ← NameError: 'signal' is not defined
```

**Correção:**
```python
stats["last_signal"] = final_action    # final_action é str: "buy" | "sell" | "hold"
```

---

### PROBLEMA 2 — BUG CRÍTICO: Ensemble mode nunca funciona em runtime
**Arquivo:** `backend/api/routes/robots.py`
**Função:** `start_robot` (endpoint `POST /{robot_id}/start`)
**Descrição:** O dicionário `config` montado no endpoint e passado para `robot_runner.start_robot()` não inclui os campos `ensemble_mode` e `ensemble_genomes`. O `robot_runner._tick()` verifica `config.get("ensemble_mode", False)` — sem esses campos, o modo ensemble **nunca é ativado** mesmo que o robô esteja configurado como ensemble.

**Código atual (incompleto):**
```python
config = {
    "id": robot.id,
    "name": robot.name,
    "symbol": robot.symbol,
    "timeframe": robot.timeframe,
    "strategy": robot.strategy,
    "strategy_params": robot.strategy_params or {},
    "position_size": robot.position_size,
    "position_size_type": robot.position_size_type,
    "stop_loss_pct": robot.stop_loss_pct,
    "take_profit_pct": robot.take_profit_pct,
    "max_daily_drawdown_pct": robot.max_daily_drawdown_pct,
    "max_drawdown_pct": robot.max_drawdown_pct,
    "mode": robot.mode,
    "capital_initial": robot.capital_initial,
    "capital_current": robot.capital_current,
    "bybit_api_key": decrypt_api_key(robot.bybit_api_key) if robot.bybit_api_key else None,
    "bybit_api_secret": decrypt_api_key(robot.bybit_api_secret) if robot.bybit_api_secret else None,
    # ← FALTAM ensemble_mode e ensemble_genomes
}
```

**Correção:** Adicionar ao final do dict `config`, antes de fechar o `}`:
```python
    "ensemble_mode": robot.ensemble_mode or False,
    "ensemble_genomes": robot.ensemble_genomes or [],
```

---

### PROBLEMA 3 — BUG: Lyapunov Exponent sempre zero (feature nunca calculada)
**Arquivo:** `backend/core/robot_runner.py`
**Função:** `_compute_physics_features`
**Descrição:** A variável `lyapunov_exponent` é inicializada como `0.0` e nunca é computada, mas é incluída no dicionário de features retornado e exibida no frontend como se fosse real.

**Código atual:**
```python
lyapunov_exponent = 0.0
if len(returns_arr) >= 10:
    tsallis_entropy = PhysicsFeatures.tsallis_entropy(returns_arr)
if len(returns_arr) >= 32:
    psd_beta = PhysicsFeatures.psd_beta(returns_arr)
# lyapunov_exponent nunca é calculado
```

**Correção:** Adicionar o cálculo do Lyapunov Exponent após a verificação de `psd_beta`. Verifique a assinatura exata de `PhysicsFeatures.lyapunov_exponent()` no arquivo `backend/core/physics/features.py` e chame-a com os parâmetros corretos. Use o mesmo padrão de guarda de tamanho mínimo (`len(returns_arr) >= N`) dos outros métodos. Se o método retornar a exponent como float, atribua o resultado a `lyapunov_exponent`.

---

### PROBLEMA 4 — BUG: Dois WebSockets simultâneos no RobotDetail
**Arquivo:** `frontend/src/pages/RobotDetail.js`
**Descrição:** O componente `RobotDetail` abre um WebSocket específico do robô (`/ws/{robot_id}`) via `createWebSocket(id)`. Porém, o store global (`useStore`) já mantém um WebSocket global (`/ws`) que recebe eventos de todos os robôs. Resultado: 2 conexões simultâneas, eventos duplicados no frontend.

**Solução:** Remover a criação do WebSocket específico do `RobotDetail` e substituir pela leitura do estado em tempo real diretamente do store global. O store já tem `updateRobotStats` que é chamado quando chega `event === 'robot_status'`. No `RobotDetail`, use:

```javascript
// Substitua o useEffect que cria o WebSocket local por:
const storeRobots = useStore((s) => s.robots);
const recentEvents = useStore((s) => s.recentEvents);

// Sincronize realtimeStats com o store quando o robô atualiza
useEffect(() => {
  const found = storeRobots.find((r) => r.id === id);
  if (found?.realtime_stats) setRealtimeStats(found.realtime_stats);
}, [storeRobots, id]);

// Para sinal recente, filtre recentEvents por robot_id e event === 'signal'
useEffect(() => {
  const evt = recentEvents.find((e) => e.robot_id === id && e.event === 'signal');
  if (evt?.data) setRecentSignal(evt.data);
}, [recentEvents, id]);

// Para novos trades em tempo real, filtre recentEvents por event === 'trade'
useEffect(() => {
  const evt = recentEvents.find((e) => e.robot_id === id && e.event === 'trade');
  if (evt?.data) setTrades((prev) => [evt.data, ...prev].slice(0, 100));
}, [recentEvents, id]);
```

Remova o `useRef(wsRef)`, o `useEffect` que chama `createWebSocket(id)`, e o import de `createWebSocket` se não for mais usado.

Também atualize o store (`useStore.js`) para processar eventos `'signal'` e `'trade'` em `_handleWsMessage`, além do `'robot_status'` já existente, para que esses eventos sejam guardados em `recentEvents` (o que já acontece atualmente pelo slice genérico).

---

### PROBLEMA 5 — BUG: `pause_robot` é idêntico a `stop_robot`
**Arquivo:** `backend/core/robot_runner.py`
**Descrição:** `pause_robot` simplesmente chama `stop_robot`, o que cancela a task asyncio e perde o estado em memória (posição aberta, capital acumulado). A semântica esperada de "pausar" é parar de abrir novas posições mas **manter a posição aberta existente** e o estado do executor.

**Implementação correta:**
Adicione um `set` em memória para rastrear robôs pausados, e no loop `_robot_loop`/`_tick`, verifique esse set para pular a abertura de novas posições (mas continuar verificando stops e enviando status):

```python
# No módulo robot_runner.py, adicionar junto aos outros globals:
_paused_robots: set = set()

def pause_robot(robot_id: str) -> bool:
    """Pausa um robô: mantém posição aberta, para de abrir novas."""
    if robot_id not in _running_robots:
        return False
    _paused_robots.add(robot_id)
    return True

def stop_robot(robot_id: str) -> bool:
    """Para o loop de um robô completamente."""
    _paused_robots.discard(robot_id)   # limpa flag de pausa se existir
    if robot_id not in _running_robots:
        return False
    entry = _running_robots.pop(robot_id)
    if not entry["task"].done():
        entry["task"].cancel()
    return True
```

No `_tick`, antes da seção "5. Executa trade", adicione:
```python
# Se robô está pausado, não abre novas posições
if robot_id in _paused_robots and executor.is_flat:
    # Broadcast status mas não opera
    stats = executor.get_stats()
    stats["last_signal"] = final_action
    stats["last_price"] = current_price
    stats["timestamp"] = datetime.now(timezone.utc).isoformat()
    stats["paused"] = True
    await ws_manager.broadcast({"event": "robot_status", "robot_id": robot_id, "data": stats})
    return
```

Também remova o `_paused_robots.discard(robot_id)` de `stop_all_robots` com o loop equivalente.

---

### PROBLEMA 6 — Estado duplicado no Dashboard (store vs. local state)
**Arquivo:** `frontend/src/pages/Dashboard.js`
**Descrição:** O componente mantém `robots` em estado local E lê `storeRobots` do Zustand, resultando em lógica confusa:
```javascript
const displayRobots = storeRobots.length > 0 ? storeRobots : robots;
```
Além disso, o `load()` do polling local chama `setStoreRobots(data)`, criando acoplamento desnecessário.

**Solução:** Remover o estado local `robots` e usar apenas o store. O polling deve apenas chamar `getRobots()` e atualizar o store via `setRobots`. O componente lê exclusivamente `storeRobots`:

```javascript
export default function Dashboard() {
  const navigate = useNavigate();
  const robots = useStore((s) => s.robots);
  const setStoreRobots = useStore((s) => s.setRobots);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const data = await getRobots();
      setStoreRobots(data);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  }, [setStoreRobots]);

  useEffect(() => {
    load();
    const interval = setInterval(load, 10000);
    return () => clearInterval(interval);
  }, [load]);

  // Usar `robots` diretamente (do store) em vez de `displayRobots`
  // ...resto do componente sem mudanças
}
```

---

### PROBLEMA 7 — Sem interceptor de resposta 401 no Axios (token expirado)
**Arquivo:** `frontend/src/services/api.js`
**Descrição:** O Axios tem apenas um interceptor de **request** (injeta o Bearer token). Não há interceptor de **response** para tratar 401 (token expirado). Quando o token expira, o usuário recebe erros genéricos em vez de ser redirecionado para o login.

**Correção:** Adicionar interceptor de response após o de request:

```javascript
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem('econofisica_token');
      // Força reload para o App.js detectar ausência de token e renderizar Login
      window.location.reload();
    }
    return Promise.reject(error);
  }
);
```

---

### PROBLEMA 8 — `taskId` pode ser `undefined` no DeployModal da Evolution
**Arquivo:** `frontend/src/pages/Evolution.js`
**Linha aproximada:** 328
**Descrição:** O `DeployModal` recebe `taskId={status?.task_id}`, mas `status` é o objeto de status retornado pelo polling (que pode ou não ter `task_id`). O taskId confiável está em `evoTaskId` do store.

**Código atual:**
```javascript
{deployTarget && (
  <DeployModal genome={deployTarget} taskId={status?.task_id} ... />
)}
```

**Correção:**
```javascript
{deployTarget && (
  <DeployModal genome={deployTarget} taskId={evoTaskId || status?.task_id} ... />
)}
```

---

### PROBLEMA 9 — `PAGE_TITLES` incompleto no Header
**Arquivo:** `frontend/src/components/Layout/Header.js`
**Descrição:** O mapa `PAGE_TITLES` não inclui várias páginas. Quando o usuário navega para Evolution, Assets ou Estratégias, o título exibido no header é o fallback `'Econofísica'`.

**Código atual:**
```javascript
const PAGE_TITLES = {
  '/dashboard': 'Dashboard',
  '/robots': 'Gerenciar Robôs',
  '/backtest': 'Backtest de Estratégias',
  '/settings': 'Configurações',
};
```

**Correção:** Adicionar as páginas faltantes:
```javascript
const PAGE_TITLES = {
  '/dashboard': 'Dashboard',
  '/robots': 'Gerenciar Robôs',
  '/backtest': 'Backtest de Estratégias',
  '/evolution': 'Evolution Engine',
  '/assets': 'Asset Manager',
  '/data': 'Biblioteca de Estratégias',
  '/settings': 'Configurações',
};
```

---

### PROBLEMA 10 — `activeDownloads` ausente no Zustand store
**Arquivo:** `frontend/src/store/useStore.js`
**Descrição:** O componente `Sidebar.js` foi atualizado para consumir `activeDownloads` do store:
```javascript
const activeDownloads = useStore((s) => s.activeDownloads);
```
Porém, `activeDownloads` **não existe** no store atual (`useStore.js`). Isso causa um erro silencioso onde `activeDownloads` é `undefined`, quebrando as linhas:
```javascript
const downloadList = Object.entries(activeDownloads);  // TypeError: undefined
```

**Correção:** Adicionar `activeDownloads` ao store com as actions necessárias para gerenciar downloads ativos. Adicione após o bloco `// ── UI`:

```javascript
// ── Downloads Ativos (Asset Manager / Data Central) ─────────────────────
// Formato: { [symbol]: { status: 'downloading' | 'done' | 'error', progress?: number } }
activeDownloads: {},

setDownloadStatus: (symbol, statusObj) =>
  set((state) => ({
    activeDownloads: { ...state.activeDownloads, [symbol]: statusObj },
  })),

clearDownload: (symbol) =>
  set((state) => {
    const next = { ...state.activeDownloads };
    delete next[symbol];
    return { activeDownloads: next };
  }),
```

Nos componentes que fazem download de dados (ex: `AssetManager.js`, `Evolution.js` — onde `dataCentralAPI.downloadBase()` é chamado), use essas actions para atualizar o estado:
```javascript
const setDownloadStatus = useStore((s) => s.setDownloadStatus);
const clearDownload = useStore((s) => s.clearDownload);

// Antes de chamar o download:
setDownloadStatus(symbol, { status: 'downloading' });
try {
  await dataCentralAPI.downloadBase(symbol, days);
  setDownloadStatus(symbol, { status: 'done' });
} catch (e) {
  setDownloadStatus(symbol, { status: 'error' });
} finally {
  setTimeout(() => clearDownload(symbol), 3000); // limpa após 3s
}
```

---

### PROBLEMA 11 — `MarketDataCacheModel` deprecated ainda existe
**Arquivo:** `backend/database/models.py`
**Descrição:** A tabela `market_data_cache` é descrita como deprecated em favor de `klines_base_5m`, mas o modelo ORM ainda existe, ainda cria a tabela no `init_db()`, e ainda pode causar confusão.

**Correção:** Remova a classe `MarketDataCacheModel` do arquivo `models.py`. Verifique se algum arquivo importa ou usa `MarketDataCacheModel` antes de remover:
```bash
grep -r "MarketDataCacheModel\|market_data_cache" backend/ --include="*.py"
```
Se houver referências, remova-as ou substitua pelo uso de `KlinesBase5mModel`. Se não houver, remova apenas a classe do `models.py`.

---

## INSTRUÇÕES GERAIS

1. **Não refatore** código além do escopo de cada correção descrita acima.
2. **Não adicione** comentários, docstrings, type hints ou logs onde não existiam antes.
3. **Preserve** o estilo existente: nomes de variáveis em português/inglês como estão, formatação de indentação, padrão de `const S = {}` no frontend.
4. **Após cada correção**, verifique se o arquivo ainda importa tudo que precisa (sem imports quebrados ou imports desnecessários após remoções).
5. Corrija na **ordem apresentada** (os problemas críticos primeiro).
6. Para o **Problema 3** (Lyapunov), leia o arquivo `backend/core/physics/features.py` antes de implementar para usar a assinatura correta do método.
7. Para o **Problema 10** (`activeDownloads`), além de adicionar ao store, identifique onde `dataCentralAPI.downloadBase()` é chamado no projeto e adicione as chamadas às actions do store nesses pontos.

---

*Gerado por revisão de arquitetura em 2026-02-21*
