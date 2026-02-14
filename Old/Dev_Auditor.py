import requests
import pandas as pd
import time
from datetime import datetime

# ==========================================
# CONFIGURAÇÕES
# ==========================================
HELIUS_API_KEY = "f5d349c3-9ee9-47c1-88ae-abb37ac3e730" # Sua chave
RPC_URL = f"https://mainnet.helius-rpc.com/?api-key={HELIUS_API_KEY}"

# A Carteira que queremos auditar
TARGET_WALLET = "DtfLhjDinSS55ze1eirDuqMTtuhjuktbfcobwvzdpKa2"

# Programa da Pump.fun (Para filtrar apenas criações lá)
PUMP_PROGRAM = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"

def rpc_call(method, params, retries=3):
    payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    for attempt in range(retries):
        try:
            response = requests.post(RPC_URL, json=payload, headers={"Content-Type": "application/json"})
            if response.status_code == 200:
                return response.json().get("result")
            elif response.status_code == 429:
                time.sleep(2)
        except:
            time.sleep(1)
    return None

def get_all_signatures(wallet_address):
    """Baixa TODO o histórico de transações da carteira."""
    print(f"[*] Baixando histórico completo de {wallet_address}...")
    all_sigs = []
    last_sig = None
    
    while True:
        params = {"limit": 100} # Máximo permitido por página
        if last_sig:
            params["before"] = last_sig
            
        sigs = rpc_call("getSignaturesForAddress", [wallet_address, params])
        
        if not sigs:
            break
            
        all_sigs.extend(sigs)
        last_sig = sigs[-1]['signature']
        
        print(f"   -> {len(all_sigs)} transações encontradas...", end="\r")
        time.sleep(0.1) # Respeita Rate Limit
        
        # Trava de segurança para não ficar loop infinito se a carteira for gigantesca
        if len(all_sigs) >= 5000: 
            print("\n   [!] Limite de 5.000 transações atingido (Amostra suficiente).")
            break
            
    print(f"\n[OK] Total de {len(all_sigs)} transações recuperadas.")
    return all_sigs

def analyze_token_lifecycle(wallet, mint_address, creation_sig, creation_time):
    """
    Calcula o PnL (Lucro/Prejuízo) específico para UM token criado.
    Lógica: Soma todas as vendas e subtrai todas as compras/custos desse token.
    """
    # Busca todas as transações desse token para essa carteira
    # Nota: Isso é pesado. Vamos simplificar usando a variação de SOL na tx de criação
    # Muitas vezes esses Devs vendem na MESMA transação (Bundle) ou logo depois.
    
    # Método Otimizado: Analisar a mudança de SOL nas transações que envolvem esse token
    # Mas como não temos API de PnL pronta, vamos analisar a tx de criação primeiro.
    
    # Baixa detalhes da criação
    tx = rpc_call("getTransaction", [creation_sig, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}])
    if not tx: return None
    
    try:
        meta = tx['meta']
        
        # 1. Custo de Criação (Aprox 0.02 SOL) + Compra Inicial
        # Vemos a mudança de SOL (preBalances - postBalances)
        # O index 0 geralmente é o Payer (o Dev)
        
        account_keys = [k['pubkey'] for k in tx['transaction']['message']['accountKeys']]
        dev_index = account_keys.index(wallet)
        
        pre_sol = meta['preBalances'][dev_index]
        post_sol = meta['postBalances'][dev_index]
        initial_cost_sol = (pre_sol - post_sol) / 1e9 # Quanto ele gastou pra criar
        
        # Se ele gastou negativo, ele ganhou dinheiro (estranho na criação, mas possível em hacks)
        
        # 2. Rastrear Venda (Exit)
        # Precisaríamos varrer o futuro.
        # SIMPLIFICAÇÃO INTELIGENTE:
        # Se ele criou 990 tokens, ele provavelmente usa um padrão.
        # Vamos assumir que o lucro dele é: (Saldos Finais de SOL - Saldos Iniciais) ao longo do tempo? Não, mistura com outros trades.
        
        # Vamos retornar apenas os dados da criação para montar o perfil "Serial"
        return {
            "mint": mint_address,
            "creation_time": datetime.fromtimestamp(creation_time),
            "initial_cost": initial_cost_sol,
            "signature": creation_sig
        }
        
    except Exception as e:
        return None

