"""
================================================================================
ML Inference - Interface de Inferência em Tempo Real
================================================================================
Carrega modelo treinado e faz predições de probabilidade de graduação
para tokens analisados pelo RealTime_Sentinel.py.
================================================================================
"""

import joblib
import pandas as pd
import numpy as np
from typing import Dict, Optional, Tuple, List
import logging
import os
import re

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Configurações
MODEL_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "sniper_model.joblib")
BUY_THRESHOLD = 0.75  # Threshold mínimo para compra (75%)
WARN_THRESHOLD = 0.50  # Threshold de aviso (50%)
GRADUATION_ZONE_MIN = 40000  # $40k USD
GRADUATION_ZONE_MAX = 60000  # $60k USD


class MLPredictor:
    """Classe para fazer inferência com modelo treinado"""
    
    def __init__(self, model_path: str = MODEL_FILE):
        """
        Inicializa o predictor carregando o modelo.
        
        Args:
            model_path: Caminho para o arquivo .joblib do modelo
        """
        self.model = None
        self.feature_names = []
        self.model_loaded = False
        
        if os.path.exists(model_path):
            self.load_model(model_path)
        else:
            logger.warning(f"Modelo não encontrado em {model_path}. Use ML_Trainer.py para treinar.")
    
    def load_model(self, model_path: str):
        """Carrega modelo do arquivo"""
        try:
            model_data = joblib.load(model_path)
            self.model = model_data['model']
            self.feature_names = model_data['feature_names']
            self.model_loaded = True
            logger.info(f"✅ Modelo carregado de {model_path}")
            logger.info(f"Features esperadas: {len(self.feature_names)}")
        except Exception as e:
            logger.error(f"Erro ao carregar modelo: {e}")
            self.model_loaded = False
    
    def _extract_motivo_features(self, motivos: str) -> Dict[str, int]:
        """
        Extrai features de motivos (mesma lógica do treinamento).
        """
        motivo_keywords = [
            'Saldo Critico', 'Saldo Baixo', 'Saldo OK', 'Saldo Baleia',
            'Carteira Virgem', 'Historico Humano', 'Bot Farm',
            'Velocity Alta', 'Velocity Media', 'Velocity OK',
            'Presenca de Baleia',
            'Na Zona de Graduacao', 'Acima da Zona', 'Abaixo da Zona',
            'Volume Alto', 'Volume OK'
        ]
        
        features = {}
        motivos_str = str(motivos).lower()
        
        for motivo in motivo_keywords:
            col_name = f"has_{motivo.lower().replace(' ', '_').replace('(', '').replace(')', '')}"
            features[col_name] = 1 if motivo.lower() in motivos_str else 0
        
        # Conta motivos
        features['motivos_count'] = sum(features.values())
        
        return features
    
    def _prepare_features(self, data: Dict) -> pd.DataFrame:
        """
        Prepara features do mesmo formato usado no treinamento.
        
        Args:
            data: Dicionário com dados do token (formato do RealTime_Sentinel)
        
        Returns:
            DataFrame com features prontas para predição
        """
        # Cria DataFrame com uma linha
        df = pd.DataFrame([data])
        
        # Garante que todas as colunas numéricas existam
        numeric_cols = [
            'balance', 'tx_count', 'score', 'market_cap', 'volume_5m_sol',
            'buy_pressure_1m', 'dev_sold_pct', 'dev_tokens_created_24h',
            'dev_tokens_dead_24h'
        ]
        
        for col in numeric_cols:
            if col not in df.columns:
                df[col] = 0
            df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)
        
        # Booleanos
        bool_cols = ['whale_presence', 'is_serial_rugger']
        for col in bool_cols:
            if col not in df.columns:
                df[col] = False
            else:
                # Converte para numérico primeiro, depois para bool
                df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)
                df[col] = df[col].astype(int).astype(bool)
        
        # Feature Engineering (mesma lógica do treinamento)
        
        # Ratio de tokens mortos
        df['dev_death_ratio'] = np.where(
            df['dev_tokens_created_24h'].fillna(0) > 0,
            df['dev_tokens_dead_24h'].fillna(0) / df['dev_tokens_created_24h'].fillna(1),
            0
        )
        
        # Log scales
        df['market_cap_log'] = np.log1p(df['market_cap'].fillna(0))
        df['volume_5m_log'] = np.log1p(df['volume_5m_sol'].fillna(0))
        
        # Normalizações
        df['score_normalized'] = df['score'].fillna(0) / 100.0
        
        # Categorizações
        try:
            balance_cat = pd.cut(
                df['balance'].fillna(0),
                bins=[-np.inf, 0.1, 1.0, 2.0, 5.0, np.inf],
                labels=[0, 1, 2, 3, 4]
            )
            df['balance_category'] = pd.to_numeric(balance_cat, errors='coerce').fillna(0)
        except Exception as e:
            logger.debug(f"Erro ao categorizar balance: {e}")
            df['balance_category'] = 0
        
        try:
            tx_cat = pd.cut(
                df['tx_count'].fillna(0),
                bins=[-np.inf, 0, 50, 2000, np.inf],
                labels=[0, 1, 2, 3]
            )
            df['tx_count_category'] = pd.to_numeric(tx_cat, errors='coerce').fillna(0)
        except Exception as e:
            logger.debug(f"Erro ao categorizar tx_count: {e}")
            df['tx_count_category'] = 0
        
        # Rejeitado?
        if 'rejected_at_stage' in df.columns:
            df['was_rejected'] = df['rejected_at_stage'].notna().astype(int)
        else:
            df['was_rejected'] = 0
        
        # Features de motivos
        motivos = data.get('motivos', '')
        motivo_features = self._extract_motivo_features(motivos)
        for key, value in motivo_features.items():
            df[key] = value
        
        # Preenche NaN e garante tipos numéricos
        df = df.fillna(0)
        
        # Converte todas as colunas numéricas para float
        for col in df.select_dtypes(include=[np.number]).columns:
            df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)
        
        return df
    
    def predict(self, data: Dict, metadata: Optional[Dict] = None) -> Optional[Dict]:
        """
        Faz predição de probabilidade de graduação com análise detalhada.
        
        Args:
            data: Dicionário com dados do token. Deve conter:
                - balance, tx_count, score, market_cap, volume_5m_sol
                - buy_pressure_1m, whale_presence, dev_sold_pct
                - dev_tokens_created_24h, dev_tokens_dead_24h
                - is_serial_rugger, motivos, rejected_at_stage (opcional)
            metadata: Dicionário opcional com:
                - mint: Endereço do token
                - dev_wallet: Carteira do desenvolvedor
                - ticker: Ticker do token (opcional)
        
        Returns:
            Dict com:
                - probability: Probabilidade de graduação (0.0 a 1.0)
                - recommendation: 'COMPRAR', 'AGUARDAR', ou 'REJEITAR'
                - gap: Diferença entre probabilidade e threshold
                - analysis: Análise detalhada das features
                - reason: Motivo da recomendação
        """
        if not self.model_loaded:
            logger.error("Modelo não carregado! Não é possível fazer predição.")
            return None
        
        try:
            # Prepara features
            df_features = self._prepare_features(data)
            
            # Garante que todas as features esperadas existam
            missing_features = [f for f in self.feature_names if f not in df_features.columns]
            
            if missing_features:
                logger.debug(f"Features faltando, preenchendo com 0: {missing_features[:5]}...")
                for feat in missing_features:
                    df_features[feat] = 0
            
            # Seleciona features na ordem esperada pelo modelo
            try:
                X = df_features[self.feature_names].copy()
            except KeyError as e:
                logger.error(f"Erro ao selecionar features: {e}")
                return None
            
            # Garante que não há NaN e converte para float
            X = X.fillna(0).astype(float)
            
            # Predição
            try:
                proba = self.model.predict_proba(X)[0, 1]  # Probabilidade da classe positiva
            except Exception as e:
                logger.error(f"Erro na predição do modelo: {e}")
                return None
            
            # Determina recomendação
            if proba >= BUY_THRESHOLD:
                recommendation = 'COMPRAR'
            elif proba >= WARN_THRESHOLD:
                recommendation = 'AGUARDAR'
            else:
                recommendation = 'REJEITAR'
            
            gap = proba - BUY_THRESHOLD
            
            # Análise das features principais
            analysis = self._analyze_features(data)
            
            # Motivo da recomendação
            reason = self._get_recommendation_reason(proba, data, analysis)
            
            return {
                'probability': float(proba),
                'recommendation': recommendation,
                'gap': float(gap),
                'threshold': BUY_THRESHOLD,
                'analysis': analysis,
                'reason': reason,
                'metadata': metadata or {}
            }
        
        except Exception as e:
            logger.error(f"Erro ao fazer predição: {e}")
            return None
    
    def _analyze_features(self, data: Dict) -> Dict:
        """Analisa features principais para explicar a decisão"""
        mcap = data.get('market_cap', 0) or 0
        volume = data.get('volume_5m_sol', 0) or 0
        buy_pressure = data.get('buy_pressure_1m', 0) or 0
        whale = data.get('whale_presence', False)
        score = data.get('score', 0) or 0
        balance = data.get('balance', 0) or 0
        tx_count = data.get('tx_count', 0) or 0
        dev_tokens = data.get('dev_tokens_created_24h', 0) or 0
        dev_dead = data.get('dev_tokens_dead_24h', 0) or 0
        is_serial = data.get('is_serial_rugger', False)
        
        # Verifica zona de graduação
        in_zone = GRADUATION_ZONE_MIN <= mcap <= GRADUATION_ZONE_MAX if mcap > 0 else False
        
        return {
            'market_cap': mcap,
            'in_graduation_zone': in_zone,
            'volume_5m_sol': volume,
            'buy_pressure_1m': buy_pressure,
            'whale_presence': whale,
            'score': score,
            'balance': balance,
            'tx_count': tx_count,
            'dev_tokens_created_24h': dev_tokens,
            'dev_tokens_dead_24h': dev_dead,
            'is_serial_rugger': is_serial,
            'dev_death_ratio': dev_dead / dev_tokens if dev_tokens > 0 else 0
        }
    
    def _get_recommendation_reason(self, proba: float, data: Dict, analysis: Dict) -> str:
        """Gera explicação para a recomendação"""
        reasons = []
        
        if proba < WARN_THRESHOLD:
            # Probabilidade muito baixa
            reasons.append("Probabilidade muito baixa")
        
        # Analisa features problemáticas
        if analysis['volume_5m_sol'] < 1.0:
            reasons.append("Volume < 1 SOL (baixo momentum)")
        
        if not analysis['in_graduation_zone'] and analysis['market_cap'] > 0:
            if analysis['market_cap'] < GRADUATION_ZONE_MIN:
                reasons.append(f"Market Cap abaixo da zona (${analysis['market_cap']/1000:.0f}k < ${GRADUATION_ZONE_MIN/1000:.0f}k)")
            else:
                reasons.append(f"Market Cap acima da zona (${analysis['market_cap']/1000:.0f}k > ${GRADUATION_ZONE_MAX/1000:.0f}k)")
        
        if analysis['buy_pressure_1m'] < 5:
            reasons.append("Baixa atividade de compra (< 5 compras/min)")
        
        if analysis['is_serial_rugger']:
            reasons.append("Dev é Serial Rugger (alto risco)")
        
        if analysis['dev_death_ratio'] > 0.5 and analysis['dev_tokens_created_24h'] > 0:
            reasons.append(f"Dev tem histórico ruim ({analysis['dev_death_ratio']*100:.0f}% tokens mortos)")
        
        if analysis['balance'] < 0.1:
            reasons.append("Saldo do Dev crítico (< 0.1 SOL)")
        
        if not reasons:
            if proba >= BUY_THRESHOLD:
                reasons.append("Todos os indicadores são favoráveis")
            else:
                reasons.append("Indicadores mistos - aguardar mais dados")
        
        return " | ".join(reasons) if reasons else "Análise inconclusiva"
    
    def _extract_ticker_from_mint(self, mint: str) -> Optional[str]:
        """Tenta extrair ticker do mint address (geralmente nos últimos caracteres)"""
        # Pump.fun tokens geralmente têm padrão, mas não há garantia
        # Retorna None por padrão, pode ser melhorado com API
        return None
    
    def _get_dev_stats(self, dev_wallet: str, data: Dict) -> Tuple[int, int]:
        """Calcula wins e losses do dev"""
        created = data.get('dev_tokens_created_24h', 0) or 0
        dead = data.get('dev_tokens_dead_24h', 0) or 0
        wins = created - dead
        return wins, dead
    
    def generate_report(self, result: Dict, verbose: bool = True) -> str:
        """
        Gera relatório visual detalhado da inferência.
        
        Args:
            result: Resultado do predict() (dict)
            verbose: Se True, imprime no console
        
        Returns:
            String com o relatório formatado
        """
        if result is None:
            return "❌ Erro: Não foi possível gerar relatório"
        
        proba = result['probability']
        recommendation = result['recommendation']
        gap = result['gap']
        threshold = result['threshold']
        analysis = result['analysis']
        reason = result['reason']
        metadata = result.get('metadata', {})
        
        # Extrai informações
        mint = metadata.get('mint', 'N/A')
        dev_wallet = metadata.get('dev_wallet', 'N/A')
        ticker = metadata.get('ticker')
        
        # Stats do dev
        wins, losses = self._get_dev_stats(dev_wallet, analysis)
        
        # Emojis para recomendação
        emoji_map = {
            'COMPRAR': '🟢',
            'AGUARDAR': '⏳',
            'REJEITAR': '🔴'
        }
        rec_emoji = emoji_map.get(recommendation, '❓')
        
        # Formata valores
        mcap_str = f"${analysis['market_cap']/1000:.0f}k" if analysis['market_cap'] > 0 else "N/A"
        zone_status = "✅" if analysis['in_graduation_zone'] else "❌"
        whale_status = "SIM" if analysis['whale_presence'] else "NÃO"
        
        # Monta relatório
        report = []
        report.append("=" * 50)
        report.append("🤖 SNIPER AI INFERENCE REPORT")
        report.append("=" * 50)
        report.append(f"🪙 TOKEN: {mint[:20]}..." + (f" (${ticker})" if ticker else ""))
        report.append(f"👤 DEV:   {dev_wallet[:20]}... (Wins: {wins} | L: {losses})")
        report.append("-" * 50)
        report.append("📊 DADOS DE ENTRADA:")
        report.append(f"   • Market Cap:      {mcap_str} {zone_status} (Zona Ideal: ${GRADUATION_ZONE_MIN/1000:.0f}k-${GRADUATION_ZONE_MAX/1000:.0f}k)")
        report.append(f"   • Volume 5m:       {analysis['volume_5m_sol']:.2f} SOL")
        report.append(f"   • Buy Pressure:    {analysis['buy_pressure_1m']:.0f} compras/min")
        report.append(f"   • Whale Presence:  {whale_status}")
        report.append(f"   • Score (Sistema): {analysis['score']:.0f}/100")
        report.append(f"   • Dev Balance:     {analysis['balance']:.2f} SOL")
        report.append("")
        report.append("🧠 ANÁLISE DO MODELO:")
        report.append(f"   • Probabilidade de Graduação: {proba:.2%}")
        report.append(f"   • Threshold Mínimo de Compra: {threshold:.2%}")
        report.append(f"   • Gap: {gap:+.2%}")
        report.append("")
        report.append(f"🚦 VEREDITO: {rec_emoji} {recommendation}")
        report.append(f"   Motivo: {reason}")
        report.append("=" * 50)
        
        report_str = "\n".join(report)
        
        if verbose:
            print("\n" + report_str + "\n")
        
        return report_str
    
    def predict_with_report(self, data: Dict, metadata: Optional[Dict] = None, verbose: bool = True) -> Optional[Dict]:
        """
        Faz predição e gera relatório visual.
        
        Args:
            data: Dados do token
            metadata: Metadados (mint, dev_wallet, ticker)
            verbose: Se True, imprime relatório no console
        
        Returns:
            Resultado completo da predição
        """
        result = self.predict(data, metadata)
        if result:
            self.generate_report(result, verbose)
        return result
    
    def predict_batch(self, data_list: List[Dict], metadata_list: Optional[List[Dict]] = None) -> List[Optional[Dict]]:
        """
        Faz predições para múltiplos tokens.
        
        Args:
            data_list: Lista de dicionários com dados dos tokens
            metadata_list: Lista opcional de metadados
        
        Returns:
            Lista de resultados completos
        """
        results = []
        for i, data in enumerate(data_list):
            metadata = metadata_list[i] if metadata_list and i < len(metadata_list) else None
            result = self.predict(data, metadata)
            results.append(result)
        return results


