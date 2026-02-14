# 📊 Análise de Dados - UniswapX Filler

## 📁 Estrutura dos Dados

Os dados são salvos em arquivos **Parquet** na pasta `data/` com o seguinte formato:

```
data/
  ├── trading_data_mainnet_2026-01-25T10-30-00.parquet
  ├── trading_data_arbitrum_2026-01-25T11-15-00.parquet
  └── ...
```

## 📋 Schema dos Dados

Cada arquivo Parquet contém as seguintes colunas:

| Coluna | Tipo | Descrição |
|--------|------|-----------|
| `timestamp` | String | ISO timestamp da oportunidade |
| `network` | String | Nome da rede (MAINNET, ARBITRUM, etc.) |
| `chainId` | Int32 | ID da chain |
| `orderHash` | String | Hash da ordem UniswapX |
| `inputToken` | String | Endereço do token de entrada |
| `inputTokenSymbol` | String | Símbolo do token de entrada |
| `inputAmount` | String | Quantidade de entrada (wei) |
| `inputAmountReadable` | Double | Quantidade de entrada (legível) |
| `outputToken` | String | Endereço do token de saída |
| `outputTokenSymbol` | String | Símbolo do token de saída |
| `outputAmount` | String | Quantidade de saída (wei) |
| `outputAmountReadable` | Double | Quantidade de saída (legível) |
| `profitGross` | String | Lucro bruto (wei) |
| `profitGrossReadable` | Double | Lucro bruto (legível) |
| `profitNet` | String | Lucro líquido (wei) |
| `profitNetReadable` | Double | Lucro líquido (legível) |
| `profitPercentage` | Double | Porcentagem de lucro (%) |
| `gasCostEstimate` | String | Custo de gas estimado (wei) |
| `gasCostEstimateReadable` | Double | Custo de gas (legível) |
| `confidenceScore` | Double | Score de confiança (0-1) |
| `isDutchAuction` | Boolean | Se é Dutch Auction |
| `dutchStartAmount` | String (opcional) | Valor inicial da auction |
| `dutchEndAmount` | String (opcional) | Valor final da auction |
| `deadline` | Int64 (opcional) | Timestamp do deadline |
| `executed` | Boolean | Se foi executado |
| `executionSuccess` | Boolean (opcional) | Se execução foi bem-sucedida |
| `normalizedSuccessfully` | Boolean | Se a ordem foi normalizada com sucesso |
| `hasValidInput` | Boolean | Se tem input válido |
| `hasValidOutput` | Boolean | Se tem output válido |
| `marketOutputAmount` | String | Preço de mercado do output (wei) |
| `marketOutputAmountReadable` | Double | Preço de mercado (legível) |
| `isProfitable` | Boolean | Se é lucrativa |
| `rejectionReason` | String (opcional) | Razão da rejeição se não lucrativa |
| `gasPriceGwei` | Double | Preço do gas em Gwei |
| `dutchCurrentAmount` | String (opcional) | Valor atual na Dutch Auction |
| `dutchCurrentAmountReadable` | Double (opcional) | Valor atual (legível) |

## 🐍 Como Analisar em Python

### 1. Instalar Dependências

```bash
pip install pandas pyarrow fastparquet
```

### 2. Carregar Dados

```python
import pandas as pd
import glob
import os

# Carregar todos os arquivos Parquet
data_dir = 'data'
parquet_files = glob.glob(os.path.join(data_dir, '*.parquet'))

# Combinar todos os arquivos
dfs = []
for file in parquet_files:
    df = pd.read_parquet(file)
    dfs.append(df)

# DataFrame combinado
df = pd.concat(dfs, ignore_index=True)

# Converter timestamp
df['timestamp'] = pd.to_datetime(df['timestamp'])

print(f"Total de registros: {len(df)}")
print(f"Período: {df['timestamp'].min()} até {df['timestamp'].max()}")
```

### 3. Análises Úteis

#### Taxa de Lucratividade
```python
# Quantas ordens são lucrativas vs não lucrativas
print(df['isProfitable'].value_counts())
print(f"Taxa de lucratividade: {df['isProfitable'].mean() * 100:.2f}%")

# Razões de rejeição
print("\nRazões de rejeição:")
print(df[df['isProfitable'] == False]['rejectionReason'].value_counts())
```

#### Por Rede
```python
# Oportunidades por rede
print(df.groupby('network').agg({
    'isProfitable': ['count', 'sum', 'mean'],
    'profitNetReadable': ['sum', 'mean'],
    'profitPercentage': 'mean'
}))
```

#### Por Token
```python
# Top tokens mais lucrativos
top_tokens = df.groupby('outputTokenSymbol').agg({
    'profitNetReadable': ['count', 'sum', 'mean'],
    'profitPercentage': 'mean'
}).sort_values(('profitNetReadable', 'sum'), ascending=False)

print(top_tokens.head(20))
```

#### Dutch Auctions vs Limit Orders
```python
# Comparar Dutch Auctions vs Limit Orders
dutch_vs_limit = df.groupby('isDutchAuction').agg({
    'profitNetReadable': ['count', 'sum', 'mean'],
    'profitPercentage': 'mean',
    'confidenceScore': 'mean'
})

print(dutch_vs_limit)
```

#### Análise Temporal
```python
# Lucro por hora
df['hour'] = df['timestamp'].dt.hour
hourly_profit = df.groupby('hour')['profitNetReadable'].sum()

import matplotlib.pyplot as plt
hourly_profit.plot(kind='bar')
plt.title('Lucro por Hora do Dia')
plt.xlabel('Hora')
plt.ylabel('Lucro Total')
plt.show()
```

