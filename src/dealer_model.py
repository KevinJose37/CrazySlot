"""
Dealer Model — Motor Bayesiano / KDE por Crupier.

NO usa PPO. Usa:
  - Distribución de Dirichlet sobre slots de aterrizaje (modelo bayesiano simple)
  - KDE (Kernel Density Estimation) sobre slots de aterrizaje observados

Cada crupier tiene su propio JSON en dealers/<dealer_id>.json.
El modelo es efímero por sesión pero persistente entre sesiones del mismo crupier.

Escalado de dealer_weight:
  0-9  rondas → dealer_weight = 0.00  (solo heurística)
  10-19        → dealer_weight = 0.20
  20-29        → dealer_weight = 0.40
  30-49        → dealer_weight = 0.60
  50+          → dealer_weight = 0.75  (máximo)

P_final = P_heuristica × (1 - dealer_weight) + P_dealer × dealer_weight

Re-entrenamiento cada 10 rondas en thread de fondo.
Si el crupier tiene >7 días de inactividad → JSON archivado.
"""

from __future__ import annotations

import copy
import json
import math
import os
import shutil
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ─── Constantes ───────────────────────────────────────────────────────────────
DEALERS_DIR = Path("dealers")
ARCHIVE_DIR = Path("dealers/archive")
N_SLOTS = 54  # tamaño de la rueda
ALL_SYMBOLS = ["1", "2", "5", "10", "coin_flip", "cash_hunt", "pachinko", "crazy_time"]

# Umbral de inactividad para archivar (7 días en segundos)
INACTIVITY_THRESHOLD_SECS = 7 * 24 * 3600

# Decay por sesión vieja (0.95^sesión para ponderar más lo reciente)
SESSION_DECAY = 0.95

# Re-entrena cada N rondas
RETRAIN_EVERY = 10

# Mínimo de observaciones para señal útil
MIN_OBS = 10

# ─── Rueda exacta (54 slots) ──────────────────────────────────────────────────
RUEDA: List[str] = [
    "crazy_time", "1", "2", "5", "1", "2",
    "pachinko", "1", "5", "1", "2", "2",
    "1", "coin_flip", "1", "1", "10", "2",
    "cash_hunt", "1", "2", "1", "5", "1",
    "coin_flip", "1", "5", "2", "10", "1",
    "pachinko", "1", "2", "5", "1", "2",
    "coin_flip", "1", "10", "1", "5", "1",
    "cash_hunt", "1", "2", "5", "1", "2",
    "coin_flip", "2", "1", "10", "2", "1",
]

SYMBOL_INDICES: Dict[str, List[int]] = {}
for _i, _s in enumerate(RUEDA):
    SYMBOL_INDICES.setdefault(_s, []).append(_i)


# ─── Estado global del módulo ─────────────────────────────────────────────────

class _DealerModelState:
    """Estado interno del modelo de un crupier activo."""

    def __init__(self):
        self.dealer_id: str = "default"
        # JSON del crupier (cargado/guardado de dealers/) — inicializado tras _empty_profile
        self.profile: Dict[str, Any] = {}  # se puebla en _init_state()
        # Observaciones de la sesión actual
        self.session_rounds: int = 0
        # Modelos activos (distribución de 54 slots, suma 1.0) por combinación "lado_intensidad" y "global"
        self.active_models: Dict[str, List[float]] = {}
        # Bandera de re-entrenamiento
        self.model_status: str = "INACTIVO"  # INACTIVO | ACTUALIZANDO | ACTIVO
        self.model_updated_at_round: int = 0
        # Lock para swap del modelo
        self._lock = threading.Lock()
        # Modelo en construcción (background)
        self._pending_models: Optional[Dict[str, List[float]]] = None

_state = _DealerModelState()  # profile se rellena abajo tras definir _empty_profile


# ═══════════════════════════════════════════════════════════════════════════════
#  SCHEMA DEL JSON DEL CRUPIER
# ═══════════════════════════════════════════════════════════════════════════════

