# Continuous Mining Mode - Guia Completo

## O que é Continuous Mining?

O **Continuous Mining Mode** permite que a evolução genética rode em **loop contínuo**, gerando múltiplas estratégias até atingir um target definido. Estratégias que passam nos filtros são **automaticamente salvas** no banco de dados.

---

## ✅ O que foi implementado

### 1. Novos Parâmetros no Evolution Request

```python
{
  "continuous_mode": true,      # Ativa mining contínuo
  "target_strategies": 10,       # Quantas estratégias aprovadas queremos
  "auto_save": true              # Salvar automaticamente no DB
}
```

### 2. Loop Inteligente

- Roda evolução até ter X estratégias aprovadas
- Apenas salva estratégias que **passam nos filtros**
- Rastreia estatísticas: total runs, taxa de aprovação, melhor fitness
- Permite **cancelamento** via `/cancel/{task_id}`

### 3. Auto-Save de Estratégias

- Estratégias aprovadas são salvas automaticamente na tabela `strategies`
- Cada estratégia recebe:
  - Nome único com timestamp
  - Genome serializado (pickle)
  - Métricas de performance (sharpe, fitness, etc.)
  - Metadata (symbol, interval, generation)

### 4. Estatísticas em Tempo Real

Durante o mining, o status mostra:
```
Mining: 3/10 estratégias | Run 12 (Gen 25/50) | Taxa: 25.0%
```

- **3/10**: Estratégias aprovadas / Target
- **Run 12**: Número de evoluções executadas
- **Gen 25/50**: Geração atual / Total
- **Taxa: 25.0%**: Taxa de aprovação

---

## 🚀 Como Usar

### Modo Normal (Single Run)

```bash
POST /api/v1/evolution/start
{
  "symbol": "BTCUSDT",
  "interval": "1h",
  "days": 180,
  "population_size": 100,
  "n_generations": 50,
  "continuous_mode": false  # Roda uma vez só
}
```

**Resultado**: Executa 1 evolução, retorna resultado.

---

### Continuous Mining (Loop Mode)

```bash
POST /api/v1/evolution/start
{
  "symbol": "BTCUSDT",
  "interval": "1h",
  "days": 180,
  "population_size": 100,
  "n_generations": 50,
  "use_filters": true,
  "min_sharpe": 0.5,
  "min_trades_per_week": 1.0,
  "validate_best": true,
  "continuous_mode": true,     # ← Liga continuous mining
  "target_strategies": 10,      # ← Queremos 10 estratégias
  "auto_save": true             # ← Salva automaticamente
}
```

**Resultado**:
- Roda evoluções em loop
- Salva estratégias aprovadas no DB
- Para quando tiver 10 estratégias aprovadas
- Retorna estatísticas finais

---

## 📊 Monitorando o Mining

### Via Polling

```bash
GET /api/v1/evolution/status/{task_id}
```

**Response durante mining**:
```json
{
  "task_id": "abc-123",
  "status": "running",
  "progress": 0.3,
  "current_generation": 25,
  "best_fitness": 1.35,
  "message": "Mining: 3/10 estratégias | Run 12 (Gen 25/50) | Taxa: 25.0%"
}
```

**Response ao finalizar**:
```json
{
  "task_id": "abc-123",
  "status": "completed",
  "progress": 1.0,
  "message": "Mining concluído! 10 estratégias aprovadas em 38 runs (taxa: 26.3%)",
  "result": {
    "total_runs": 38,
    "approved_count": 10,
    "approval_rate": 26.3,
    "best_fitness_overall": 1.85,
    "saved_strategy_ids": [1, 5, 8, 12, 15, 19, 23, 28, 33, 37]
  }
}
```

---

### Via WebSocket (Tempo Real)

```javascript
// Frontend conecta ao WebSocket
ws.send({
  "action": "subscribe",
  "topic": "evolution:abc-123"
});

// Recebe updates em tempo real
ws.onmessage = (event) => {
  const data = JSON.parse(event.data);
  console.log(data.message);  // "Mining: 5/10 estratégias..."
};
```

