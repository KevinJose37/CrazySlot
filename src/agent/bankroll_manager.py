"""
Bankroll Manager — Gestión de apuestas mediante el Criterio de Kelly.

Decide cuánto apostar a cada símbolo basándose en:
  - Señales del Bias Detector (score de confianza)
  - Criterio de Kelly adaptado
  - Perfil de riesgo (límites de apuesta, símbolos permitidos)
  - Reglas de stop-loss y take-profit

También implementa el sistema de Apuestas Fantasma:
  - Bankroll independiente del usuario
  - Montos discretos válidos (500/1000/2000/5000/10000 COP)
  - La IA decide cuántos símbolos y cuánto apostar basándose en Kelly puro
  - Siempre activo, sin filtro de confianza mínima
"""

from __future__ import annotations

import math
from typing import Dict, Any, List, Optional
import numpy as np

from src.constants import PERFILES, PROB_TEORICA, SIMBOLOS

# ─── Apuestas Fantasma — Montos Discretos Permitidos (COP) ───────────────────
MONTOS_DISCRETOS = [500, 1000, 2000, 5000, 10000]


def snap_to_discrete(monto: float) -> int:
    """Redondea hacia abajo al monto discreto válido más cercano.

    Si el monto es menor al mínimo permitido (500), retorna 0 (no apostar).

    Args:
        monto: Monto en COP calculado por Kelly.

    Returns:
        El monto discreto válido, o 0 si no alcanza el mínimo.
    """
    valido = 0
    for m in MONTOS_DISCRETOS:
        if monto >= m:
            valido = m
    return valido


def kelly_fraction_simbolo(
    prob_teorica: float,
    score_confianza: float,
    multiplicador_esperado: float,
    kelly_multiplier: float
) -> float:
    """Calcula la fracción de Kelly para una apuesta simple.

    f = (bp - q) / b
    Donde:
      b = odds de ganancia neta (ej: paga 2 a 1 → b = 2)
      p = probabilidad real de ganar (ajustada por nuestra confianza)
      q = probabilidad de perder (1 - p)

    Args:
        prob_teorica:           Probabilidad base del juego (0.0 a 1.0).
        score_confianza:        Score del agente [0.0 a 1.0]. A mayor score, más sube 'p'.
        multiplicador_esperado: Pago neto si se gana.
        kelly_multiplier:       Ajuste conservador (ej: 0.25 para "Quarter Kelly").
    """
    if multiplicador_esperado <= 0:
        return 0.0

    # Ajustamos la probabilidad p artificialmente usando la confianza del agente.
    # Si score = 0, p = prob_teorica. Si score = 1, p = prob_teorica * 1.5
    # (Asumimos que una señal fuerte aumenta la chance real hasta un 50% sobre la base).
    boost = 1.0 + (score_confianza * 0.5)
    p = min(prob_teorica * boost, 0.99)
    q = 1.0 - p
    b = multiplicador_esperado

    f = (b * p - q) / b

    if f <= 0:
        return 0.0
    return f * kelly_multiplier


def get_multiplicador_base(simbolo: str) -> float:
    """Multiplicador de pago esperado básico para cada símbolo."""
    if simbolo == "1": return 1.0
    if simbolo == "2": return 2.0
    if simbolo == "5": return 5.0
    if simbolo == "10": return 10.0
    if simbolo == "coin_flip": return 15.0   # media conservadora
    if simbolo == "cash_hunt": return 25.0
    if simbolo == "pachinko": return 15.0
    if simbolo == "crazy_time": return 50.0
    return 1.0


