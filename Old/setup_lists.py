import pandas as pd
import os
from datetime import datetime

# Configuração
BLACKLIST_FILE = "blacklist_devs.csv"
WHITELIST_FILE = "whitelist_devs.csv"

def setup():
    # 1. Criar Blacklist com o Vilão conhecido
    if not os.path.exists(BLACKLIST_FILE):
        print(f"[*] Criando {BLACKLIST_FILE}...")
        df_black = pd.DataFrame([
            {
                "dev_wallet": "DtfLhjDinSS55ze1eirDuqMTtuhjuktbfcobwvzdpKa2", 
                "reason": "Scammer Serial (990 tokens)", 
                "date": datetime.now()
            }
        ])
        df_black.to_csv(BLACKLIST_FILE, index=False)
        print("   -> Vilão 'DtfLhj...' adicionado.")
    else:
        print(f"   -> {BLACKLIST_FILE} já existe.")

    # 2. Criar Whitelist Vazia
    if not os.path.exists(WHITELIST_FILE):
        print(f"[*] Criando {WHITELIST_FILE}...")
        df_white = pd.DataFrame(columns=["dev_wallet", "reason", "date"])
        df_white.to_csv(WHITELIST_FILE, index=False)
    else:
        print(f"   -> {WHITELIST_FILE} já existe.")

if __name__ == "__main__":
    setup()