def _empty_profile(dealer_id: str = "unknown") -> Dict[str, Any]:
    """Retorna un perfil vacío para un nuevo crupier."""
    return {
        "dealer_id": dealer_id,
        "created_at": _now_iso(),
        "last_seen": _now_iso(),
        "total_rondas": 0,
        "sesiones": [],
        "historial_rondas": [],      # [{ts, slot_inicio, lado, vueltas, intensidad, slot_caida}, ...]
        "ultima_sesion": None,
        "lado_dominante": None,
        "intensidad_tipica": None,
        "vueltas_prom_izq": 0.0,
        "vueltas_prom_der": 0.0,
        "zona_aterrizaje": {          # por lado e intensidad
            "izq": {"corto": [], "medio": [], "largo": []},
            "der": {"corto": [], "medio": [], "largo": []},
            "centro": {"corto": [], "medio": [], "largo": []},
        },
        "slot_counts": [0] * N_SLOTS,  # conteos acumulados de aterrizaje por slot
        "model_version": 0,
    }


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _now_ts() -> float:
    return time.time()


# Inicializar el perfil del estado global ahora que _empty_profile está definido
_state.profile = _empty_profile("default")


# ═══════════════════════════════════════════════════════════════════════════════
#  PERSISTENCIA
# ═══════════════════════════════════════════════════════════════════════════════

def _dealer_path(dealer_id: str) -> Path:
    DEALERS_DIR.mkdir(parents=True, exist_ok=True)
    return DEALERS_DIR / f"{dealer_id}.json"


def load_dealer_profile(dealer_id: str) -> Dict[str, Any]:
    """Carga el JSON del crupier, o retorna perfil vacío si no existe."""
    p = _dealer_path(dealer_id)
    if not p.exists():
        return _empty_profile(dealer_id)
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        # Migrar campos faltantes en perfiles viejos
        for key, val in _empty_profile(dealer_id).items():
            if key not in data:
                data[key] = val
        return data
    except Exception:
        return _empty_profile(dealer_id)


def save_dealer_profile(profile: Dict[str, Any]) -> None:
    """Guarda el JSON del crupier en dealers/."""
    dealer_id = profile.get("dealer_id", "unknown")
    p = _dealer_path(dealer_id)
    DEALERS_DIR.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(profile, f, ensure_ascii=False, indent=2)


def archive_dealer_if_stale(dealer_id: str) -> bool:
    """
    Si el crupier no ha aparecido en 7 días, archiva su JSON.
    Retorna True si fue archivado.
    """
    p = _dealer_path(dealer_id)
    if not p.exists():
        return False
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        last_seen_str = data.get("last_seen")
        if not last_seen_str:
            return False
        last_seen = datetime.fromisoformat(last_seen_str)
        delta = (datetime.now(timezone.utc) - last_seen).total_seconds()
        if delta > INACTIVITY_THRESHOLD_SECS:
            ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
            ts = int(_now_ts())
            dst = ARCHIVE_DIR / f"{dealer_id}_{ts}.json"
            shutil.move(str(p), str(dst))
            return True
    except Exception:
        pass
    return False


# ═══════════════════════════════════════════════════════════════════════════════
#  API PRINCIPAL: inicializar/cambiar crupier
# ═══════════════════════════════════════════════════════════════════════════════

def set_dealer(dealer_id: str) -> Dict[str, Any]:
    """
    Cambia al crupier activo.
    - Guarda y cierra el JSON del crupier anterior.
    - Carga (o crea) el JSON del nuevo crupier.
    - Si el crupier no tiene JSON → perfil vacío, modo heurística pura.
    Retorna el perfil cargado.
    """
    global _state

    # 1. Guardar el crupier anterior
    if _state.dealer_id != dealer_id and _state.profile.get("total_rondas", 0) > 0:
        _flush_session_to_profile()
        save_dealer_profile(_state.profile)

    # 2. Verificar si el nuevo crupier lleva >7 días inactivo
    archive_dealer_if_stale(dealer_id)

    # 3. Cargar nuevo perfil
    profile = load_dealer_profile(dealer_id)
    profile["last_seen"] = _now_iso()

    _state.dealer_id = dealer_id
    _state.profile = profile
    _state.session_rounds = 0
    _state.model_status = "INACTIVO"
    _state.model_updated_at_round = 0

    # 4. Construir modelo inicial desde el perfil cargado
    n_obs = profile.get("total_rondas", 0)
    if n_obs > 0:
        models = _build_models_from_profile(profile)
        with _state._lock:
            _state.active_models = models
            _state.model_status = "ACTIVO"
    else:
        with _state._lock:
            _state.active_models = {}
            _state.model_status = "INACTIVO"

    return profile


