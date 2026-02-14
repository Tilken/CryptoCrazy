import pandas as pd
import asyncio
import os
from web3 import Web3, AsyncWeb3
from dotenv import load_dotenv

# ==========================================
# 🔧 CORREÇÃO DE COMPATIBILIDADE WEB3
# ==========================================
try:
    from web3.providers.async_rpc import AsyncHTTPProvider
except ImportError:
    try:
        from web3.providers.async_base import AsyncHTTPProvider
    except ImportError:
        # Para web3.py 7.x+, AsyncHTTPProvider está em AsyncWeb3
        AsyncHTTPProvider = AsyncWeb3.AsyncHTTPProvider

# ==========================================
# ⚙️ CONFIGURAÇÃO
# ==========================================
load_dotenv()
# URL RPC Pública da Base como fallback se a do .env falhar
BASE_RPC_URL = os.getenv("BASE_RPC_URL", "https://mainnet.base.org")
WETH_ADDRESS = "0x4200000000000000000000000000000000000006"

async def inspect_pool(pool_address, web3, weth_contract):
    try:
        # Checa saldo WETH
        balance_wei = await weth_contract.functions.balanceOf(pool_address).call()
        balance_eth = float(balance_wei) / 1e18
        
        print(f"🔍 Pool: {pool_address}")
        print(f"   💰 Liquidez WETH Detectada: {balance_eth:.6f} ETH")
        
        if balance_eth > 0.05:
            print("   ✅ ESTA POOL DEVERIA TER GRADUADO! (Possível erro no worker)")
        else:
            print("   ❄️ Pool realmente vazia/baixa (O bot está certo em esperar)")
            
        return balance_eth
    except Exception as e:
        print(f"   ❌ Erro ao ler pool {pool_address}: {e}")
        return 0

async def main():
    print("="*60)
    print("🕵️ DIAGNÓSTICO DE LIQUIDEZ (BASE)")
    print("="*60)
    
    parquet_file = "pending_pools.parquet"
    if not os.path.exists(parquet_file):
        print("❌ Arquivo pending_pools.parquet não encontrado.")
        return

    df = pd.read_parquet(parquet_file)
    waiting_df = df[df['status'] == 'WAITING']
    
    print(f"📊 Total Pools Pendentes: {len(waiting_df)}")
    
    if len(waiting_df) == 0:
        print("ℹ️ Nenhuma pool pendente para verificar.")
        return

    # Conecta Web3 com tratamento de erro
    try:
        if AsyncHTTPProvider:
            provider = AsyncHTTPProvider(BASE_RPC_URL)
        else:
            provider = AsyncWeb3.AsyncHTTPProvider(BASE_RPC_URL)
            
        web3 = AsyncWeb3(provider)
        if not await web3.is_connected():
            print(f"❌ Falha ao conectar no RPC: {BASE_RPC_URL}")
            return
        print("✅ Conectado ao RPC da Base")
    except Exception as e:
        print(f"❌ Erro crítico ao conectar Web3: {e}")
        return
    
    # ABI Mínimo para BalanceOf
    abi = [{"constant":True,"inputs":[{"name":"_owner","type":"address"}],"name":"balanceOf","outputs":[{"name":"balance","type":"uint256"}],"type":"function"}]
    weth = web3.eth.contract(address=Web3.to_checksum_address(WETH_ADDRESS), abi=abi)

    print("\n--- Testando as 5 pools mais antigas ---")
    oldest = waiting_df.sort_values('creation_time').head(5)
    
    for _, row in oldest.iterrows():
        try:
            addr = Web3.to_checksum_address(row['pool_address'])
            await inspect_pool(addr, web3, weth)
        except Exception as e:
            print(f"   ⚠️ Endereço inválido {row['pool_address']}: {e}")
        
    print("\n--- Testando as 5 pools mais recentes ---")
    newest = waiting_df.sort_values('creation_time', ascending=False).head(5)
    
    for _, row in newest.iterrows():
        try:
            addr = Web3.to_checksum_address(row['pool_address'])
            await inspect_pool(addr, web3, weth)
        except Exception as e:
            print(f"   ⚠️ Endereço inválido {row['pool_address']}: {e}")

if __name__ == "__main__":
    asyncio.run(main())