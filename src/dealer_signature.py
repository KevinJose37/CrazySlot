"""
Dealer Signature — Módulo de análisis de firma del crupier.

Registra las observaciones físicas de cada giro y construye un perfil
estadístico del crupier activo para predecir zonas probables de caída.

COMPLETAMENTE AISLADO del sistema existente:
  - No importa ningún módulo del proyecto (excepto constantes de símbolos).
  - Escribe solo en data/dealer_signature_buffer.jsonl.
  - Exporta get_dealer_signal() para uso opcional en advisor.py.

Flujo:
  1. Antes del giro: registrar_pre_giro() → almacena inputs físicos del crupier.
  2. Después del giro: registrar_resultado() → cierra la observación con el símbolo caído.
  3. get_dealer_signal() → devuelve vector de probabilidades por símbolo.

Referencia de la ruleta — 54 slots en orden exacto (índice 0..53):
  [0]  crazy_time  [1]  1    [2]  2    [3]  5    [4]  1    [5]  2
  [6]  pachinko    [7]  1    [8]  5    [9]  1    [10] 2    [11] 2
  [12] 1           [13] coin_flip [14] 1  [15] 1   [16] 10   [17] 2
  [18] cash_hunt   [19] 1   [20] 2    [21] 1   [22] 5    [23] 1
  [24] coin_flip   [25] 1   [26] 5    [27] 2   [28] 10   [29] 1
  [30] pachinko    [31] 1   [32] 2    [33] 5   [34] 1    [35] 2
  [36] coin_flip   [37] 1   [38] 10   [39] 1   [40] 5    [41] 1
  [42] cash_hunt   [43] 1   [44] 2    [45] 5   [46] 1    [47] 2
  [48] coin_flip   [49] 2   [50] 1    [51] 10  [52] 2    [53] 1
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any

# ─── Rueda exacta (54 slots) ──────────────────────────────────────────────────
RUEDA: List[str] = [
    "crazy_time",  # 0
    "1",           # 1
    "2",           # 2
    "5",           # 3
    "1",           # 4
    "2",           # 5
    "pachinko",    # 6
    "1",           # 7
    "5",           # 8
    "1",           # 9
    "2",           # 10
    "2",           # 11
    "1",           # 12
    "coin_flip",   # 13
    "1",           # 14
    "1",           # 15
    "10",          # 16
    "2",           # 17
    "cash_hunt",   # 18
    "1",           # 19
    "2",           # 20
    "1",           # 21
    "5",           # 22
    "1",           # 23
    "coin_flip",   # 24
    "1",           # 25
    "5",           # 26
    "2",           # 27
    "10",          # 28
    "1",           # 29
    "pachinko",    # 30
    "1",           # 31
    "2",           # 32
    "5",           # 33
    "1",           # 34
    "2",           # 35
    "coin_flip",   # 36
    "1",           # 37
    "10",          # 38
    "1",           # 39
    "5",           # 40
    "1",           # 41
    "cash_hunt",   # 42
    "1",           # 43
    "2",           # 44
    "5",           # 45
    "1",           # 46
    "2",           # 47
    "coin_flip",   # 48
    "2",           # 49
    "1",           # 50
    "10",          # 51
    "2",           # 52
    "1",           # 53
]

N_SLOTS = len(RUEDA)  # 54

# ─── Mapa símbolo → índices en la rueda ───────────────────────────────────────
def _build_symbol_indices() -> Dict[str, List[int]]:
    idx: Dict[str, List[int]] = {}
    for i, sym in enumerate(RUEDA):
        idx.setdefault(sym, []).append(i)
    return idx

SYMBOL_INDICES: Dict[str, List[int]] = _build_symbol_indices()

# Todos los símbolos posibles (para el vector de salida)
ALL_SYMBOLS = ["1", "2", "5", "10", "coin_flip", "cash_hunt", "pachinko", "crazy_time"]

# ─── Rangos de desplazamiento por intensidad (en slots recorridos) ─────────────
INTENSIDAD_SLOTS = {
    "corto":  (27, 65),    # 0.5 – 1.2 vueltas
    "medio":  (65, 108),   # 1.2 – 2.0 vueltas
    "largo":  (108, 162),  # 2.0 – 3.0 vueltas
}

# Dirección de giro por posición del crupier.
# Crupier a la DERECHA → giro HORARIO  (+1, avanza índices)
# Crupier a la IZQUIERDA → giro ANTIHORARIO (-1, retrocede índices)
SPIN_DIRECTION: dict = {
    "der":    +1,
    "izq":    -1,
    "centro": +1,  # default horario si está en el centro
}


def calcular_slot_antes_giro(
    slot_caida_anterior: int,
    vueltas_acomodo: float,
    lado_crupier: str,
) -> int:
    """
    Calcula el slot donde queda el puntero DESPUÉS del acomodo del crupier
    y ANTES del giro real, dado el slot donde cayó la tirada anterior.

    El usuario cuenta cuántas veces el mismo número pasa por el punto superior
    (el puntero) durante el acomodo: cada vuelta completa = N_SLOTS (54) slots.
    La fracción indica posición parcial (ej: 2.2 vueltas = 2 vueltas + ~11 slots).

    Dirección:
      - der (crupier a la derecha) → giro horario  → avanza en índices
      - izq (crupier a la izquierda) → antihorario → retrocede en índices
    """
    rotacion = round(vueltas_acomodo * N_SLOTS)
    direccion = SPIN_DIRECTION.get(lado_crupier, +1)
    return (slot_caida_anterior + direccion * rotacion) % N_SLOTS

# Mínimo de observaciones para considerar el perfil confiable
MIN_OBS_CONFIANZA = 10

# ─── Ruta de datos (relativa al directorio de trabajo del proyecto) ────────────
DEFAULT_BUFFER_PATH = Path("data/dealer_signature_buffer.jsonl")

# ─── Estado interno (sesión) ───────────────────────────────────────────────────
_dealer_id: str = "default"
_pre_giro_pendiente: Optional[Dict[str, Any]] = None
_observaciones_sesion: List[Dict[str, Any]] = []

# ─── Tracking de posición y alternancia ──────────────────────────────────────
# Slot donde quedó el puntero tras la última tirada (None = no sabemos aún)
_ultimo_slot_caido: Optional[int] = None
# Historial de lados girados esta sesión ("izq", "der", "centro")
_historial_lados: List[str] = []
# Último símbolo caído (para el mapa)
_ultimo_simbolo_caido: Optional[str] = None


# ═══════════════════════════════════════════════════════════════════════════════
#  FUNCIONES DE INFERENCIA DE SLOT
# ═══════════════════════════════════════════════════════════════════════════════

def simbolo_a_slot_mas_probable(
    simbolo_inicio: str,
    vueltas_acomodo: int,
    lado_crupier: str,
    intensidad: str,
    simbolo_caido: str,
) -> Tuple[int, float]:
    """
    Infiere el slot de inicio más probable (0-53) dado el símbolo visible en el
    puntero antes del giro, y estima la distancia recorrida.

    Retorna:
        (slot_inicio_inferido, distancia_media_estimada)
    """
    # 1. Encontrar los slots posibles para el símbolo de inicio
    slots_inicio = SYMBOL_INDICES.get(simbolo_inicio, [0])

    # 2. Rango de distancia por intensidad
    d_min, d_max = INTENSIDAD_SLOTS.get(intensidad, (65, 108))
    d_media = (d_min + d_max) / 2.0

    # 3. Sin bias adicional: la dirección ya se aplica vía calcular_slot_antes_giro().
    # Esta función se usa solo como fallback cuando no hay slot_actual conocido.
    d_ajustada = d_media

    # 4. Encontrar los slots posibles para el símbolo caído
    slots_caidos_posibles = SYMBOL_INDICES.get(simbolo_caido, [0])

    # 5. Para cada combinación (inicio, caído), calcular cuál se acerca más a d_ajustada
    mejor_inicio = slots_inicio[0]
    mejor_dist = float("inf")

    for s_inicio in slots_inicio:
        for s_caido in slots_caidos_posibles:
            # Distancia en sentido de giro (modular, hacia adelante)
            dist = (s_caido - s_inicio) % N_SLOTS
            delta = abs(dist - d_ajustada)
            if delta < mejor_dist:
                mejor_dist = delta
                mejor_inicio = s_inicio

    return mejor_inicio, d_ajustada


def construir_distribucion_destino(
    slot_inicio: int,
    distancia_media: float,
    intensidad: str,
    lado_crupier: str,
    vueltas_acomodo: float = 0.0,
) -> List[float]:
    """
    Genera un vector de probabilidad de 54 valores (por slot de destino)
    basado en una distribución normal centrada en slot_inicio ± distancia_media
    según la dirección del crupier.

    La desviación estándar refleja la incertidumbre de la intensidad.
    """
    d_min, d_max = INTENSIDAD_SLOTS.get(intensidad, (65, 108))
    sigma = (d_max - d_min) / 4.0

    # El giro real va en la dirección del crupier
    direccion = SPIN_DIRECTION.get(lado_crupier, +1)
    centro = (slot_inicio + direccion * distancia_media) % N_SLOTS

    pesos = []
    for i in range(N_SLOTS):
        dist = min(abs(i - centro), N_SLOTS - abs(i - centro))
        peso = math.exp(-0.5 * (dist / sigma) ** 2)
        pesos.append(peso)

    total = sum(pesos) or 1.0
    return [p / total for p in pesos]


def slot_dist_a_simbolo_dist(slot_dist: List[float]) -> Dict[str, float]:
    """
    Colapsa el vector de 54 slots en un dict de probabilidad por símbolo.
    """
    sym_prob: Dict[str, float] = {s: 0.0 for s in ALL_SYMBOLS}
    for i, prob in enumerate(slot_dist):
        sym = RUEDA[i]
        sym_prob[sym] = sym_prob.get(sym, 0.0) + prob

    # Renormalizar
    total = sum(sym_prob.values()) or 1.0
    return {s: round(p / total, 6) for s, p in sym_prob.items()}


# ═══════════════════════════════════════════════════════════════════════════════
#  GESTIÓN DE OBSERVACIONES Y PERFIL
# ═══════════════════════════════════════════════════════════════════════════════

def set_dealer(dealer_id: str) -> None:
    """Establece el ID del crupier activo para esta sesión.
    
    También inicializa el motor bayesiano de dealer_model para este crupier.
    """
    global _dealer_id, _observaciones_sesion, _ultimo_slot_caido, _historial_lados, _ultimo_simbolo_caido
    _dealer_id = dealer_id
    _observaciones_sesion = []  # resetea el cache de la sesión
    _ultimo_slot_caido = None
    _historial_lados = []
    _ultimo_simbolo_caido = None
    # Inicializar el motor Bayesiano/KDE para este crupier
    try:
        from src import dealer_model as dm
        dm.set_dealer(dealer_id)
    except Exception:
        pass


def inferir_proximo_lado(historial_lados: List[str]) -> str:
    """
    Infiere el lado más probable para el PRÓXIMO giro según el patrón de alternancia.
    """
    if not historial_lados:
        return "der" # Default si no hay nada, pero se recomienda usar set_ultimo_lado
    
    ultimo = historial_lados[-1]
    if ultimo == "der":
        return "izq"
    return "der"

def set_ultimo_lado(lado: str) -> None:
    """Fuerza el último lado conocido para arrancar la alternancia."""
    global _historial_lados
    lado = lado.lower()
    if lado in ("izq", "der"):
        _historial_lados = [lado]


def get_proximo_lado_predicho() -> str:
    """Retorna el lado predicho para el próximo giro basado en el historial de la sesión."""
    return inferir_proximo_lado(_historial_lados)


def get_estado_rueda() -> Dict[str, Any]:
    """
    Retorna el estado actual de la rueda para el mapa visual.

    Returns:
        {
            "slot_actual":       int | None,   # slot donde está el puntero ahora
            "simbolo_actual":    str | None,   # símbolo en el puntero
            "proximo_lado":      str,           # "izq" | "der" | "centro" (predicho)
            "historial_lados":   [str, ...],   # últimas N direcciones
            "n_giros":           int,
        }
    """
    return {
        "slot_actual":    _ultimo_slot_caido,
        "simbolo_actual": _ultimo_simbolo_caido,
        "proximo_lado":   get_proximo_lado_predicho(),
        "historial_lados": list(_historial_lados[-6:]),   # últimos 6 giros
        "n_giros":        len(_historial_lados),
    }


def predict_next_landing(
    buffer_path: Path = DEFAULT_BUFFER_PATH,
) -> Dict[str, Any]:
    """
    Calcula la distribución de probabilidad de caída para la PRÓXIMA tirada
    usando:
      1. Posición actual del puntero (slot donde cayó la última tirada)
      2. Dirección predicha por alternancia (izq/der)
      3. Perfil histórico del crupier (distancia media, intensidad dominante)

    Returns:
        {
            "slot_inicio":      int,          # slot de partida
            "simbolo_inicio":   str,          # símbolo en ese slot
            "proximo_lado":     str,          # lado predicho
            "dist_media":       float,        # distancia estimada en slots
            "slot_destino":     int,          # slot más probable de caída
            "simbolo_destino":  str,          # símbolo en ese slot
            "top5_slots":       [(slot, sym, prob), ...],  # top 5 destinos
            "top5_simbolos":    [(sym, prob), ...],        # top 5 símbolos
            "slot_dist":        [float × 54], # distribución completa
            "confianza":        float,        # 0.0-1.0 (basada en n_obs)
        }
    """
    # Estado actual de la rueda
    slot_inicio = _ultimo_slot_caido
    simbolo_inicio = _ultimo_simbolo_caido

    # Si no tenemos posición, no podemos predecir
    if slot_inicio is None:
        return {
            "slot_inicio":     None,
            "simbolo_inicio":  None,
            "proximo_lado":    get_proximo_lado_predicho(),
            "dist_media":      None,
            "slot_destino":    None,
            "simbolo_destino": None,
            "top5_slots":      [],
            "top5_simbolos":   [],
            "slot_dist":       [1.0 / N_SLOTS] * N_SLOTS,
            "confianza":       0.0,
        }

    # Cargar perfil del dealer
    obs = cargar_observaciones_dealer(_dealer_id, buffer_path)
    if _observaciones_sesion and _dealer_id == _dealer_id:
        ts_en_disco = {o.get("ts") for o in obs}
        extra = [o for o in _observaciones_sesion if o.get("ts") not in ts_en_disco]
        obs = obs + extra

    perfil = construir_perfil_dealer(obs)
    n_obs = perfil["n_obs"]

    # Lado predicho por alternancia
    proximo_lado = get_proximo_lado_predicho()

    # Parámetros de giro: del perfil si es confiable, si no usa defaults
    if perfil["confiable"]:
        intens_freq = perfil.get("intensidad_freq", {})
        intens_dom = max(intens_freq, key=lambda k: intens_freq[k]) if intens_freq else "medio"
        vuelta_media = perfil.get("vuelta_media", 2.0)
        confianza = min(0.30 + (n_obs / 100) * 0.70, 1.0)  # crece con observaciones
    else:
        intens_dom = "medio"
        vuelta_media = 2.0
        confianza = max(0.05, n_obs / 30)  # muy baja si no es confiable

    # Distancia base de giro según intensidad histórica.
    # La dirección (horario/antihorario) la aplica construir_distribucion_destino().
    d_min, d_max = INTENSIDAD_SLOTS.get(intens_dom, (65, 108))
    dist_media = (d_min + d_max) / 2.0

    # Construir distribución de destino desde el slot actual
    slot_dist = construir_distribucion_destino(
        slot_inicio=slot_inicio,
        distancia_media=dist_media,
        intensidad=intens_dom,
        lado_crupier=proximo_lado,
        vueltas_acomodo=int(vuelta_media),
    )

    # Si el perfil es confiable, aplicar el sesgo histórico de distancia
    if perfil["confiable"]:
        dist_hist = perfil.get("dist_dist", [1.0/N_SLOTS]*N_SLOTS)
        # Rotar la distribución histórica de distancias para que coincida con el slot_inicio actual
        slot_dist_hist = [0.0] * N_SLOTS
        for d, prob in enumerate(dist_hist):
            target_s = (slot_inicio + d) % N_SLOTS
            slot_dist_hist[target_s] = prob
        
        # Mezclar: 60% física actual + 40% hábito histórico
        slot_dist = [0.60 * slot_dist[i] + 0.40 * slot_dist_hist[i] for i in range(N_SLOTS)]
        total = sum(slot_dist) or 1.0
        slot_dist = [p / total for p in slot_dist]

    # Top 5 slots por probabilidad
    slots_ordenados = sorted(range(N_SLOTS), key=lambda i: slot_dist[i], reverse=True)
    top5_slots = [
        (i, RUEDA[i], round(slot_dist[i], 4))
        for i in slots_ordenados[:5]
    ]

    # Top 5 símbolos (colapsando slots del mismo símbolo)
    sym_prob: Dict[str, float] = {}
    for i, prob in enumerate(slot_dist):
        sym = RUEDA[i]
        sym_prob[sym] = sym_prob.get(sym, 0.0) + prob
    total_sym = sum(sym_prob.values()) or 1.0
    sym_prob = {s: round(p / total_sym, 4) for s, p in sym_prob.items()}
    top5_simbolos = sorted(sym_prob.items(), key=lambda x: x[1], reverse=True)[:5]

    # Slot destino más probable
    slot_destino = slots_ordenados[0]
    simbolo_destino = RUEDA[slot_destino]

    return {
        "slot_inicio":     slot_inicio,
        "simbolo_inicio":  simbolo_inicio,
        "proximo_lado":    proximo_lado,
        "dist_media":      round(dist_media, 1),
        "slot_destino":    slot_destino,
        "simbolo_destino": simbolo_destino,
        "top5_slots":      top5_slots,
        "top5_simbolos":   top5_simbolos,
        "slot_dist":       slot_dist,
        "confianza":       round(confianza, 3),
    }


def registrar_pre_giro(
    simbolo_inicio: str,
    lado_crupier: str,
    vueltas_acomodo: int,
    intensidad: str,
) -> None:
    """
    Registra los inputs físicos observados ANTES del giro.
    Llama a esta función justo antes de que el dealer gire la ruleta.

    Args:
        simbolo_inicio:  Símbolo visible en el puntero antes del giro.
        lado_crupier:    "izq" | "der" | "centro"
        vueltas_acomodo: Entero 0-15, vueltas de preparación del dealer.
        intensidad:      "corto" | "medio" | "largo"
    """
    global _pre_giro_pendiente, _historial_lados

    # Validaciones simples
    lado_crupier = lado_crupier.strip().lower()
    if lado_crupier not in SPIN_DIRECTION:
        lado_crupier = "centro"
    if intensidad not in INTENSIDAD_SLOTS:
        intensidad = "medio"
    vueltas_acomodo = max(0.0, min(15.0, float(vueltas_acomodo)))

    # Registrar el lado en el historial de alternancia
    _historial_lados.append(lado_crupier)

    _pre_giro_pendiente = {
        "simbolo_inicio": simbolo_inicio,
        "lado_crupier":   lado_crupier,
        "vueltas_acomodo": vueltas_acomodo,
        "intensidad":     intensidad,
        "ts_pre":         time.time(),
    }


def registrar_resultado(
    simbolo_caido: str,
    buffer_path: Path = DEFAULT_BUFFER_PATH,
) -> Optional[Dict[str, Any]]:
    """
    Cierra la observación con el símbolo que cayó.
    Calcula el slot de inicio real (post-acomodo) y la distancia real recorrida.
    Guarda la observación en el buffer JSONL.

    Retorna el registro guardado, o None si no había pre-giro pendiente.
    """
    global _pre_giro_pendiente, _observaciones_sesion, _ultimo_slot_caido, _ultimo_simbolo_caido

    if _pre_giro_pendiente is None:
        return None

    pre = _pre_giro_pendiente
    _pre_giro_pendiente = None

    # ── Slot de inicio real (posición del puntero después del acomodo) ──────────
    if _ultimo_slot_caido is not None:
        # Caso exacto: sabemos dónde estaba la rueda → aplicar acomodo físico
        slot_inicio_real = calcular_slot_antes_giro(
            slot_caida_anterior=_ultimo_slot_caido,
            vueltas_acomodo=pre["vueltas_acomodo"],
            lado_crupier=pre["lado_crupier"],
        )
    else:
        # Fallback: no conocemos el slot anterior, inferir por símbolo
        slot_inicio_real, _ = simbolo_a_slot_mas_probable(
            simbolo_inicio=pre["simbolo_inicio"],
            vueltas_acomodo=pre["vueltas_acomodo"],
            lado_crupier=pre["lado_crupier"],
            intensidad=pre["intensidad"],
            simbolo_caido=simbolo_caido,
        )

    # ── Elegir el slot real de caída más coherente con la distancia de giro ─────
    d_min, d_max = INTENSIDAD_SLOTS.get(pre["intensidad"], (65, 108))
    d_media = (d_min + d_max) / 2.0
    direccion = SPIN_DIRECTION.get(pre["lado_crupier"], +1)

    slots_caidos = SYMBOL_INDICES.get(simbolo_caido, [0])
    if len(slots_caidos) == 1:
        slot_caida_real = slots_caidos[0]
    else:
        mejor_slot = slots_caidos[0]
        mejor_delta = float("inf")
        for s in slots_caidos:
            # Distancia en la dirección del giro
            if direccion > 0:
                dist = (s - slot_inicio_real) % N_SLOTS
            else:
                dist = (slot_inicio_real - s) % N_SLOTS
            delta = abs(dist - d_media)
            if delta < mejor_delta:
                mejor_delta = delta
                mejor_slot = s
        slot_caida_real = mejor_slot

    # Distancia real recorrida (en dirección del giro)
    if direccion > 0:
        dist_real = (slot_caida_real - slot_inicio_real) % N_SLOTS
    else:
        dist_real = (slot_inicio_real - slot_caida_real) % N_SLOTS

    registro = {
        "dealer_id":       _dealer_id,
        "ts":              pre["ts_pre"],
        "simbolo_inicio":  pre["simbolo_inicio"],
        "lado_crupier":    pre["lado_crupier"],
        "vueltas_acomodo": pre["vueltas_acomodo"],
        "intensidad":      pre["intensidad"],
        "simbolo_caido":   simbolo_caido,
        "slot_inicio_inf": slot_inicio_real,   # posición real post-acomodo
        "slot_caida_real": slot_caida_real,    # slot exacto donde cayó
        "dist_estimada":   round(dist_real, 2),  # distancia real del giro
    }

    buffer_path.parent.mkdir(parents=True, exist_ok=True)
    with open(buffer_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(registro, ensure_ascii=False) + "\n")

    _observaciones_sesion.append(registro)

    # ── Actualizar posición de la rueda con el slot real ─────────────────────────
    _ultimo_slot_caido = slot_caida_real
    _ultimo_simbolo_caido = simbolo_caido

    return registro


def actualizar_posicion_rueda(simbolo_caido: str) -> None:
    """
    Actualiza la posición del puntero de la rueda con el símbolo caído,
    SIN requerir que haya un pre-giro registrado.

    Si ya conocemos la posición anterior del puntero, elige el slot del
    símbolo caído más cercano en sentido horario (sentido normal de giro),
    lo que da una estimación más precisa de la posición real.
    Si no hay posición anterior, usa el primer slot disponible.

    Args:
        simbolo_caido: Símbolo que cayó en esta ronda (ej: "1", "coin_flip").
    """
    global _ultimo_slot_caido, _ultimo_simbolo_caido
    slots = SYMBOL_INDICES.get(simbolo_caido)
    if not slots:
        return

    if _ultimo_slot_caido is None:
        # Sin posición previa: usar el primer slot
        _ultimo_slot_caido = slots[0]
    else:
        # Elegir el slot del símbolo caído que queda a una distancia
        # razonable en sentido horario desde la posición anterior.
        # Usamos la distancia media esperada (65-108 slots ≈ 1.2-2 vueltas)
        d_min, d_max = INTENSIDAD_SLOTS["medio"]
        d_esperada = (d_min + d_max) / 2.0  # ~86 slots

        mejor_slot = slots[0]
        mejor_delta = float("inf")
        for s in slots:
            dist = (s - _ultimo_slot_caido) % N_SLOTS
            delta = abs(dist - d_esperada)
            if delta < mejor_delta:
                mejor_delta = delta
                mejor_slot = s
        _ultimo_slot_caido = mejor_slot

    _ultimo_simbolo_caido = simbolo_caido


def anclar_slot_exacto(slot_idx: int) -> None:
    """
    Corrige MANUALMENTE el slot exacto donde está el puntero de la rueda.

    Usar cuando el sistema detectó bien el SÍMBOLO pero eligió el índice
    incorrecto (hay varios slots del mismo símbolo en la rueda).

    Args:
        slot_idx: Índice exacto (0-53) del slot donde está el puntero ahora.

    Raises:
        ValueError: Si slot_idx está fuera del rango válido.
    """
    global _ultimo_slot_caido, _ultimo_simbolo_caido
    if not (0 <= slot_idx < N_SLOTS):
        raise ValueError(f"slot_idx debe estar entre 0 y {N_SLOTS - 1}, se recibió: {slot_idx}")
    _ultimo_slot_caido = slot_idx
    _ultimo_simbolo_caido = RUEDA[slot_idx]


def get_slots_para_simbolo(simbolo: str) -> List[Tuple[int, str]]:
    """
    Retorna todos los slots donde aparece un símbolo en la rueda.

    Útil para mostrar en la UI los candidatos y permitir corrección manual.

    Returns:
        Lista de (índice, símbolo) ordenados por índice.
    """
    return [(i, RUEDA[i]) for i in SYMBOL_INDICES.get(simbolo, [])]


def cargar_observaciones_dealer(
    dealer_id: str,
    buffer_path: Path = DEFAULT_BUFFER_PATH,
    max_obs: int = 200,
) -> List[Dict[str, Any]]:
    """
    Carga las últimas *max_obs* observaciones del dealer especificado
    desde el archivo JSONL.
    """
    if not buffer_path.exists():
        return []

    obs: List[Dict[str, Any]] = []
    try:
        with open(buffer_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                    if rec.get("dealer_id") == dealer_id:
                        obs.append(rec)
                except json.JSONDecodeError:
                    continue
    except OSError:
        return []

    # Retornar las últimas max_obs (más recientes)
    return obs[-max_obs:]


def construir_perfil_dealer(
    observaciones: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Agrega todas las observaciones para construir el perfil del crupier.

    Retorna:
        {
            "n_obs":        int,
            "confiable":    bool,   # True si n_obs >= MIN_OBS_CONFIANZA
            "slot_dist":    [float × 54],  # distribución acumulada de destino
            "bias_lado":    {"izq": float, "der": float, "centro": float},
            "intensidad_freq": {"corto": float, "medio": float, "largo": float},
            "vuelta_media": float,
        }
    """
    n = len(observaciones)
    if n == 0:
        return {
            "n_obs":       0,
            "confiable":   False,
            "dist_dist":   [1.0 / N_SLOTS] * N_SLOTS,
            "bias_lado":   {"izq": 0.0, "der": 0.0, "centro": 0.0},
            "intensidad_freq": {"corto": 0.0, "medio": 0.0, "largo": 0.0},
            "vuelta_media": 0.0,
        }

    # Acumular distribuciones de DISTANCIA (offsets en sentido del giro)
    dist_acum = [0.0] * N_SLOTS
    bias_count: Dict[str, int] = {"izq": 0, "der": 0, "centro": 0}
    intens_count: Dict[str, int] = {"corto": 0, "medio": 0, "largo": 0}
    vuelta_total = 0.0

    for obs in observaciones:
        slot_ini_inf = obs.get("slot_inicio_inf", 0)
        lado = obs.get("lado_crupier", "der")
        direccion = SPIN_DIRECTION.get(lado, +1)

        # Prioridad: usar slot_caida_real guardado (nuevas obs);
        # si no existe (obs antiguas), reconstruir desde dist_estimada.
        slot_caida_real = obs.get("slot_caida_real")
        if slot_caida_real is not None:
            if direccion > 0:
                mejor_dist_real = (slot_caida_real - slot_ini_inf) % N_SLOTS
            else:
                mejor_dist_real = (slot_ini_inf - slot_caida_real) % N_SLOTS
        else:
            # Legado: inferir del símbolo caído y dist_estimada
            simbolo_caido = obs.get("simbolo_caido", "1")
            slots_caidos = SYMBOL_INDICES.get(simbolo_caido, [0])
            dist_est = obs.get("dist_estimada", 86)
            mejor_dist_real = (slots_caidos[0] - slot_ini_inf) % N_SLOTS
            mejor_delta = abs(mejor_dist_real - (dist_est % N_SLOTS))
            for s_c in slots_caidos:
                if direccion > 0:
                    d_r = (s_c - slot_ini_inf) % N_SLOTS
                else:
                    d_r = (slot_ini_inf - s_c) % N_SLOTS
                delta = abs(d_r - (dist_est % N_SLOTS))
                if delta < mejor_delta:
                    mejor_delta = delta
                    mejor_dist_real = d_r

        # Campana de Gauss alrededor de la distancia real observada
        sigma = 1.5
        for d in range(N_SLOTS):
            diff = min(abs(d - mejor_dist_real), N_SLOTS - abs(d - mejor_dist_real))
            dist_acum[d] += math.exp(-0.5 * (diff / sigma) ** 2)

        bias_count[obs.get("lado_crupier", "centro")] += 1
        intens_count[obs.get("intensidad", "medio")] += 1
        vuelta_total += float(obs.get("vueltas_acomodo", 0))

    # Normalizar distribución de distancias
    total_acum = sum(dist_acum) or 1.0
    dist_dist = [p / total_acum for p in dist_acum]

    return {
        "n_obs":       n,
        "confiable":   n >= MIN_OBS_CONFIANZA,
        "dist_dist":   dist_dist,
        "bias_lado":   {k: round(v / n, 3) for k, v in bias_count.items()},
        "intensidad_freq": {k: round(v / n, 3) for k, v in intens_count.items()},
        "vuelta_media": round(vuelta_total / n, 2),
    }