def calcular_apuestas(
    señales: Dict[str, Any],
    bankroll_actual: float,
    bankroll_inicial: float,
    perfil_nombre: str = "conservador"
) -> Dict[str, Any]:
    """Determina las apuestas para la próxima ronda.

    Args:
        señales: Dict devuelto por `bias_detector.analizar_estado()`.
        bankroll_actual: Dinero disponible actual.
        bankroll_inicial: Dinero al inicio de la sesión.
        perfil_nombre: Llave en constants.PERFILES.

    Returns:
        {
            "apuestas_pct": {"1": 0.002, "coin_flip": 0.001, ...},
            "apuestas_fiat": {"1": 400.0, "coin_flip": 200.0, ...},
            "total_pct": 0.003,
            "total_fiat": 600.0,
            "skip_round": False,
            "alerta": "Ninguna",
        }
    """
    perfil = PERFILES.get(perfil_nombre, PERFILES["conservador"])

    max_bet_pct         = perfil["max_bet_pct"]
    max_single_bet_pct  = perfil["max_single_bet_pct"]
    stop_loss           = perfil["stop_loss"]
    take_profit         = perfil["take_profit"]
    min_confianza       = perfil["min_confianza"]
    kelly_multiplier    = perfil["kelly_fraction"]
    simbolos_permitidos = perfil["simbolos_permitidos"]

    bankroll_r = bankroll_actual / bankroll_inicial if bankroll_inicial > 0 else 1.0
    pnl_pct    = bankroll_r - 1.0

    resultado = {
        "apuestas_pct": {},
        "apuestas_fiat": {},
        "total_pct": 0.0,
        "total_fiat": 0.0,
        "skip_round": False,
        "alerta": "Ninguna",
        "apuesta_fantasma": None,
    }
    
    # Determinar la apuesta fantasma (el símbolo con mayor score independientemente de la confianza global)
    top_simbolo = max(señales["señales"].items(), key=lambda x: x[1]["score"])[0]
    resultado["apuesta_fantasma"] = top_simbolo

    # 1. Chequeos de riesgo absoluto (Stop Loss / Take Profit)
    if pnl_pct <= -stop_loss:
        resultado["skip_round"] = True
        resultado["alerta"] = "🛑 STOP LOSS ALCANZADO. Detén la sesión."
        return resultado

    if pnl_pct >= take_profit:
        resultado["skip_round"] = True
        resultado["alerta"] = "✅ TAKE PROFIT ALCANZADO. Asegura ganancias y detén."
        return resultado

    # 2. Chequeo de confianza global
    if señales["max_score"] < min_confianza:
        resultado["skip_round"] = True
        resultado["alerta"] = "⚠️ Confianza baja. Mejor esperar."
        return resultado

    # 3. Calcular fracciones de Kelly por símbolo permitido
    apuestas_raw = {}
    for simbolo in simbolos_permitidos:
        info = señales["señales"][simbolo]
        score = info["score"]

        # Solo apostamos si el símbolo tiene un score decente individual
        # (ej: score > 0.3)
        if score > 0.3:
            f = kelly_fraction_simbolo(
                prob_teorica=PROB_TEORICA[simbolo],
                score_confianza=score,
                multiplicador_esperado=get_multiplicador_base(simbolo),
                kelly_multiplier=kelly_multiplier
            )
            if f > 0:
                apuestas_raw[simbolo] = f

    # 4. Ajustar y capar según los límites del perfil
    total_pct = sum(apuestas_raw.values())

    # Si nos pasamos del límite total, escalamos todas proporcionalmente
    scale = 1.0
    if total_pct > max_bet_pct:
        scale = max_bet_pct / total_pct

    total_real_pct = 0.0
    for sym, pct in apuestas_raw.items():
        # Aplicar escala y límite individual
        final_pct = min(pct * scale, max_single_bet_pct)

        # Truncar apuestas microscópicas (< 0.05% del bankroll)
        if final_pct >= 0.0005:
            resultado["apuestas_pct"][sym] = round(final_pct, 4)
            resultado["apuestas_fiat"][sym] = round(final_pct * bankroll_actual, 2)
            total_real_pct += final_pct

    resultado["total_pct"] = round(total_real_pct, 4)
    resultado["total_fiat"] = round(total_real_pct * bankroll_actual, 2)

    # Si después de filtrar no quedó nada, skipeamos
    if not resultado["apuestas_pct"]:
        resultado["skip_round"] = True
        resultado["alerta"] = "Señales débiles. No hay apuestas rentables."

    return resultado


# ─── Sistema de Apuestas Fantasma ─────────────────────────────────────────────

