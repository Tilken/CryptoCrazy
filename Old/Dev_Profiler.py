import pandas as pd
import requests
import time
from datetime import datetime

# ==========================================
# CONFIGURAÇÕES DE INTEGRAÇÃO
# ==========================================
# [ATENÇÃO] Chave API deve ser a mesma usada no Hunter
HELIUS_API_KEY = "f5d349c3-9ee9-47c1-88ae-abb37ac3e730"

# [INTEGRAÇÃO] Agora aponta para o arquivo gerado pelo Hunter V3 Turbo
INPUT_FILE = "baleias_encontradas_v3.csv" 
OUTPUT_FILE = "alvos_de_elite.csv"

def rpc_call(method, params):
    url = f"https://mainnet.helius-rpc.com/?api-key={HELIUS_API_KEY}"
    try:
        response = requests.post(url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
        return response.json().get("result")
    except:
        return None

def check_wallet_age_and_funding(wallet_address):
    """Verifica idade e origem da carteira."""
    # Busca histórico (limitado para performance)
    history = rpc_call("getSignaturesForAddress", [wallet_address, {"limit": 1000}])
    
    if not history:
        return {"age_days": 0, "tx_count": 0, "is_fresh": True}
    
    last_tx_time = history[-1]['blockTime']
    age_days = (time.time() - last_tx_time) / (60 * 60 * 24)
    is_fresh = len(history) < 1000 # Se tem menos de 1000 txs, chegamos ao início
    
    return {
        "age_days": round(age_days, 1),
        "tx_count": len(history),
        "is_fresh": is_fresh
    }

def main():
    print("="*60)
    print(" 🕵️  DEV PROFILER (Conectado ao Hunter V3)")
    print("="*60)
    
    try:
        df = pd.read_csv(INPUT_FILE)
        print(f"[*] Carregado arquivo '{INPUT_FILE}' com sucesso.")
    except FileNotFoundError:
        print(f"[ERRO] O arquivo '{INPUT_FILE}' não existe.")
        print("Certifique-se de que o 'Hunter_v3_Turbo.py' rodou e encontrou tokens.")
        return

    # Deduplicar Devs
    if 'dev_wallet' not in df.columns:
        print("[ERRO] Coluna 'dev_wallet' não encontrada no CSV.")
        return

    unique_devs = df['dev_wallet'].unique()
    print(f"[*] Analisando {len(unique_devs)} desenvolvedores únicos...")
    
    elite_targets = []
    
    for dev in unique_devs:
        print(f"\n[Analise] Dev: {dev}")
        
        # 1. Perfil
        profile = check_wallet_age_and_funding(dev)
        
        # 2. Score de "Serial Builder" (Quantos tokens V3 ele acertou?)
        wins_in_database = df[df['dev_wallet'] == dev].shape[0]
        
        score = 0
        reasons = []
        
        # Regras de Pontuação
        if wins_in_database >= 2:
            score += 50
            reasons.append(f"Serial Builder ({wins_in_database} hits)")
        elif wins_in_database == 1:
            score += 10
            
        if not profile['is_fresh'] and profile['age_days'] > 30:
            score += 20
            reasons.append("Carteira Antiga")
        
        if profile['is_fresh'] and profile['age_days'] < 1:
            score -= 10
            reasons.append("Risco: Carteira Nova")

        print(f"   -> Score: {score}/100 | Hits: {wins_in_database} | Idade: {profile['age_days']} dias")
        
        if score >= 20: 
            print("   [✅] APROVADO")
            elite_targets.append({
                "dev_wallet": dev,
                "score": score,
                "motivo": ", ".join(reasons),
                "idade_dias": profile['age_days'],
                "wins_registrados": wins_in_database
            })
            
        time.sleep(0.2) # Respeitar API rate limit

    if elite_targets:
        df_elite = pd.DataFrame(elite_targets)
        df_elite.sort_values(by='score', ascending=False, inplace=True)
        df_elite.to_csv(OUTPUT_FILE, index=False)
        print(f"\n[SUCESSO] {len(elite_targets)} Alvos de Elite salvos em '{OUTPUT_FILE}'.")
    else:
        print("\n[!] Nenhum desenvolvedor atingiu o score mínimo.")

if __name__ == "__main__":
    main()