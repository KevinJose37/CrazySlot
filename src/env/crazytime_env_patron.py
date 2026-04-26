"""
src/env/crazytime_env_patron.py
=================================
Versión del entorno CrazyTime que enriquece el estado PPO con el vector
de "patrón de apuesta" (patron_features) calculado sobre las últimas N rondas.

Estado extendido: STATE_DIM (36) + PATRON_FEATURE_DIM (10) = STATE_DIM_PATRON (46)

NO modifica CrazyTimeEnv original. Hereda de él y sobreescribe únicamente:
  - observation_space  → 46 dimensiones
  - _get_obs()         → concatena patron_features al estado base
  - _calcular_pago()   → usa multiplicadores realistas (EV correcto)
  - step()             → añade reward de diversificación

Uso en train_patron.py:
    from src.env.crazytime_env_patron import CrazyTimeEnvPatron
    env = CrazyTimeEnvPatron(bankroll_inicial=100_000, ventana_patron=50)
"""

from __future__ import annotations

from typing import Optional, List, Tuple, Any
import numpy as np

try:
    from gymnasium import spaces
except ImportError:
    spaces = None

from src.env.crazytime_env import CrazyTimeEnv
from src.features.patron_features import calcular_patron_features, PATRON_FEATURE_DIM
from src.constants import STATE_DIM, SIMBOLOS, BONUS_SIMBOLOS, NUMEROS

# Dimensión total del estado extendido
STATE_DIM_PATRON = STATE_DIM + PATRON_FEATURE_DIM  # 36 + 10 = 46

# ── Multiplicadores REALISTAS para entrenamiento ──────────────────────────────
# Usa el promedio histórico real del juego, no el jackpot máximo.
# Esto evita que el modelo aprenda "apuesta siempre a crazy_time porque da 50x".
# Fuente: distribución observada en el historial de caídas real.
MULT_REALISTA = {
    "1":          2.0,    # devuelve 1x + stake → 2x efectivo
    "2":          3.0,    # devuelve 2x + stake → 3x efectivo
    "5":          6.0,    # devuelve 5x + stake → 6x efectivo
    "10":         11.0,   # devuelve 10x + stake → 11x efectivo
    "coin_flip":  12.0,   # media histórica: ~12x (rango 2-50)
    "cash_hunt":  30.0,   # media histórica: ~30x (rango 15-500)
    "pachinko":   18.0,   # media histórica: ~18x (rango 5-100)
    "crazy_time": 40.0,   # media histórica: ~40x (rango 10-20000)
}

# Peso de la penalización por no incluir números
DIVERSIFICACION_PENALTY = 0.15   # resta 0.15 de reward si apuesta SOLO a bonos
DIVERSIFICACION_BONUS   = 0.05   # suma 0.05 si apuesta a al menos 1 número Y 1 bonus


class CrazyTimeEnvPatron(CrazyTimeEnv):
    """
    Entorno CrazyTime con estado ampliado por features de patrón estadístico.

    Parámetros adicionales vs CrazyTimeEnv:
        ventana_patron (int): Últimas N rondas para calcular el patrón (default: 50).
    """

    def __init__(
        self,
        bankroll_inicial: float = 100_000.0,
        perfil: str = "moderado",
        historical_data: Optional[List[str]] = None,
        ventana_patron: int = 50,
    ):
        super().__init__(
            bankroll_inicial=bankroll_inicial,
            perfil=perfil,
            historical_data=historical_data,
        )
        self.ventana_patron = ventana_patron

        # Sobreescribir observation_space con la dimensión extendida
        if spaces is not None:
            self.observation_space = spaces.Box(
                low=-2.0,
                high=10.0,
                shape=(STATE_DIM_PATRON,),
                dtype=np.float32,
            )

    def _get_obs(self) -> np.ndarray:
        """Estado base (36d) + features de patrón (10d) = 46d."""
        from src.data.preprocessor import build_state, state_to_numpy

        # Estado base (igual que CrazyTimeEnv)
        self.estado_dict = build_state(
            historial=self.historial,
            bankroll_actual=self.bankroll,
            bankroll_inicial=self.bankroll_inicial,
            session_pnl=self.session_pnl,
            rondas_jugadas=self.rondas_jugadas,
        )
        base_vec = state_to_numpy(self.estado_dict)  # shape (36,)

        # Vector de patrón calculado sobre el historial actual
        patron_vec = calcular_patron_features(
            historial=self.historial,
            ventana=self.ventana_patron,
        )  # shape (10,)

        # Concatenar
        return np.concatenate([base_vec, patron_vec], axis=0).astype(np.float32)

    def _calcular_pago(self, simbolo: str, apuesta_fiat: float) -> float:
        """
        Paga la apuesta usando multiplicadores realistas (media histórica),
        no el jackpot máximo. Esto evita que el modelo aprenda a apostar
        exclusivamente a bonos de alto multiplicador.
        """
        if apuesta_fiat <= 0:
            return 0.0
        mult = MULT_REALISTA.get(simbolo, 1.0)
        return apuesta_fiat * mult

    def step(self, action: np.ndarray) -> Tuple[np.ndarray, float, bool, bool, dict]:
        """
        Extiende el step base con un reward de diversificación:
          - Penaliza si apuesta SOLO a bonos (ningún número)
          - Bonifica si apuesta a al menos un número Y un bonus
        Esto guía al modelo a mantener cobertura en números (alta frecuencia)
        además de apostar a bonos (alta recompensa).
        """
        obs, reward, terminated, truncated, info = super().step(action)

        # ── Analizar qué apostó en este step ────────────────────────────────
        from src.constants import PERFILES
        perfil_config = self.perfil_config
        max_pct_total  = perfil_config["max_bet_pct"]
        max_pct_single = perfil_config["max_single_bet_pct"]

        total_raw = float(np.sum(action))
        scale = (1.0 / total_raw) if total_raw > 1.0 else 1.0

        aposto_numero = False
        aposto_bonus  = False

        for i, sym in enumerate(SIMBOLOS):
            val = min((action[i] * scale) * max_pct_total, max_pct_single)
            if val >= 0.0005 and sym in perfil_config["simbolos_permitidos"]:
                if sym in BONUS_SIMBOLOS:
                    aposto_bonus = True
                elif sym in NUMEROS:
                    aposto_numero = True

        # ── Aplicar corrección de diversificación ────────────────────────────
        if aposto_bonus and not aposto_numero:
            # Solo bonos → penalizar para desincentivar concentración
            reward -= DIVERSIFICACION_PENALTY
        elif aposto_numero and aposto_bonus:
            # Mix número + bonus → bonificar (comportamiento deseado)
            reward += DIVERSIFICACION_BONUS
        # Si solo aposta a números sin bonos: sin ajuste (neutral)

        return obs, reward, terminated, truncated, info
