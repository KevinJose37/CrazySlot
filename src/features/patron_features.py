"""
src/features/patron_features.py
=================================
Extrae el vector de features del "patrón de apuesta" a partir del historial
de caídas recientes. Estas features amplían el estado que ve el modelo PPO.

Vector de 10 features (PATRON_FEATURE_DIM = 10):
  [0]  pct_bonos_norm       → % bonos en ventana / 100
  [1]  desv_bonos_norm      → (obs% - teórico%) bonos / 20
  [2]  gap_ct_norm          → rondas sin CT / 50
  [3]  gap_ch_norm          → rondas sin CH / 30
  [4]  gap_cf_norm          → rondas sin CF / 20
  [5]  gap_pa_norm          → rondas sin PA / 30
  [6]  racha_nums_norm      → racha actual sin bono / 20
  [7]  tendencia_bonos_norm → (bonos 2ª mitad - bonos 1ª mitad) / n*0.5
  [8]  pct_1_norm           → % "1" en ventana / 100
  [9]  score_norm           → señal score [-8..+10] normalizado a [0..1]

Rango del vector: aprox [-1, 2] → seguro para concatenar con el estado base.
"""

from __future__ import annotations

from collections import Counter
from typing import List

import numpy as np

# Probabilidades teóricas
TEORICO_BONOS_PCT = 11.1   # % teórico de bonos
TEORICO_1_PCT     = 45.6   # % teórico del "1"

BONOS   = {"coin_flip", "pachinko", "cash_hunt", "crazy_time"}
NUMEROS = {"1", "2", "5", "10"}

# Dimensión del vector de features de patrón
PATRON_FEATURE_DIM = 10

# Umbrales (mismos que patron_apuesta.py)
UMBRAL_BONOS_ALTO   = 18.0
UMBRAL_BONOS_BAJO   = 8.0
UMBRAL_NUM1_ALTO    = 42.0
UMBRAL_CT_AUSENTE   = 20
UMBRAL_CH_AUSENTE   = 15
UMBRAL_DOBLES_BONO  = 3


def calcular_patron_features(
    historial: List[str],
    ventana: int = 50,
) -> np.ndarray:
    """
    Calcula el vector de patrón a partir de las últimas `ventana` rondas.

    Args:
        historial: Lista de resultados (más antiguo primero).
        ventana:   Número de rondas a analizar (default: 50).

    Returns:
        Array numpy de shape (PATRON_FEATURE_DIM,), dtype=float32.
    """
    data = historial[-ventana:] if len(historial) >= ventana else historial
    n = len(data)

    if n == 0:
        return np.zeros(PATRON_FEATURE_DIM, dtype=np.float32)

    c = Counter(data)

    # ── Métricas brutas ─────────────────────────────────────────────────
    n_bonos   = sum(c.get(b, 0) for b in BONOS)
    pct_bonos = n_bonos / n * 100
    desv_bonos = pct_bonos - TEORICO_BONOS_PCT
    pct_1 = c.get("1", 0) / n * 100

    # Gaps (rondas desde la última aparición de cada bonus)
    def gap(sym: str) -> int:
        for i in range(len(data) - 1, -1, -1):
            if data[i] == sym:
                return len(data) - 1 - i
        return n  # nunca apareció

    gap_ct = gap("crazy_time")
    gap_ch = gap("cash_hunt")
    gap_cf = gap("coin_flip")
    gap_pa = gap("pachinko")

    # Racha de números consecutivos al final (sin bono)
    racha_nums = 0
    for r in reversed(data):
        if r in NUMEROS:
            racha_nums += 1
        else:
            break

    # Tendencia: bonos en 2ª mitad vs 1ª mitad
    mitad = max(1, n // 2)
    bonos_1 = sum(1 for r in data[:mitad] if r in BONOS)
    bonos_2 = sum(1 for r in data[mitad:] if r in BONOS)
    tendencia = bonos_2 - bonos_1  # positivo = acelerando bonos

    # ── Score de señal (mismo sistema que patron_apuesta.py) ────────────
    puntos = 0.0

    if pct_bonos < UMBRAL_BONOS_BAJO:
        puntos += 3
    elif pct_bonos > UMBRAL_BONOS_ALTO:
        puntos -= 3

    if gap_ct >= UMBRAL_CT_AUSENTE:
        puntos += 2
    elif gap_ct < 5:
        puntos -= 2

    if gap_ch >= UMBRAL_CH_AUSENTE:
        puntos += 1
    elif gap_ch < 3:
        puntos -= 1

    if pct_1 > UMBRAL_NUM1_ALTO:
        puntos += 2
    elif pct_1 < 25:
        puntos -= 1

    if racha_nums >= 8:
        puntos += 2
    elif racha_nums >= 5:
        puntos += 1

    # Bonos consecutivos al final
    racha_bonos_final = 0
    for r in reversed(data):
        if r in BONOS:
            racha_bonos_final += 1
        else:
            break
    if racha_bonos_final >= 2:
        puntos -= 2

    if tendencia < -2:
        puntos += 1
    elif tendencia > 2:
        puntos -= 1

    # Max bonos consecutivos
    max_bono_consec = cur = 0
    for r in data:
        if r in BONOS:
            cur += 1
            max_bono_consec = max(max_bono_consec, cur)
        else:
            cur = 0
    if max_bono_consec >= UMBRAL_DOBLES_BONO:
        puntos -= 2

    # ── Normalizar a [~-1, ~2] ──────────────────────────────────────────
    # El rango de puntos teórico es [-10, +11].
    # Mapeamos a [0, 1] para consistencia con el resto del estado.
    score_norm = (puntos + 10) / 21.0  # 0=mínimo, 1=máximo

    vec = np.array([
        pct_bonos / 100.0,                      # [0] pct_bonos
        desv_bonos / 20.0,                      # [1] desviación bonos
        min(gap_ct, 50) / 50.0,                 # [2] gap CT
        min(gap_ch, 30) / 30.0,                 # [3] gap CH
        min(gap_cf, 20) / 20.0,                 # [4] gap CF
        min(gap_pa, 30) / 30.0,                 # [5] gap PA
        min(racha_nums, 20) / 20.0,             # [6] racha números
        tendencia / max(mitad, 1),              # [7] tendencia bonos
        pct_1 / 100.0,                          # [8] pct "1"
        score_norm,                             # [9] score señal
    ], dtype=np.float32)

    return vec


def patron_features_dict(
    historial: List[str],
    ventana: int = 50,
) -> dict:
    """Versión en dict para logging/debug."""
    vec = calcular_patron_features(historial, ventana)
    keys = [
        "pct_bonos", "desv_bonos", "gap_ct", "gap_ch",
        "gap_cf", "gap_pa", "racha_nums", "tendencia_bonos",
        "pct_1", "score",
    ]
    return {k: float(v) for k, v in zip(keys, vec)}
