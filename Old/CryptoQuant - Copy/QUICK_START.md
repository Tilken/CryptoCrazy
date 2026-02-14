# 🚀 CryptoQuant - Quick Start Guide

## Problema Atual Identificado

❌ **Evolution Lab não funciona** - "Network error"
**Causa**: Celery worker não está rodando (evolution usa Celery para tasks assíncronas)

## ✅ Solução Imediata

### 1. Instalar Dependências Backend

```bash
cd CryptoQuant
pip install -r backend/requirements.txt
```

### 2. Iniciar Backend (FastAPI)

Terminal 1:
```bash
cd CryptoQuant/backend/api
python app.py
```

Deve aparecer:
```
INFO:     Uvicorn running on http://0.0.0.0:8000
INFO:     CryptoQuant API starting...
INFO:     Initializing database...
INFO:     Database initialized successfully
```

### 3. Iniciar Celery Worker (IMPORTANTE!)

Terminal 2:
```bash
cd CryptoQuant
celery -A backend.api.tasks.celery_tasks worker --loglevel=info --pool=solo
```

⚠️ **No Windows, use `--pool=solo` ao invés de `--pool=threads`**

### 4. Iniciar Frontend (React)

Terminal 3:
```bash
cd CryptoQuant/frontend
npm install  # Só na primeira vez
npm start
```

Abre em: http://localhost:3000

---

## 🔧 Problema: Evolution Lab Network Error

### Diagnóstico

O erro acontece porque:
1. Frontend (React) chama `POST /api/v1/evolution/start`
2. Backend cria uma Celery task com `run_evolution_task.delay()`
3. **Se Celery não está rodando**, a task fica travada
4. Sem Celery = sem resposta = network error

### Solução

**Opção A: Rodar com Celery** (recomendado para produção)
```bash
# Terminal separado
celery -A backend.api.tasks.celery_tasks worker --loglevel=info --pool=solo
```

**Opção B: Desabilitar Celery** (modo simplificado)

Vou criar uma versão sem Celery para você agora...

---

## 📊 Dashboard - O que deve aparecer?

O Dashboard deve mostrar:

### Métricas Principais (Cards no topo)
- **Active Sessions**: Número de sessões de trading ativas (Paper/Real)
- **Total Strategies**: Total de estratégias no banco de dados
- **Open Positions**: Posições abertas em todas as sessões
- **Total P&L**: Lucro/prejuízo total

### Gráfico de Performance
- Equity curve do portfólio ao longo do tempo
- Retorno acumulado

### Tabela de Atividade Recente
- Trades recentes
- Estratégias validadas
- Gerações completadas

**Status Atual**: Dashboard está com dados mock (precisa conectar com API real)

---

## 🧹 Limpeza de Arquivos

Arquivos que NÃO são mais usados:
- `app.py` (NiceGUI - substituído por React)
- `app_v2.py` (incompleto)
- Todo o código NiceGUI antigo

Vou criar pasta `deletados/` e mover para lá.

---

## 📈 Gráfico de Gerações (do NiceGUI)

O gráfico que você gostava mostra:
- **Fitness Médio** por geração (linha azul)
- **Melhor Fitness** por geração (linha verde)
- **Fitness Teste (OOS)** quando disponível (linha laranja tracejada)

Vou portar isso para React usando Recharts/Plotly.

---

## Próximos Passos

1. ✅ Corrigir Evolution Lab (remover dependência de Celery ou rodar Celery)
2. ✅ Implementar Dashboard com dados reais
3. ✅ Portar gráfico de gerações para React
4. ✅ Mover arquivos não usados

Confirma que posso continuar com essas correções?