# ==========================================
# Exemplo de uso
# ==========================================
if __name__ == "__main__":
    # Inicializa predictor
    predictor = MLPredictor()
    
    if predictor.model_loaded:
        # Exemplo de dados (formato do RealTime_Sentinel)
        example_data = {
            'balance': 5.0,
            'tx_count': 100,
            'score': 75,
            'market_cap': 45200.0,
            'volume_5m_sol': 2.5,
            'buy_pressure_1m': 12,
            'whale_presence': False,
            'dev_sold_pct': 0.0,
            'dev_tokens_created_24h': 2,
            'dev_tokens_dead_24h': 0,
            'is_serial_rugger': False,
            'motivos': "['Saldo Baleia', 'Na Zona de Graduacao ($45k)', 'Volume OK (2.5 SOL)']",
            'rejected_at_stage': None
        }
        
        # Metadados
        metadata = {
            'mint': '8YDfbdjoydEEwWdMBh1X86cAUmoKXB2uzmMys2G4pump',
            'dev_wallet': 'CNkKUweMsFPSheuQUeHa56D746Ga2WpoKaPEnxgnL2bv',
            'ticker': None  # Pode ser obtido via API se necessário
        }
        
        # Faz predição com relatório
        result = predictor.predict_with_report(example_data, metadata, verbose=True)
        
        if result:
            # Acesso programático aos dados
            print(f"\n[Programático] Probabilidade: {result['probability']:.2%}")
            print(f"[Programático] Recomendação: {result['recommendation']}")
        else:
            logger.error("Falha na predição")
    else:
        logger.error("Modelo não disponível. Execute ML_Trainer.py primeiro.")