#### Taxa de Sucesso
```python
# Taxa de sucesso de execuções
executed = df[df['executed'] == True]
if len(executed) > 0:
    success_rate = executed['executionSuccess'].mean() * 100
    print(f"Taxa de sucesso: {success_rate:.2f}%")
```

### 4. Machine Learning

#### Preparar Features
```python
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestClassifier

# Features
features = [
    'chainId',
    'inputAmountReadable',
    'outputAmountReadable',
    'profitPercentage',
    'gasCostEstimateReadable',
    'confidenceScore',
    'isDutchAuction',
    'hour'  # se adicionar coluna de hora
]

X = df[features].fillna(0)
y = df['executionSuccess'].fillna(False)

# Treinar modelo
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2)
model = RandomForestClassifier()
model.fit(X_train, y_train)

# Avaliar
score = model.score(X_test, y_test)
print(f"Acurácia: {score:.2%}")

# Feature importance
importances = pd.DataFrame({
    'feature': features_encoded,
    'importance': model.feature_importances_
}).sort_values('importance', ascending=False)

print(importances)

# Análise de erros
from sklearn.metrics import classification_report, confusion_matrix
y_pred = model.predict(X_test)
print("\nRelatório de Classificação:")
print(classification_report(y_test, y_pred))
print("\nMatriz de Confusão:")
print(confusion_matrix(y_test, y_pred))
```

#### Prever Razão de Rejeição (Multi-class)
```python
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import LabelEncoder

# Features
features = [
    'chainId',
    'inputAmountReadable',
    'outputAmountReadable',
    'marketOutputAmountReadable',
    'gasCostEstimateReadable',
    'gasPriceGwei',
    'isDutchAuction'
]

# Filtrar apenas ordens não lucrativas
df_rejected = df[df['isProfitable'] == False].copy()

# Encodar razões de rejeição
le_reason = LabelEncoder()
df_rejected['rejectionReason_encoded'] = le_reason.fit_transform(df_rejected['rejectionReason'].fillna('unknown'))

X = df_rejected[features].fillna(0)
y = df_rejected['rejectionReason_encoded']

X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2)
model = RandomForestClassifier()
model.fit(X_train, y_train)

score = model.score(X_test, y_test)
print(f"Acurácia na previsão de razão: {score:.2%}")

# Ver quais razões são mais comuns
print("\nRazões de rejeição mais comuns:")
print(df_rejected['rejectionReason'].value_counts())
```

## 📈 Métricas Importantes

1. **ROI por Rede**: Qual rede tem melhor retorno?
2. **ROI por Token**: Quais tokens são mais lucrativos?
3. **Timing**: Qual horário do dia tem mais oportunidades?
4. **Dutch Auctions**: São mais lucrativas que Limit Orders?
5. **Taxa de Sucesso**: Qual % das execuções são bem-sucedidas?
6. **Gas Efficiency**: Qual rede tem melhor relação lucro/gas?

## 🎯 Próximos Passos

1. Coletar dados por algumas horas/dias
2. Analisar padrões
3. Ajustar parâmetros (minProfitPercentage, maxGasPriceGwei)
4. Treinar modelo de ML para prever oportunidades lucrativas
5. Otimizar estratégia baseada nos dados

## 🤖 Análise Automatizada com Machine Learning

### Script Python Completo

Foi criado um script Python completo (`analise_ml.py`) que faz análise automatizada:

#### Instalação

```bash
pip install -r requirements_analise.txt
```

#### Execução

```bash
python analise_ml.py
```

#### O que o script faz:

1. **Carrega todos os dados Parquet** da pasta `data/`
2. **Estatísticas básicas**:
   - Taxa de lucratividade geral
   - Razões de rejeição mais comuns
   - Análise por rede
   
3. **Gráficos gerados**:
   - `analise_lucratividade.png` - Distribuição de lucratividade, por rede, razões de rejeição, por hora
   - `analise_rede.png` - Volume, lucro médio, taxa de lucratividade e gas por rede
   - `analise_token.png` - Top tokens negociados, mais lucrativos, taxa de lucratividade
   - `analise_temporal.png` - Análise por hora, dia da semana, evolução temporal
   
4. **Machine Learning**:
   - **Modelo de Previsão de Lucratividade**: Prever se uma ordem será lucrativa
   - **Modelo de Razão de Rejeição**: Prever qual será a razão de rejeição
   - Feature importance (quais fatores são mais importantes)
   - Matrizes de confusão
   
5. **Relatório em texto** (`relatorio_analise.txt`):
   - Resumo completo das análises
   - Top tokens e redes
   - Razões de rejeição

#### Exemplo de uso:

```python
from analise_ml import UniswapXAnalyzer

# Criar analisador
analyzer = UniswapXAnalyzer(data_dir='data')

# Executar análise completa
analyzer.run_full_analysis()

# Ou executar análises individuais
analyzer.load_data()
analyzer.plot_profitability_distribution()
analyzer.train_profitability_model()
```

#### Arquivos gerados:

- `analise_lucratividade.png` - Gráficos de lucratividade
- `analise_rede.png` - Análise por rede
- `analise_token.png` - Análise por token
- `analise_temporal.png` - Análise temporal
- `importancia_das_features_lucratividade.png` - Importância das features
- `matriz_de_confusao_lucratividade.png` - Matriz de confusão (lucratividade)
- `matriz_de_confusao_razao_de_rejeicao.png` - Matriz de confusão (razão)
- `relatorio_analise.txt` - Relatório em texto
