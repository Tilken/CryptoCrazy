# Instalação do Quant Factory

## Opção 1: Instalação em Modo Desenvolvimento (Recomendado)

Execute do diretório `CryptoQuant`:

```bash
cd CryptoQuant
pip install -e .
```

Isso instala o pacote em modo "editable", permitindo que você modifique o código e os imports funcionem de qualquer lugar.

**Depois disso, você pode executar de qualquer lugar:**
```bash
python CryptoQuant/example_usage.py
# ou
cd CryptoQuant
python example_usage.py
```

## Opção 2: Executar do Diretório Pai (Sem Instalação)

Execute o script do diretório `CryptoCrazy` (pai):

```bash
cd CryptoCrazy
python CryptoQuant/example_usage.py
```

## Opção 3: Scripts Auxiliares

Use os scripts fornecidos que configuram o caminho automaticamente:

**Windows (PowerShell):**
```powershell
cd CryptoQuant
.\run_example.ps1
```

**Windows (CMD):**
```cmd
cd CryptoQuant
run_example.bat
```

## Opção 4: Usar sys.path (Já Implementado)

O arquivo `example_usage.py` já inclui código para adicionar o diretório pai ao PYTHONPATH automaticamente. Deve funcionar mesmo executando de dentro de `CryptoQuant`:

```bash
cd CryptoQuant
python example_usage.py
```

## Verificar Instalação

Após instalar (Opção 1), teste os imports:

```bash
python -c "from CryptoQuant.data_engine import DataLoader; print('✅ Import funcionando!')"
```

## Solução de Problemas

Se ainda tiver erro de importação:

1. **Verifique que está no diretório correto:**
   ```bash
   # Deve mostrar CryptoCrazy
   cd CryptoCrazy
   python CryptoQuant/example_usage.py
   ```

2. **Instale em modo desenvolvimento:**
   ```bash
   cd CryptoQuant
   pip install -e .
   ```

3. **Verifique a estrutura:**
   ```
   CryptoCrazy/
     └── CryptoQuant/
         ├── __init__.py
         ├── data_engine/
         ├── physics_lab/
         └── example_usage.py
   ```
