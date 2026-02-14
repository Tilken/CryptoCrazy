"""
================================================================================
ML Auto Retrainer - Sistema de Re-treino Automático
================================================================================
Roda em background e re-treina o modelo periodicamente com dados novos.
Integra ML_Data_Labeler.py e ML_Trainer.py em um ciclo contínuo.
================================================================================
"""

import asyncio
import subprocess
import os
import time
import logging
from datetime import datetime
from typing import Optional
import sys

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('ml_retrainer.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Configurações
RETRAIN_INTERVAL_HOURS = 6  # Re-treina a cada 6 horas
MIN_DATASET_SIZE = 50  # Mínimo de amostras para treinar
SCRIPT_DIR = os.path.dirname(__file__)
BASE_DIR = os.path.dirname(SCRIPT_DIR)

# Caminhos dos scripts
LABELER_SCRIPT = os.path.join(SCRIPT_DIR, "ML_Data_Labeler.py")
TRAINER_SCRIPT = os.path.join(SCRIPT_DIR, "ML_Trainer.py")
MODEL_FILE = os.path.join(BASE_DIR, "sniper_model.joblib")
DATASET_FILE = os.path.join(BASE_DIR, "training_dataset.csv")
LABELED_DATASET_FILE = os.path.join(BASE_DIR, "labeled_dataset_v1.csv")


class AutoRetrainer:
    """Sistema de re-treino automático"""
    
    def __init__(self):
        self.last_retrain_time = 0
        self.retrain_count = 0
        self.running = True
    
    def check_dataset_size(self) -> bool:
        """Verifica se dataset tem tamanho suficiente"""
        try:
            if not os.path.exists(DATASET_FILE):
                logger.warning(f"Dataset não encontrado: {DATASET_FILE}")
                return False
            
            import pandas as pd
            df = pd.read_csv(DATASET_FILE)
            
            # Verifica se tem header
            if len(df.columns) == 1 and df.columns[0] == '2026-01-26 08:02:07':
                # CSV sem header, conta linhas
                size = len(df)
            else:
                size = len(df)
            
            if size < MIN_DATASET_SIZE:
                logger.warning(
                    f"Dataset muito pequeno ({size} amostras). "
                    f"Mínimo recomendado: {MIN_DATASET_SIZE}. Pulando re-treino."
                )
                return False
            
            logger.info(f"Dataset OK: {size} amostras")
            return True
        
        except Exception as e:
            logger.error(f"Erro ao verificar dataset: {e}")
            return False
    
    def run_labeler(self) -> bool:
        """Executa ML_Data_Labeler.py"""
        logger.info("="*60)
        logger.info("PASSO A: Executando ML_Data_Labeler.py...")
        logger.info("="*60)
        
        try:
            # Executa script de labeling
            result = subprocess.run(
                [sys.executable, LABELER_SCRIPT],
                cwd=SCRIPT_DIR,
                capture_output=True,
                text=True,
                timeout=3600  # 1 hora timeout
            )
            
            if result.returncode == 0:
                logger.info("✅ ML_Data_Labeler executado com sucesso")
                if result.stdout:
                    logger.info("Output:\n" + result.stdout[-500:])  # Últimas 500 linhas
                return True
            else:
                logger.error(f"❌ Erro ao executar ML_Data_Labeler: {result.stderr}")
                return False
        
        except subprocess.TimeoutExpired:
            logger.error("❌ ML_Data_Labeler excedeu timeout de 1 hora")
            return False
        except Exception as e:
            logger.error(f"❌ Erro ao executar ML_Data_Labeler: {e}")
            return False
    
    def run_trainer(self) -> bool:
        """Executa ML_Trainer.py"""
        logger.info("="*60)
        logger.info("PASSO B: Executando ML_Trainer.py...")
        logger.info("="*60)
        
        try:
            # Executa script de treinamento
            result = subprocess.run(
                [sys.executable, TRAINER_SCRIPT],
                cwd=SCRIPT_DIR,
                capture_output=True,
                text=True,
                timeout=1800  # 30 minutos timeout
            )
            
            if result.returncode == 0:
                logger.info("✅ ML_Trainer executado com sucesso")
                if result.stdout:
                    # Extrai métricas importantes do output
                    output_lines = result.stdout.split('\n')
                    for line in output_lines:
                        if any(keyword in line for keyword in ['Precision:', 'Recall:', 'F1-Score:', 'ROC-AUC:']):
                            logger.info(f"  {line.strip()}")
                
                # Verifica se modelo foi criado
                if os.path.exists(MODEL_FILE):
                    model_size = os.path.getsize(MODEL_FILE) / 1024  # KB
                    logger.info(f"✅ Modelo salvo: {MODEL_FILE} ({model_size:.1f} KB)")
                    return True
                else:
                    logger.error("❌ Modelo não foi criado!")
                    return False
            else:
                logger.error(f"❌ Erro ao executar ML_Trainer: {result.stderr}")
                return False
        
        except subprocess.TimeoutExpired:
            logger.error("❌ ML_Trainer excedeu timeout de 30 minutos")
            return False
        except Exception as e:
            logger.error(f"❌ Erro ao executar ML_Trainer: {e}")
            return False
    
    def retrain(self) -> bool:
        """Executa ciclo completo de re-treino"""
        logger.info("="*60)
        logger.info(f"🔄 INICIANDO RE-TREINO #{self.retrain_count + 1}")
        logger.info(f"⏰ {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info("="*60)
        
        # Verifica dataset
        if not self.check_dataset_size():
            return False
        
        # Passo A: Labeling
        if not self.run_labeler():
            logger.error("Falha no labeling. Abortando re-treino.")
            return False
        
        # Pequena pausa entre processos
        time.sleep(2)
        
        # Passo B: Treinamento
        if not self.run_trainer():
            logger.error("Falha no treinamento. Abortando re-treino.")
            return False
        
        # Sucesso!
        self.retrain_count += 1
        self.last_retrain_time = time.time()
        
        logger.info("="*60)
        logger.info("✅ RE-TREINO CONCLUÍDO COM SUCESSO!")
        logger.info(f"📊 Modelo atualizado: {MODEL_FILE}")
        logger.info(f"🔄 Total de re-treinos: {self.retrain_count}")
        logger.info("="*60)
        
        return True
    
    async def retrain_loop(self):
        """Loop assíncrono de re-treino"""
        logger.info("="*60)
        logger.info("🤖 ML AUTO RETRAINER - Iniciando...")
        logger.info(f"⏰ Intervalo: {RETRAIN_INTERVAL_HOURS} horas")
        logger.info(f"📂 Dataset: {DATASET_FILE}")
        logger.info(f"📂 Modelo: {MODEL_FILE}")
        logger.info("="*60)
        
        # Primeiro treino imediato (se dataset existe)
        if os.path.exists(DATASET_FILE):
            logger.info("Dataset encontrado. Executando primeiro treino...")
            self.retrain()
        else:
            logger.info("Dataset não encontrado. Aguardando dados...")
        
        # Loop periódico
        while self.running:
            try:
                # Calcula próximo re-treino
                next_retrain = self.last_retrain_time + (RETRAIN_INTERVAL_HOURS * 3600)
                wait_seconds = max(0, next_retrain - time.time())
                
                if wait_seconds > 0:
                    hours = wait_seconds / 3600
                    logger.info(f"⏳ Próximo re-treino em {hours:.1f} horas...")
                    await asyncio.sleep(wait_seconds)
                
                # Executa re-treino
                self.retrain()
                
                # Aguarda intervalo antes do próximo
                await asyncio.sleep(RETRAIN_INTERVAL_HOURS * 3600)
            
            except KeyboardInterrupt:
                logger.info("\n[!] Re-trainer interrompido pelo usuário")
                self.running = False
                break
            except Exception as e:
                logger.error(f"Erro no loop de re-treino: {e}", exc_info=True)
                # Aguarda 1 hora antes de tentar novamente em caso de erro
                await asyncio.sleep(3600)


async def main():
    """Função principal"""
    retrainer = AutoRetrainer()
    try:
        await retrainer.retrain_loop()
    except KeyboardInterrupt:
        logger.info("\n[!] Auto Retrainer desligado.")
    except Exception as e:
        logger.error(f"Erro fatal: {e}", exc_info=True)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("\n[!] Auto Retrainer desligado.")
    except Exception as e:
        logger.error(f"Erro fatal: {e}", exc_info=True)
