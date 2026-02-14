# Quant Factory - Fase 1: Fundação e Data Engine

Sistema de Trading Algorítmico de Próxima Geração baseado em Programação Genética, Econofísica e Validação Estatística Avançada.

## 📁 Estrutura do Projeto

```
CryptoQuant/
├── data_engine/          # Motor de processamento de dados (Polars)
│   ├── __init__.py
│   └── loader.py         # DataLoader com LazyFrames
├── physics_lab/          # Laboratório de Econofísica
│   ├── __init__.py
│   ├── entropy.py        # Entropia de Shannon
│   └── fractal.py        # Expoente de Hurst
├── genome/               # Programação Genética (Fase 2)
├── simulation/           # Backtesting vetorizado (Fase 2)
├── validation/           # Validação estatística (Fase 2)
├── portfolio/            # Otimização de portfólio (Fase 2)
├── requirements.txt
└── README.md
```

## 🚀 Instalação

### ⚠️ Requisitos Críticos

- **Python 3.10 ou 3.11** (Python 3.12+ e 3.14 NÃO são suportados)
- **NumPy < 2.0** (VectorBT não suporta NumPy 2.0+)

### Setup Rápido (Conda - Recomendado)

```bash
# Comando único completo
conda create -n quant_factory python=3.11 -y && conda activate quant_factory && cd CryptoQuant && pip install -r requirements.txt && pip install -e . && python test_all.py
```

**Ou use o script automatizado:**
- Windows: `setup_env.bat`
- Linux/Mac: `./setup_env.sh`

Veja `QUICK_SETUP.md` para detalhes completos.

### Setup Manual

1. **Criar ambiente Python 3.11:**
```bash
conda create -n quant_factory python=3.11 -y
conda activate quant_factory
```

2. **Instalar dependências:**
```bash
cd CryptoQuant
pip install -r requirements.txt
pip install -e .
```

Isso instala o pacote em modo desenvolvimento, permitindo imports absolutos.

### 3. Testar Instalação

```bash
python test_all.py
```

Se todos os imports funcionarem, o script conclui sem erros (verifique a saída do teste).

### 4. Executar Exemplos

```bash
# Do diretório CryptoCrazy (recomendado)
cd ..
python CryptoQuant/example_usage.py

# Ou do diretório CryptoQuant (se instalou com pip install -e .)
cd CryptoQuant
python example_usage.py
```

**Nota:** Se tiver problemas de importação, consulte `INSTALL.md` para soluções alternativas.

## 💡 Conceitos Fundamentais

### Avaliação Preguiçosa (Lazy Evaluation) com Polars

O `DataLoader` utiliza `LazyFrames` do Polars, que implementam **avaliação preguiçosa**:

1. **Construção do Plano**: Quando você encadeia operações (ex: `filter()`, `select()`, `group_by()`), o Polars não executa nada imediatamente. Em vez disso, constrói um **plano de execução otimizado**.

2. **Otimização Automática**: O Polars analisa todo o plano e:
   - **Funde operações**: Combina múltiplas operações em uma única passada
   - **Reordena operações**: Move filtros para antes de transformações pesadas
   - **Minimiza cópias**: Reutiliza memória sempre que possível

3. **Execução Paralela**: Quando você chama `.collect()`, o Polars executa o plano otimizado usando todos os núcleos da CPU disponíveis.

**Exemplo Prático:**
```python
# Estas operações NÃO executam imediatamente - apenas constroem o plano
lazy_plan = (
    pl.scan_csv("large_file.csv")
    .filter(pl.col("volume") > 1000)
    .select(["timestamp", "close", "volume"])
    .group_by("date")
    .agg([pl.col("close").mean()])
)

# Apenas aqui o Polars executa tudo de uma vez, otimizado
result = lazy_plan.collect()
```

Isso é **crítico** para algoritmos genéticos que precisam processar terabytes de dados de tick em milhares de backtests.

## 📊 Uso Básico

### DataLoader - Carregamento e Reamostragem

```python
from CryptoQuant.data_engine import DataLoader

# Carrega CSV de forma lazy (não lê o arquivo ainda)
loader = DataLoader.from_csv("data/tick_data.csv", lazy=True)

# Reamostra de Ticks para M1 (resolve "Ilusão Intra-bar")
m1_data = loader.resample(
    time_column="timestamp",
    interval="1m",
    agg_dict={
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "volume": "sum"
    }
)

# Converte para NumPy (compatível com VectorBT)
numpy_array = m1_data.to_numpy(columns=["open", "high", "low", "close"])

# Ou materializa como DataFrame do Polars
df = m1_data.collect()
```

### Entropia de Shannon - Detecção de Regime

```python
from CryptoQuant.physics_lab import calculate_shannon_entropy, detect_low_entropy_regime
import polars as pl

# Carrega dados
df = pl.read_csv("data/prices.csv")

# Calcula entropia rolante (janela de 252 dias)
entropy = calculate_shannon_entropy(
    returns=df["close"],
    window=252,
    bins=50,
    normalize=True
)

# Detecta regimes de baixa entropia (herding behavior)
low_entropy = detect_low_entropy_regime(entropy, threshold=0.3)

# Quando low_entropy == True, ativar "Circuit Breaker"
# (não abrir novas posições, apertar stop losses)
```

### Expoente de Hurst - Classificação de Regime

```python
from CryptoQuant.physics_lab import (
    calculate_hurst_exponent,
    calculate_rolling_hurst,
    classify_market_regime,
    is_strategy_compatible
)

# Calcula Hurst para série completa
hurst = calculate_hurst_exponent(prices, method="R/S")

# Classifica regime
regime = classify_market_regime(hurst)
# Retorna: "random_walk", "trending", ou "mean_reverting"

# Verifica compatibilidade de estratégia
is_compatible = is_strategy_compatible(
    strategy_type="trend_following",
    hurst=hurst,
    threshold=0.1
)

# Se is_compatible == False, NÃO operar a estratégia
```

## 🔬 Filtros de Regime de Mercado

O sistema implementa dois filtros principais (Seção 5 do manifesto):

### 1. Entropia de Shannon
- **Baixa Entropia (< 0.3)**: Mercado em estado de alta ordem (herding)
- **Risco**: Precede crashes ou reversões violentas
- **Ação**: Ativar "Circuit Breaker" interno

### 2. Expoente de Hurst
- **H ≈ 0.5**: Passeio Aleatório → Não operar
- **H > 0.5**: Persistência (Tendência) → Priorizar Trend Following
- **H < 0.5**: Anti-persistência → Priorizar Mean Reversion

## 🎯 Status do Projeto

- **✅ Fase 1**: Fundação e Data Engine (COMPLETA)
- **✅ Fase 2**: Motor Genético (DEAP) e Simulação (VectorBT) (COMPLETA)
- **✅ Fase 3**: Validação Estatística (CPCV, DSR) (COMPLETA)
- **✅ Fase 4**: Construção de Portfólio (HRP, RMT) (COMPLETA)
- **✅ Fase 5**: Operação em Produção (COMPLETA)
- **✅ Fase 6**: Mineração contínua + Interface NiceGUI (COMPLETA)

**Detalhes por fase:** `README_FASE3.md`, `README_FASE4.md`, `README_FASE5.md`, `README_FASE6.md`. **Visão geral:** `RESUMO_COMPLETO.md`.

## 📚 Referências

- Manifesto Técnico: "Arquitetura de Sistemas de Trading Algorítmico de Próxima Geração"
- Polars: https://pola-rs.github.io/polars/
- VectorBT: https://vectorbt.dev/
- DEAP: https://deap.readthedocs.io/