# ═══════════════════════════════════════════════════════════════════════════════
#  API PÚBLICA — INTEGRACIÓN CON EL SISTEMA EXISTENTE
# ═══════════════════════════════════════════════════════════════════════════════

def get_dealer_signal(
    simbolo_inicio: Optional[str] = None,
    dealer_id: Optional[str] = None,
    buffer_path: Path = DEFAULT_BUFFER_PATH,
) -> Dict[str, float]:
    """
    Devuelve un dict con la probabilidad estimada por símbolo basada en el
    perfil del crupier activo.

    Si hay menos de MIN_OBS_CONFIANZA observaciones → distribución uniforme
    (no influye en la decisión del sistema principal).

    Args:
        simbolo_inicio: Símbolo actualmente en el puntero (puede ser None).
        dealer_id:      ID del crupier. Si es None usa el activo en sesión.
        buffer_path:    Ruta al archivo JSONL de observaciones.

    Returns:
        Dict {símbolo: probabilidad} listo para multiplicarse con el score
        combinado existente del advisor. Suma ≈ 1.0.
    """
    _id = dealer_id or _dealer_id

    # Cargar y agregar observaciones del dealer
    obs = cargar_observaciones_dealer(_id, buffer_path)

    # Añadir las de la sesión actual (que aún no están en disco si se llamó
    # registrar_resultado antes de flush, pero en la práctica ya se persisten)
    # Usar las de sesión para tener datos frescos inmediatamente
    if _observaciones_sesion and _id == _dealer_id:
        # Evitar duplicados (por timestamp)
        ts_en_disco = {o.get("ts") for o in obs}
        extra = [o for o in _observaciones_sesion if o.get("ts") not in ts_en_disco]
        obs = obs + extra

    perfil = construir_perfil_dealer(obs)

    if not perfil["confiable"]:
        # Distribución uniforme → señal neutra (no sesga al sistema)
        return {s: 1.0 / len(ALL_SYMBOLS) for s in ALL_SYMBOLS}

    # Usar slot exacto corregido por el usuario si está disponible;
    # si no, caer back al primer índice del símbolo de referencia.
    proximo_lado = get_proximo_lado_predicho()
    direccion = SPIN_DIRECTION.get(proximo_lado, +1)

    if _ultimo_slot_caido is not None:
        idx_ref = _ultimo_slot_caido
    else:
        sim_ref = simbolo_inicio or _ultimo_simbolo_caido or "1"
        idx_ref = SYMBOL_INDICES.get(sim_ref, [0])[0]

    # Proyectar distancias históricas en la dirección correcta del giro
    dist_dist = perfil.get("dist_dist", [1/N_SLOTS]*N_SLOTS)
    slot_dist_hist = [0.0] * N_SLOTS
    for d, prob in enumerate(dist_dist):
        idx_dest = (idx_ref + direccion * d) % N_SLOTS
        slot_dist_hist[idx_dest] = slot_dist_hist[idx_dest] + prob

    sym_dist_hist = slot_dist_a_simbolo_dist(slot_dist_hist)
    return sym_dist_hist


