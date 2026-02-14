"""
Setup script para instalação do Quant Factory em modo desenvolvimento.

IMPORTANTE: Este pacote requer Python 3.10 ou 3.11.
Python 3.12+ e 3.14 não são suportados devido a incompatibilidades com Numba/VectorBT.
"""

from setuptools import setup, find_packages

# Encontra todos os pacotes
packages = find_packages()

setup(
    name="CryptoQuant",
    version="0.1.0",
    description="Sistema de Trading Algoritmico de Proxima Geracao",
    author="Quant Factory Team",
    packages=packages,
    install_requires=[
        # Data Processing (Polars)
        # Polars 0.20+ suporta Python 3.8-3.12
        "polars>=0.20.0",
        "pyarrow>=14.0.0",
        
        # Backtesting & Vectorization
        # CRÍTICO: VectorBT não suporta NumPy 2.0+
        # VectorBT 0.28.2+ suporta Python 3.6-3.12 (incluindo 3.11)
        "numpy>=1.23.5,<2.0.0",
        "vectorbt>=0.28.0",  # Versão mais recente compatível com Python 3.11
        "numba>=0.58.0,<0.60.0",
        
        # Genetic Programming
        "deap>=1.4.1,<1.5.0",
        
        # Physics & Fractal Analysis
        "nolds>=0.5.2,<0.6.0",
        "scipy>=1.11.0,<1.13.0",  # Compatível com NumPy < 2.0
        
        # Statistical Validation
        "scikit-learn>=1.3.0,<1.5.0",
        
        # Portfolio Optimization
        "pyportfolioopt>=1.5.5,<1.6.0",
        
        # Utilities (compatibilidade)
        "pandas>=2.0.0,<2.2.0",  # Compatível com NumPy < 2.0
        "python-dateutil>=2.8.2",
        "pytz>=2023.3",
    ],
    python_requires=">=3.10,<3.12",  # Python 3.10 ou 3.11 apenas
    extras_require={
        "indicators": [
            "pandas-ta>=0.3.14b0",  # Opcional: indicadores técnicos completos
        ],
    },
)
