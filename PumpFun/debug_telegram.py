import os
import requests
from dotenv import load_dotenv

# 1. Tenta carregar o .env
print("📂 Carregando arquivo .env...")
load_dotenv()

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

# 2. Verifica se as variáveis existem
print(f"🔑 Token encontrado? {'SIM' if TOKEN else 'NÃO'}")
if TOKEN:
    print(f"   Fragmento: {TOKEN[:5]}...{TOKEN[-5:]}")
print(f"🆔 Chat ID encontrado? {'SIM' if CHAT_ID else 'NÃO'}")
print(f"   ID: {CHAT_ID}")

# 3. Tenta enviar mensagem via HTTP puro (sem async para isolar erro)
if TOKEN and CHAT_ID:
    print("\n📨 Tentando enviar mensagem de teste...")
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": "🚨 TESTE DE DEBUG: Se você ler isso, seu .env está perfeito!",
        "parse_mode": "Markdown"
    }
    
    try:
        response = requests.post(url, json=payload, timeout=10)
        print(f"📡 Status Code: {response.status_code}")
        print(f"📄 Resposta: {response.text}")
        
        if response.status_code == 200:
            print("\n✅ SUCESSO! O problema não é o .env, é a lógica do Sentinela.")
        else:
            print("\n❌ FALHA! Verifique o Token ou Chat ID.")
            if response.status_code == 401:
                print("   -> Erro 401: O Token do Bot está errado.")
            elif response.status_code == 400:
                print("   -> Erro 400: O Chat ID está errado ou o bot não é admin.")
            elif response.status_code == 403:
                print("   -> Erro 403: Você não iniciou o bot. Vá no Telegram e clique em /start.")
    except Exception as e:
        print(f"❌ Erro de Conexão: {e}")
else:
    print("\n❌ ERRO: Variáveis de ambiente vazias. Verifique o arquivo .env")