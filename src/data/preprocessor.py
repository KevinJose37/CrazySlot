"""
Preprocessor — Construye el vector de estado completo a partir del historial.

Toma una lista de resultados (strings con símbolo caído) y produce:
  - Gaps actuales de cada símbolo
  - Frecuencias en ventana corta (10) y larga (50)
  - Desviaciones vs probabilidad teórica
  - Features financieras
  - Detección de clustering de bonus

Todo como dict Python y como array numpy para el entorno Gymnasium.
"""

from __future__ import annotations

from collections import Counter
from typing import List, Dict, Optional
import numpy as np

from src.constants import (
    SIMBOLOS, PROB_TEORICA, GAP_ESPERADO, BONUS_SIMBOLOS, STATE_DIM
)


# ─── Cálculo de gaps ──────────────────────────────────────────────────────────

def calcular_gaps(historial: List[str]) -> Dict[str, int]:
    """Número de rondas desde la última aparición de cada símbolo.

    Args:
        historial: Lista de resultados, más antiguo primero.

    Returns:
        Dict {simbolo: gap} — 0 si cayó en la última ronda.
    """
    gaps = {s: 0 for s in SIMBOLOS}
    for simbolo in SIMBOLOS:
        gap = 0
        for resultado in reversed(historial):
            if resultado == simbolo:
                break
            gap += 1
        gaps[simbolo] = gap
    return gaps


# ─── Cálculo de frecuencias ───────────────────────────────────────────────────

def calcular_frecuencias(historial: List[str], ventana: int) -> Dict[str, float]:
    """Frecuencia observada de cada símbolo en las últimas *ventana* rondas."""
    muestra = historial[-ventana:] if len(historial) >= ventana else historial
    n = len(muestra)
    if n == 0:
        return {s: 0.0 for s in SIMBOLOS}
    conteo = Counter(muestra)
    return {s: conteo.get(s, 0) / n for s in SIMBOLOS}


# ─── Desviaciones ─────────────────────────────────────────────────────────────

def calcular_desviaciones(frecuencias: Dict[str, float]) -> Dict[str, float]:
    """Diferencia entre frecuencia observada y probabilidad teórica."""
    return {s: frecuencias[s] - PROB_TEORICA[s] for s in SIMBOLOS}


# ─── Clustering de bonus ──────────────────────────────────────────────────────

def detectar_clustering_bonus(historial: List[str], ventana: int = 20) -> bool:
    """True si cayeron >= 3 bonus en las últimas *ventana* rondas."""
    muestra = historial[-ventana:]
    count = sum(1 for r in muestra if r in BONUS_SIMBOLOS)
    return count >= 3


# ─── Constructor principal del estado ────────────────────────────────────────

def build_state(
    historial: List[str],
    bankroll_actual: float,
    bankroll_inicial: float,
    session_pnl: float,
    rondas_jugadas: int,
    multiplier_visible: float = 0.0,
    ventana_50: int = 50,
    ventana_10: int = 10,
) -> Dict:
    """Construye el dict de estado completo para una ronda.

    Args:
        historial:          Lista de resultados caídos (más antiguo primero).
        bankroll_actual:    Bankroll en este momento.
        bankroll_inicial:   Bankroll al inicio de la sesión.
        session_pnl:        P&L total de la sesión (puede ser negativo).
        rondas_jugadas:     Número de rondas completadas en la sesión.
        multiplier_visible: Multiplicador del bonus activo (0 si no hay).
        ventana_50:         Ventana larga de frecuencias.
        ventana_10:         Ventana corta de frecuencias.

    Returns:
        Dict con todos los campos del estado definido en el prompt maestro.
    """
    gaps       = calcular_gaps(historial)
    freq_50    = calcular_frecuencias(historial, ventana_50)
    freq_10    = calcular_frecuencias(historial, ventana_10)
    devs       = calcular_desviaciones(freq_50)

    bankroll_ratio = bankroll_actual / bankroll_inicial if bankroll_inicial > 0 else 1.0
    pnl_norm       = session_pnl / bankroll_inicial if bankroll_inicial > 0 else 0.0

    state: Dict = {}

    # Gaps
    for s in SIMBOLOS:
        key = f"gap_{s}"
        state[key] = gaps[s]

    # Frecuencias ventana 50
    for s in SIMBOLOS:
        state[f"freq_{s}_50"] = freq_50[s]

    # Frecuencias ventana 10 (para detectar tendencia)
    for s in SIMBOLOS:
        state[f"freq_{s}_10"] = freq_10[s]

    # Desviaciones
    for s in SIMBOLOS:
        state[f"dev_{s}"] = devs[s]

    # Estado financiero
    state["bankroll_ratio"]  = bankroll_ratio
    state["session_pnl"]     = pnl_norm
    state["rondas_jugadas"]  = rondas_jugadas

    # Multiplicador visible
    state["multiplier_visible"] = multiplier_visible

    # Bonus clustering (feature adicional útil)
    state["bonus_cluster"] = 1.0 if detectar_clustering_bonus(historial) else 0.0

    return state


def state_to_numpy(state: Dict) -> np.ndarray:
    """Convierte el dict de estado al array numpy para el entorno/modelo PPO.

    Orden fijo (STATE_DIM = 36 + 1 bonus_cluster = 37 en realidad,
    pero mantenemos STATE_DIM = 36 excluyendo bonus_cluster del array base).
    """
    vec = []
    for s in SIMBOLOS:
        vec.append(float(state[f"gap_{s}"]) / 100.0)          # normalizado
    for s in SIMBOLOS:
        vec.append(float(state[f"freq_{s}_50"]))
    for s in SIMBOLOS:
        vec.append(float(state[f"freq_{s}_10"]))
    for s in SIMBOLOS:
        vec.append(float(state[f"dev_{s}"]))
    vec.append(float(state["bankroll_ratio"]))
    vec.append(float(state["session_pnl"]))
    vec.append(float(state["rondas_jugadas"]) / 1000.0)        # normalizado
    vec.append(float(state["multiplier_visible"]) / 100.0)     # normalizado

    # Ajustar al STATE_DIM exacto
    while len(vec) < STATE_DIM:
        vec.append(0.0)
    return np.array(vec[:STATE_DIM], dtype=np.float32)