def get_active_dealer_id() -> str:
    return _state.dealer_id


# ═══════════════════════════════════════════════════════════════════════════════
#  REGISTRO DE OBSERVACIONES
# ═══════════════════════════════════════════════════════════════════════════════

def registrar_observacion(
    slot_inicio: int,
    lado_crupier: str,
    vueltas_acomodo: float,
    intensidad: str,
    slot_caida: int,
) -> None:
    """
    Registra una observación completa (pre-giro + resultado resuelto internamente).
    Llama al re-entrenamiento en background cada RETRAIN_EVERY rondas.
    """
    global _state

    ts = _now_ts()
    obs = {
        "ts": ts,
        "slot_inicio": slot_inicio,
        "lado": lado_crupier,
        "vueltas": vueltas_acomodo,
        "intensidad": intensidad,
        "slot_caida": slot_caida,
        "sesion_idx": len(_state.profile.get("sesiones", [])),
    }

    # Actualizar conteos
    counts = _state.profile.get("slot_counts", [0] * N_SLOTS)
    if 0 <= slot_caida < N_SLOTS:
        counts[slot_caida] = counts[slot_caida] + 1
    _state.profile["slot_counts"] = counts

    # Actualizar zona de aterrizaje
    lado = lado_crupier if lado_crupier in ("izq", "der", "centro") else "centro"
    intens = intensidad if intensidad in ("corto", "medio", "largo") else "medio"
    zona = _state.profile.setdefault("zona_aterrizaje", {
        "izq": {"corto": [], "medio": [], "largo": []},
        "der": {"corto": [], "medio": [], "largo": []},
        "centro": {"corto": [], "medio": [], "largo": []},
    })
    zona[lado][intens].append(slot_caida)
    # Mantener solo los últimos 50 por categoría
    zona[lado][intens] = zona[lado][intens][-50:]

    # Actualizar vueltas promedio por lado
    key_prom = f"vueltas_prom_{lado}" if lado in ("izq", "der") else "vueltas_prom_der"
    old_prom = _state.profile.get(key_prom, 0.0)
    n = _state.profile.get("total_rondas", 0)
    _state.profile[key_prom] = (old_prom * n + vueltas_acomodo) / (n + 1)

    # Historial de rondas (últimas 200)
    hist = _state.profile.get("historial_rondas", [])
    hist.append(obs)
    hist = hist[-200:]
    _state.profile["historial_rondas"] = hist

    _state.profile["total_rondas"] = _state.profile.get("total_rondas", 0) + 1
    _state.profile["last_seen"] = _now_iso()
    _state.session_rounds += 1

    # Actualizar lado dominante
    _update_dominant_stats()

    # Persistir inmediatamente
    save_dealer_profile(_state.profile)

    # Re-entrenamiento en background cada RETRAIN_EVERY rondas
    if _state.session_rounds % RETRAIN_EVERY == 0:
        _trigger_retrain()


def _update_dominant_stats() -> None:
    """Actualiza lado dominante e intensidad típica basado en historial."""
    hist = _state.profile.get("historial_rondas", [])
    if not hist:
        return
    lado_count: Dict[str, int] = {"izq": 0, "der": 0, "centro": 0}
    intens_count: Dict[str, int] = {"corto": 0, "medio": 0, "largo": 0}
    for r in hist:
        lado_count[r.get("lado", "centro")] = lado_count.get(r.get("lado", "centro"), 0) + 1
        intens_count[r.get("intensidad", "medio")] = intens_count.get(r.get("intensidad", "medio"), 0) + 1
    _state.profile["lado_dominante"] = max(lado_count, key=lambda k: lado_count[k])
    _state.profile["intensidad_tipica"] = max(intens_count, key=lambda k: intens_count[k])


# ═══════════════════════════════════════════════════════════════════════════════
#  MODELO BAYESIANO (DIRICHLET) + KDE
# ═══════════════════════════════════════════════════════════════════════════════

