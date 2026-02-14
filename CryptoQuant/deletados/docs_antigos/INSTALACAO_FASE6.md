# Instalação Fase 6 - Interface Visual

## Dependências Adicionais

A Fase 6 requer dependências adicionais para a interface visual:

```bash
pip install streamlit>=1.28.0 plotly>=5.17.0
```

Ou instale todas as dependências:

```bash
cd CryptoQuant
pip install -r requirements.txt
pip install -e .
```

## Executar Interface

```bash
# Do diretório CryptoQuant
streamlit run app.py

# Ou do diretório pai
streamlit run CryptoQuant/app.py
```

A interface abrirá automaticamente no navegador.

## Verificação Rápida

```bash
# Verifica se Streamlit está instalado
python -c "import streamlit; print('OK')"

# Verifica se Plotly está instalado
python -c "import plotly; print('OK')"

# Verifica se workflow está funcionando
python -c "from CryptoQuant.workflow import StrategyMiner; print('OK')"
```

## Estrutura Criada

```
CryptoQuant/
├── workflow/
│   ├── __init__.py
│   ├── miner.py          # StrategyMiner - Motor de mineração
│   └── databank.py       # StrategyDatabank - Armazenamento
├── app.py                 # Interface Streamlit
└── data/
    └── databank/          # Estratégias salvas (criado automaticamente)
        ├── strategies/    # Funções compiladas (.pkl)
        ├── metadata.parquet
        └── STRAT_*_record.json
```

## Próximos Passos

1. Instale Streamlit e Plotly
2. Execute `streamlit run app.py`
3. Configure e inicie mineração
4. Analise e otimize portfólio
