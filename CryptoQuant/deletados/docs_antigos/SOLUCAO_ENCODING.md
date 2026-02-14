# Solução: Erro de Encoding no requirements.txt

## Problema

Erro ao executar `pip install -r requirements.txt`:
```
UnicodeDecodeError: 'charmap' codec can't decode byte 0x8d in position 502
```

Isso acontece porque o arquivo `requirements.txt` tem caracteres especiais (acentos) que o pip não consegue ler com o encoding padrão do Windows (cp1252).

## ✅ Solução

### Opção 1: Usar Versão Limpa (Recomendado)

Use o arquivo `requirements_clean.txt` que não tem acentos:

```bash
pip install -r requirements_clean.txt
```

### Opção 2: Instalação Manual

Instale as dependências diretamente sem usar o arquivo:

```bash
pip install polars pyarrow numpy vectorbt numba deap nolds scipy scikit-learn pyportfolioopt pandas python-dateutil pytz streamlit plotly
```

### Opção 3: Corrigir Encoding

Se quiser manter o `requirements.txt` original, salve-o como UTF-8:

1. Abra o arquivo em um editor (VS Code, Notepad++)
2. Salve como UTF-8 (sem BOM)
3. Tente instalar novamente

## 🔧 Scripts Atualizados

Os scripts `.bat` foram atualizados para:
- Tentar primeiro o `requirements.txt`
- Se falhar, usar `requirements_clean.txt`
- Se ainda falhar, instalar manualmente

## 📝 Arquivos Criados

1. **`requirements.txt`** - Versão corrigida (sem acentos nos comentários)
2. **`requirements_clean.txt`** - Versão minimalista (apenas dependências, sem comentários)
3. **`INSTALAR_TUDO.bat`** - Atualizado com fallback automático

## 🚀 Próximos Passos

Execute novamente:

```bash
INSTALAR_TUDO.bat
```

Ou manualmente:

```bash
pip install -r requirements_clean.txt
pip install -e .
streamlit run app.py
```