def _build_models_from_profile(profile: Dict[str, Any]) -> Dict[str, List[float]]:
    """
    Construye distribuciones de aterrizaje (54 slots) separadas por combinación
    (lado, intensidad) y una "global" como fallback.
    
    Combina:
    1. Dirichlet posterior
    2. KDE gaussiano (sigma=2 slots)
    
    Ajuste dinámico según rondas de la combinación:
      < 20 rondas: 90% Dirichlet + 10% KDE
      20-40 rondas: 70% Dirichlet + 30% KDE
      40+ rondas: 50% Dirichlet + 50% KDE
    """
    hist = profile.get("historial_rondas", [])
    if not hist:
        return {}

    # Agrupar historial
    grouped: Dict[str, List[Dict]] = {"global": hist}
    for obs in hist:
        lado = obs.get("lado", "centro")
        intensidad = obs.get("intensidad", "medio")
        key = f"{lado}_{intensidad}"
        grouped.setdefault(key, []).append(obs)

    max_sesion = max((r.get("sesion_idx", 0) for r in hist), default=0)
    models = {}

    for key, obs_list in grouped.items():
        n = len(obs_list)
        # Solo usar fallback "global" si la combinación tiene menos de 5 observaciones
        if key != "global" and n < 5:
            continue

        alpha = [1.0] * N_SLOTS
        kde = [0.0] * N_SLOTS
        sigma_kde = 2.0

        for obs in obs_list:
            sc = obs.get("slot_caida", -1)
            if not (0 <= sc < N_SLOTS):
                continue
            sesion_idx = obs.get("sesion_idx", 0)
            age = max_sesion - sesion_idx
            weight = SESSION_DECAY ** age

            alpha[sc] += weight
            for d in range(N_SLOTS):
                diff = min(abs(d - sc), N_SLOTS - abs(d - sc))
                kde[d] += weight * math.exp(-0.5 * (diff / sigma_kde) ** 2)

        sum_alpha = sum(alpha)
        dir_dist = [a / sum_alpha for a in alpha]
        sum_kde = sum(kde) or 1.0
        kde_dist = [k / sum_kde for k in kde]

        # Mezcla según cantidad de rondas
        if n < 20:
            w_dir, w_kde = 0.90, 0.10
        elif n <= 40:
            w_dir, w_kde = 0.70, 0.30
        else:
            w_dir, w_kde = 0.50, 0.50

        combined = [w_dir * dir_dist[i] + w_kde * kde_dist[i] for i in range(N_SLOTS)]
        total = sum(combined) or 1.0
        models[key] = [c / total for c in combined]

    return models


def _trigger_retrain() -> None:
    """Lanza el re-entrenamiento en un thread de fondo."""
    profile_snap = copy.deepcopy(_state.profile)
    session_round = _state.session_rounds

    def _worker():
        _state.model_status = "ACTUALIZANDO"
        try:
            new_models = _build_models_from_profile(profile_snap)
            with _state._lock:
                _state.active_models = new_models
                _state.model_status = "ACTIVO"
                _state.model_updated_at_round = session_round
        except Exception:
            _state.model_status = "ACTIVO"

    t = threading.Thread(target=_worker, daemon=True)
    t.start()


# ═══════════════════════════════════════════════════════════════════════════════
#  API PÚBLICA: señal del dealer
# ═══════════════════════════════════════════════════════════════════════════════

def get_dealer_weight(lado: Optional[str] = None, intensidad: Optional[str] = None) -> float:
    """
    Retorna el peso del modelo del dealer escalado por combinación específica:
      obs < 5:  0.0
      5-9:      0.2
      10-19:    0.4
      20+:      0.6
    """
    l = lado or _state.profile.get("lado_dominante", "der")
    i = intensidad or _state.profile.get("intensidad_tipica", "medio")
    
    hist = _state.profile.get("historial_rondas", [])
    n = sum(1 for r in hist if r.get("lado") == l and r.get("intensidad") == i)

    if n < 5:
        return 0.0
    elif n < 10:
        return 0.2
    elif n < 20:
        return 0.4
    else:
        return 0.6


