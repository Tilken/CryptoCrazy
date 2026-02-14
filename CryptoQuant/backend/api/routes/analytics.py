"""
Analytics API Routes
Análise de padrões e métricas
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Dict, Any, Optional
import sys
from pathlib import Path

# Add CryptoQuant to path
_root = Path(__file__).resolve().parents[3]
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

from CryptoQuant.analysis import get_analyzer

router = APIRouter(prefix="/analytics", tags=["analytics"])


class RejectionAnalysisResponse(BaseModel):
    """Response do análise de rejeições"""
    analysis: Dict[str, Any]
    success: bool
    message: str


class ConfigSuggestionRequest(BaseModel):
    """Request para sugestões de configuração"""
    current_config: Dict[str, Any]


class ConfigSuggestionResponse(BaseModel):
    """Response com sugestões de configuração"""
    suggestions: Dict[str, Any]
    success: bool


@router.get("/rejections/analyze", response_model=RejectionAnalysisResponse)
async def analyze_rejections():
    """
    Analisa padrões em estratégias rejeitadas

    Returns:
        Análise completa com padrões, estatísticas e recomendações
    """
    try:
        analyzer = get_analyzer()
        analysis = analyzer.analyze_patterns()

        return RejectionAnalysisResponse(
            analysis=analysis,
            success=True,
            message=f"Análise completa de {analysis.get('total_rejections', 0)} rejeições"
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/rejections/suggest-config", response_model=ConfigSuggestionResponse)
async def suggest_config_adjustments(request: ConfigSuggestionRequest):
    """
    Sugere ajustes na configuração baseados em análise de rejeições

    Args:
        request: Configuração atual

    Returns:
        Sugestões de ajustes
    """
    try:
        analyzer = get_analyzer()
        suggestions = analyzer.suggest_config_adjustments(request.current_config)

        return ConfigSuggestionResponse(
            suggestions=suggestions,
            success=True
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/rejections/export")
async def export_rejection_report():
    """
    Exporta relatório completo de análise de rejeições

    Returns:
        Caminho do arquivo gerado
    """
    try:
        analyzer = get_analyzer()
        report_path = analyzer.export_report()

        return {
            "success": True,
            "report_path": report_path,
            "message": "Relatório exportado com sucesso"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/rejections/reload")
async def reload_rejection_history(days: int = 30):
    """
    Recarrega histórico de rejeições

    Args:
        days: Número de dias para carregar

    Returns:
        Número de registros carregados
    """
    try:
        analyzer = get_analyzer()
        analyzer.load_history(days=days)

        return {
            "success": True,
            "records_loaded": len(analyzer.rejections),
            "message": f"Histórico de {days} dias recarregado"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
