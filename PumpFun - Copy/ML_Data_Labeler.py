"""
================================================================================
ML Data Labeler - Enriquecimento de Dados com Targets
================================================================================
Este script enriquece o training_dataset.csv consultando a API do DexScreener
para criar variáveis alvo (targets) que indicam se o token "graduou" ou não.
================================================================================
"""

import pandas as pd
import aiohttp
import asyncio
import time
import os
from typing import Dict, Optional, Tuple
import logging
from datetime import datetime

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Configurações
INPUT_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "training_dataset.csv")
OUTPUT_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "labeled_dataset_v1.csv")
DEXSCREENER_BASE_URL = "https://api.dexscreener.com/latest/dex/tokens/"

# Rate limiting
RATE_LIMIT_DELAY = 0.5  # 500ms entre chamadas (2 calls/sec)
BATCH_SIZE = 10  # Processa em lotes de 10
GRADUATION_MCAP_THRESHOLD = 58000  # $58k USD
MAX_RETRIES = 3


class DataLabeler:
    """Classe para enriquecer dados com targets"""
    
    def __init__(self):
        self.session: Optional[aiohttp.ClientSession] = None
        self.last_api_call = 0.0
        self.processed_count = 0
        self.failed_count = 0
        self.graduated_count = 0
    
    async def get_token_data(self, mint: str) -> Optional[Dict]:
        """
        Consulta DexScreener para obter dados atuais do token.
        Retorna: {mcap, dex_id, is_graduated, max_mcap_estimate}
        """
        # Rate limiting
        now = time.time()
        time_since_last = now - self.last_api_call
        if time_since_last < RATE_LIMIT_DELAY:
            await asyncio.sleep(RATE_LIMIT_DELAY - time_since_last)
        
        url = f"{DEXSCREENER_BASE_URL}{mint}"
        
        for attempt in range(MAX_RETRIES):
            try:
                self.last_api_call = time.time()
                
                async with self.session.get(
                    url,
                    timeout=aiohttp.ClientTimeout(total=10)
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        pairs = data.get('pairs', [])
                        
                        if not pairs:
                            # Token não tem par de negociação (morreu)
                            return {
                                'mcap': 0.0,
                                'dex_id': None,
                                'is_graduated': False,
                                'max_mcap_estimate': 0.0
                            }
                        
                        # Pega o melhor par (maior liquidez)
                        best_pair = None
                        max_mcap = 0.0
                        
                        for p in pairs:
                            mcap = float(p.get('fdv', 0))
                            if mcap > max_mcap:
                                max_mcap = mcap
                                best_pair = p
                        
                        if best_pair:
                            dex_id = best_pair.get('dexId', '').lower()
                            current_mcap = float(best_pair.get('fdv', 0))
                            
                            # Verifica se graduou
                            is_graduated = (
                                dex_id == 'raydium' or
                                current_mcap >= GRADUATION_MCAP_THRESHOLD
                            )
                            
                            return {
                                'mcap': current_mcap,
                                'dex_id': dex_id,
                                'is_graduated': is_graduated,
                                'max_mcap_estimate': max_mcap  # Estimativa do máximo
                            }
                    
                    elif resp.status == 429:
                        # Rate limit, aguarda mais
                        wait_time = 2.0 * (attempt + 1)
                        logger.warning(f"Rate limit atingido, aguardando {wait_time}s...")
                        await asyncio.sleep(wait_time)
                        continue
                    else:
                        logger.debug(f"Status {resp.status} para {mint[:8]}...")
                        return None
            
            except asyncio.TimeoutError:
                logger.debug(f"Timeout ao consultar {mint[:8]}...")
                if attempt < MAX_RETRIES - 1:
                    await asyncio.sleep(1.0)
                    continue
                return None
            except Exception as e:
                logger.debug(f"Erro ao consultar {mint[:8]}...: {e}")
                if attempt < MAX_RETRIES - 1:
                    await asyncio.sleep(1.0)
                    continue
                return None
        
        return None
    
    def calculate_targets(self, row: pd.Series, token_data: Optional[Dict]) -> Dict:
        """
        Calcula variáveis alvo baseado nos dados do token.
        """
        entry_mcap = row.get('market_cap', 0)
        
        if token_data is None:
            # Não conseguiu obter dados
            return {
                'target_graduated': 0,
                'max_roi_pct': -100.0,  # Assumimos que morreu
                'current_mcap': 0.0,
                'dex_id': None
            }
        
        current_mcap = token_data.get('mcap', 0)
        is_graduated = token_data.get('is_graduated', False)
        max_mcap = token_data.get('max_mcap_estimate', current_mcap)
        dex_id = token_data.get('dex_id')
        
        # Target: Graduou?
        target_graduated = 1 if is_graduated else 0
        
        # ROI máximo
        if entry_mcap > 0:
            max_roi_pct = ((max_mcap - entry_mcap) / entry_mcap) * 100
        else:
            # Se não tinha mcap na entrada, usa 0 como base
            max_roi_pct = 0.0 if max_mcap > 0 else -100.0
        
        return {
            'target_graduated': target_graduated,
            'max_roi_pct': max_roi_pct,
            'current_mcap': current_mcap,
            'dex_id': dex_id
        }
    
    async def process_batch(self, batch: pd.DataFrame) -> pd.DataFrame:
        """Processa um lote de tokens"""
        results = []
        
        for idx, row in batch.iterrows():
            mint = row.get('mint', '')
            
            if not mint or pd.isna(mint):
                logger.warning(f"Linha {idx} sem mint, pulando...")
                continue
            
            # Consulta API
            token_data = await self.get_token_data(mint)
            
            # Calcula targets
            targets = self.calculate_targets(row, token_data)
            
            # Adiciona targets ao row
            new_row = row.copy()
            new_row['target_graduated'] = targets['target_graduated']
            new_row['max_roi_pct'] = targets['max_roi_pct']
            new_row['current_mcap'] = targets['current_mcap']
            new_row['dex_id'] = targets['dex_id']
            
            results.append(new_row)
            
            self.processed_count += 1
            if targets['target_graduated'] == 1:
                self.graduated_count += 1
            
            if self.processed_count % 10 == 0:
                logger.info(
                    f"Processados: {self.processed_count} | "
                    f"Graduados: {self.graduated_count} | "
                    f"Taxa: {self.graduated_count/self.processed_count*100:.1f}%"
                )
        
        return pd.DataFrame(results)
    
    async def label_dataset(self):
        """Processa o dataset completo"""
        logger.info("="*60)
        logger.info("ML Data Labeler - Iniciando...")
        logger.info("="*60)
        
        # Carrega dataset
        if not os.path.exists(INPUT_FILE):
            logger.error(f"Arquivo não encontrado: {INPUT_FILE}")
            return
        
        logger.info(f"Carregando {INPUT_FILE}...")
        df = pd.read_csv(INPUT_FILE)
        
        # Verifica se tem header
        if df.columns[0] == '2026-01-26 08:02:07':  # Primeira linha parece ser dados
            # CSV sem header, define colunas manualmente
            df.columns = [
                'timestamp', 'mint', 'dev_wallet', 'balance', 'tx_count', 'score',
                'market_cap', 'volume_5m_sol', 'buy_pressure_1m', 'whale_presence',
                'dev_sold_pct', 'motivos', 'rejected_at_stage', 'is_serial_rugger',
                'dev_tokens_created_24h', 'dev_tokens_dead_24h'
            ]
            logger.info("CSV sem header detectado, colunas definidas manualmente")
        
        logger.info(f"Dataset carregado: {len(df)} linhas")
        logger.info(f"Colunas: {df.columns.tolist()}")
        
        # Remove duplicatas por mint (mantém a mais recente)
        df = df.drop_duplicates(subset=['mint'], keep='last')
        logger.info(f"Após remover duplicatas: {len(df)} linhas únicas")
        
        # Verifica se já tem targets
        if 'target_graduated' in df.columns:
            logger.warning("Dataset já possui targets! Deseja reprocessar? (S/N)")
            # Por padrão, reprocessa apenas os que não têm target
            missing_targets = df['target_graduated'].isna()
            if missing_targets.sum() > 0:
                logger.info(f"Reprocessando {missing_targets.sum()} linhas sem target...")
                df_to_process = df[missing_targets].copy()
            else:
                logger.info("Todos os tokens já têm target. Saindo...")
                return
        else:
            df_to_process = df.copy()
        
        # Inicializa sessão HTTP
        self.session = aiohttp.ClientSession()
        
        try:
            # Processa em lotes
            total_batches = (len(df_to_process) + BATCH_SIZE - 1) // BATCH_SIZE
            logger.info(f"Processando {len(df_to_process)} tokens em {total_batches} lotes...")
            
            all_results = []
            
            for i in range(0, len(df_to_process), BATCH_SIZE):
                batch = df_to_process.iloc[i:i+BATCH_SIZE]
                logger.info(f"Processando lote {i//BATCH_SIZE + 1}/{total_batches}...")
                
                batch_results = await self.process_batch(batch)
                all_results.append(batch_results)
                
                # Pequena pausa entre lotes
                await asyncio.sleep(0.5)
            
            # Combina resultados
            if all_results:
                labeled_df = pd.concat(all_results, ignore_index=True)
                
                # Se havia dados antigos, combina
                if 'target_graduated' in df.columns:
                    # Atualiza apenas as linhas processadas
                    for idx, row in labeled_df.iterrows():
                        mint = row['mint']
                        df.loc[df['mint'] == mint, 'target_graduated'] = row['target_graduated']
                        df.loc[df['mint'] == mint, 'max_roi_pct'] = row['max_roi_pct']
                        df.loc[df['mint'] == mint, 'current_mcap'] = row['current_mcap']
                        df.loc[df['mint'] == mint, 'dex_id'] = row['dex_id']
                    
                    final_df = df
                else:
                    # Adiciona targets ao dataset original
                    final_df = df.copy()
                    final_df['target_graduated'] = 0
                    final_df['max_roi_pct'] = -100.0
                    final_df['current_mcap'] = 0.0
                    final_df['dex_id'] = None
                    
                    # Atualiza com resultados
                    for idx, row in labeled_df.iterrows():
                        mint = row['mint']
                        mask = final_df['mint'] == mint
                        final_df.loc[mask, 'target_graduated'] = row['target_graduated']
                        final_df.loc[mask, 'max_roi_pct'] = row['max_roi_pct']
                        final_df.loc[mask, 'current_mcap'] = row['current_mcap']
                        final_df.loc[mask, 'dex_id'] = row['dex_id']
                
                # Salva resultado
                final_df.to_csv(OUTPUT_FILE, index=False)
                logger.info(f"✅ Dataset rotulado salvo em: {OUTPUT_FILE}")
                
                # Estatísticas
                total_graduated = final_df['target_graduated'].sum()
                total_tokens = len(final_df)
                graduation_rate = (total_graduated / total_tokens * 100) if total_tokens > 0 else 0
                
                logger.info("="*60)
                logger.info("ESTATÍSTICAS FINAIS:")
                logger.info(f"Total de tokens: {total_tokens}")
                logger.info(f"Tokens graduados: {total_graduated}")
                logger.info(f"Taxa de graduação: {graduation_rate:.2f}%")
                logger.info(f"Processados nesta execução: {self.processed_count}")
                logger.info("="*60)
            else:
                logger.warning("Nenhum resultado obtido!")
        
        finally:
            await self.session.close()


async def main():
    """Função principal"""
    labeler = DataLabeler()
    await labeler.label_dataset()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("\n[!] Processamento interrompido pelo usuário")
    except Exception as e:
        logger.error(f"Erro fatal: {e}", exc_info=True)
