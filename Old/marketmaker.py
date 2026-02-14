import asyncio
import aiohttp
import time
import os
from web3 import AsyncWeb3
from web3.providers import AsyncHTTPProvider

# --- 🔑 SUA CHAVE MESTRA ---
# Recomenda-se usar variáveis de ambiente: export INFURA_API_KEY="sua_chave"
INFURA_API_KEY = os.getenv("INFURA_API_KEY", "4f68bab1930e4a1eb63ff3ef2710c251")

# --- ⚙️ CONFIGURAÇÃO MULTI-CHAIN ---
NETWORKS = {
    1: {
        "name": "MAINNET",
        "rpc": f"https://mainnet.infura.io/v3/{INFURA_API_KEY}",
        "quoter": "0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6",
        "weth": "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2",
        "min_profit": 0.003 # ETH (Gás L1 é caro)
    },
    42161: {
        "name": "ARBITRUM",
        "rpc": f"https://arbitrum-mainnet.infura.io/v3/{INFURA_API_KEY}",
        "quoter": "0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6",
        "weth": "0x82aF49447D8a07e3bd95BD0d56f35241523fBab1",
        "min_profit": 0.0005 # ETH
    },
    10: {
        "name": "OPTIMISM",
        "rpc": f"https://optimism-mainnet.infura.io/v3/{INFURA_API_KEY}",
        "quoter": "0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6",
        "weth": "0x4200000000000000000000000000000000000006",
        "min_profit": 0.0005 # ETH
    },
    137: {
        "name": "POLYGON",
        "rpc": f"https://polygon-mainnet.infura.io/v3/{INFURA_API_KEY}",
        "quoter": "0xb27308f9F90D607463bb33eA1BeBb41C27CE5AB6",
        "weth": "0x0d500B1d8E8eF31E21C99d1Db9A6444d3ADf1270",
        "min_profit": 1.0 # MATIC
    }
}

UNISWAPX_API_URL = "https://api.uniswap.org/v2/orders"
ETH_ZERO_ADDR = "0x0000000000000000000000000000000000000000"

# ABIs
QUOTER_ABI = '[{"inputs":[{"internalType":"address","name":"tokenIn","type":"address"},{"internalType":"address","name":"tokenOut","type":"address"},{"internalType":"uint24","name":"fee","type":"uint24"},{"internalType":"uint256","name":"amountIn","type":"uint256"},{"internalType":"uint160","name":"sqrtPriceLimitX96","type":"uint160"}],"name":"quoteExactInputSingle","outputs":[{"internalType":"uint256","name":"amountOut","type":"uint256"}],"stateMutability":"view","type":"function"}]'
ERC20_ABI = '[{"constant":true,"inputs":[],"name":"decimals","outputs":[{"name":"","type":"uint8"}],"payable":false,"stateMutability":"view","type":"function"},{"constant":true,"inputs":[],"name":"symbol","outputs":[{"name":"","type":"string"}],"payable":false,"stateMutability":"view","type":"function"}]'

# Cache Global: { "chain_id_address": (symbol, decimals) }
token_cache = {}

async def get_token_info(chain_id, w3, token_address):
    """Busca info do token com cache por chain"""
    cache_key = f"{chain_id}_{token_address}"
    if token_address == ETH_ZERO_ADDR: return "ETH", 18
    if cache_key in token_cache: return token_cache[cache_key]

    try:
        addr = w3.to_checksum_address(token_address)
        token_contract = w3.eth.contract(address=addr, abi=ERC20_ABI)
        symbol_task = token_contract.functions.symbol().call()
        decimals_task = token_contract.functions.decimals().call()
        symbol, decimals = await asyncio.gather(symbol_task, decimals_task)
        
        token_cache[cache_key] = (symbol, decimals)
        return symbol, decimals
    except:
        return token_address[:6], 18

async def get_best_quote(w3, quoter_contract, weth_addr, token_in, token_out, amount_in):
    """Testa pools V3 em paralelo para uma chain específica"""
    t_in = weth_addr if token_in == ETH_ZERO_ADDR else w3.to_checksum_address(token_in)
    t_out = weth_addr if token_out == ETH_ZERO_ADDR else w3.to_checksum_address(token_out)
    amount_in = int(amount_in)

    fees = [100, 500, 3000, 10000] 
    tasks = []

    for fee in fees:
        tasks.append(quoter_contract.functions.quoteExactInputSingle(t_in, t_out, fee, amount_in, 0).call())

    results = await asyncio.gather(*tasks, return_exceptions=True)
    
    best_out = 0
    best_fee = 0
    
    for i, res in enumerate(results):
        if not isinstance(res, Exception):
            if res > best_out:
                best_out = res
                best_fee = fees[i]
                
    return best_out, best_fee

