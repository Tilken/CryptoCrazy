# Como Executar a Interface (NiceGUI)

A aplicação **Quant Factory Pro** usa **NiceGUI** (não Streamlit). A interface oferece abas de Configuração, Mineração e Portfólio.

## ✅ Forma mais fácil

### Windows

```cmd
cd CryptoQuant
run_app.bat
```

O script:
- Verifica se Python e o pacote CryptoQuant estão disponíveis
- Instala NiceGUI se necessário
- Executa a aplicação com `python app.py`

### Linux/Mac

```bash
cd CryptoQuant
pip install -e .   # se ainda não instalou
pip install nicegui plotly
python app.py
```

## 🌐 Acesso

Após iniciar:
- **URL:** `http://localhost:8080`
- O navegador pode abrir automaticamente; se não abrir, acesse o endereço acima.

## 🛑 Parar o servidor

- Pressione `Ctrl+C` no terminal onde o app está rodando.

## 📋 Pré-requisitos

1. **Ambiente:** Python 3.10 ou 3.11 (recomendado: `conda create -n quant_factory python=3.11`).
2. **Pacote instalado:** do diretório `CryptoQuant`, execute `pip install -e .`.
3. **Dependências:** `pip install -r requirements.txt` (já inclui NiceGUI e Plotly).

## ❓ Troubleshooting

### Erro: "No module named 'nicegui'"
```bash
pip install nicegui
```

### Erro: "No module named 'CryptoQuant'"
- Execute a partir da raiz do repositório ou do diretório `CryptoQuant`.
- Instale o pacote: `cd CryptoQuant` e `pip install -e .`.
- Se estiver no diretório pai: `python CryptoQuant/app.py` (com o pacote instalado).

### Erro: "Port 8080 already in use"
- Feche outra instância do app ou altere a porta em `app.py` (parâmetro `port=` em `ui.run(...)`).

## 📝 Notas

- A aplicação é iniciada com **`python app.py`** (não há comando `streamlit run`).
- Certifique-se de estar no ambiente onde o CryptoQuant foi instalado (ex.: `conda activate quant_factory`).