# NOTA: get_estado_rueda() ya está definida arriba (línea ~275) con retorno
# completo (historial_lados, proximo_lado, n_giros). Esta versión duplicada
# fue eliminada para evitar que sobreescriba la definición detallada.


def get_perfil_resumen(
    dealer_id: Optional[str] = None,
    buffer_path: Path = DEFAULT_BUFFER_PATH,
) -> Dict[str, Any]:
    """
    Devuelve un resumen legible del perfil del crupier activo.
    Útil para mostrarlo en la UI sin afectar la lógica.
    """
    _id = dealer_id or _dealer_id
    obs  = cargar_observaciones_dealer(_id, buffer_path)

    # Añadir observaciones de la sesión actual
    if _observaciones_sesion and _id == _dealer_id:
        ts_en_disco = {o.get("ts") for o in obs}
        extra = [o for o in _observaciones_sesion if o.get("ts") not in ts_en_disco]
        obs = obs + extra

    if not obs:
        return {
            "dealer_id":       _id,
            "n_obs":           0,
            "confiable":       False,
            "bias_lado":       {"izq": 0, "der": 0, "centro": 0},
            "intensidad_freq": {"corto": 0, "medio": 0, "largo": 0},
            "vuelta_media":    0,
            "top3_simbolos":   []
        }

    perfil = construir_perfil_dealer(obs)
    
    # Proyectar probabilidades desde el slot exacto actual (o fallback al símbolo)
    proximo_lado = get_proximo_lado_predicho()
    direccion = SPIN_DIRECTION.get(proximo_lado, +1)

    if _ultimo_slot_caido is not None:
        idx_ref = _ultimo_slot_caido
    else:
        estado = get_estado_rueda()
        sim_ref = estado.get("simbolo_actual") or "1"
        idx_ref = SYMBOL_INDICES.get(sim_ref, [0])[0]

    dist_dist = perfil.get("dist_dist", [1/N_SLOTS]*N_SLOTS)
    slot_dist = [0.0] * N_SLOTS
    for d, prob in enumerate(dist_dist):
        idx_dest = (idx_ref + direccion * d) % N_SLOTS
        slot_dist[idx_dest] = slot_dist[idx_dest] + prob

    sym_dist = slot_dist_a_simbolo_dist(slot_dist)
    top3 = sorted(sym_dist.items(), key=lambda x: x[1], reverse=True)[:3]

    return {
        "dealer_id":       _id,
        "n_obs":           perfil["n_obs"],
        "confiable":       perfil["confiable"],
        "bias_lado":       perfil["bias_lado"],
        "intensidad_freq": perfil["intensidad_freq"],
        "vuelta_media":    perfil["vuelta_media"],
        "top3_simbolos":   top3,   # [(sym, prob), ...]
        "sym_dist":        sym_dist,
    }


