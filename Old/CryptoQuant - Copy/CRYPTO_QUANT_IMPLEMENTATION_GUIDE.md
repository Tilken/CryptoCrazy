## CONTEXTO DO PROJETO
Sistema de trading algorítmico superior ao StrategyQuant com:
- Validação estatística rigorosa (DSR, CPCV)
- Filtros de econofísica (Hurst, Entropy)
- Interface web moderna (React + FastAPI)

## ARQUITETURA ATUAL

### Backend (FastAPI + Celery)
```
backend/
├── api/
│   ├── app.py              # ✅ IMPLEMENTADO
│   ├── routes/
│   │   ├── data.py         # ✅ IMPLEMENTADO
│   │   ├── evolution.py    # ✅ IMPLEMENTADO
│   │   ├── backtest.py     # ⏳ PENDENTE
│   │   └── portfolio.py    # ⏳ PENDENTE
│   ├── websocket/
│   │   └── events.py       # ✅ IMPLEMENTADO
│   └── tasks/
│       └── celery_tasks.py # ✅ IMPLEMENTADO
```

### Frontend (React)
```
frontend/src/
├── components/
│   ├── Layout/
│   │   ├── Sidebar.js              # ✅ IMPLEMENTADO
│   │   └── Header.js               # ✅ IMPLEMENTADO
│   ├── Evolution/
│   │   ├── EvolutionConfig.js      # ✅ IMPLEMENTADO
│   │   ├── EvolutionProgress.js    # ✅ IMPLEMENTADO
│   │   ├── EvolutionResults.js     # ✅ IMPLEMENTADO
│   │   └── ActiveEvolutions.js     # ✅ IMPLEMENTADO
│   ├── Charts/
│   │   └── PriceChart.js           # ✅ IMPLEMENTADO
│   ├── DataExplorer/               # ✅ PRINCIPAIS COMPONENTES (parcial fino)
│   │   ├── RegimeIndicator.js      # ✅ IMPLEMENTADO
│   │   ├── StatisticsCard.js       # ✅ IMPLEMENTADO
│   │   └── DataTable.js            # ✅ IMPLEMENTADO
│   └── Common/
│       ├── LoadingSpinner.js       # ✅ IMPLEMENTADO
│       └── ErrorMessage.js         # ✅ IMPLEMENTADO
├── pages/
│   ├── Dashboard.js                # ⏳ PENDENTE (só esqueleto)
│   ├── DataExplorer.js             # ✅ IMPLEMENTADO
│   ├── EvolutionLab.js             # ✅ IMPLEMENTADO
│   ├── BacktestStudio.js           # ⏳ PENDENTE
│   ├── PortfolioOptimizer.js       # ⏳ PENDENTE
│   └── LiveMonitor.js              # ⏳ PENDENTE
├── hooks/
│   └── useWebSocket.js             # ✅ IMPLEMENTADO
├── services/
│   └── api.js                      # ✅ IMPLEMENTADO
└── store/
    └── useAppStore.js              # ✅ IMPLEMENTADO
```

## PRÓXIMOS PASSOS (EM ORDEM)
1. [ ] Refinar componentes do DataExplorer (legendas, filtros, mais métricas)
2. [ ] Dashboard completo (cards de saúde, últimos regimes, evoluções recentes)
3. [ ] PortfolioOptimizer (UI e integração com endpoints)
4. [ ] BacktestStudio (configuração, resultados, gráficos)
5. [ ] LiveMonitor (status API/WS, alertas em tempo real)

## REFERÊNCIAS RÁPIDAS

### Importações Padrão React
```javascript
import React, { useState, useEffect } from 'react';
import { useQuery, useMutation } from 'react-query';
import { useAppStore } from '../store/useAppStore';
import api from '../services/api';
```

### Padrão de API Endpoint
```python
@router.post("/endpoint")
async def endpoint_name(request: RequestModel):
    try:
        # Logic here
        return ResponseModel(...)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
```

### Padrão de Componente Card
```javascript
<div className="card">
  <h2 className="text-xl font-semibold mb-4">Título</h2>
  {/* Content */}
</div>
```

## DECISÕES TÉCNICAS IMPORTANTES

### Por que FastAPI e não Flask?
- Async nativo (necessário para WebSocket)
- Documentação automática (Swagger)
- Type hints com Pydantic
- Performance superior

### Por que não Streamlit?
- ❌ Não suporta WebSocket nativamente
- ❌ Reexecuta todo script a cada interação
- ❌ Problemas com código assíncrono
- ❌ Limitações de customização UI

### Stack de Validação
- DSR (Deflated Sharpe Ratio) - ajusta para multiple testing
- CPCV (Combinatorial Purged CV) - evita overfitting temporal
- RMT (Random Matrix Theory) - limpa ruído de correlações
- Hurst Exponent - detecta regime de mercado
- Shannon Entropy - detecta herding

## COMANDOS ÚTEIS

### Backend
```bash
# Ambiente local
cd backend
python -m uvicorn api.app:app --reload --host 0.0.0.0 --port 8000

# Worker Celery
celery -A api.tasks.celery_tasks worker --loglevel=info
```

### Frontend
```bash
cd frontend
npm start
```

### Docker (dev completo)
```bash
cd CryptoQuant
docker-compose up --build
```

## DEBUGGING COMMON ISSUES

