# 🚀 Sistema V3.0 - Reconstruído do Zero

## 🎯 Filosofia

**"Salvar TUDO, Detectar RÁPIDO, Aprender com DADOS REAIS"**

### Mudanças Principais:

1. **Sistema SIMPLES** - Um único arquivo
2. **Salva TUDO** - Todos os tokens no CSV
3. **Score PERMISSIVO** - Começa com 40 pontos base
4. **Oportunidades RÁPIDAS** - Score >= 50 já é oportunidade
5. **Logs CLAROS** - Vê exatamente o que está acontecendo

---

## ⚡ Como Usar

### 1. Rodar o Sistema:
```bash
cd C:\Users\tilke\OneDrive\Documents\CryptoCrazy
python tracker_v3.py
```

### 2. O Que Vai Acontecer:

**Primeiros 30 segundos:**
```
🚀 PUMP.FUN TRACKER V3.0
📡 API retornou 50 tokens
💾 [1] TOKEN1 | Score: 45/100 | MCap: $5,234
💾 [2] TOKEN2 | Score: 65/100 | MCap: $12,450
🚀 OPORTUNIDADE #1! TOKEN2 | Score: 65/100
💾 [3] TOKEN3 | Score: 42/100 | MCap: $3,120
...
📊 Total salvos: 50 | Oportunidades: 5 | Uptime: 0.5min
```

**A cada 15 segundos:**
- Busca 50 tokens mais recentes
- Salva TODOS no CSV (sem filtro)
- Identifica oportunidades (score >= 50)
- Mostra estatísticas

---

## 📊 Sistema de Score (MUITO PERMISSIVO)

### Base: 40 pontos (começa alto!)

### MCap:
- \> $50k → +20 pontos
- \> $10k → +15 pontos
- \> $5k → +10 pontos
- \> $1k → +5 pontos

### Holders:
- \> 100 → +15 pontos
- \> 50 → +10 pontos
- \> 20 → +5 pontos

### Social:
- Twitter → +10 pontos
- Telegram → +10 pontos
- Website → +5 pontos

### Resultado:
- Score 40-49: Salvo no CSV
- Score 50+: **OPORTUNIDADE!** 🚀

---

## 📁 Arquivo CSV Gerado

**Localização:** `data/tokens_ml.csv`

**Colunas:**
```csv
timestamp,mint,name,symbol,creator,market_cap,liquidity,holder_count,created_timestamp,twitter,telegram,website,score
2026-01-25 15:30:01,ABC123...,TokenName,SYMBOL,Creator123...,12450,5.2,45,1234567890,@token,https://t.me/token,https://token.com,65
```

**Todos os dados salvos:**
- ✅ Tokens bons (score alto)
- ✅ Tokens ruins (score baixo)
- ✅ Todos os metadados
- ✅ Pronto para ML!

---

## 🎯 Resultados Esperados

### Primeiros 2 minutos:
- ✅ 50-100 tokens salvos
- ✅ 5-15 oportunidades identificadas
- ✅ CSV crescendo rapidamente

### Primeiros 10 minutos:
- ✅ 300+ tokens salvos
- ✅ 30-50 oportunidades
- ✅ Dados suficientes para análise

### Primeira hora:
- ✅ 1000+ tokens salvos
- ✅ 100+ oportunidades
- ✅ Dataset robusto para ML

---

## 📈 Vantagens do V3.0

### ✅ SIMPLES
- Um único arquivo
- Sem dependências complexas
- Fácil de entender

### ✅ RÁPIDO
- Detecta oportunidades imediatamente
- Não perde tempo com filtros
- API polling a cada 15s

### ✅ COMPLETO
- Salva TODOS os dados
- Não descarta tokens "ruins"
- Ideal para Machine Learning

### ✅ PERMISSIVO
- Score base alto (40)
- Threshold baixo (50)
- Mais oportunidades detectadas

---

## 🔍 Monitorar Sistema

### Ver CSV crescendo:
```powershell
# PowerShell
Get-Item data\tokens_ml.csv | Select-Object Length, LastWriteTime
```

### Ver últimos tokens salvos:
```powershell
Get-Content data\tokens_ml.csv -Tail 5
```

### Ver logs:
```powershell
Get-Content logs\sentinel.log -Tail 20 -Wait
```

---

## 💡 Por Que V3.0 é Melhor?

### Versões Antigas:
- ❌ Complexas demais
- ❌ Muitos arquivos
- ❌ Critérios muito duros
- ❌ Não salvavam dados ruins
- ❌ Demoravam para detectar oportunidades

### V3.0:
- ✅ Um arquivo simples
- ✅ Salva TUDO
- ✅ Critérios permissivos
- ✅ Detecta oportunidades em segundos
- ✅ Perfeito para ML

---

## 🎓 Próximos Passos

### Imediato (Agora):
1. Execute: `python tracker_v3.py`
2. Veja tokens sendo salvos
3. Aguarde 2 minutos

### Curto Prazo (Hoje):
1. Deixe rodar por 1-2 horas
2. Colete 500-1000 tokens
3. Analise oportunidades detectadas

### Médio Prazo (Esta Semana):
1. Analise CSV com 1000+ tokens
2. Veja quais scores deram certo
3. Ajuste threshold se necessário
4. Treine modelo ML inicial

---

## ⚠️ Se API Der 530

O sistema tem **retry automático**. Se a API bloquear:
1. Aguarda 15 segundos
2. Tenta novamente
3. Continua tentando até funcionar

**Não precisa fazer nada!**

---

## 🎉 Resumo

**Sistema V3.0:**
- ✅ Simples e direto
- ✅ Salva TUDO para ML
- ✅ Detecta oportunidades rápido
- ✅ Critérios permissivos
- ✅ Funciona AGORA!

**Execute:**
```bash
python tracker_v3.py
```

**E veja os dados crescerem em tempo real!** 🚀

---

**Versão:** 3.0  
**Data:** 25/01/2026  
**Status:** ✅ Pronto para Uso
