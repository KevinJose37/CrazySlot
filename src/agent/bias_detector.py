"""
Bias Detector — Detección de sesgos y patrones estadísticos.

Implementa las 4 heurísticas del prompt maestro:
  1. Gap Anómalo
  2. Desviación de Frecuencia
  3. Clustering de Bonus
  4. Score de Confianza Compuesto

Retorna señales estructuradas por símbolo y el score global de confianza.
"""

from __future__ import annotations

from typing import Dict, Any
from src.constants import (
    SIMBOLOS, PROB_TEORICA, GAP_ESPERADO,
    BONUS_SIMBOLOS, NOMBRE_DISPLAY
)


# ─── Umbrales (pueden sobreescribirse desde config) ───────────────────────────
UMBRAL_GAP_X      = 2.5   # multiplicador sobre el gap esperado → señal
UMBRAL_GAP_XX     = 3.5   # gap muy anómalo → señal fuerte
UMBRAL_DEV_MOD    = 0.05  # desviación moderada
UMBRAL_DEV_FUERTE = 0.10  # desviación fuerte


# ─── Señal por símbolo ────────────────────────────────────────────────────────

def analizar_simbolo(simbolo: str, estado: Dict) -> Dict[str, Any]:
    """Analiza un símbolo específico y retorna su señal completa.

    Returns:
        {
            "simbolo":       str,
            "gap_actual":    int,
            "gap_esperado":  float,
            "señal_gap":     "normal" | "anomalo" | "muy_anomalo",
            "dev_50":        float,   # desviación en ventana 50
            "señal_dev":     "normal" | "moderada" | "fuerte",
            "tendencia":     "subiendo" | "bajando" | "neutral",
            "score":         float,   # 0.0 – 1.0
        }
    """
    key = simbolo
    gap_actual  = estado.get(f"gap_{key}", 0)
    gap_esp     = GAP_ESPERADO[simbolo]
    freq_50     = estado.get(f"freq_{simbolo}_50", PROB_TEORICA[simbolo])
    freq_10     = estado.get(f"freq_{simbolo}_10", PROB_TEORICA[simbolo])
    dev_50      = estado.get(f"dev_{simbolo}", 0.0)
    bankroll_r  = estado.get("bankroll_ratio", 1.0)

    score = 0.0

    # ── Factor 1: Gap anómalo ────────────────────────────────────────────────
    if gap_actual > gap_esp * UMBRAL_GAP_X:
        score += 0.25
        señal_gap = "anomalo"
    else:
        señal_gap = "normal"

    if gap_actual > gap_esp * UMBRAL_GAP_XX:
        score += 0.15
        señal_gap = "muy_anomalo"

    # ── Factor 2: Desviación de frecuencia ───────────────────────────────────
    dev_abs = abs(dev_50)
    if dev_abs > UMBRAL_DEV_MOD:
        score += 0.20
        señal_dev = "moderada"
    else:
        señal_dev = "normal"

    if dev_abs > UMBRAL_DEV_FUERTE:
        score += 0.15
        señal_dev = "fuerte"

    # ── Factor 3: Tendencia (ventana corta > ventana larga) ──────────────────
    if freq_10 > freq_50 * 1.1:
        score += 0.10
        tendencia = "subiendo"
    elif freq_10 < freq_50 * 0.9:
        tendencia = "bajando"
    else:
        tendencia = "neutral"

    # ── Factor 4: Situación financiera ───────────────────────────────────────
    if bankroll_r > 1.0:
        score += 0.05

    return {
        "simbolo":      simbolo,
        "display":      NOMBRE_DISPLAY[simbolo],
        "gap_actual":   gap_actual,
        "gap_esperado": round(gap_esp, 1),
        "señal_gap":    señal_gap,
        "dev_50":       round(dev_50, 4),
        "dev_50_pct":   round(dev_50 * 100, 2),
        "señal_dev":    señal_dev,
        "tendencia":    tendencia,
        "score":        round(min(score, 1.0), 3),
    }


# ─── Clustering de bonus ──────────────────────────────────────────────────────

def detectar_cluster_bonus(historial: list[str], ventana: int = 20) -> bool:
    """True si cayeron >= 3 bonus en las últimas *ventana* rondas."""
    muestra = historial[-ventana:] if historial else []
    return sum(1 for r in muestra if r in BONUS_SIMBOLOS) >= 3


# ─── Análisis completo ────────────────────────────────────────────────────────

def analizar_estado(estado: Dict, historial: list[str] | None = None, phantom_stats: Dict[str, int] | None = None) -> Dict[str, Any]:
    """Analiza todos los símbolos y retorna el mapa de señales completo.

    Args:
        estado:        Dict de estado del preprocessor.
        historial:     Lista de resultados para detectar clustering (opcional).
        phantom_stats: Estadísticas de las apuestas fantasma (opcional).

    Returns:
        {
            "señales":         {simbolo: señal_dict},
            "top_apuestas":    [simbolo, ...],   # ordenados por score desc
            "cluster_bonus":   bool,
            "señal_global":    "baja" | "moderada" | "fuerte",
        }
    """
    señales = {s: analizar_simbolo(s, estado) for s in SIMBOLOS}

    cluster = detectar_cluster_bonus(historial or [])

    # Ordenar por score descendente
    top = sorted(SIMBOLOS, key=lambda s: señales[s]["score"], reverse=True)

    # Señal global basada en el score máximo
    max_score = señales[top[0]]["score"] if top else 0.0
    
    if phantom_stats:
        aciertos = phantom_stats.get("aciertos", 0)
        fallos = phantom_stats.get("fallos", 0)
        racha = phantom_stats.get("racha_aciertos", 0)
        total = aciertos + fallos
        
        # Bonus por racha de aciertos en mente
        if racha >= 2:
            max_score += 0.15
            
        # Bonus estático por buen winrate simulado
        if total >= 5 and (aciertos / total) >= 0.30:
            max_score += 0.10
            
    max_score = min(max_score, 1.0)

    if max_score >= 0.60:
        señal_global = "fuerte"
    elif max_score >= 0.35:
        señal_global = "moderada"
    else:
        señal_global = "baja"

    # --- Generar Razonamiento (para Dashboard y CLI) ---
    razonamiento = []
    for sym in top[:2]:
        info = señales[sym]
        if info["score"] >= 0.2:
            name = NOMBRE_DISPLAY[sym]
            r_gap = f"{name} lleva {info['gap_actual']} rondas sin caer (esperado: ~{info['gap_esperado']}). "
            r_dev = ""
            if abs(info["dev_50"]) > 0.03:
                sign = "+" if info["dev_50"] > 0 else ""
                r_dev = f"Dev. frecuencia: {sign}{info['dev_50_pct']}% sobre lo teórico."
            razonamiento.append(f"• {r_gap}{r_dev}")

    if cluster:
        razonamiento.append("• 🔥 Modo Caliente de Bonus: >=3 bonus recientes.")

    if not razonamiento:
        razonamiento.append("• Sin anomalías fuertes detectadas en esta ronda.")

    return {
        "señales":      señales,
        "top_apuestas": top,
        "cluster_bonus": cluster,
        "señal_global": señal_global,
        "max_score":    max_score,
        "confianza":    int(max_score * 100),
        "razonamiento": razonamiento,
    }