def mezclar_señal_dealer(
    señales: Dict[str, Any],
    dealer_signal: Dict[str, float],
    n_obs: int,
) -> Dict[str, Any]:
    """
    Mezcla la señal del dealer con los scores heurísticos/RL existentes.

    Delega al motor Bayesiano/KDE de dealer_model cuando está disponible.
    Si no, aplica la mezcla directa con escala de peso mejorada:

      Escala de dealer_weight (basada en rondas totales del dealer, NO solo sesión):
        0-9   rondas → dealer_weight = 0.00  (solo heurística)
        10-19         → dealer_weight = 0.20
        20-29         → dealer_weight = 0.40
        30-49         → dealer_weight = 0.60
        50+           → dealer_weight = 0.75  (máximo)

    P_final = P_heuristica × (1 - dealer_weight) + P_dealer × dealer_weight

    Args:
        señales:       Dict devuelto por bias_detector.analizar_estado().
        dealer_signal: Dict {símbolo: prob} de get_dealer_signal().
        n_obs:         Número de observaciones del crupier activo.

    Returns:
        Nuevo dict de señales con scores modificados y top_apuestas recalculado.
    """
    import copy

    # Intentar usar dealer_model (motor Bayesiano) si está disponible
    try:
        from src import dealer_model as dm
        return dm.mezclar_con_heuristica(señales, dealer_signal)
    except Exception:
        pass

    # Fallback: lógica directa con nueva escala de peso
    if n_obs < 10:
        peso = 0.0
    elif n_obs < 20:
        peso = 0.20
    elif n_obs < 30:
        peso = 0.40
    elif n_obs < 50:
        peso = 0.60
    else:
        peso = 0.75

    if peso == 0.0:
        result = copy.deepcopy(señales)
        result["_dealer_peso"] = 0.0
        result["_dealer_n_obs"] = n_obs
        result["_dealer_weight"] = 0.0
        return result

    # Escalar dealer_signal para que el max sea 1.0 (comparables con scores 0–1)
    max_prob = max(dealer_signal.values()) if dealer_signal else 1.0
    if max_prob <= 0:
        max_prob = 1.0
    dealer_norm = {s: p / max_prob for s, p in dealer_signal.items()}

    nuevas_señales = copy.deepcopy(señales)

    for sym, info in nuevas_señales["señales"].items():
        score_heur   = info["score"]
        boost_dealer = dealer_norm.get(sym, 0.0)
        score_nuevo  = (1.0 - peso) * score_heur + peso * boost_dealer
        info["score"] = round(min(score_nuevo, 1.0), 3)

    # Recalcular top_apuestas y max_score con los nuevos scores
    top = sorted(
        nuevas_señales["señales"].keys(),
        key=lambda s: nuevas_señales["señales"][s]["score"],
        reverse=True
    )
    nuevas_señales["top_apuestas"] = top

    max_score = nuevas_señales["señales"][top[0]]["score"] if top else 0.0
    nuevas_señales["max_score"] = round(max_score, 3)

    if max_score >= 0.60:
        nuevas_señales["señal_global"] = "fuerte"
    elif max_score >= 0.35:
        nuevas_señales["señal_global"] = "moderada"
    else:
        nuevas_señales["señal_global"] = "baja"

    # Guardar metadata de la mezcla (útil para la UI / debug)
    nuevas_señales["_dealer_peso"] = round(peso, 2)
    nuevas_señales["_dealer_n_obs"] = n_obs
    nuevas_señales["_dealer_weight"] = round(peso, 2)

    return nuevas_señales
