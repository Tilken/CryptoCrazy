# 🚀 Setup Rápido - Quant Factory

## ⚠️ IMPORTANTE: Instalar o Pacote

Após criar o ambiente e instalar dependências, você **DEVE** instalar o pacote:

```bash
cd CryptoQuant
pip install -e .
```

Isso permite que os imports `from CryptoQuant...` funcionem.

## Comando Único Completo (Conda - Recomendado)

Execute este comando completo no terminal:

```bash
conda create -n quant_factory python=3.11 -y && conda activate quant_factory && cd CryptoQuant && pip install -r requirements.txt && pip install -e . && python test_all.py
```

**Ou use o script de setup:**

### Windows:
```cmd
cd CryptoQuant
setup_env.bat
```

### Linux/Mac:
```bash
cd CryptoQuant
chmod +x setup_env.sh
./setup_env.sh
```

## ✅ Verificação Pós-Instalação

Após o setup, verifique as versões críticas:

```bash
python -c "import sys; print(f'Python: {sys.version_info.major}.{sys.version_info.minor}')"
python -c "import numpy; print(f'NumPy: {numpy.__version__}')"
python -c "import numba; print(f'Numba: {numba.__version__}')"
python -c "import vectorbt; print(f'VectorBT instalado: OK')"
```

**Versões esperadas:**
- ✅ Python: 3.10 ou 3.11
- ✅ NumPy: 1.23.5 - 1.26.x (NÃO 2.0+)
- ✅ Numba: 0.58.0+

## 📝 Arquivos Corrigidos

1. ✅ `setup.py` - Versões pinadas, `python_requires='>=3.10,<3.12'`
2. ✅ `requirements.txt` - NumPy < 2.0, versões compatíveis
3. ✅ `example_usage.py` - Removido hack de sys.path, verificação de import
4. ✅ `example_genetic.py` - Removido hack de sys.path, verificação de import
5. ✅ `data_engine/loader.py` - Sintaxe Polars atualizada (group_by_dynamic)

## 🎯 Próximos Passos

Após setup bem-sucedido:

```bash
# Ativar ambiente
conda activate quant_factory

# Executar exemplos
cd CryptoQuant
python example_usage.py      # Fase 1: Data Engine + Physics
python example_genetic.py    # Fase 2: Motor Genético
```
