"""
Collector — Gestión del buffer de experiencias del agente.

Archivo: data/experience_buffer.jsonl
Cada línea registra una ronda completa: estado, acción, resultado, reward.

Este buffer se usa para:
  - Fine-tuning del modelo PPO con datos reales
  - Análisis de performance del agente
  - Cálculo del Sharpe Ratio entre versiones
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, List, Optional

DEFAULT_BUFFER  = Path("data/experience_buffer.jsonl")
DEFAULT_SESSIONS = Path("data/sessions")


# ─── I/O ──────────────────────────────────────────────────────────────────────

def _ensure(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.touch()


def guardar_experiencia(
    estado: Dict,
    accion: Dict,
    resultado: str,
    reward: float,
    bankroll_antes: float,
    bankroll_despues: float,
    sesion_id: str = "",
    path: Path = DEFAULT_BUFFER,
) -> None:
    """Añade una experiencia al buffer.

    Args:
        estado:           Dict de estado antes de la ronda.
        accion:           Dict de acción tomada (apuestas, razonamiento, etc.).
        resultado:        Símbolo que cayó realmente.
        reward:           Recompensa calculada.
        bankroll_antes:   Bankroll antes de la ronda.
        bankroll_despues: Bankroll después de la ronda.
        sesion_id:        ID de la sesión.
    """
    _ensure(path)
    exp: Dict[str, Any] = {
        "timestamp":        datetime.now(tz=timezone.utc).isoformat(),
        "sesion_id":        sesion_id,
        "estado_previo":    estado,
        "accion_tomada":    accion,
        "resultado":        resultado,
        "reward":           reward,
        "bankroll_antes":   bankroll_antes,
        "bankroll_despues": bankroll_despues,
    }
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(exp, ensure_ascii=False) + "\n")


def cargar_buffer(path: Path = DEFAULT_BUFFER, n: Optional[int] = None) -> List[Dict]:
    """Carga el buffer completo o las últimas *n* experiencias."""
    _ensure(path)
    registros = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    registros.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    if n is not None:
        registros = registros[-n:]
    return registros


def total_experiencias(path: Path = DEFAULT_BUFFER) -> int:
    return len(cargar_buffer(path))


# ─── Función de recompensa ────────────────────────────────────────────────────

def calcular_reward(
    resultado: str,
    apuestas: Dict[str, float],
    bankroll_antes: float,
    bankroll_despues: float,
    estado: Dict,
    skip_round: bool = False,
) -> float:
    """Calcula la recompensa de una ronda según la función del prompt maestro.

    Args:
        resultado:        Símbolo que cayó.
        apuestas:         Fracciones apostadas por símbolo.
        bankroll_antes:   Bankroll antes.
        bankroll_despues: Bankroll después.
        estado:           Dict de estado actual.
        skip_round:       Si el agente recomendó no apostar.

    Returns:
        Recompensa escalar.
    """
    ganancia_neta = bankroll_despues - bankroll_antes

    # Recompensa base normalizada
    r = ganancia_neta / bankroll_antes if bankroll_antes > 0 else 0.0

    # Penalización por drawdown severo (>20% en la ronda)
    if bankroll_despues < bankroll_antes * 0.80:
        r -= 0.5

    # Premio por skip correcto (no apostó y no perdió nada)
    if skip_round and ganancia_neta == 0:
        r += 0.01

    # Premio por explotar sesgo real detectado
    dev_key = f"dev_{resultado}"
    dev = estado.get(dev_key, 0.0)
    bet_simbolo = apuestas.get(resultado, 0.0)
    if bet_simbolo > 0 and dev > 0.05:
        r += 0.05  # bonus por detectar y apostar al sesgo correcto

    return float(r)


# ─── Logs de sesión ───────────────────────────────────────────────────────────

def iniciar_sesion(sesion_id: str, bankroll_inicial: float, perfil: str, modelo_usado: str = None) -> Path:
    """Crea el archivo de log para una sesión."""
    DEFAULT_SESSIONS.mkdir(parents=True, exist_ok=True)
    log_path = DEFAULT_SESSIONS / f"{sesion_id}.jsonl"
    header = {
        "tipo":             "inicio_sesion",
        "ts":               datetime.now(tz=timezone.utc).isoformat(),
        "sesion_id":        sesion_id,
        "bankroll_inicial": bankroll_inicial,
        "perfil":           perfil,
        "modelo_usado":     modelo_usado,
    }
    with open(log_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(header, ensure_ascii=False) + "\n")
    return log_path


def registrar_ronda_sesion(
    log_path: Path,
    ronda: int,
    resultado: str,
    multiplicador: float | None,
    pnl_real_ronda: float,
    pnl_real_acumulado: float,
    pnl_fantasma_ronda: float,
    pnl_fantasma_acumulado: float,
) -> None:
    """Registra el resultado de una ronda específica en el log de la sesión."""
    registro = {
        "tipo": "ronda",
        "ts": datetime.now(tz=timezone.utc).isoformat(),
        "ronda": ronda,
        "resultado": resultado,
        "multiplicador": multiplicador,
        "pnl_real_ronda": pnl_real_ronda,
        "pnl_real_acumulado": pnl_real_acumulado,
        "pnl_fantasma_ronda": pnl_fantasma_ronda,
        "pnl_fantasma_acumulado": pnl_fantasma_acumulado,
    }
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(registro, ensure_ascii=False) + "\n")


def cerrar_sesion(
    log_path: Path,
    bankroll_final: float,
    rondas: int,
    pnl: float,
    max_pnl: float = 0.0,
    ronda_max_pnl: int = 0,
    min_pnl: float = 0.0,
    ronda_min_pnl: int = 0,
    max_pnl_fantasma: float = 0.0,
    ronda_max_pnl_fantasma: int = 0,
    min_pnl_fantasma: float = 0.0,
    ronda_min_pnl_fantasma: int = 0,
    modelo_usado: str = None,
    pnl_fantasma: float = 0.0,
    winrate_fantasma: float = 0.0,
) -> None:
    """Registra el cierre de sesión."""
    footer = {
        "tipo":           "fin_sesion",
        "ts":             datetime.now(tz=timezone.utc).isoformat(),
        "bankroll_final": bankroll_final,
        "rondas":         rondas,
        "pnl":            pnl,
        "max_pnl":        max_pnl,
        "ronda_max_pnl":  ronda_max_pnl,
        "min_pnl":        min_pnl,
        "ronda_min_pnl":  ronda_min_pnl,
        "max_pnl_fantasma": max_pnl_fantasma,
        "ronda_max_pnl_fantasma": ronda_max_pnl_fantasma,
        "min_pnl_fantasma": min_pnl_fantasma,
        "ronda_min_pnl_fantasma": ronda_min_pnl_fantasma,
        "roi_pct":        round(pnl / (bankroll_final - pnl) * 100, 2) if (bankroll_final - pnl) > 0 else 0.0,
        "modelo_usado":   modelo_usado,
        "pnl_fantasma":   pnl_fantasma,
        "winrate_fantasma": winrate_fantasma,
    }
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(footer, ensure_ascii=False) + "\n")
        
    sesion_id = log_path.stem
    guardar_modelo_performance(
        sesion_id, modelo_usado, rondas, pnl, footer["roi_pct"], 
        pnl_fantasma, winrate_fantasma, 
        max_pnl_fantasma, min_pnl_fantasma
    )

def guardar_modelo_performance(
    sesion_id: str,
    modelo_usado: str,
    rondas_jugadas: int,
    pnl_real: float,
    roi_real: float,
    pnl_fantasma: float,
    winrate_fantasma: float,
    max_pnl_fantasma: float,
    min_pnl_fantasma: float,
) -> None:
    """Consolida el rendimiento final del modelo de una sesión para fácil comparación."""
    path = Path("data/model_performance.jsonl")
    _ensure(path)
    
    registro = {
        "timestamp": datetime.now(tz=timezone.utc).isoformat(),
        "sesion_id": sesion_id,
        "modelo_usado": modelo_usado if modelo_usado else "heuristica",
        "rondas_jugadas": rondas_jugadas,
        "pnl_real": pnl_real,
        "roi_real": roi_real,
        "pnl_fantasma": pnl_fantasma,
        "winrate_fantasma": winrate_fantasma,
        "max_pnl_fantasma": max_pnl_fantasma,
        "min_pnl_fantasma": min_pnl_fantasma,
    }
    
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(registro, ensure_ascii=False) + "\n")