def get_dealer_signal_slots(lado: Optional[str] = None, intensidad: Optional[str] = None) -> List[float]:
    """
    Retorna la distribución de 54 slots del modelo del dealer activo para la combinación dada.
    Si la combinación no tiene suficientes datos, usa la distribución global.
    Si no hay datos en absoluto → distribución uniforme.
    """
    with _state._lock:
        models = _state.active_models

    l = lado or _state.profile.get("lado_dominante", "der")
    i = intensidad or _state.profile.get("intensidad_tipica", "medio")
    key = f"{l}_{i}"

    if key in models:
        return list(models[key])
    elif "global" in models:
        return list(models["global"])
    else:
        return [1.0 / N_SLOTS] * N_SLOTS


def get_dealer_signal_symbols(lado: Optional[str] = None, intensidad: Optional[str] = None) -> Dict[str, float]:
    """
    Retorna distribución por símbolo {sym: prob} del modelo del dealer activo.
    """
    slot_dist = get_dealer_signal_slots(lado, intensidad)
    sym_prob: Dict[str, float] = {s: 0.0 for s in ALL_SYMBOLS}
    for idx, prob in enumerate(slot_dist):
        sym = RUEDA[idx]
        sym_prob[sym] = sym_prob.get(sym, 0.0) + prob
    total = sum(sym_prob.values()) or 1.0
    return {s: round(p / total, 6) for s, p in sym_prob.items()}


