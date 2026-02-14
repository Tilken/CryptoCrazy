# 🤖 Integração ML - Ciclo de Aprendizado Contínuo

## Visão Geral

O sistema agora integra Machine Learning diretamente ao fluxo em tempo real, criando um **Ciclo de Aprendizado Contínuo** onde:

1. O bot usa ML para decidir quais tokens comprar (Trigger)
2. Dados são coletados continuamente
3. O modelo é re-treinado automaticamente a cada 6 horas
4. O modelo é recarregado sem reiniciar o bot (Hot-Reload)

## Arquitetura Integrada

```
RealTime_Sentinel.py (Tempo Real)
    ↓
Stage 3: Regras (Pré-Filtro) → Score >= 50
    ↓
ML Predictor (Juiz Final) → Probabilidade >= 70%
    ↓
Watchlist + Telegram Alert

ML_Auto_Retrainer.py (Background)
    ↓
A cada 6 horas:
    1. ML_Data_Labeler.py (Atualiza targets)
    2. ML_Trainer.py (Treina novo modelo)
    ↓
sniper_model.joblib (Atualizado)
    ↓
Hot-Reload no Sentinel (a cada 10 min)
```

## Componentes

### 1. RealTime_Sentinel.py (Modificado)

**Mudanças:**
- Importa `MLPredictor` do `ML_Inference.py`
- Inicializa predictor no `__init__`
- Lógica híbrida no `stage3_process`:
  - **Pré-Filtro:** Score das regras >= 50 (evita inferir lixo)
  - **Juiz Final:** ML Probability >= 70% (trigger de compra)
- Hot-reload automático a cada 10 minutos
- Fallback para modo legado se ML não disponível

**Logs:**
```
[STAGE3] 8YDfbd... | Score Regra: 60/100 | ML Prob: 82% ✅ | MCap: $45k
```

**Modos de Operação:**
- `ML:HYBRID` - ML ativo e funcionando
- `ML:LEGACY` - Apenas regras (ML não disponível ou falhou)

### 2. ML_Auto_Retrainer.py (Novo)

**Funcionalidades:**
- Roda em background como serviço assíncrono
- Re-treina modelo a cada 6 horas (configurável)
- Executa automaticamente:
  1. `ML_Data_Labeler.py` - Enriquece dados com targets
  2. `ML_Trainer.py` - Treina novo modelo
- Verifica tamanho mínimo do dataset (50 amostras)
- Logs detalhados em `ml_retrainer.log`

**Uso:**
```bash
cd PumpFun
python ML_Auto_Retrainer.py
```

**Configuração:**
```python
RETRAIN_INTERVAL_HOURS = 6  # Ajuste conforme necessário
MIN_DATASET_SIZE = 50       # Mínimo de amostras
```

### 3. Hot-Reload

**Implementação:**
- `heartbeat()` verifica modificação do modelo a cada 10 minutos
- Se `sniper_model.joblib` foi modificado, recarrega automaticamente
- Não precisa reiniciar o bot
- Logs quando modelo é recarregado

## Fluxo de Decisão Híbrida

```
Token detectado
    ↓
Stage 1: Filtro rápido (Volume/Create)
    ↓
Stage 2: Análise de mercado (MCap na zona?)
    ↓
Stage 3: Investigação profunda
    ├─ Calcula Score (Regras) → Score = 60
    ├─ Pré-Filtro: Score >= 50? ✅
    ├─ ML Predictor → Probabilidade = 82%
    └─ Decisão Final: ML >= 70%? ✅
        ↓
    ADICIONA À WATCHLIST + TELEGRAM
```

## Configurações

### Thresholds

```python
# RealTime_Sentinel.py
ML_PROBABILITY_THRESHOLD = 0.70  # 70% para trigger de compra
ML_PRE_FILTER_SCORE = 50         # Score mínimo para usar ML
ML_HOT_RELOAD_INTERVAL = 600     # 10 minutos
```

### Ajustes Recomendados

- **Alta Precisão (menos falsos positivos):** Aumente `ML_PROBABILITY_THRESHOLD` para 0.75-0.80
- **Mais Oportunidades:** Diminua para 0.65-0.70
- **Re-treino mais frequente:** Diminua `RETRAIN_INTERVAL_HOURS` para 4 horas

## Fallback e Segurança

### Modo Legado Automático

Se o ML não estiver disponível, o sistema automaticamente:
- Opera apenas com regras (ScoreEngine)
- Loga aviso: `[ML] Modo: LEGADO`
- Continua funcionando normalmente
- Não bloqueia o sistema

### Verificações

- Modelo existe? → Carrega
- Modelo válido? → Usa
- Erro no ML? → Fallback para regras
- Dataset muito pequeno? → Não re-treina

## Execução

### Modo Completo (Recomendado)

**Terminal 1:**
```bash
cd PumpFun
python RealTime_Sentinel.py
```

**Terminal 2:**
```bash
cd PumpFun
python ML_Auto_Retrainer.py
```

### Modo Standalone (Apenas Sentinel)

```bash
cd PumpFun
python RealTime_Sentinel.py
# Operará em modo legado até modelo ser treinado
```

## Monitoramento

### Logs do Sentinel

```
[HEARTBEAT] ... | ML:HYBRID | ...
[STAGE3] ... | Score Regra: 60/100 | ML Prob: 82% ✅
[ML] Novo modelo detectado! Recarregando...
[ML] ✅ Modelo recarregado com sucesso!
```

### Logs do Retrainer

```
🔄 INICIANDO RE-TREINO #1
PASSO A: Executando ML_Data_Labeler.py...
✅ ML_Data_Labeler executado com sucesso
PASSO B: Executando ML_Trainer.py...
✅ ML_Trainer executado com sucesso
✅ RE-TREINO CONCLUÍDO COM SUCESSO!
```

## Troubleshooting

### ML não está sendo usado

**Verifique:**
1. Modelo existe? `ls ../sniper_model.joblib`
2. Logs mostram `ML:HYBRID` ou `ML:LEGACY`?
3. Score >= 50? (pré-filtro)

### Modelo não recarrega

**Verifique:**
1. Arquivo foi modificado? (timestamp)
2. Permissões de leitura?
3. Logs mostram verificação a cada 10 min?

### Re-treino falha

**Verifique:**
1. Dataset tem >= 50 amostras?
2. `ML_Data_Labeler.py` funciona isoladamente?
3. `ML_Trainer.py` funciona isoladamente?
4. Logs em `ml_retrainer.log`

## Próximos Passos

1. **A/B Testing:** Compare performance ML vs Regras
2. **Feature Engineering:** Adicione novas features baseadas em insights
3. **Ensemble:** Combine múltiplos modelos
4. **Backtesting:** Teste estratégias em dados históricos

## Notas Importantes

- **Primeira Execução:** Sistema operará em modo legado até primeiro treino
- **Dataset Pequeno:** Re-treino só acontece com >= 50 amostras
- **Hot-Reload:** Modelo é recarregado sem perder conexão WebSocket
- **Performance:** ML adiciona ~10-50ms por predição (aceitável)

---

**Sistema Autônomo e Auto-Adaptativo! 🚀**
