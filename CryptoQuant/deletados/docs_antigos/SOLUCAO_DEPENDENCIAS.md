# Solução: Erro de Importação de Dependências

## Problema

Você vê erros como:
- `No module named 'polars'`
- `No module named 'vectorbt'`
- `No module named 'CryptoQuant'`

Isso significa que as dependências não estão instaladas no ambiente Python que o Streamlit está usando.

## ✅ Solução Rápida

### Opção 1: Script Automatizado (Mais Fácil)

Execute o script que instala tudo automaticamente:

```bash
# Do diretório CryptoQuant
install_dependencies.bat
```

Este script:
1. Instala todas as dependências do `requirements.txt`
2. Instala o pacote CryptoQuant em modo desenvolvimento
3. Verifica se tudo foi instalado corretamente

### Opção 2: Instalação Manual Completa

```bash
# 1. Instale todas as dependências
pip install -r requirements.txt

# 2. Instale o pacote em modo desenvolvimento
pip install -e .

# 3. Verifique se funcionou
python -c "import CryptoQuant; print('OK')"
```

### Opção 3: Instalação Individual

Se quiser instalar apenas o que falta:

```bash
# Dependências principais
pip install polars pyarrow numpy vectorbt deap nolds scipy scikit-learn pyportfolioopt pandas streamlit plotly

# Instale o pacote
pip install -e .
```

## 🔍 Verificação

Para verificar se tudo está instalado:

```bash
# Teste imports principais
python -c "import polars; print('Polars OK')"
python -c "import vectorbt; print('VectorBT OK')"
python -c "import CryptoQuant; print('CryptoQuant OK')"
python -c "import streamlit; print('Streamlit OK')"
```

Ou execute o script de teste:

```bash
python test_all.py
```

## ⚠️ Ambiente Python

**IMPORTANTE:** Certifique-se de usar o mesmo ambiente Python para:
1. Instalar dependências
2. Executar o Streamlit

Para verificar qual Python está sendo usado:

```bash
# Verifica qual Python
where python

# Verifica versão
python --version

# Deve ser Python 3.10 ou 3.11
```

## 📋 Comandos Completos (Conda)

Se você está usando Conda:

```bash
# 1. Ative o ambiente
conda activate quant_factory

# 2. Instale dependências
pip install -r requirements.txt

# 3. Instale o pacote
pip install -e .

# 4. Execute o app
streamlit run app.py
```

## 🛠️ Troubleshooting

### Erro: "pip não é reconhecido"
- Use: `python -m pip install ...`
- Ou instale pip primeiro

### Erro: "Permission denied"
- Use: `pip install --user ...`
- Ou execute como administrador

### Erro: "No module named 'CryptoQuant'"
- Execute: `pip install -e .` do diretório CryptoQuant
- Verifique se está no diretório correto

### Múltiplos Pythons Instalados
Se você tem múltiplos Pythons (Windows Store, Anaconda, etc.):

```bash
# Use o Python específico do Anaconda
C:\Users\tilke\anaconda3\python.exe -m pip install -r requirements.txt
C:\Users\tilke\anaconda3\python.exe -m pip install -e .

# Execute o Streamlit com o mesmo Python
C:\Users\tilke\anaconda3\Scripts\streamlit.exe run app.py
```

## 📝 Checklist de Instalação

- [ ] Python 3.10 ou 3.11 instalado
- [ ] Dependências instaladas (`pip install -r requirements.txt`)
- [ ] Pacote instalado (`pip install -e .`)
- [ ] Teste de imports passou (`python test_all.py`)
- [ ] Streamlit instalado (`pip install streamlit`)
- [ ] App executando (`streamlit run app.py`)

## 🚀 Próximos Passos

Após instalar tudo:

1. Execute: `streamlit run app.py`
2. Ou use: `run_app.bat`
3. A interface abrirá em `http://localhost:8501`
