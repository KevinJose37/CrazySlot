"""Constantes del juego Crazy Time (Evolution Gaming) — 54 segmentos totales."""

# ─── Distribución de segmentos ────────────────────────────────────────────────
SLOTS = {
    "1":          21,
    "2":          13,
    "5":          7,
    "10":         4,
    "coin_flip":  4,
    "cash_hunt":  2,
    "pachinko":   2,
    "crazy_time": 1,
}

TOTAL_SLOTS = 54

# Probabilidades teóricas
PROB_TEORICA = {k: v / TOTAL_SLOTS for k, v in SLOTS.items()}

# Gap esperado (media de rondas entre apariciones)
GAP_ESPERADO = {k: 1.0 / p for k, p in PROB_TEORICA.items()}

SIMBOLOS       = list(SLOTS.keys())
BONUS_SIMBOLOS = ["coin_flip", "cash_hunt", "pachinko", "crazy_time"]
NUMEROS        = ["1", "2", "5", "10"]

# ─── Multiplicadores de bonus ─────────────────────────────────────────────────
MULTIPLICADORES_BONUS = {
    "coin_flip":  {"min": 2,   "max": 50},
    "cash_hunt":  {"min": 15,  "max": 500},
    "pachinko":   {"min": 5,   "max": 100},
    "crazy_time": {"min": 10,  "max": 20_000},
}

# ─── Perfiles de riesgo ───────────────────────────────────────────────────────
PERFILES = {
    "ultra_conservador": {
        "max_bet_pct":         0.005,
        "max_single_bet_pct":  0.003,
        "stop_loss":           0.10,
        "take_profit":         0.20,
        "min_confianza":       0.65,
        "kelly_fraction":      0.10,
        "simbolos_permitidos": ["1", "2"],
    },
    "conservador": {
        "max_bet_pct":         0.01,
        "max_single_bet_pct":  0.007,
        "stop_loss":           0.15,
        "take_profit":         0.25,
        "min_confianza":       0.55,
        "kelly_fraction":      0.25,
        "simbolos_permitidos": ["1", "2", "5", "coin_flip"],
    },
    "moderado": {
        "max_bet_pct":         0.02,
        "max_single_bet_pct":  0.015,
        "stop_loss":           0.20,
        "take_profit":         0.35,
        "min_confianza":       0.45,
        "kelly_fraction":      0.50,
        "simbolos_permitidos": ["1", "2", "5", "10", "coin_flip", "cash_hunt"],
    },
    "agresivo": {
        "max_bet_pct":         0.05,
        "max_single_bet_pct":  0.03,
        "stop_loss":           0.30,
        "take_profit":         0.50,
        "min_confianza":       0.35,
        "kelly_fraction":      1.0,
        "simbolos_permitidos": ["1", "2", "5", "10", "coin_flip", "cash_hunt", "pachinko", "crazy_time"],
    },
}

# ─── Espacio de estado y acción ───────────────────────────────────────────────
# 8 gaps + 8 freq_50 + 8 freq_10 + 8 devs + bankroll_ratio + session_pnl +
# rondas_jugadas + multiplier_visible = 36
STATE_DIM  = 36
ACTION_DIM = 8   # fracción de apuesta por símbolo

# ─── Aliases para input del usuario en consola ───────────────────────────────
ALIAS_SIMBOLO = {
    "1": "1", "2": "2", "5": "5", "10": "10",
    "cf": "coin_flip", "coin_flip": "coin_flip", "coin": "coin_flip",
    "ch": "cash_hunt", "cash_hunt": "cash_hunt", "cash": "cash_hunt",
    "pa": "pachinko",  "pachinko": "pachinko",
    "ct": "crazy_time","crazy_time": "crazy_time", "crazy": "crazy_time",
}

NOMBRE_DISPLAY = {
    "1": "1", "2": "2", "5": "5", "10": "10",
    "coin_flip":  "Coin Flip",
    "cash_hunt":  "Cash Hunt",
    "pachinko":   "Pachinko",
    "crazy_time": "Crazy Time",
}
