import requests
import time
import pandas as pd
import os
from datetime import datetime, timedelta

# ==========================================
# CONFIGURAÇÕES
# ==========================================
HELIUS_API_KEY = "f5d349c3-9ee9-47c1-88ae-abb37ac3e730"
RPC_URL = f"https://mainnet.helius-rpc.com/?api-key={HELIUS_API_KEY}"

OUTPUT_FILE = "baleias_encontradas_v3.csv"
HOURS_TO_LOOK_BACK = 48    
MIN_MARKET_CAP_WIN = 30000 
MIN_LIQUIDITY = 1000       
PUMP_PROGRAM = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"

SEEN_MINTS = set()

def load_existing_progress():
    if os.path.exists(OUTPUT_FILE):
        try:
            df = pd.read_csv(OUTPUT_FILE)
            if 'mint' in df.columns:
                existing = set(df['mint'].tolist())
                print(f"[*] Recuperado histórico: {len(existing)} tokens já salvos.")
                return existing
        except:
            pass
    return set()

def save_checkpoint(new_data):
    if not new_data: return
    df = pd.DataFrame([new_data]) # Salva 1 por vez
    header = not os.path.exists(OUTPUT_FILE)
    df.to_csv(OUTPUT_FILE, mode='a', header=header, index=False)
    print(f"    💾 [SALVO] {new_data['mint'][:6]}... (+{new_data['roi_percentual']:.0f}%)")

def rpc_call(method, params, retries=3):
    """Chamada RPC Simples (Sem Batch) com Retry"""
    payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    
    for attempt in range(retries):
        try:
            response = requests.post(RPC_URL, json=payload, headers={"Content-Type": "application/json"})
            
            if response.status_code == 429:
                print(f"[⏳] Rate Limit. Aguardando 2s...")
                time.sleep(2)
                continue
            
            # Tratamento para erro interno da Helius (500 ou timeout)
            if response.status_code != 200:
                time.sleep(1)
                continue
                
            return response.json().get("result")
        except:
            time.sleep(1)
    return None

def get_market_data(mint):
    """Consulta DexScreener para 1 token"""
    url = f"https://api.dexscreener.com/latest/dex/tokens/{mint}"
    try:
        response = requests.get(url, timeout=5)
        if response.status_code == 200:
            data = response.json()
            if data.get('pairs'):
                # Pega o melhor par (com SOL e maior liquidez)
                pairs = data.get('pairs', [])
                best_pair = None
                for p in pairs:
                    if p['quoteToken']['symbol'] == 'SOL':
                        if best_pair is None or float(p.get('liquidity',{}).get('usd',0)) > float(best_pair.get('liquidity',{}).get('usd',0)):
                            best_pair = p
                
                if best_pair:
                    return {
                        "mcap": float(best_pair.get('fdv', 0)),
                        "liq": float(best_pair.get('liquidity', {}).get('usd', 0)),
                        "pair_url": best_pair.get('url')
                    }
    except:
        pass
    return None

def extract_creation_data(tx_data):
    if not tx_data or not tx_data.get("meta") or tx_data["meta"]["err"]: return None
    logs = tx_data["meta"].get("logMessages", [])
    if not any("Instruction: Create" in log for log in logs): return None
    try:
        post_balances = tx_data["meta"]["postTokenBalances"]
        if post_balances:
            return {
                "mint": post_balances[0]["mint"],
                "dev": post_balances[0]["owner"],
                "timestamp": tx_data.get("blockTime", 0)
            }
    except:
        pass
    return None

def main():
    global SEEN_MINTS
    print("="*60)
    print(f" 🛡️ HUNTER V4: MODO SOBREVIVENTE (1 por 1)")
    print("="*60)

    SEEN_MINTS = load_existing_progress()
    limit_time = int((datetime.now() - timedelta(hours=HOURS_TO_LOOK_BACK)).timestamp())
    last_sig = None
    total_processed = 0
    stop_search = False

    while not stop_search:
        # 1. Pega lista de assinaturas (Paginação de 50 em 50)
        signatures_data = rpc_call("getSignaturesForAddress", [PUMP_PROGRAM, {"limit": 50, "before": last_sig}])
        
        if not signatures_data:
            print("[!] Fim do histórico ou erro API.")
            break

        print(f"[*] Processando lote de {len(signatures_data)} assinaturas...")

        for tx_summary in signatures_data:
            last_sig = tx_summary['signature']
            
            # Verifica Data
            if tx_summary.get('blockTime', 0) < limit_time:
                stop_search = True
                print("[!] Limite de 48h atingido.")
                break

            # 2. Processa UM POR UM (Serial)
            # Baixa detalhes da transação
            tx_details = rpc_call("getTransaction", [
                tx_summary['signature'], 
                {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}
            ])

            creation = extract_creation_data(tx_details)
            
            if creation:
                mint = creation['mint']
                
                # Só analisa se for inédito
                if mint not in SEEN_MINTS:
                    SEEN_MINTS.add(mint)
                    
                    # 3. Consulta DexScreener
                    market = get_market_data(mint)
                    
                    if market:
                        mcap = market['mcap']
                        liq = market['liq']
                        
                        # Filtro de Sucesso
                        if mcap >= MIN_MARKET_CAP_WIN and liq >= MIN_LIQUIDITY:
                            roi = ((mcap - 5000) / 5000) * 100
                            
                            winner_data = {
                                "data_criacao": datetime.fromtimestamp(creation['timestamp']),
                                "mint": mint,
                                "dev_wallet": creation['dev'],
                                "mcap_atual": mcap,
                                "liquidez": liq,
                                "roi_percentual": roi,
                                "link": market['pair_url']
                            }
                            
                            # Imprime e Salva imediatamente
                            print(f"  [💎 GEM] {mint[:6]}... | MC: ${mcap:,.0f} (+{roi:.0f}%)")
                            save_checkpoint(winner_data)
            
            total_processed += 1
            
            # PAUSA CRÍTICA (0.2s entre cada tx = 5 req/s)
            # Isso mantém você abaixo do limite de 10 req/s com margem de segurança
            time.sleep(0.2) 

        print(f"[*] Progresso: {total_processed} txs analisadas...")

    print("\n[FIM] Varredura completa.")

if __name__ == "__main__":
    main()