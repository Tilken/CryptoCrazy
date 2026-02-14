# 🤖 Como Usar a Análise de Machine Learning

## 📋 Pré-requisitos

1. Python 3.8 ou superior instalado
2. Dados coletados na pasta `data/` (arquivos Parquet)

## 🚀 Instalação Rápida

```bash
# Instalar dependências
pip install -r requirements_analise.txt
```

## ▶️ Executar Análise

```bash
# Executar análise completa
python analise_ml.py
```

## 📊 O que será gerado:

### Gráficos (PNG):
1. **analise_lucratividade.png** - Distribuição geral, por rede, razões de rejeição, por hora
2. **analise_rede.png** - Volume, lucro médio, taxa de lucratividade, gas por rede
3. **analise_token.png** - Top tokens negociados e mais lucrativos
4. **analise_temporal.png** - Análise por hora, dia da semana, evolução temporal
5. **importancia_das_features_lucratividade.png** - Quais fatores são mais importantes
6. **matriz_de_confusao_lucratividade.png** - Precisão do modelo de lucratividade
7. **matriz_de_confusao_razao_de_rejeicao.png** - Precisão do modelo de razão

### Relatórios:
- **relatorio_analise.txt** - Resumo completo em texto

## 🔍 Exemplo de Saída

```
======================================================================
🚀 INICIANDO ANÁLISE COMPLETA
======================================================================

📊 CARREGANDO DADOS
======================================================================
📁 Encontrados 5 arquivo(s) Parquet
   ✅ trading_data_mainnet_2026-01-26T01-38-37.parquet: 1,234 registros
   ✅ trading_data_arbitrum_2026-01-26T02-15-00.parquet: 567 registros
   
✅ Total de registros carregados: 1,801
📅 Período: 2026-01-26 01:38:37 até 2026-01-26 05:30:00

📈 ESTATÍSTICAS BÁSICAS
======================================================================

💰 LUCratividade Geral:
   Total de ordens: 1,801
   Lucrativas: 234 (12.99%)
   Não lucrativas: 1,567 (87.01%)

🚫 RAZÕES DE REJEIÇÃO (Top 10):
   market_price_too_low: 856 (54.58%)
   below_min_profit: 432 (27.57%)
   gas_too_high: 189 (12.07%)
   ...

🤖 MACHINE LEARNING - Previsão de Lucratividade
======================================================================
📈 Métricas do Modelo:
   Acurácia: 0.8542 (85.42%)
   Precisão: 0.8234
   Recall: 0.8542
   F1-Score: 0.8381

🔝 Top 10 Features Mais Importantes:
   marketOutputAmountReadable: 0.2341
   gasPriceGwei: 0.1892
   outputAmountReadable: 0.1567
   ...
```

## 🎯 Interpretação dos Resultados

### Taxa de Lucratividade
- **Alta taxa (>20%)**: Boa estratégia, muitas oportunidades
- **Baixa taxa (<5%)**: Ajustar parâmetros (minProfitPercentage, maxGasPriceGwei)

### Razões de Rejeição
- **market_price_too_low**: Preço de mercado menor que requerido - normal
- **below_min_profit**: Abaixo do lucro mínimo - ajustar `minProfitPercentage`
- **gas_too_high**: Gas muito caro - ajustar `maxGasPriceGwei` ou mudar de rede

### Por Rede
- Identificar qual rede tem melhor taxa de lucratividade
- Comparar gas prices entre redes

### Por Token
- Identificar quais tokens são mais lucrativos
- Focar em tokens com alta taxa de lucratividade

### Machine Learning
- **Acurácia >80%**: Modelo confiável para prever lucratividade
- **Feature Importance**: Mostra quais fatores são mais importantes
- Use o modelo para filtrar ordens antes de processar

## 🔧 Personalização

Você pode modificar o script `analise_ml.py` para:
- Adicionar mais features
- Usar outros algoritmos de ML (XGBoost, LightGBM, etc.)
- Criar gráficos customizados
- Exportar dados para Excel/CSV

## ❓ Problemas Comuns

### "Nenhum arquivo Parquet encontrado"
- Certifique-se de que o código TypeScript está rodando e salvando dados
- Verifique se a pasta `data/` existe e contém arquivos `.parquet`

### "Dados insuficientes para treinar modelo"
- Colete mais dados (deixe o código rodando por mais tempo)
- Mínimo recomendado: 100 amostras para lucratividade, 50 para razão

### Erro ao instalar dependências
```bash
# Tente atualizar pip primeiro
python -m pip install --upgrade pip
pip install -r requirements_analise.txt
```

## 📚 Próximos Passos

1. **Coletar mais dados**: Deixe o código rodando por horas/dias
2. **Analisar padrões**: Use os gráficos para identificar padrões
3. **Ajustar parâmetros**: Baseado nas análises, ajuste o código TypeScript
4. **Otimizar estratégia**: Use o modelo de ML para filtrar ordens
5. **Backtesting**: Teste a estratégia otimizada com dados históricos