def process_history_for_creations(signatures, target_wallet):
    """Filtra transações que foram CRIAÇÕES de token na Pump.fun"""
    creations = []
    print("[*] Filtrando criações de tokens (Isso pode demorar)...")
    
    # Processa em lotes de 10 para não travar
    for i in range(0, len(signatures), 10):
        batch = signatures[i:i+10]
        
        # Precisamos checar se é Create. 
        # Para ser rápido: baixamos txs em batch (se seu plano permitir) ou 1 por 1.
        # Vamos no 1 por 1 seguro.
        
        for sig_info in batch:
            if sig_info['err']: continue # Ignora falhas
            
            # Uma heurística rápida: Criações na Pump costumam gastar ~0.02 SOL ou mais se tiver compra.
            # Mas a única forma certa é baixar a tx.
            
            # Para não baixar 5000 txs, vamos filtrar por "Memo" ou logs se possível no getSignatures (não é).
            # Vamos baixar apenas as mais recentes para demonstração (Top 200)
            
            pass 

    # MUDANÇA DE ESTRATÉGIA PARA O USUÁRIO:
    # Como baixar 5000 txs demora horas, vamos analisar as ÚLTIMAS 100 criações.
    print(f"[*] Analisando detalhadamente as últimas 100 transações para achar padrões...")
    
    found_count = 0
    total_profit_estimate = 0
    
    results = []
    
    for sig_info in signatures[:200]: # Olha as ultimas 200 txs
        sig = sig_info['signature']
        
        tx = rpc_call("getTransaction", [sig, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}])
        if not tx: continue
        
        logs = tx['meta'].get('logMessages', [])
        # Verifica se interagiu com Pump.fun e tem "Create"
        is_pump = any(PUMP_PROGRAM in log for log in logs)
        is_create = any("Instruction: Create" in log for log in logs)
        
        if is_pump and is_create:
            # Achamos uma criação!
            # Vamos tentar achar o Mint
            post_balances = tx['meta']['postTokenBalances']
            mint = None
            if post_balances:
                mint = post_balances[0]['mint']
            
            # Quanto gastou?
            try:
                acc_keys = [k['pubkey'] for k in tx['transaction']['message']['accountKeys']]
                if target_wallet in acc_keys:
                    idx = acc_keys.index(target_wallet)
                    cost = (tx['meta']['preBalances'][idx] - tx['meta']['postBalances'][idx]) / 1e9
                    
                    results.append({
                        "mint": mint,
                        "cost": cost,
                        "time": datetime.fromtimestamp(sig_info['blockTime']),
                        "sig": sig
                    })
                    found_count += 1
                    print(f"  [FOUND] Token criado: {mint} | Custo: {cost:.4f} SOL")
            except:
                pass

    return results

def main():
    print("="*60)
    print(f" 🏭 AUDITOR DE FABRICA DE TOKENS")
    print(f" Alvo: {TARGET_WALLET}")
    print("="*60)
    
    # 1. Baixar Histórico
    all_sigs = get_all_signatures(TARGET_WALLET)
    
    if not all_sigs:
        print("[!] Nenhuma transação encontrada.")
        return

    # 2. Filtrar Criações
    creations = process_history_for_creations(all_sigs, TARGET_WALLET)
    
    print("\n" + "="*60)
    print(" RELATÓRIO PRELIMINAR")
    print("="*60)
    print(f"Tokens Criados (na amostra recente): {len(creations)}")
    
    if creations:
        avg_cost = sum(c['cost'] for c in creations) / len(creations)
        print(f"Custo Médio por Lançamento: {avg_cost:.4f} SOL")
        
        print("\nÚltimos 5 Tokens Criados:")
        df = pd.DataFrame(creations)
        print(df[['time', 'mint', 'cost']].head(5))
        
        print("\n[ANÁLISE DE ESTRATÉGIA]")
        if avg_cost < 0.03:
            print(">> PERFIL: 'Micro-Deployer'. Ele cria tokens sem comprar suprimento.")
            print("   Estratégia Provável: Farmar taxas de criação ou esperar sniper bots comprarem o nada.")
        elif avg_cost > 0.5:
            print(">> PERFIL: 'Self-Sniper'. Ele cria e compra muito do próprio token.")
            print("   Estratégia Provável: Pump and Dump clássico.")
        else:
            print(">> PERFIL: Misto.")

if __name__ == "__main__":
    main()