---

## 🛑 Cancelar Mining

```bash
DELETE /api/v1/evolution/cancel/{task_id}
```

O mining vai parar no fim da evolução atual e retornar quantas estratégias foram aprovadas até o momento.

---

## 📝 Filtros de Qualidade

Para uma estratégia ser **aprovada e salva**, ela precisa passar:

### 1. Filtros Básicos (se `use_filters: true`)
- `min_sharpe`: Sharpe ratio mínimo (ex: 0.5)
- `min_trades_per_week`: Trades por semana mínimo (ex: 1.0)

### 2. Validação (se `validate_best: true`)
- Out-of-sample fitness positivo
- Monte Carlo simulation (se `use_monte_carlo: true`)

**Apenas estratégias que passam TODOS os critérios são salvas.**

---

## 💾 Estratégias Salvas no Banco

Após o mining, você pode consultar as estratégias:

```sql
SELECT
  id,
  name,
  sharpe_ratio,
  oos_sharpe,
  fitness,
  generation,
  created_at
FROM strategies
WHERE symbol = 'BTCUSDT'
  AND timeframe = '1h'
  AND is_validated = 1
ORDER BY sharpe_ratio DESC;
```

Ou via API (quando implementarmos endpoint de listagem).

---

## ⚡ Performance

### Com Cache
- **Primeira evolução**: ~5-10 segundos (download + evolução)
- **Evoluções seguintes**: ~2-3 segundos (apenas evolução)

### Estimativa de Tempo

Para `target_strategies: 10` com taxa de aprovação de 25%:
- Runs necessários: ~40 evoluções
- Tempo estimado: **2 minutos** (com cache)
- Sem cache: **20+ minutos**

---

## 🎯 Casos de Uso

### Uso 1: Popular Banco de Estratégias
```json
{
  "continuous_mode": true,
  "target_strategies": 50,
  "min_sharpe": 0.5,
  "validate_best": true
}
```
**Resultado**: 50 estratégias validadas e prontas para backtest.

---

### Uso 2: Mining de Alta Qualidade
```json
{
  "continuous_mode": true,
  "target_strategies": 10,
  "min_sharpe": 1.0,        # Muito seletivo
  "min_trades_per_week": 2.0,
  "use_monte_carlo": true,
  "monte_carlo_simulations": 200
}
```
**Resultado**: 10 estratégias de **altíssima qualidade**, leva mais tempo mas vale a pena.

---

### Uso 3: Teste Rápido
```json
{
  "continuous_mode": true,
  "target_strategies": 5,
  "population_size": 50,    # Menor
  "n_generations": 20,      # Menor
  "use_filters": false,     # Sem filtros
  "validate_best": false
}
```
**Resultado**: 5 estratégias rapidamente (30 segundos), sem garantia de qualidade.

---

## 🔧 Próximas Melhorias

- [ ] Dashboard no frontend mostrando mining em tempo real
- [ ] Botão "Stop Mining" no Evolution Lab
- [ ] Gráfico de taxa de aprovação ao longo do tempo
- [ ] Exportar estratégias aprovadas para JSON/CSV
- [ ] Endpoint para listar estratégias do DB

---

## ⚠️ Notas Importantes

1. **Deletar Database**: Se você já tinha estratégias antigas, delete `cryptoquant.db` e reinicie o backend para recriar as tabelas.

2. **Cache Obrigatório**: Use `populate_cache.py` primeiro para ter dados locais. Mining sem cache é MUITO lento.

3. **Rate Limits**: Se não usar cache, o Bybit pode bloquear após muitas requisições.

4. **Memória**: Mining contínuo usa pouca memória (reutiliza mesma população). Pode rodar por horas sem problema.

---

**Status**: ✅ Totalmente implementado e funcional
**Última atualização**: 2025-02-10