def mezclar_con_heuristica(
    señales: Dict[str, Any],
    dealer_signal: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """
    Mezcla la señal heurística con la señal del dealer usando dealer_weight.

    P_final = P_heuristica × (1 - dealer_weight) + P_dealer × dealer_weight

    Retorna un NUEVO dict de señales (copia profunda).
    """
    peso = get_dealer_weight()
    n_obs = _state.profile.get("total_rondas", 0)

    # Si peso == 0, no mezclar
    if peso == 0.0:
        result = copy.deepcopy(señales)
        result["_dealer_peso"] = 0.0
        result["_dealer_n_obs"] = n_obs
        result["_dealer_weight"] = 0.0
        return result

    ds = dealer_signal or get_dealer_signal_symbols()

    # Escalar dealer_signal para que max sea 1.0 (comparables con scores 0–1)
    max_prob = max(ds.values()) if ds else 1.0
    if max_prob <= 0:
        max_prob = 1.0
    dealer_norm = {s: p / max_prob for s, p in ds.items()}

    nuevas = copy.deepcopy(señales)
    for sym, info in nuevas["señales"].items():
        score_heur = info["score"]
        boost_dealer = dealer_norm.get(sym, 0.0)
        score_nuevo = (1.0 - peso) * score_heur + peso * boost_dealer
        info["score"] = round(min(score_nuevo, 1.0), 3)

    # Recalcular top_apuestas y max_score
    top = sorted(
        nuevas["señales"].keys(),
        key=lambda s: nuevas["señales"][s]["score"],
        reverse=True,
    )
    nuevas["top_apuestas"] = top
    max_score = nuevas["señales"][top[0]]["score"] if top else 0.0
    nuevas["max_score"] = round(max_score, 3)

    if max_score >= 0.60:
        nuevas["señal_global"] = "fuerte"
    elif max_score >= 0.35:
        nuevas["señal_global"] = "moderada"
    else:
        nuevas["señal_global"] = "baja"

    nuevas["_dealer_peso"] = round(peso, 2)
    nuevas["_dealer_n_obs"] = n_obs
    nuevas["_dealer_weight"] = round(peso, 2)
    return nuevas


# ═══════════════════════════════════════════════════════════════════════════════
#  RESUMEN DEL MODELO PARA DASHBOARD
# ═══════════════════════════════════════════════════════════════════════════════

def get_model_status_str() -> str:
    """
    Retorna string legible para el dashboard:
    'INACTIVO' | 'ACTUALIZANDO' | 'ACTIVO (ronda N)'
    """
    if _state.model_status == "ACTIVO":
        return f"ACTIVO (ronda {_state.model_updated_at_round})"
    return _state.model_status


def get_hot_zone(lado: Optional[str] = None, intensidad: Optional[str] = None) -> Optional[str]:
    """
    Encuentra la ventana de 8 slots con mayor probabilidad acumulada
    y retorna su rango junto a los símbolos contenidos.
    Ejemplo: 'slots 40-47 → [5, 1, CH, 1, 2, 5, 1, 2]'
    """
    n_obs = _state.profile.get("total_rondas", 0)
    if n_obs < 5:
        return None

    dist = get_dealer_signal_slots(lado, intensidad)
    window_size = 8
    max_sum = -1.0
    best_start = 0

    for i in range(N_SLOTS):
        w_sum = sum(dist[(i + j) % N_SLOTS] for j in range(window_size))
        if w_sum > max_sum:
            max_sum = w_sum
            best_start = i

    end_idx = (best_start + window_size - 1) % N_SLOTS
    
    syms = [RUEDA[(best_start + j) % N_SLOTS] for j in range(window_size)]
    def _map_sym(s):
        if s == "coin_flip": return "CF"
        if s == "cash_hunt": return "CH"
        if s == "pachinko": return "PA"
        if s == "crazy_time": return "CT"
        return s
        
    sym_str = ", ".join(_map_sym(s) for s in syms)
    
    if best_start <= end_idx:
        range_str = f"slots {best_start}-{end_idx}"
    else:
        range_str = f"slots {best_start}-...-{end_idx}"
        
    return f"{range_str} → [{sym_str}]"


def get_dealer_dashboard_info() -> Dict[str, Any]:
    """
    Info completa para mostrar en el dashboard:
    {
        dealer_id, rondas, dealer_weight, model_status, hot_zone,
        lado_dominante, intensidad_tipica, vueltas_prom_izq, vueltas_prom_der,
        top3_slots, ultima_sesion
    }
    """
    n = _state.profile.get("total_rondas", 0)
    w = get_dealer_weight()
    sym_dist = get_dealer_signal_symbols()
    top3_sym = sorted(sym_dist.items(), key=lambda x: x[1], reverse=True)[:3]

    # Top 3 slots
    dist = get_dealer_signal_slots()
    top3_slots = sorted(range(N_SLOTS), key=lambda i: dist[i], reverse=True)[:3]
    top3_slots_info = [(i, RUEDA[i], round(dist[i], 4)) for i in top3_slots]

    return {
        "dealer_id":       _state.dealer_id,
        "rondas":          n,
        "dealer_weight":   w,
        "model_status":    get_model_status_str(),
        "hot_zone":        get_hot_zone(),
        "lado_dominante":  _state.profile.get("lado_dominante"),
        "intensidad_tipica": _state.profile.get("intensidad_tipica"),
        "vueltas_prom_izq": round(_state.profile.get("vueltas_prom_izq", 0.0), 2),
        "vueltas_prom_der": round(_state.profile.get("vueltas_prom_der", 0.0), 2),
        "top3_simbolos":   top3_sym,
        "top3_slots":      top3_slots_info,
        "ultima_sesion":   _state.profile.get("ultima_sesion"),
        "total_sesiones":  len(_state.profile.get("sesiones", [])),
        "confiable":       n >= MIN_OBS,
    }


# ═══════════════════════════════════════════════════════════════════════════════
#  GESTIÓN DE SESIÓN
# ═══════════════════════════════════════════════════════════════════════════════

def iniciar_sesion_dealer(sesion_id: str) -> None:
    """Registra el inicio de una nueva sesión en el perfil."""
    sesiones = _state.profile.setdefault("sesiones", [])
    sesiones.append({
        "sesion_id": sesion_id,
        "inicio": _now_iso(),
        "fin": None,
        "rondas": 0,
    })
    _state.profile["ultima_sesion"] = _now_iso()


def cerrar_sesion_dealer(sesion_id: str) -> None:
    """Cierra la sesión activa y persiste el JSON."""
    _flush_session_to_profile()
    sesiones = _state.profile.get("sesiones", [])
    for s in reversed(sesiones):
        if s.get("sesion_id") == sesion_id:
            s["fin"] = _now_iso()
            s["rondas"] = _state.session_rounds
            break
    save_dealer_profile(_state.profile)


def _flush_session_to_profile() -> None:
    """Actualiza los metadatos de la sesión en el perfil."""
    _state.profile["last_seen"] = _now_iso()
    _update_dominant_stats()