def calculate_decay(start_amount, end_amount, start_time, end_time):
    """Calcula o preço atual baseado no Leilão Holandês"""
    now = time.time()
    
    # Se não tiver tempo definido, assume preço fixo (start)
    if start_time == 0 or end_time == 0:
        return start_amount

    if now <= start_time:
        return start_amount
    if now >= end_time:
        return end_amount
        
    duration = end_time - start_time
    elapsed = now - start_time
    
    # Decaimento linear: Preço cai de Start -> End
    delta = start_amount - end_amount
    decayed_amount = delta * (elapsed / duration)
    return int(start_amount - decayed_amount)

async def process_order(session, order, chain_id, w3, quoter, weth_addr, min_profit):
    """Analisa uma ordem com lógica de Decaimento"""
    try:
        # 0. Validação de Deadline
        info = order.get('info', {})
        deadline = int(info.get('deadline', 0))
        if deadline > 0 and deadline < time.time():
            return None 

        # 1. Extração de Dados e Decaimento
        in_token = order['input']['token']
        out_token = order['outputs'][0]['token']
        in_amt = int(order['input']['startAmount'])
        
        # Lógica de Decaimento (Dutch Auction)
        out_start = int(order['outputs'][0]['startAmount'])
        out_end = int(order['outputs'][0]['endAmount'])
        decay_start = int(info.get('decayStartTime', 0))
        decay_end = int(info.get('decayEndTime', 0))
        
        # Calcula quanto o usuário aceita AGORA
        out_amt_req = calculate_decay(out_start, out_end, decay_start, decay_end)

        # 2. Busca Info e Cotação
        task_info_in = get_token_info(chain_id, w3, in_token)
        task_info_out = get_token_info(chain_id, w3, out_token)
        task_quote = get_best_quote(w3, quoter, weth_addr, in_token, out_token, in_amt)

        (in_sym, in_dec), (out_sym, out_dec), (real_out, fee) = await asyncio.gather(task_info_in, task_info_out, task_quote)

        # 3. Comparação
        diff = real_out - out_amt_req
        
        # Threshold ajustado pelos decimais do token de saída
        threshold_wei = min_profit * (10**out_dec)
        
        if diff > threshold_wei:
            diff_readable = diff / (10**out_dec)
            return {
                "status": "PROFIT",
                "chain": NETWORKS[chain_id]['name'],
                "msg": f"[{NETWORKS[chain_id]['name']}] 💰 L: {diff_readable:.4f} {out_sym} | {in_sym}->{out_sym} | Req: {out_amt_req} vs Mkt: {real_out}"
            }
        return None

    except Exception as e:
        return None

async def scan_chain(session, chain_id):
    """Loop infinito para uma chain específica"""
    config = NETWORKS[chain_id]
    print(f"[*] Iniciando Worker: {config['name']}")
    
    # Conexão Web3 dedicada para este worker
    w3 = AsyncWeb3(AsyncHTTPProvider(config['rpc']))
    quoter = w3.eth.contract(address=config['quoter'], abi=QUOTER_ABI)
    
    if not await w3.is_connected():
        print(f"❌ Falha ao conectar em {config['name']}")
        return

    while True:
        try:
            params = {"orderStatus": "open", "chainId": chain_id}
            # Headers para simular navegador e evitar bloqueio WAF da Uniswap
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Origin": "https://app.uniswap.org"
            }
            async with session.get(UNISWAPX_API_URL, params=params, headers=headers) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    orders = data.get("orders", [])
                else:
                    print(f"[{config['name']}] ❌ Erro API: {resp.status}")
                    orders = []

            print(f"[{config['name']}] 💓 Heartbeat: {len(orders)} ordens encontradas.")

            if orders:
                tasks = [process_order(session, o, chain_id, w3, quoter, config['weth'], config['min_profit']) for o in orders]
                results = await asyncio.gather(*tasks)

                for res in results:
                    if res and res['status'] == "PROFIT":
                        print(f"\n{res['msg']}")

        except Exception as e:
            print(f"⚠️ Erro em {config['name']}: {e}")
        
        await asyncio.sleep(2) # Polling interval

async def main():
    if "SUA_CHAVE" in INFURA_API_KEY or not INFURA_API_KEY:
        print("❌ Configure sua INFURA_API_KEY.")
        return

    print(f"🚀 Sniper Multi-Chain Iniciado (4 Redes)!")
    print(f"📡 Monitorando decaimento de preços (Dutch Auction)...")
    print("---------------------------------------------------")

    async with aiohttp.ClientSession() as session:
        # Cria um worker para cada chain configurada
        tasks = [scan_chain(session, chain_id) for chain_id in NETWORKS]
        await asyncio.gather(*tasks)

if __name__ == "__main__":
    # Roda o loop principal assíncrono
    asyncio.run(main())