### WebSocket não conecta
- Verificar CORS no backend
- Verificar URL: `ws://localhost:8000` (não `wss://` em dev)
- Verificar se Redis e backend estão rodando

### Evolution não inicia
- Verificar Celery worker status
- Verificar Redis connection
- Conferir logs: `docker-compose logs celery_worker` ou terminal local do worker

---
**Última atualização:** 2026-01-26  
**Status:** Em desenvolvimento - Fase 5 (Interface)

## CONTEXTO DO PROJETO
Sistema de trading algorítmico superior ao StrategyQuant com:
- Validação estatística rigorosa (DSR, CPCV)
- Filtros de econofísica (Hurst, Entropy)
- Interface web moderna (React + FastAPI)

## ARQUITETURA ATUAL

### Backend (FastAPI + BackgroundTasks)
```
backend/
├── api/
│   ├── app.py              # ✅ IMPLEMENTADO
│   ├── routes/
│   │   ├── data.py         # ✅ IMPLEMENTADO
│   │   ├── evolution.py    # ✅ IMPLEMENTADO
│   │   ├── backtest.py     # ⏳ PENDENTE
│   │   └── portfolio.py    # ⏳ PENDENTE
│   ├── websocket/
│   │   └── events.py       # ✅ IMPLEMENTADO
│   └── tasks/
│       └── celery_tasks.py # ✅ IMPLEMENTADO (infra; ainda não ligado na API)
```

### Frontend (React)
```
frontend/src/
├── components/
│   ├── Layout/
│   │   ├── Sidebar.js              # ✅ IMPLEMENTADO
│   │   └── Header.js               # ✅ IMPLEMENTADO
│   ├── Evolution/
│   │   ├── EvolutionConfig.js      # ✅ IMPLEMENTADO
│   │   ├── EvolutionProgress.js    # ✅ IMPLEMENTADO
│   │   └── EvolutionResults.js     # ✅ IMPLEMENTADO
│   ├── Charts/
│   │   └── PriceChart.js           # ✅ IMPLEMENTADO
│   └── DataExplorer/               # ⏳ PARCIAL
├── pages/
│   ├── Dashboard.js                # ⏳ PENDENTE
│   ├── DataExplorer.js             # ✅ IMPLEMENTADO
│   ├── EvolutionLab.js             # ✅ IMPLEMENTADO
│   ├── BacktestStudio.js           # ⏳ PENDENTE
│   ├── PortfolioOptimizer.js       # ⏳ PENDENTE
│   └── LiveMonitor.js              # ⏳ PENDENTE
├── hooks/
│   └── useWebSocket.js             # ✅ IMPLEMENTADO
├── services/
│   └── api.js                      # ✅ IMPLEMENTADO
└── store/
    └── useAppStore.js              # ✅ IMPLEMENTADO
```

## PRÓXIMOS PASSOS (EM ORDEM)
1. [ ] Componentes faltantes do DataExplorer
2. [ ] Dashboard completo
3. [ ] PortfolioOptimizer
4. [ ] BacktestStudio
5. [ ] LiveMonitor

## REFERÊNCIAS RÁPIDAS

### Importações Padrão React
```javascript
import React, { useState, useEffect } from 'react';
import { useQuery, useMutation } from 'react-query';
import { useAppStore } from '../store/useAppStore';
import api from '../services/api';
```

### Padrão de API Endpoint (FastAPI)
```python
@router.post("/endpoint")
async def endpoint_name(request: RequestModel):
    try:
        # Logic here
        return ResponseModel(...)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
```

### Padrão de Componente Card (Frontend)
```javascript
<div className="card">
  <h2 className="text-xl font-semibold mb-4">Título</h2>
  {/* Content */}
</div>
```

## DECISÕES TÉCNICAS IMPORTANTES

### Por que FastAPI e não Flask?
- Async nativo (necessário para WebSocket)
- Documentação automática (Swagger)
- Type hints com Pydantic
- Performance superior

### Por que não Streamlit?
- ❌ Não suporta WebSocket nativamente
- ❌ Reexecuta todo script a cada interação
- ❌ Problemas com código assíncrono
- ❌ Limitações de customização UI

### Stack de Validação
- DSR (Deflated Sharpe Ratio) - ajusta para multiple testing
- CPCV (Combinatorial Purged CV) - evita overfitting temporal
- RMT (Random Matrix Theory) - limpa ruído de correlações
- Hurst Exponent - detecta regime de mercado
- Shannon Entropy - detecta herding

## COMANDOS ÚTEIS

### Backend (desenvolvimento)
```bash
cd CryptoQuant/backend
python -m uvicorn api.app:app --reload --host 0.0.0.0 --port 8000
```

### Frontend
```bash
cd CryptoQuant/frontend
npm start
```

### Docker
```bash
cd CryptoQuant
docker-compose up --build
```

## DEBUGGING COMMON ISSUES

### WebSocket não conecta
- Verificar CORS no backend
- Verificar URL: `ws://localhost:8000` (não `wss://` em dev)
- Verificar se o backend está rodando

### Evolution não inicia
- Verificar se o backend está sem erros
- Verificar logs do endpoint `/api/v1/evolution/start`
- Verificar conexão de WebSocket no frontend

---
**Última atualização:** [preencher ao editar]
**Status:** Em desenvolvimento - Fase 5 (Interface)

