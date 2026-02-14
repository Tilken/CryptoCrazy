import asyncio
import websockets
import json
import aiohttp
import pandas as pd
import os
import time
from datetime import datetime

# ==========================================
# ⚙️ CONFIGURAÇÕES (V7 FINAL)
# ==========================================
HELIUS_API_KEY = "f5d349c3-9ee9-47c1-88ae-abb37ac3e730"
WSS_URL = f"wss://mainnet.helius-rpc.com/?api-key={HELIUS_API_KEY}"
RPC_URL = f"https://mainnet.helius-rpc.com/?api-key={HELIUS_API_KEY}"

# Arquivos
BLACKLIST_FILE = "blacklist_devs.csv"
WHITELIST_FILE = "whitelist_devs.csv"
DATASET_FILE = "training_dataset.csv" # ONDE ESTÁ O PROBLEMA
WATCHLIST_FILE = "live_watchlist.csv"

PUMP_PROGRAM = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"

# Watchdog
WATCHDOG_TIMEOUT = 60 

class ScoringEngine:
    """Cérebro de Avaliação"""
    def calculate_score(self, profile):
        score = 50 
        reasons = []

        # Fator Saldo
        bal = profile.get('balance', 0)
        if bal < 0.1: score -= 40; reasons.append("Saldo Critico")
        elif bal < 1.0: score -= 10; reasons.append("Saldo Baixo")
        elif bal > 5.0: score += 25; reasons.append("Saldo Baleia")
        elif bal > 2.0: score += 10

        # Fator Histórico
        txs = profile.get('tx_count', 0)
        if txs == 0: score -= 20; reasons.append("Carteira Virgem")
        elif txs < 50: score += 10; reasons.append("Historico Humano")
        elif txs > 2000: score -= 30; reasons.append("Bot Farm")

        return max(0, min(100, score)), reasons

