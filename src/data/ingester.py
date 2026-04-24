"""
Ingester — Gestión del historial de caídas reales.

Archivo: data/historial_caidas.jsonl
Cada línea es un JSON con el resultado de un giro real.

Formato de cada entrada:
    {
        "ts":           "2026-04-24T10:30:00-05:00",
        "resultado":    "coin_flip",
        "multiplicador": 7,          # null si es número (1/2/5/10)
        "sesion_id":    "S001",
        "notas":        ""
    }

El usuario puede:
  - Agregar caídas interactivamente desde advisor.py
  - Editar el archivo manualmente en cualquier editor de texto
  - Pegar un historial previo respetando el formato JSONL
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Dict, Any

DEFAULT_PATH = Path("data/historial_caidas.jsonl")


# ─── I/O Básico ───────────────────────────────────────────────────────────────

def _ensure_file(path: Path) -> None:
    """Crea el archivo y los directorios necesarios si no existen."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.touch()


def cargar_historial(path: Path = DEFAULT_PATH, n: Optional[int] = None) -> List[Dict[str, Any]]:
    """Carga el historial completo o las últimas *n* entradas.

    Returns:
        Lista de dicts ordenados de más antiguo a más reciente.
    """
    _ensure_file(path)
    registros = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    registros.append(json.loads(line))
                except json.JSONDecodeError:
                    pass  # línea corrupta, ignorar
    if n is not None:
        registros = registros[-n:]
    return registros


def agregar_caida(
    resultado: str,
    multiplicador: Optional[float] = None,
    sesion_id: str = "",
    notas: str = "",
    path: Path = DEFAULT_PATH,
) -> Dict[str, Any]:
    """Agrega una nueva caída al historial.

    Args:
        resultado:      Símbolo que cayó (ej: "2", "coin_flip").
        multiplicador:  Multiplicador del bonus, si aplica.
        sesion_id:      Identificador de la sesión actual.
        notas:          Texto libre opcional.

    Returns:
        El registro guardado.
    """
    _ensure_file(path)
    registro: Dict[str, Any] = {
        "ts":           datetime.now(tz=timezone.utc).isoformat(),
        "resultado":    resultado,
        "multiplicador": multiplicador,
        "sesion_id":    sesion_id,
        "notas":        notas,
    }
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(registro, ensure_ascii=False) + "\n")
    return registro


def get_resultados(path: Path = DEFAULT_PATH, n: Optional[int] = None) -> List[str]:
    """Retorna solo la lista de símbolos caídos (más antiguo primero).

    Útil para el preprocessor que solo necesita la secuencia de resultados.
    """
    return [r["resultado"] for r in cargar_historial(path, n)]


def get_ultimas_n(n: int, path: Path = DEFAULT_PATH) -> List[str]:
    """Alias explícito para obtener las últimas n caídas."""
    return get_resultados(path, n)


def total_rondas(path: Path = DEFAULT_PATH) -> int:
    """Número total de rondas registradas."""
    return len(cargar_historial(path))


def resumen_historial(path: Path = DEFAULT_PATH) -> Dict[str, Any]:
    """Estadísticas básicas del historial completo."""
    from collections import Counter
    from src.constants import PROB_TEORICA, NOMBRE_DISPLAY

    registros = cargar_historial(path)
    n = len(registros)
    if n == 0:
        return {"total": 0, "frecuencias": {}, "desviaciones": {}}

    resultados = [r["resultado"] for r in registros]
    conteo = Counter(resultados)

    frecuencias: Dict[str, float] = {}
    desviaciones: Dict[str, float] = {}
    for sym, prob in PROB_TEORICA.items():
        freq = conteo.get(sym, 0) / n
        frecuencias[NOMBRE_DISPLAY[sym]] = round(freq * 100, 2)
        desviaciones[NOMBRE_DISPLAY[sym]] = round((freq - prob) * 100, 2)

    primera_ts = registros[0].get("ts", "")
    ultima_ts  = registros[-1].get("ts", "")

    return {
        "total":       n,
        "primera_ts":  primera_ts,
        "ultima_ts":   ultima_ts,
        "frecuencias": frecuencias,   # % observado
        "desviaciones": desviaciones,  # diferencia vs teórico en pp
    }
