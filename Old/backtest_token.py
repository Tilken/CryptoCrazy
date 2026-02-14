import pandas as pd
import requests
import time
import os

# ==========================================
# CONFIGURAÇÕES
# ==========================================
INPUT_FILE = "backtest_tokens_criados.csv"
OUTPUT_FILE = "relatorio_final_backtest.csv"

# Valor inicial de Market Cap na Pump.fun (aprox. $5k USD na criação)
INITIAL_MC_ESTIMATE = 5000 

def get_token_market_data(mint_address):
    """
    Consulta a API do DexScreener para ver o estado ATUAL do token.
    """
    url = f"https://api.dexscreener.com/latest/dex/tokens/{mint_address}"
    try:
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            pairs = data.get('pairs', [])
            
            if not pairs:
                return None # Token não tem par de negociação (morreu antes de nascer)

            # Pega o par com maior liquidez (geralmente Raydium ou Pump.fun)
            best_pair = max(pairs, key=lambda x: x.get('liquidity', {}).get('usd', 0))
            
            return {
                "price_usd": float(best_pair.get('priceUsd', 0)),
                "liquidity_usd": float(best_pair.get('liquidity', {}).get('usd', 0)),
                "market_cap": float(best_pair.get('fdv', 0)), # FDV é o Market Cap diluído
                "dex": best_pair.get('dexId'),
                "pair_url": best_pair.get('url')
            }
    except Exception as e:
        print(f"[!] Erro ao consultar DexScreener para {mint_address}: {e}")
        return None
    return None

def main():
    print("="*60)
    print(" 📉 SIMULADOR DE PNL: SOLANA MEME COINS")
    print("="*60)

    # 1. Carregar CSV
    if not os.path.exists(INPUT_FILE):
        print(f"[ERRO] Arquivo '{INPUT_FILE}' não encontrado.")
        print("Rode o script 'helius_backtest_v1.py' primeiro para gerar os dados.")
        return

    df = pd.read_csv(INPUT_FILE)
    print(f"[*] Carregados {len(df)} tokens para análise.")
    
    results = []
    
    # 2. Iterar sobre cada token
    print("[*] Consultando preços atuais no DexScreener (Aguarde)...")
    
    for index, row in df.iterrows():
        mint = row['mint']
        dev = row['dev']
        time_created = row['time']
        
        market_data = get_token_market_data(mint)
        
        # Pausa para não estourar limite da API (300 req/min)
        time.sleep(0.3) 
        
        entry = {
            "time_created": time_created,
            "mint": mint,
            "dev": dev,
            "status": "DESCONHECIDO",
            "market_cap_atual": 0,
            "liquidez": 0,
            "roi_percentual": 0,
            "resultado": "NEUTRO"
        }

        if market_data:
            mc_atual = market_data['market_cap']
            liq = market_data['liquidity_usd']
            
            entry['market_cap_atual'] = mc_atual
            entry['liquidez'] = liq
            entry['dex'] = market_data['dex']
            
            # CÁLCULO DE LUCRO/PREJUÍZO (Simulação)
            # ROI = (Valor Atual - Valor Inicial) / Valor Inicial * 100
            if mc_atual > 0:
                roi = ((mc_atual - INITIAL_MC_ESTIMATE) / INITIAL_MC_ESTIMATE) * 100
            else:
                roi = -100

            entry['roi_percentual'] = round(roi, 2)

            # CLASSIFICAÇÃO DO RESULTADO
            if liq < 500:
                entry['status'] = "RUG/MORTO"
                entry['resultado'] = "PERDA TOTAL (-100%)"
                # Se não tem liquidez, não dá pra vender, lucro é zero
                entry['roi_percentual'] = -100 
            elif mc_atual > 60000: # ~$60k é o nível de graduação para Raydium
                entry['status'] = "GRADUADO/SUCESSO"
                entry['resultado'] = f"LUCRO ({roi:.0f}%)"
            elif mc_atual > INITIAL_MC_ESTIMATE:
                entry['status'] = "VIVO"
                entry['resultado'] = f"LUCRO PEQUENO ({roi:.0f}%)"
            else:
                entry['status'] = "DUMPADO"
                entry['resultado'] = f"PREJUÍZO ({roi:.0f}%)"
                
            print(f"  [{index+1}/{len(df)}] {mint[:6]}... | MC: ${mc_atual:,.0f} | Status: {entry['status']}")
        else:
            entry['status'] = "INEXISTENTE"
            entry['resultado'] = "NÃO LISTADO"
            print(f"  [{index+1}/{len(df)}] {mint[:6]}... | Token não encontrado no DexScreener")

        results.append(entry)

    # 3. Gerar Relatório Final
    df_results = pd.DataFrame(results)
    
    # Ordenar pelos maiores ganhadores
    df_results = df_results.sort_values(by='roi_percentual', ascending=False)
    
    # Salvar
    df_results.to_csv(OUTPUT_FILE, index=False)
    
    print("\n" + "="*60)
    print(" RESUMO DO BACKTEST")
    print("="*60)
    
    total_tokens = len(df_results)
    rugs = len(df_results[df_results['status'] == "RUG/MORTO"])
    winners = len(df_results[df_results['roi_percentual'] > 100]) # Mais de 2x (100% de lucro)
    
    print(f"Total Analisado: {total_tokens}")
    print(f"Tokens Mortos (Rugs): {rugs} ({(rugs/total_tokens)*100:.1f}%)")
    print(f"Tokens Vencedores (>2x): {winners} ({(winners/total_tokens)*100:.1f}%)")
    
    print("\nTOP 3 MELHORES DESEMPENHOS:")
    print(df_results[['mint', 'market_cap_atual', 'roi_percentual']].head(3))
    
    print(f"\n[+] Relatório detalhado salvo em: {OUTPUT_FILE}")

if __name__ == "__main__":
    main()