class SentinelBot:
    def __init__(self):
        self.blacklist = set()
        self.whitelist = set()
        self.session = None
        self.brain = ScoringEngine()
        
        # Métricas
        self.logs_processed = 0
        self.start_time = time.time()
        self.last_useful_data = time.time()
        self.force_restart = False
        
        self.load_intelligence()

    def load_intelligence(self):
        if os.path.exists(BLACKLIST_FILE):
            try: self.blacklist = set(pd.read_csv(BLACKLIST_FILE)['dev_wallet'].tolist())
            except: pass
        if os.path.exists(WHITELIST_FILE):
            try: self.whitelist = set(pd.read_csv(WHITELIST_FILE)['dev_wallet'].tolist())
            except: pass
        print(f"[*] Memória Carregada: {len(self.blacklist)} Blacklist | {len(self.whitelist)} Whitelist")

    # --- FUNÇÕES DE SALVAMENTO COM DEBUG (SEM PASS) ---
    def save_to_dataset(self, data_row):
        """Salva TODOS os tokens para treino de ML"""
        # print(f"   💾 [DEBUG] Tentando escrever no dataset...") # Descomente se quiser ver cada tentativa
        try:
            df = pd.DataFrame([data_row])
            header = not os.path.exists(DATASET_FILE)
            
            # Tenta escrever
            df.to_csv(DATASET_FILE, mode='a', header=header, index=False)
            
        except PermissionError:
            print(f"\n❌ [ERRO CRÍTICO] PERMISSÃO NEGADA EM '{DATASET_FILE}'!")
            print("👉 O ARQUIVO ESTÁ ABERTO NO EXCEL? FECHE-O AGORA!")
        except Exception as e:
            print(f"\n❌ [ERRO DE ARQUIVO] Falha ao salvar Dataset: {e}")

    def save_to_watchlist(self, data_row):
        """Salva apenas os VENCEDORES"""
        try:
            data_row['status_sniper'] = 'PENDENTE'
            df = pd.DataFrame([data_row])
            header = not os.path.exists(WATCHLIST_FILE)
            df.to_csv(WATCHLIST_FILE, mode='a', header=header, index=False)
            print(f"    🚀 [SALVO] {data_row['mint']} adicionado à Watchlist.")
        except Exception as e:
            print(f"\n❌ [ERRO] Falha ao salvar Watchlist: {e}")

    async def rpc_call(self, method, params):
        try:
            async with self.session.post(RPC_URL, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data.get("result")
        except: return None

    async def get_dev_profile(self, dev_wallet):
        sigs = await self.rpc_call("getSignaturesForAddress", [dev_wallet, {"limit": 50}])
        bal_resp = await self.rpc_call("getBalance", [dev_wallet])
        balance = 0.0
        if bal_resp and 'value' in bal_resp: balance = bal_resp['value'] / 1e9
        return {"dev_wallet": dev_wallet, "tx_count": len(sigs) if sigs else 0, "balance": balance}

    async def heartbeat(self):
        """Mostra que o bot está vivo"""
        while True:
            if self.force_restart: break
            
            uptime = int(time.time() - self.start_time)
            silence = int(time.time() - self.last_useful_data)
            status = "🟢 OK" if silence < 30 else f"⚠️ Silêncio ({silence}s)"
            
            # Verifica tamanho do arquivo para confirmar que está salvando
            dataset_size = 0
            if os.path.exists(DATASET_FILE):
                dataset_size = os.path.getsize(DATASET_FILE) / 1024 # KB
            
            print(f"💓 [V7] Uptime: {uptime}s | Msgs: {self.logs_processed} | Dataset: {dataset_size:.1f}KB | {status}      ", end="\r")
            
            if silence > WATCHDOG_TIMEOUT:
                print(f"\n\n[WATCHDOG] Conexão Zumbi detectada. Reiniciando...")
                self.force_restart = True
                break
                
            await asyncio.sleep(2)

    async def analyze_token_event(self, signature):
        tx = await self.rpc_call("getTransaction", [signature, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}])
        if not tx or not tx.get("meta"): return

        try:
            post_balances = tx["meta"]["postTokenBalances"]
            if not post_balances: return
            mint = post_balances[0]["mint"]
            acct_keys = tx['transaction']['message']['accountKeys']
            dev_wallet = next((a['pubkey'] for a in acct_keys if a['signer']), None)
        except: return

        if dev_wallet in self.blacklist: return

        profile = await self.get_dev_profile(dev_wallet)
        score, reasons = self.brain.calculate_score(profile)
        
        data_row = {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "mint": mint,
            "dev_wallet": dev_wallet,
            "balance": profile['balance'],
            "score": score,
            "motivos": str(reasons)
        }
        
        # 3. SALVAR DATASET (Agora vai funcionar ou gritar erro)
        self.save_to_dataset(data_row)

        print(f"\n✨ [NOVO] {mint} | Score: {score}/100")
        print(f"   📊 Saldo: {profile['balance']:.2f} SOL | Motivos: {reasons}")

        if score >= 70:
            print(f"   🚀 [ALTA PROBABILIDADE] Enviando para Watchlist...")
            self.save_to_watchlist(data_row)
        elif score <= 20:
            print(f"   🗑️ [LIXO] Auto-Ban.")
            self.blacklist.add(dev_wallet)

    async def run(self):
        print("="*60)
        print(" 🧠 SENTINELA V7: DEBUG DE ESCRITA ATIVO")
        print(f" 📂 Pasta: {os.getcwd()}")
        print("="*60)
        
        # --- TESTE DE DIAGNÓSTICO NA PARTIDA ---
        print("[*] Testando permissões de escrita...")
        try:
            with open(DATASET_FILE, "a") as f:
                f.write("") # Tenta abrir e fechar
            print(f"✅ [SUCESSO] O Python consegue escrever em '{DATASET_FILE}'")
        except PermissionError:
            print(f"❌ [ERRO FATAL] PERMISSÃO NEGADA PARA '{DATASET_FILE}'")
            print("👉 O arquivo está aberto? O OneDrive bloqueou? Execute como Admin ou feche o Excel.")
            return # Para tudo se não der pra escrever
        except Exception as e:
            print(f"❌ [ERRO] {e}")
            return
        # ---------------------------------------

        self.session = aiohttp.ClientSession()
        
        while True:
            self.force_restart = False
            self.last_useful_data = time.time()
            hb_task = asyncio.create_task(self.heartbeat())

            try:
                async with websockets.connect(WSS_URL) as ws:
                    await ws.send(json.dumps({
                        "jsonrpc": "2.0", "id": 1, "method": "logsSubscribe",
                        "params": [{"mentions": [PUMP_PROGRAM]}, {"commitment": "processed"}]
                    }))
                    print("[*] Conectado! Monitorando...")
                    
                    while not self.force_restart:
                        try:
                            msg = await asyncio.wait_for(ws.recv(), timeout=5.0)
                            self.logs_processed += 1
                            data = json.loads(msg)
                            
                            if "params" in data:
                                self.last_useful_data = time.time()
                                logs = data["params"]["result"]["value"]["logs"]
                                sig = data["params"]["result"]["value"]["signature"]
                                
                                if any("Instruction: Create" in log for log in logs):
                                    asyncio.create_task(self.analyze_token_event(sig))
                                    
                        except asyncio.TimeoutError: continue
                        except Exception: break
            except Exception as e:
                print(f"[!] Erro de Conexão: {e}")
            
            hb_task.cancel()
            print("[*] Reconectando em 2s...")
            await asyncio.sleep(2)

if __name__ == "__main__":
    bot = SentinelBot()
    try:
        asyncio.run(bot.run())
    except KeyboardInterrupt:
        print("\n[!] Sentinela desligada.")
        if bot.session: asyncio.run(bot.session.close())