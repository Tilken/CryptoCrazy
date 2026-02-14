#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Análise de Machine Learning - UniswapX Filler
Analisa dados coletados e identifica padrões de lucratividade
"""

import pandas as pd
import numpy as np
import glob
import os
from pathlib import Path
import matplotlib.pyplot as plt
import seaborn as sns
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.preprocessing import LabelEncoder, StandardScaler
from sklearn.metrics import (
    classification_report, 
    confusion_matrix, 
    accuracy_score,
    precision_score,
    recall_score,
    f1_score
)
import warnings
warnings.filterwarnings('ignore')

# Configuração de estilo
plt.style.use('seaborn-v0_8-darkgrid')
sns.set_palette("husl")
plt.rcParams['figure.figsize'] = (12, 6)
plt.rcParams['font.size'] = 10

# Cores para os gráficos
CORES = {
    'profitable': '#2ecc71',
    'not_profitable': '#e74c3c',
    'neutral': '#3498db'
}

class UniswapXAnalyzer:
    """Classe principal para análise de dados do UniswapX Filler"""
    
    def __init__(self, data_dir='data'):
        self.data_dir = data_dir
        self.df = None
        self.models = {}
        self.label_encoders = {}
        
    def load_data(self):
        """Carrega todos os arquivos Parquet da pasta data"""
        print("=" * 70)
        print("📊 CARREGANDO DADOS")
        print("=" * 70)
        
        parquet_files = glob.glob(os.path.join(self.data_dir, '*.parquet'))
        
        if not parquet_files:
            print(f"❌ Nenhum arquivo Parquet encontrado em {self.data_dir}")
            return False
        
        print(f"📁 Encontrados {len(parquet_files)} arquivo(s) Parquet")
        
        dfs = []
        for file in parquet_files:
            try:
                df = pd.read_parquet(file)
                dfs.append(df)
                print(f"   ✅ {os.path.basename(file)}: {len(df)} registros")
            except Exception as e:
                print(f"   ❌ Erro ao ler {file}: {e}")
        
        if not dfs:
            print("❌ Nenhum arquivo foi carregado com sucesso")
            return False
        
        self.df = pd.concat(dfs, ignore_index=True)
        
        # Converter timestamp
        self.df['timestamp'] = pd.to_datetime(self.df['timestamp'])
        
        # Adicionar colunas derivadas
        self.df['hour'] = self.df['timestamp'].dt.hour
        self.df['day_of_week'] = self.df['timestamp'].dt.day_name()
        self.df['date'] = self.df['timestamp'].dt.date
        
        print(f"\n✅ Total de registros carregados: {len(self.df):,}")
        print(f"📅 Período: {self.df['timestamp'].min()} até {self.df['timestamp'].max()}")
        
        return True
    
    def basic_statistics(self):
        """Estatísticas básicas dos dados"""
        print("\n" + "=" * 70)
        print("📈 ESTATÍSTICAS BÁSICAS")
        print("=" * 70)
        
        # Taxa de lucratividade geral
        total = len(self.df)
        profitable = self.df['isProfitable'].sum()
        not_profitable = total - profitable
        
        print(f"\n💰 LUCratividade Geral:")
        print(f"   Total de ordens: {total:,}")
        print(f"   Lucrativas: {profitable:,} ({profitable/total*100:.2f}%)")
        print(f"   Não lucrativas: {not_profitable:,} ({not_profitable/total*100:.2f}%)")
        
        # Razões de rejeição
        print(f"\n🚫 RAZÕES DE REJEIÇÃO (Top 10):")
        rejected = self.df[self.df['isProfitable'] == False]
        if len(rejected) > 0:
            rejection_reasons = rejected['rejectionReason'].value_counts()
            for reason, count in rejection_reasons.head(10).items():
                pct = count / len(rejected) * 100
                print(f"   {reason}: {count:,} ({pct:.2f}%)")
        
        # Por rede
        print(f"\n🌐 POR REDE:")
        network_stats = self.df.groupby('network').agg({
            'isProfitable': ['count', 'sum', 'mean']
        }).round(4)
        network_stats.columns = ['Total', 'Lucrativas', 'Taxa_Lucratividade']
        network_stats['Taxa_Lucratividade'] = network_stats['Taxa_Lucratividade'] * 100
        print(network_stats.to_string())
        
        return network_stats
    
    def plot_profitability_distribution(self):
        """Gráfico de distribuição de lucratividade"""
        fig, axes = plt.subplots(2, 2, figsize=(15, 12))
        fig.suptitle('📊 Análise de Lucratividade', fontsize=16, fontweight='bold')
        
        # 1. Distribuição geral
        ax1 = axes[0, 0]
        profitable_count = self.df['isProfitable'].value_counts()
        
        # Garantir que temos ambos os valores (True e False)
        labels_list = []
        values_list = []
        colors_list = []
        
        if False in profitable_count.index:
            labels_list.append('Não Lucrativas')
            values_list.append(profitable_count[False])
            colors_list.append(CORES['not_profitable'])
        else:
            labels_list.append('Não Lucrativas')
            values_list.append(0)
            colors_list.append(CORES['not_profitable'])
        
        if True in profitable_count.index:
            labels_list.append('Lucrativas')
            values_list.append(profitable_count[True])
            colors_list.append(CORES['profitable'])
        else:
            labels_list.append('Lucrativas')
            values_list.append(0)
            colors_list.append(CORES['profitable'])
        
        # Filtrar valores zero para não aparecerem no gráfico
        filtered_data = [(l, v, c) for l, v, c in zip(labels_list, values_list, colors_list) if v > 0]
        if filtered_data:
            labels_final = [d[0] for d in filtered_data]
            values_final = [d[1] for d in filtered_data]
            colors_final = [d[2] for d in filtered_data]
            ax1.pie(values_final, labels=labels_final, autopct='%1.1f%%', 
                   colors=colors_final, startangle=90)
        else:
            ax1.text(0.5, 0.5, 'Sem dados', ha='center', va='center', 
                    transform=ax1.transAxes, fontsize=12)
        
        ax1.set_title('Distribuição Geral de Lucratividade')
        
        # 2. Por rede
        ax2 = axes[0, 1]
        network_profit = self.df.groupby('network')['isProfitable'].mean() * 100
        network_profit.sort_values(ascending=True).plot(kind='barh', ax=ax2, 
                                                         color=CORES['neutral'])
        ax2.set_title('Taxa de Lucratividade por Rede (%)')
        ax2.set_xlabel('Taxa de Lucratividade (%)')
        ax2.grid(axis='x', alpha=0.3)
        
        # 3. Razões de rejeição
        ax3 = axes[1, 0]
        rejected = self.df[self.df['isProfitable'] == False]
        if len(rejected) > 0:
            rejection_reasons = rejected['rejectionReason'].value_counts().head(8)
            rejection_reasons.plot(kind='barh', ax=ax3, color=CORES['not_profitable'])
            ax3.set_title('Top 8 Razões de Rejeição')
            ax3.set_xlabel('Quantidade')
            ax3.grid(axis='x', alpha=0.3)
        
        # 4. Por hora do dia
        ax4 = axes[1, 1]
        hourly_profit = self.df.groupby('hour')['isProfitable'].mean() * 100
        hourly_profit.plot(kind='line', ax=ax4, marker='o', color=CORES['neutral'], linewidth=2)
        ax4.set_title('Taxa de Lucratividade por Hora do Dia')
        ax4.set_xlabel('Hora')
        ax4.set_ylabel('Taxa de Lucratividade (%)')
        ax4.grid(alpha=0.3)
        ax4.set_xticks(range(0, 24, 2))
        
        plt.tight_layout()
        plt.savefig('analise_lucratividade.png', dpi=300, bbox_inches='tight')
        print("\n💾 Gráfico salvo: analise_lucratividade.png")
        plt.close()
    
    def plot_network_analysis(self):
        """Análise detalhada por rede"""
        fig, axes = plt.subplots(2, 2, figsize=(15, 12))
        fig.suptitle('🌐 Análise por Rede', fontsize=16, fontweight='bold')
        
        # 1. Volume por rede
        ax1 = axes[0, 0]
        network_volume = self.df.groupby('network').size()
        network_volume.sort_values(ascending=True).plot(kind='barh', ax=ax1, 
                                                         color=CORES['neutral'])
        ax1.set_title('Volume de Ordens por Rede')
        ax1.set_xlabel('Quantidade de Ordens')
        ax1.grid(axis='x', alpha=0.3)
        
        # 2. Lucro médio por rede (apenas lucrativas)
        ax2 = axes[0, 1]
        profitable_df = self.df[self.df['isProfitable'] == True]
        if len(profitable_df) > 0:
            network_profit = profitable_df.groupby('network')['profitNetReadable'].mean()
            network_profit.sort_values(ascending=True).plot(kind='barh', ax=ax2, 
                                                            color=CORES['profitable'])
            ax2.set_title('Lucro Médio por Rede (Apenas Lucrativas)')
            ax2.set_xlabel('Lucro Médio')
            ax2.grid(axis='x', alpha=0.3)
        
        # 3. Taxa de lucratividade por rede
        ax3 = axes[1, 0]
        network_stats = self.df.groupby('network')['isProfitable'].agg(['count', 'sum', 'mean'])
        network_stats['taxa'] = network_stats['mean'] * 100
        network_stats['taxa'].sort_values(ascending=True).plot(kind='barh', ax=ax3, 
                                                                 color=CORES['neutral'])
        ax3.set_title('Taxa de Lucratividade por Rede (%)')
        ax3.set_xlabel('Taxa (%)')
        ax3.grid(axis='x', alpha=0.3)
        
        # 4. Gas price por rede
        ax4 = axes[1, 1]
        network_gas = self.df.groupby('network')['gasPriceGwei'].mean()
        network_gas.sort_values(ascending=True).plot(kind='barh', ax=ax4, 
                                                      color='#f39c12')
        ax4.set_title('Gas Price Médio por Rede (Gwei)')
        ax4.set_xlabel('Gas Price (Gwei)')
        ax4.grid(axis='x', alpha=0.3)
        
        plt.tight_layout()
        plt.savefig('analise_rede.png', dpi=300, bbox_inches='tight')
        print("💾 Gráfico salvo: analise_rede.png")
        plt.close()
    
    def plot_token_analysis(self):
        """Análise por token"""
        fig, axes = plt.subplots(2, 2, figsize=(15, 12))
        fig.suptitle('🪙 Análise por Token', fontsize=16, fontweight='bold')
        
        # 1. Top 15 tokens mais negociados
        ax1 = axes[0, 0]
        top_tokens = self.df['outputTokenSymbol'].value_counts().head(15)
        top_tokens.plot(kind='barh', ax=ax1, color=CORES['neutral'])
        ax1.set_title('Top 15 Tokens Mais Negociados')
        ax1.set_xlabel('Quantidade de Ordens')
        ax1.grid(axis='x', alpha=0.3)
        
        # 2. Top 15 tokens mais lucrativos (por lucro total)
        ax2 = axes[0, 1]
        profitable_df = self.df[self.df['isProfitable'] == True]
        if len(profitable_df) > 0:
            token_profit = profitable_df.groupby('outputTokenSymbol')['profitNetReadable'].sum()
            token_profit = token_profit.sort_values(ascending=False).head(15)
            token_profit.plot(kind='barh', ax=ax2, color=CORES['profitable'])
            ax2.set_title('Top 15 Tokens por Lucro Total')
            ax2.set_xlabel('Lucro Total')
            ax2.grid(axis='x', alpha=0.3)
        
        # 3. Taxa de lucratividade por token (mínimo 10 ordens)
        ax3 = axes[1, 0]
        token_stats = self.df.groupby('outputTokenSymbol').agg({
            'isProfitable': ['count', 'sum', 'mean']
        })
        token_stats.columns = ['count', 'profitable', 'rate']
        token_stats = token_stats[token_stats['count'] >= 10]
        token_stats = token_stats.sort_values('rate', ascending=False).head(15)
        token_stats['rate'] = token_stats['rate'] * 100
        token_stats['rate'].plot(kind='barh', ax=ax3, color=CORES['neutral'])
        ax3.set_title('Top 15 Tokens por Taxa de Lucratividade (min 10 ordens)')
        ax3.set_xlabel('Taxa de Lucratividade (%)')
        ax3.grid(axis='x', alpha=0.3)
        
        # 4. Lucro médio por token (mínimo 5 ordens lucrativas)
        ax4 = axes[1, 1]
        if len(profitable_df) > 0:
            token_avg_profit = profitable_df.groupby('outputTokenSymbol')['profitNetReadable'].agg(['count', 'mean'])
            token_avg_profit = token_avg_profit[token_avg_profit['count'] >= 5]
            token_avg_profit = token_avg_profit.sort_values('mean', ascending=False).head(15)
            token_avg_profit['mean'].plot(kind='barh', ax=ax4, color=CORES['profitable'])
            ax4.set_title('Top 15 Tokens por Lucro Médio (min 5 lucrativas)')
            ax4.set_xlabel('Lucro Médio')
            ax4.grid(axis='x', alpha=0.3)
        
        plt.tight_layout()
        plt.savefig('analise_token.png', dpi=300, bbox_inches='tight')
        print("💾 Gráfico salvo: analise_token.png")
        plt.close()
    
    def plot_temporal_analysis(self):
        """Análise temporal"""
        fig, axes = plt.subplots(2, 2, figsize=(15, 12))
        fig.suptitle('⏰ Análise Temporal', fontsize=16, fontweight='bold')
        
        # 1. Lucratividade por hora
        ax1 = axes[0, 0]
        hourly_profit = self.df.groupby('hour')['isProfitable'].mean() * 100
        hourly_profit.plot(kind='line', ax=ax1, marker='o', color=CORES['neutral'], linewidth=2)
        ax1.set_title('Taxa de Lucratividade por Hora do Dia')
        ax1.set_xlabel('Hora')
        ax1.set_ylabel('Taxa de Lucratividade (%)')
        ax1.grid(alpha=0.3)
        ax1.set_xticks(range(0, 24, 2))
        
        # 2. Volume por hora
        ax2 = axes[0, 1]
        hourly_volume = self.df.groupby('hour').size()
        hourly_volume.plot(kind='bar', ax=ax2, color=CORES['neutral'], alpha=0.7)
        ax2.set_title('Volume de Ordens por Hora do Dia')
        ax2.set_xlabel('Hora')
        ax2.set_ylabel('Quantidade de Ordens')
        ax2.grid(axis='y', alpha=0.3)
        # Ajustar ticks para corresponder aos dados disponíveis
        if len(hourly_volume) > 0:
            ax2.set_xticks(range(len(hourly_volume)))
            ax2.set_xticklabels([str(h) for h in hourly_volume.index], rotation=0)
        
        # 3. Lucratividade por dia da semana
        ax3 = axes[1, 0]
        day_order = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
        day_profit = self.df.groupby('day_of_week')['isProfitable'].mean() * 100
        day_profit = day_profit.reindex([d for d in day_order if d in day_profit.index])
        day_profit.plot(kind='bar', ax=ax3, color=CORES['neutral'], alpha=0.7)
        ax3.set_title('Taxa de Lucratividade por Dia da Semana')
        ax3.set_xlabel('Dia da Semana')
        ax3.set_ylabel('Taxa de Lucratividade (%)')
        ax3.grid(axis='y', alpha=0.3)
        plt.setp(ax3.xaxis.get_majorticklabels(), rotation=45, ha='right')
        
        # 4. Evolução temporal (se houver dados suficientes)
        ax4 = axes[1, 1]
        if len(self.df) > 100:
            daily_profit = self.df.groupby('date')['isProfitable'].mean() * 100
            daily_profit.plot(kind='line', ax=ax4, marker='o', color=CORES['neutral'], linewidth=2, markersize=4)
            ax4.set_title('Evolução da Taxa de Lucratividade (Diária)')
            ax4.set_xlabel('Data')
            ax4.set_ylabel('Taxa de Lucratividade (%)')
            ax4.grid(alpha=0.3)
            plt.setp(ax4.xaxis.get_majorticklabels(), rotation=45, ha='right')
        else:
            ax4.text(0.5, 0.5, 'Dados insuficientes\npara análise diária', 
                    ha='center', va='center', transform=ax4.transAxes, fontsize=12)
            ax4.set_title('Evolução da Taxa de Lucratividade (Diária)')
        
        plt.tight_layout()
        plt.savefig('analise_temporal.png', dpi=300, bbox_inches='tight')
        print("💾 Gráfico salvo: analise_temporal.png")
        plt.close()
    
    def prepare_features(self, target='isProfitable'):
        """Prepara features para Machine Learning"""
        print(f"\n🔧 Preparando features para prever: {target}")
        
        # Features numéricas
        numeric_features = [
            'chainId',
            'inputAmountReadable',
            'outputAmountReadable',
            'marketOutputAmountReadable',
            'gasCostEstimateReadable',
            'gasPriceGwei',
            'isDutchAuction',
            'hour'
        ]
        
        # Features categóricas
        categorical_features = ['network', 'inputTokenSymbol', 'outputTokenSymbol']
        
        # Criar DataFrame de features
        X = self.df[numeric_features + categorical_features].copy()
        
        # Encodar features categóricas
        for feature in categorical_features:
            if feature not in self.label_encoders:
                self.label_encoders[feature] = LabelEncoder()
                X[feature + '_encoded'] = self.label_encoders[feature].fit_transform(
                    X[feature].astype(str).fillna('UNKNOWN')
                )
            else:
                # Para features já encodadas, usar transform
                try:
                    X[feature + '_encoded'] = self.label_encoders[feature].transform(
                        X[feature].astype(str).fillna('UNKNOWN')
                    )
                except:
                    # Se houver novos valores, usar fit_transform novamente
                    self.label_encoders[feature] = LabelEncoder()
                    X[feature + '_encoded'] = self.label_encoders[feature].fit_transform(
                        X[feature].astype(str).fillna('UNKNOWN')
                    )
        
        # Selecionar features finais
        feature_names = numeric_features + [f + '_encoded' for f in categorical_features]
        X = X[feature_names]
        
        # Target
        if target == 'isProfitable':
            y = self.df['isProfitable'].fillna(False)
        elif target == 'rejectionReason':
            # Apenas ordens não lucrativas
            mask = self.df['isProfitable'] == False
            X = X[mask]
            y = self.df.loc[mask, 'rejectionReason'].fillna('unknown')
        else:
            raise ValueError(f"Target desconhecido: {target}")
        
        # Remover NaN
        mask = ~(X.isna().any(axis=1))
        X = X[mask]
        y = y[mask]
        
        print(f"   ✅ Features preparadas: {len(feature_names)} features")
        print(f"   ✅ Amostras: {len(X):,}")
        
        return X, y, feature_names
    
    def train_profitability_model(self):
        """Treina modelo para prever lucratividade"""
        print("\n" + "=" * 70)
        print("🤖 MACHINE LEARNING - Previsão de Lucratividade")
        print("=" * 70)
        
        X, y, feature_names = self.prepare_features('isProfitable')
        
        if len(X) < 100:
            print("❌ Dados insuficientes para treinar modelo (mínimo 100 amostras)")
            return None
        
        # Split
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.2, random_state=42, stratify=y
        )
        
        print(f"\n📊 Divisão dos dados:")
        print(f"   Treino: {len(X_train):,} amostras")
        print(f"   Teste: {len(X_test):,} amostras")
        
        # Treinar Random Forest
        print(f"\n🌲 Treinando Random Forest...")
        rf_model = RandomForestClassifier(
            n_estimators=100,
            max_depth=10,
            random_state=42,
            n_jobs=-1
        )
        rf_model.fit(X_train, y_train)
        
        # Avaliar
        y_pred = rf_model.predict(X_test)
        accuracy = accuracy_score(y_test, y_pred)
        precision = precision_score(y_test, y_pred, average='weighted', zero_division=0)
        recall = recall_score(y_test, y_pred, average='weighted', zero_division=0)
        f1 = f1_score(y_test, y_pred, average='weighted', zero_division=0)
        
        print(f"\n📈 Métricas do Modelo:")
        print(f"   Acurácia: {accuracy:.4f} ({accuracy*100:.2f}%)")
        print(f"   Precisão: {precision:.4f}")
        print(f"   Recall: {recall:.4f}")
        print(f"   F1-Score: {f1:.4f}")
        
        # Feature importance
        feature_importance = pd.DataFrame({
            'feature': feature_names,
            'importance': rf_model.feature_importances_
        }).sort_values('importance', ascending=False)
        
        print(f"\n🔝 Top 10 Features Mais Importantes:")
        for idx, row in feature_importance.head(10).iterrows():
            print(f"   {row['feature']}: {row['importance']:.4f}")
        
        # Salvar modelo
        self.models['profitability'] = rf_model
        
        # Plot feature importance
        self.plot_feature_importance(feature_importance, 'Importância das Features - Lucratividade')
        
        # Plot confusion matrix
        self.plot_confusion_matrix(y_test, y_pred, 'Matriz de Confusão - Lucratividade')
        
        return rf_model
    
    def train_rejection_reason_model(self):
        """Treina modelo para prever razão de rejeição"""
        print("\n" + "=" * 70)
        print("🤖 MACHINE LEARNING - Previsão de Razão de Rejeição")
        print("=" * 70)
        
        X, y, feature_names = self.prepare_features('rejectionReason')
        
        if len(X) < 50:
            print("❌ Dados insuficientes para treinar modelo (mínimo 50 amostras)")
            return None
        
        # Filtrar razões com pelo menos 5 ocorrências
        reason_counts = y.value_counts()
        valid_reasons = reason_counts[reason_counts >= 5].index
        mask = y.isin(valid_reasons)
        X = X[mask]
        y = y[mask]
        
        if len(X) < 50:
            print("❌ Dados insuficientes após filtrar razões raras")
            return None
        
        # Encodar razões
        if 'rejectionReason' not in self.label_encoders:
            self.label_encoders['rejectionReason'] = LabelEncoder()
            y_encoded = self.label_encoders['rejectionReason'].fit_transform(y)
        else:
            y_encoded = self.label_encoders['rejectionReason'].transform(y)
        
        # Split
        X_train, X_test, y_train, y_test = train_test_split(
            X, y_encoded, test_size=0.2, random_state=42, stratify=y_encoded
        )
        
        print(f"\n📊 Divisão dos dados:")
        print(f"   Treino: {len(X_train):,} amostras")
        print(f"   Teste: {len(X_test):,} amostras")
        print(f"   Classes: {len(valid_reasons)} razões de rejeição")
        
        # Treinar Random Forest
        print(f"\n🌲 Treinando Random Forest...")
        rf_model = RandomForestClassifier(
            n_estimators=100,
            max_depth=10,
            random_state=42,
            n_jobs=-1
        )
        rf_model.fit(X_train, y_train)
        
        # Avaliar
        y_pred = rf_model.predict(X_test)
        accuracy = accuracy_score(y_test, y_pred)
        
        print(f"\n📈 Métricas do Modelo:")
        print(f"   Acurácia: {accuracy:.4f} ({accuracy*100:.2f}%)")
        
        # Classification report
        print(f"\n📋 Relatório de Classificação:")
        class_names = self.label_encoders['rejectionReason'].classes_
        print(classification_report(y_test, y_pred, target_names=class_names, zero_division=0))
        
        # Salvar modelo
        self.models['rejectionReason'] = rf_model
        
        # Plot confusion matrix
        self.plot_confusion_matrix(y_test, y_pred, 'Matriz de Confusão - Razão de Rejeição', 
                                  class_names=class_names)
        
        return rf_model
    
    def plot_feature_importance(self, feature_importance, title):
        """Plota importância das features"""
        fig, ax = plt.subplots(figsize=(10, 8))
        
        top_features = feature_importance.head(15)
        top_features = top_features.sort_values('importance', ascending=True)
        
        ax.barh(range(len(top_features)), top_features['importance'], color=CORES['neutral'])
        ax.set_yticks(range(len(top_features)))
        ax.set_yticklabels(top_features['feature'])
        ax.set_xlabel('Importância')
        ax.set_title(title)
        ax.grid(axis='x', alpha=0.3)
        
        plt.tight_layout()
        filename = title.lower().replace(' ', '_').replace('-', '_') + '.png'
        plt.savefig(filename, dpi=300, bbox_inches='tight')
        print(f"💾 Gráfico salvo: {filename}")
        plt.close()
    
    def plot_confusion_matrix(self, y_test, y_pred, title, class_names=None):
        """Plota matriz de confusão"""
        cm = confusion_matrix(y_test, y_pred)
        
        fig, ax = plt.subplots(figsize=(10, 8))
        
        if class_names is not None and len(class_names) <= 10:
            sns.heatmap(cm, annot=True, fmt='d', cmap='Blues', ax=ax,
                       xticklabels=class_names, yticklabels=class_names)
        else:
            sns.heatmap(cm, annot=True, fmt='d', cmap='Blues', ax=ax)
        
        ax.set_title(title)
        ax.set_ylabel('Valor Real')
        ax.set_xlabel('Valor Previsto')
        
        plt.tight_layout()
        filename = title.lower().replace(' ', '_').replace('-', '_') + '.png'
        plt.savefig(filename, dpi=300, bbox_inches='tight')
        print(f"💾 Gráfico salvo: {filename}")
        plt.close()
    
    def generate_summary_report(self):
        """Gera relatório resumo em texto"""
        print("\n" + "=" * 70)
        print("📄 GERANDO RELATÓRIO RESUMO")
        print("=" * 70)
        
        report = []
        report.append("=" * 70)
        report.append("RELATÓRIO DE ANÁLISE - UNISWAPX FILLER")
        report.append("=" * 70)
        report.append("")
        
        # Estatísticas gerais
        total = len(self.df)
        profitable = self.df['isProfitable'].sum()
        report.append(f"📊 ESTATÍSTICAS GERAIS:")
        report.append(f"   Total de ordens: {total:,}")
        report.append(f"   Lucrativas: {profitable:,} ({profitable/total*100:.2f}%)")
        report.append(f"   Não lucrativas: {total-profitable:,} ({(total-profitable)/total*100:.2f}%)")
        report.append("")
        
        # Por rede
        report.append("🌐 POR REDE:")
        network_stats = self.df.groupby('network').agg({
            'isProfitable': ['count', 'sum', 'mean'],
            'profitNetReadable': 'sum'
        })
        network_stats.columns = ['Total', 'Lucrativas', 'Taxa', 'Lucro_Total']
        network_stats['Taxa'] = network_stats['Taxa'] * 100
        for network, row in network_stats.iterrows():
            report.append(f"   {network}:")
            report.append(f"      Total: {row['Total']:,}")
            report.append(f"      Taxa lucratividade: {row['Taxa']:.2f}%")
            if pd.notna(row['Lucro_Total']):
                report.append(f"      Lucro total: {row['Lucro_Total']:.6f}")
        report.append("")
        
        # Top tokens
        report.append("🪙 TOP 10 TOKENS MAIS LUCrativos (por lucro total):")
        profitable_df = self.df[self.df['isProfitable'] == True]
        if len(profitable_df) > 0:
            top_tokens = profitable_df.groupby('outputTokenSymbol')['profitNetReadable'].sum().sort_values(ascending=False).head(10)
            for i, (token, profit) in enumerate(top_tokens.items(), 1):
                report.append(f"   {i}. {token}: {profit:.6f}")
        report.append("")
        
        # Razões de rejeição
        report.append("🚫 TOP 5 RAZÕES DE REJEIÇÃO:")
        rejected = self.df[self.df['isProfitable'] == False]
        if len(rejected) > 0:
            rejection_reasons = rejected['rejectionReason'].value_counts().head(5)
            for reason, count in rejection_reasons.items():
                pct = count / len(rejected) * 100
                report.append(f"   {reason}: {count:,} ({pct:.2f}%)")
        
        # Salvar relatório
        report_text = "\n".join(report)
        with open('relatorio_analise.txt', 'w', encoding='utf-8') as f:
            f.write(report_text)
        
        print(report_text)
        print("\n💾 Relatório salvo: relatorio_analise.txt")
    
    def run_full_analysis(self):
        """Executa análise completa"""
        print("\n" + "=" * 70)
        print("🚀 INICIANDO ANÁLISE COMPLETA")
        print("=" * 70)
        
        # Carregar dados
        if not self.load_data():
            return
        
        # Estatísticas básicas
        self.basic_statistics()
        
        # Gráficos
        print("\n📊 Gerando gráficos...")
        self.plot_profitability_distribution()
        self.plot_network_analysis()
        self.plot_token_analysis()
        self.plot_temporal_analysis()
        
        # Machine Learning
        self.train_profitability_model()
        self.train_rejection_reason_model()
        
        # Relatório
        self.generate_summary_report()
        
        print("\n" + "=" * 70)
        print("✅ ANÁLISE COMPLETA FINALIZADA!")
        print("=" * 70)
        print("\n📁 Arquivos gerados:")
        print("   - analise_lucratividade.png")
        print("   - analise_rede.png")
        print("   - analise_token.png")
        print("   - analise_temporal.png")
        print("   - importancia_das_features_lucratividade.png")
        print("   - matriz_de_confusao_lucratividade.png")
        print("   - matriz_de_confusao_razao_de_rejeicao.png")
        print("   - relatorio_analise.txt")
        print("\n🎉 Pronto! Verifique os arquivos gerados.")


def main():
    """Função principal"""
    analyzer = UniswapXAnalyzer(data_dir='data')
    analyzer.run_full_analysis()


if __name__ == '__main__':
    main()
