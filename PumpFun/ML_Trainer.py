"""
================================================================================
ML Trainer - Pipeline de Treinamento
================================================================================
Treina um modelo RandomForest para prever probabilidade de graduação de tokens.
Foca em alta Precisão (evitar comprar lixo) mesmo que o Recall seja baixo.
================================================================================
"""

import pandas as pd
import numpy as np
import joblib
import os
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split, cross_val_score
from sklearn.metrics import (
    precision_score, recall_score, f1_score, 
    classification_report, confusion_matrix,
    roc_auc_score, precision_recall_curve
)
import matplotlib.pyplot as plt
import seaborn as sns
from typing import Dict, List, Tuple
import logging
import ast
import warnings
warnings.filterwarnings('ignore')

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Configurações
INPUT_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "labeled_dataset_v1.csv")
MODEL_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "sniper_model.joblib")
FEATURE_IMPORTANCE_PLOT = os.path.join(os.path.dirname(os.path.dirname(__file__)), "feature_importance.png")
MIN_SAMPLES_WARNING = 100


class MLTrainer:
    """Classe para treinar modelo de ML"""
    
    def __init__(self):
        self.model = None
        self.feature_names = []
        self.feature_importance_df = None
    
    def load_and_clean_data(self) -> pd.DataFrame:
        """Carrega e limpa o dataset"""
        logger.info("="*60)
        logger.info("Carregando dataset...")
        logger.info("="*60)
        
        if not os.path.exists(INPUT_FILE):
            raise FileNotFoundError(f"Arquivo não encontrado: {INPUT_FILE}")
        
        df = pd.read_csv(INPUT_FILE)
        
        # Verifica se tem header
        if df.columns[0] == '2026-01-26 08:02:07':  # Primeira linha parece ser dados
            df.columns = [
                'timestamp', 'mint', 'dev_wallet', 'balance', 'tx_count', 'score',
                'market_cap', 'volume_5m_sol', 'buy_pressure_1m', 'whale_presence',
                'dev_sold_pct', 'motivos', 'rejected_at_stage', 'is_serial_rugger',
                'dev_tokens_created_24h', 'dev_tokens_dead_24h'
            ]
            logger.info("CSV sem header detectado, colunas definidas manualmente")
        
        logger.info(f"Dataset carregado: {len(df)} linhas, {len(df.columns)} colunas")
        
        # Verifica se tem target
        if 'target_graduated' not in df.columns:
            raise ValueError("Dataset não possui 'target_graduated'! Execute ML_Data_Labeler.py primeiro.")
        
        # Remove linhas sem target
        df = df.dropna(subset=['target_graduated'])
        logger.info(f"Após remover linhas sem target: {len(df)} linhas")
        
        # Aviso se dataset é pequeno
        if len(df) < MIN_SAMPLES_WARNING:
            logger.warning(
                f"⚠️ ATENÇÃO: Dataset muito pequeno ({len(df)} amostras). "
                f"Modelo pode ser instável. Recomendado: {MIN_SAMPLES_WARNING}+ amostras."
            )
        
        return df
    
    def feature_engineering(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Feature Engineering: Cria features derivadas e trata dados.
        """
        logger.info("="*60)
        logger.info("Feature Engineering...")
        logger.info("="*60)
        
        df_clean = df.copy()
        
        # ==========================================
        # 1. Tratamento de tipos
        # ==========================================
        
        # Converte colunas numéricas
        numeric_cols = [
            'balance', 'tx_count', 'score', 'market_cap', 'volume_5m_sol',
            'buy_pressure_1m', 'dev_sold_pct', 'dev_tokens_created_24h',
            'dev_tokens_dead_24h'
        ]
        
        for col in numeric_cols:
            if col in df_clean.columns:
                df_clean[col] = pd.to_numeric(df_clean[col], errors='coerce')
        
        # Converte booleanos
        bool_cols = ['whale_presence', 'is_serial_rugger']
        for col in bool_cols:
            if col in df_clean.columns:
                df_clean[col] = df_clean[col].astype(str).str.lower() == 'true'
        
        # ==========================================
        # 2. Feature Engineering de 'motivos'
        # ==========================================
        
        logger.info("Processando coluna 'motivos'...")
        
        # Lista de motivos possíveis (extraídos do dataset)
        motivo_keywords = [
            'Saldo Critico', 'Saldo Baixo', 'Saldo OK', 'Saldo Baleia',
            'Carteira Virgem', 'Historico Humano', 'Bot Farm',
            'Velocity Alta', 'Velocity Media', 'Velocity OK',
            'Presenca de Baleia',
            'Na Zona de Graduacao', 'Acima da Zona', 'Abaixo da Zona',
            'Volume Alto', 'Volume OK'
        ]
        
        # Cria colunas one-hot para cada motivo
        for motivo in motivo_keywords:
            col_name = f"has_{motivo.lower().replace(' ', '_').replace('(', '').replace(')', '')}"
            df_clean[col_name] = df_clean['motivos'].astype(str).str.contains(motivo, case=False, na=False).astype(int)
        
        # Conta quantos motivos positivos tem
        motivo_cols = [col for col in df_clean.columns if col.startswith('has_')]
        df_clean['motivos_count'] = df_clean[motivo_cols].sum(axis=1)
        
        # ==========================================
        # 3. Features derivadas
        # ==========================================
        
        logger.info("Criando features derivadas...")
        
        # Ratio de tokens mortos
        df_clean['dev_death_ratio'] = np.where(
            df_clean['dev_tokens_created_24h'] > 0,
            df_clean['dev_tokens_dead_24h'] / df_clean['dev_tokens_created_24h'],
            0
        )
        
        # Market Cap normalizado (log scale para reduzir outliers)
        df_clean['market_cap_log'] = np.log1p(df_clean['market_cap'].fillna(0))
        
        # Volume normalizado
        df_clean['volume_5m_log'] = np.log1p(df_clean['volume_5m_sol'].fillna(0))
        
        # Score normalizado (0-1)
        df_clean['score_normalized'] = df_clean['score'] / 100.0
        
        # Balance categorizado
        df_clean['balance_category'] = pd.cut(
            df_clean['balance'].fillna(0),
            bins=[-np.inf, 0.1, 1.0, 2.0, 5.0, np.inf],
            labels=[0, 1, 2, 3, 4]
        ).astype(float)
        
        # Tx count categorizado
        df_clean['tx_count_category'] = pd.cut(
            df_clean['tx_count'].fillna(0),
            bins=[-np.inf, 0, 50, 2000, np.inf],
            labels=[0, 1, 2, 3]
        ).astype(float)
        
        # Rejeitado em algum estágio?
        df_clean['was_rejected'] = df_clean['rejected_at_stage'].notna().astype(int)
        
        # ==========================================
        # 4. Preenche valores faltantes
        # ==========================================
        
        logger.info("Preenchendo valores faltantes...")
        
        # Preenche com 0 ou mediana
        for col in df_clean.select_dtypes(include=[np.number]).columns:
            if df_clean[col].isna().sum() > 0:
                if col in ['balance', 'market_cap', 'volume_5m_sol']:
                    df_clean[col] = df_clean[col].fillna(df_clean[col].median())
                else:
                    df_clean[col] = df_clean[col].fillna(0)
        
        logger.info(f"Features criadas. Total de colunas: {len(df_clean.columns)}")
        
        return df_clean
    
    def select_features(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, List[str]]:
        """
        Seleciona features para treinamento.
        Remove colunas não preditivas.
        """
        logger.info("="*60)
        logger.info("Selecionando features...")
        logger.info("="*60)
        
        # Colunas a excluir
        exclude_cols = [
            'timestamp', 'mint', 'dev_wallet',  # Identificadores
            'target_graduated', 'max_roi_pct', 'current_mcap', 'dex_id',  # Targets
            'rejected_at_stage',  # Já temos 'was_rejected'
            'motivos'  # Já processamos em features one-hot
        ]
        
        # Features a incluir
        feature_cols = [
            # Features numéricas básicas
            'balance', 'tx_count', 'score', 'market_cap', 'volume_5m_sol',
            'buy_pressure_1m', 'dev_sold_pct',
            'dev_tokens_created_24h', 'dev_tokens_dead_24h',
            
            # Features booleanas
            'whale_presence', 'is_serial_rugger',
            
            # Features derivadas
            'market_cap_log', 'volume_5m_log', 'score_normalized',
            'balance_category', 'tx_count_category',
            'dev_death_ratio', 'was_rejected', 'motivos_count'
        ]
        
        # Adiciona features de motivos (one-hot)
        motivo_cols = [col for col in df.columns if col.startswith('has_')]
        feature_cols.extend(motivo_cols)
        
        # Filtra apenas colunas que existem
        available_features = [col for col in feature_cols if col in df.columns]
        
        # Remove colunas excluídas
        available_features = [col for col in available_features if col not in exclude_cols]
        
        logger.info(f"Features selecionadas: {len(available_features)}")
        logger.info(f"Features: {available_features}")
        
        X = df[available_features].copy()
        
        # Garante que não há NaN
        X = X.fillna(0)
        
        return X, available_features
    
    def train_model(self, X: pd.DataFrame, y: pd.Series) -> Dict:
        """
        Treina o modelo RandomForest.
        """
        logger.info("="*60)
        logger.info("Treinando modelo RandomForest...")
        logger.info("="*60)
        
        # Split train/test
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.2, random_state=42, stratify=y
        )
        
        logger.info(f"Train: {len(X_train)} amostras")
        logger.info(f"Test: {len(X_test)} amostras")
        logger.info(f"Distribuição de classes (train): {y_train.value_counts().to_dict()}")
        
        # Treina modelo
        # Parâmetros focados em alta precisão
        self.model = RandomForestClassifier(
            n_estimators=200,
            max_depth=15,
            min_samples_split=10,
            min_samples_leaf=5,
            class_weight='balanced',  # Balanceia classes desbalanceadas
            random_state=42,
            n_jobs=-1
        )
        
        logger.info("Treinando...")
        self.model.fit(X_train, y_train)
        
        # Predições
        y_pred = self.model.predict(X_test)
        y_pred_proba = self.model.predict_proba(X_test)[:, 1]
        
        # Métricas
        precision = precision_score(y_test, y_pred)
        recall = recall_score(y_test, y_pred)
        f1 = f1_score(y_test, y_pred)
        auc = roc_auc_score(y_test, y_pred_proba)
        
        logger.info("="*60)
        logger.info("MÉTRICAS DE PERFORMANCE:")
        logger.info(f"Precision: {precision:.4f} (Alta = menos falsos positivos)")
        logger.info(f"Recall: {recall:.4f} (Alta = menos falsos negativos)")
        logger.info(f"F1-Score: {f1:.4f}")
        logger.info(f"ROC-AUC: {auc:.4f}")
        logger.info("="*60)
        
        # Classification report
        logger.info("\nClassification Report:")
        logger.info("\n" + classification_report(y_test, y_pred))
        
        # Confusion matrix
        cm = confusion_matrix(y_test, y_pred)
        logger.info("\nConfusion Matrix:")
        logger.info(f"True Negatives: {cm[0,0]}")
        logger.info(f"False Positives: {cm[0,1]}")
        logger.info(f"False Negatives: {cm[1,0]}")
        logger.info(f"True Positives: {cm[1,1]}")
        
        # Feature importance
        self.feature_importance_df = pd.DataFrame({
            'feature': X.columns,
            'importance': self.model.feature_importances_
        }).sort_values('importance', ascending=False)
        
        logger.info("\nTop 10 Features Mais Importantes:")
        for idx, row in self.feature_importance_df.head(10).iterrows():
            logger.info(f"  {row['feature']}: {row['importance']:.4f}")
        
        # Cross-validation
        logger.info("\nExecutando Cross-Validation...")
        cv_scores = cross_val_score(self.model, X_train, y_train, cv=5, scoring='f1')
        logger.info(f"CV F1-Score: {cv_scores.mean():.4f} (+/- {cv_scores.std() * 2:.4f})")
        
        return {
            'precision': precision,
            'recall': recall,
            'f1': f1,
            'auc': auc,
            'confusion_matrix': cm
        }
    
    def plot_feature_importance(self):
        """Plota importância das features"""
        if self.feature_importance_df is None:
            logger.warning("Feature importance não disponível!")
            return
        
        plt.figure(figsize=(12, 8))
        top_features = self.feature_importance_df.head(20)
        
        sns.barplot(
            data=top_features,
            x='importance',
            y='feature',
            palette='viridis'
        )
        
        plt.title('Top 20 Features Mais Importantes para Previsão de Graduação', fontsize=14, fontweight='bold')
        plt.xlabel('Importância', fontsize=12)
        plt.ylabel('Feature', fontsize=12)
        plt.tight_layout()
        plt.savefig(FEATURE_IMPORTANCE_PLOT, dpi=300, bbox_inches='tight')
        logger.info(f"✅ Gráfico salvo em: {FEATURE_IMPORTANCE_PLOT}")
        plt.close()
    
    def save_model(self):
        """Salva o modelo treinado"""
        if self.model is None:
            raise ValueError("Modelo não foi treinado!")
        
        joblib.dump({
            'model': self.model,
            'feature_names': self.feature_names,
            'feature_importance': self.feature_importance_df
        }, MODEL_FILE)
        
        logger.info(f"✅ Modelo salvo em: {MODEL_FILE}")
    
    def run(self):
        """Executa pipeline completo"""
        # 1. Carrega dados
        df = self.load_and_clean_data()
        
        # 2. Feature engineering
        df = self.feature_engineering(df)
        
        # 3. Seleciona features
        X, feature_names = self.select_features(df)
        self.feature_names = feature_names
        
        # 4. Target
        y = df['target_graduated']
        
        logger.info(f"\nDistribuição de classes:")
        logger.info(y.value_counts())
        logger.info(f"\nTaxa de graduação: {y.mean()*100:.2f}%")
        
        # 5. Treina modelo
        metrics = self.train_model(X, y)
        
        # 6. Plota feature importance
        self.plot_feature_importance()
        
        # 7. Salva modelo
        self.save_model()
        
        logger.info("="*60)
        logger.info("✅ TREINAMENTO CONCLUÍDO!")
        logger.info("="*60)
        
        return metrics


def main():
    """Função principal"""
    trainer = MLTrainer()
    try:
        metrics = trainer.run()
        logger.info("\n🎯 Modelo pronto para uso em ML_Inference.py")
    except Exception as e:
        logger.error(f"Erro durante treinamento: {e}", exc_info=True)


if __name__ == "__main__":
    main()
