# 🧠 Pipeline de Machine Learning - Graduation Sniper

## Visão Geral

Este pipeline substitui as regras fixas do `ScoringEngine` por um modelo probabilístico (RandomForest) que prevê a probabilidade de um token da Pump.fun "graduar" para a Raydium (atingir $60k Mcap).

## Arquitetura do Pipeline

```
training_dataset.csv
    ↓
[ML_Data_Labeler.py] → Enriquece com targets (graduou ou não?)
    ↓
labeled_dataset_v1.csv
    ↓
[ML_Trainer.py] → Treina modelo RandomForest
    ↓
sniper_model.joblib
    ↓
[ML_Inference.py] → Predições em tempo real
```

## Módulos

### 1. ML_Data_Labeler.py

**Objetivo:** Enriquece o dataset com variáveis alvo consultando a API do DexScreener.

**Funcionalidades:**
- Lê `training_dataset.csv`
- Para cada token, consulta DexScreener para verificar status atual
- Cria targets:
  - `target_graduated`: 1 se graduou (Raydium ou Mcap > $58k), 0 caso contrário
  - `max_roi_pct`: ROI máximo atingido
  - `current_mcap`: Market cap atual
  - `dex_id`: DEX onde está listado

**Uso:**
```bash
cd PumpFun
python ML_Data_Labeler.py
```

**Rate Limiting:**
- 500ms entre chamadas (2 calls/sec)
- Retry automático em caso de rate limit
- Processa em lotes de 10 tokens

**Output:** `labeled_dataset_v1.csv`

---

### 2. ML_Trainer.py

**Objetivo:** Treina modelo RandomForest para prever graduação.

**Feature Engineering:**
- Converte `motivos` (lista de strings) em features one-hot
- Cria features derivadas:
  - `dev_death_ratio`: Ratio de tokens mortos do dev
  - `market_cap_log`: Log do market cap (reduz outliers)
  - `volume_5m_log`: Log do volume
  - `score_normalized`: Score normalizado (0-1)
  - `balance_category`: Categorização do saldo
  - `tx_count_category`: Categorização do histórico
  - `was_rejected`: Se foi rejeitado em algum estágio

**Modelo:**
- **Algoritmo:** RandomForestClassifier
- **Foco:** Alta Precisão (evitar comprar lixo)
- **Parâmetros:**
  - `n_estimators=200`
  - `max_depth=15`
  - `class_weight='balanced'` (lida com classes desbalanceadas)

**Métricas:**
- Precision, Recall, F1-Score
- ROC-AUC
- Confusion Matrix
- Feature Importance (gráfico)

**Uso:**
```bash
cd PumpFun
python ML_Trainer.py
```

**Outputs:**
- `sniper_model.joblib`: Modelo treinado
- `feature_importance.png`: Gráfico de importância das features

**Aviso:** Se dataset < 100 amostras, modelo pode ser instável.

---

### 3. ML_Inference.py

**Objetivo:** Interface para fazer predições em tempo real.

**Classe Principal:** `MLPredictor`

**Uso:**
```python
from ML_Inference import MLPredictor

# Inicializa
predictor = MLPredictor()

# Dados do token (formato do RealTime_Sentinel)
data = {
    'balance': 5.0,
    'tx_count': 100,
    'score': 75,
    'market_cap': 45000.0,
    'volume_5m_sol': 2.5,
    'buy_pressure_1m': 15,
    'whale_presence': True,
    'dev_sold_pct': 0.0,
    'dev_tokens_created_24h': 2,
    'dev_tokens_dead_24h': 0,
    'is_serial_rugger': False,
    'motivos': "['Saldo Baleia', 'Na Zona de Graduacao']"
}

# Predição
proba = predictor.predict(data)
print(f"Probabilidade de graduação: {proba:.2%}")
```

**Retorno:**
- `float`: Probabilidade de graduação (0.0 a 1.0)
- `None`: Se houver erro

---

## Integração com RealTime_Sentinel.py

Para integrar o modelo ao sistema em tempo real, modifique o `stage3_process`:

```python
from ML_Inference import MLPredictor

# No __init__ do PipelineManager:
self.ml_predictor = MLPredictor()

# No stage3_process, após calcular score:
ml_proba = self.ml_predictor.predict(data_row)
if ml_proba and ml_proba > 0.7:  # Threshold ajustável
    # Token tem alta probabilidade de graduar
    logger.info(f"[ML] Probabilidade: {ml_proba:.2%}")
    # Envia alerta ou adiciona à watchlist
```

---

## Features Mais Preditivas

Baseado na análise de importância, as features mais importantes são:

1. **Market Cap** (na zona de graduação)
2. **Volume 5min** (momentum)
3. **Dev Death Ratio** (histórico de rug pulls)
4. **Balance do Dev** (recursos)
5. **Score Normalizado** (score do sistema antigo)
6. **Whale Presence** (interesse institucional)
7. **Buy Pressure 1min** (velocity)

---

## Troubleshooting

### Erro: "Dataset não possui 'target_graduated'"
**Solução:** Execute `ML_Data_Labeler.py` primeiro.

### Erro: "Modelo não encontrado"
**Solução:** Execute `ML_Trainer.py` para treinar o modelo.

### Dataset muito pequeno
**Aviso:** Se < 100 amostras, modelo será instável. Continue coletando dados.

### Rate Limit do DexScreener
**Solução:** O labeler já tem rate limiting. Se persistir, aumente `RATE_LIMIT_DELAY`.

---

## Próximos Passos

1. **Coletar mais dados:** Quanto mais tokens analisados, melhor o modelo
2. **Ajustar threshold:** Teste diferentes probabilidades (0.6, 0.7, 0.8)
3. **Feature Engineering:** Adicione novas features baseadas em insights
4. **Ensemble:** Combine múltiplos modelos (XGBoost + RandomForest)
5. **Time-based features:** Adicione features temporais (hora do dia, dia da semana)

---

## Estrutura de Arquivos

```
PumpFun/
├── ML_Data_Labeler.py      # Enriquecimento de dados
├── ML_Trainer.py            # Treinamento do modelo
├── ML_Inference.py          # Interface de inferência
├── ML_PIPELINE_README.md    # Esta documentação
│
../ (raiz CryptoCrazy)
├── training_dataset.csv     # Dataset original
├── labeled_dataset_v1.csv  # Dataset com targets
├── sniper_model.joblib     # Modelo treinado
└── feature_importance.png  # Gráfico de importância
```

---

## Notas Importantes

- **Precisão > Recall:** Preferimos evitar comprar lixo (alta precisão) mesmo que percamos algumas oportunidades (baixo recall)
- **Classes Desbalanceadas:** O modelo usa `class_weight='balanced'` para lidar com isso
- **Feature Engineering:** A conversão de `motivos` em one-hot é crucial para o modelo
- **Cache:** O labeler pode ser executado múltiplas vezes (apenas processa tokens sem target)

---

## Suporte

Para questões ou melhorias, consulte os logs ou ajuste os parâmetros conforme necessário.