def calcular_apuestas_fantasma(
    señales: Dict[str, Any],
    bankroll_fantasma: float,
    accion_rl: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    """Calcula las apuestas del mundo fantasma usando el modelo PPO (o heurísticas).

    El fantasma SIEMPRE apuesta — no hay umbral mínimo de confianza.
    
    Si se proporciona `accion_rl` (predicción del modelo PPO de RL):
      - Se ordenan los símbolos según la intensidad de la fracción que el modelo
        decidió apostar.
      - Se mapea esa fracción a los montos discretos.
      - Se garantiza que el símbolo top (el que la IA prefiere) siempre
        reciba al menos $500, incluso si la red neuronal devuelve acciones bajas.
        
    Si NO se proporciona `accion_rl`:
      - Se usa el score heurístico del `bias_detector`.

    Args:
        señales:           Dict devuelto por `bias_detector.analizar_estado()`.
        bankroll_fantasma: Bankroll actual del mundo fantasma.
        accion_rl:         Vector numpy con las fracciones predecidas por PPO.

    Returns:
        Dict con apuestas_fiat, total_fiat, simbolos, sin_fondos.
    """
    resultado = {
        "apuestas_fiat":  {},
        "total_fiat":     0.0,
        "simbolos":       [],
        "sin_fondos":     False,
    }

    if bankroll_fantasma < MONTOS_DISCRETOS[0]:
        resultado["sin_fondos"] = True
        return resultado

    # Determinar las intensidades por símbolo (RL + Heurística/Dealer)
    simbolo_intensidad = {}
    for i, sym in enumerate(SIMBOLOS):
        score_heur = señales["señales"][sym]["score"]
        
        if accion_rl is not None and np.sum(accion_rl) > 0:
            # Mezclar: 70% RL + 30% Heurística/Dealer
            # Esto permite que la IA 'sienta' la firma del dealer
            val_rl = float(accion_rl[i])
            simbolo_intensidad[sym] = (val_rl * 0.7) + (score_heur * 0.3)
        else:
            # Solo heurística (que ya incluye la firma del dealer)
            simbolo_intensidad[sym] = score_heur

    # Ordenar símbolos por intensidad descendente
    simbolos_ordenados = sorted(
        SIMBOLOS,
        key=lambda s: simbolo_intensidad[s],
        reverse=True
    )

    # Tabla de umbrales: Intensidad -> monto discreto ideal
    # (Para RL las acciones suelen estar capadas al max_bet_pct que es muy bajo,
    # así que normalizamos la intensidad con respecto a la acción máxima de esta ronda)
    max_intensidad = max(simbolo_intensidad.values()) if max(simbolo_intensidad.values()) > 0 else 1.0
    
    def intensidad_a_monto(intensidad: float) -> int:
        norm_int = intensidad / max_intensidad
        if norm_int >= 0.8: return 10000
        if norm_int >= 0.5: return 5000
        if norm_int >= 0.3: return 2000
        if norm_int >= 0.1: return 1000
        if norm_int > 0.0:  return 500
        return 0

    bankroll_restante = bankroll_fantasma
    es_top1 = True  # Bandera para forzar apuesta mínima al símbolo #1

    for simbolo in simbolos_ordenados:
        intensidad = simbolo_intensidad[simbolo]
        monto_ideal = intensidad_a_monto(intensidad)

        # El top-1 símbolo siempre recibe algo (al menos $500) si hay fondos
        if es_top1 and monto_ideal == 0:
            monto_ideal = MONTOS_DISCRETOS[0]  # $500 mínimo garantizado
        es_top1 = False

        if monto_ideal == 0:
            continue  # Intensidad 0 en símbolo no-top → saltar

        # Si no alcanza el ideal, bajar al monto más alto posible
        monto_final = snap_to_discrete(min(monto_ideal, bankroll_restante))

        if monto_final == 0:
            break  # Sin fondos para más apuestas

        resultado["apuestas_fiat"][simbolo] = monto_final
        resultado["simbolos"].append(simbolo)
        bankroll_restante -= monto_final

        # Dejar de apostar si ya no hay fondos mínimos
        if bankroll_restante < MONTOS_DISCRETOS[0]:
            break

    resultado["total_fiat"] = sum(resultado["apuestas_fiat"].values())
    return resultado



def resolver_ganancia_fantasma(
    resultado_ronda: str,
    apuestas_fantasma: Dict[str, Any],
    multiplicador: float | None,
) -> float:
    """Calcula la ganancia neta del mundo fantasma para una ronda.

    Args:
        resultado_ronda:   Símbolo que cayó realmente.
        apuestas_fantasma: Dict retornado por calcular_apuestas_fantasma().
        multiplicador:     Multiplicador real del bonus (None si no es bonus).

    Returns:
        Ganancia neta en COP (puede ser negativa = pérdida neta).
    """
    total_apostado = apuestas_fantasma.get("total_fiat", 0.0)
    apuestas = apuestas_fantasma.get("apuestas_fiat", {})

    if resultado_ronda in apuestas:
        monto_en_ese = apuestas[resultado_ronda]

        if multiplicador and multiplicador > 0:
            ganancia_bruta = monto_en_ese * multiplicador
        else:
            mult = get_multiplicador_base(resultado_ronda)
            ganancia_bruta = monto_en_ese * mult
            # Los números devuelven la apuesta base también
            if resultado_ronda in ["1", "2", "5", "10"]:
                ganancia_bruta += monto_en_ese

        # Ganancia neta = lo que recibimos MENOS todo lo que apostamos
        return ganancia_bruta - total_apostado
    else:
        # Perdimos todo lo apostado
        return -total_apostado
