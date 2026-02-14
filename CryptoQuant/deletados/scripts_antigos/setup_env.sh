#!/bin/bash
# Script de setup automatizado para Linux/Mac (Conda)
# Cria ambiente Python 3.11 e instala todas as dependências

set -e  # Para em caso de erro

echo "============================================================"
echo "QUANT FACTORY - Setup Automatizado"
echo "============================================================"
echo ""

# Verifica se conda está disponível
if ! command -v conda &> /dev/null; then
    echo "ERRO: Conda não encontrado. Instale Anaconda ou Miniconda primeiro."
    exit 1
fi

echo "[1/5] Criando ambiente conda com Python 3.11..."
conda create -n quant_factory python=3.11 -y

echo ""
echo "[2/5] Ativando ambiente..."
source "$(conda info --base)/etc/profile.d/conda.sh"
conda activate quant_factory

echo ""
echo "[3/5] Navegando para diretório do projeto..."
cd "$(dirname "$0")"

echo ""
echo "[4/5] Instalando dependências..."
pip install -r requirements.txt

echo ""
echo "[5/5] Instalando pacote em modo desenvolvimento..."
pip install -e .

echo ""
echo "============================================================"
echo "SETUP CONCLUÍDO COM SUCESSO!"
echo "============================================================"
echo ""
echo "Para usar o ambiente:"
echo "  conda activate quant_factory"
echo "  cd CryptoQuant"
echo "  python example_usage.py"
echo ""
