import pandas as pd
import requests
import time
import os

# ==========================================
# CONFIGURAÇÕES DE INTEGRAÇÃO
# ==========================================
HELIUS_API_KEY = "f5d349c3-9ee9-47c1-88ae-abb37ac3e730"
# [INTEGRAÇÃO] Aponta para o arquivo do Hunter V3
INPUT_FILE = "baleias_encontradas_v3.csv" 
OUTPUT_FILE = "relatorio_baleias_final.csv"

def get_all_token_transactions(mint_address):
    """
    [CRÍTICO] Loop de paginação para pegar TODO o histórico, 
    não apenas as últimas 100 transações.
    """
    base_url = f"https://api-mainnet.helius-rpc.com/v0/addresses/{mint_address}/transactions"
    all_txs = []
    last_signature = None
    
    print(f"   -> Baixando histórico completo para {mint_address}...")
    
    while True:
        params = {
            "api-key": HELIUS_API_KEY,
            "type": "TRANSFER",
            "limit": 100
        }
        if last_signature:
            params["before"] = last_signature

        try:
            response = requests.get(base_url, params=params)
            data = response.json()

            if not data or not isinstance(data, list):
                break 

            all_txs.extend(data)
            last_signature = data[-1]['signature']
            
            # Limite de segurança para não travar em tokens gigantes
            if len(all_txs) > 3000:
                print("   [!] Limite de 3000 txs atingido (amostra suficiente).")
                break
                
            time.sleep(0.1) 

        except Exception as e:
            print(f"   [!] Erro API: {e}")
            break

    return all_txs

def process_whales(transactions, dev_wallet, mint_address):
    """Identifica quem comprou cedo e lucrou."""
    wallets = {}
    # Inverter para ordem cronológica (Criação -> Agora)
    txs_chrono = transactions[::-1]

    for tx in txs_chrono:
        if "tokenTransfers" not in tx: continue
        
        for t in tx["tokenTransfers"]:
            receiver = t.get("toUserAccount")
            sender = t.get("fromUserAccount")
            amount = t.get("tokenAmount", 0)
            
            if t["mint"] == mint_address:
                # Compra/Recebimento
                if receiver and receiver != dev_wallet:
                    if receiver not in wallets: wallets[receiver] = {"bought": 0, "sold": 0}
                    wallets[receiver]["bought"] += amount
                
                # Venda/Envio
                if sender and sender != dev_wallet:
                    if sender not in wallets: wallets[sender] = {"bought": 0, "sold": 0}
                    wallets[sender]["sold"] += amount

    # Filtra Baleias Vencedoras (Comprou muito E vendeu)
    winners = []
    for w, data in wallets.items():
        if data["bought"] > 0 and data["sold"] > 0:
            # Quem realizou lucro significativo
            winners.append({
                "mint": mint_address,
                "whale_wallet": w,
                "volume_bought": data["bought"],
                "volume_sold": data["sold"]
            })
            
    # Retorna top 5 por volume vendido
    return sorted(winners, key=lambda x: x["volume_sold"], reverse=True)[:5]

def main():
    print("="*60)
    print(" BACKTEST DE BALEIAS (Conectado ao Hunter V3)")
    print("="*60)

    if not os.path.exists(INPUT_FILE):
        print(f"[ERRO] Arquivo '{INPUT_FILE}' não encontrado.")
        return

    df = pd.read_csv(INPUT_FILE)
    # Remove duplicatas de tokens para não analisar o mesmo 2x
    if 'mint' in df.columns:
        df = df.drop_duplicates(subset=['mint'])
    
    print(f"[*] Carregados {len(df)} tokens vencedores.")
    
    all_whales = []

    for index, row in df.iterrows():
        mint = row['mint']
        dev = row['dev_wallet']
        
        print(f"\n[{index+1}/{len(df)}] Token: {mint}")
        
        txs = get_all_token_transactions(mint)
        if txs:
            top_whales = process_whales(txs, dev, mint)
            if top_whales:
                print(f"   -> {len(top_whales)} baleias detectadas.")
                all_whales.extend(top_whales)
            else:
                print("   -> Nenhuma baleia relevante.")
        
    if all_whales:
        pd.DataFrame(all_whales).to_csv(OUTPUT_FILE, index=False)
        print(f"\n[SUCESSO] Relatório salvo em '{OUTPUT_FILE}'")

if __name__ == "__main__":
    main()