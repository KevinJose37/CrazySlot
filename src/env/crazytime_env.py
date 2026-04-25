"""
Entorno Gymnasium de Crazy Time.

Permite simular el juego para pre-entrenar al agente PPO.
El entorno maneja:
- Historial interno de caídas.
- Probabilidades teóricas para samplear resultados.
- Construcción del vector de estado usando preprocessor.py.
- Cálculo de recompensas.
"""

from __future__ import annotations

import random
from typing import Dict, Tuple, Any, Optional
import numpy as np

try:
    import gymnasium as gym
    from gymnasium import spaces
except ImportError:
    gym = None
    spaces = None

from src.constants import (
    SIMBOLOS, PROB_TEORICA, STATE_DIM, ACTION_DIM, PERFILES
)
from src.data.preprocessor import build_state, state_to_numpy
from src.data.collector import calcular_reward


class CrazyTimeEnv(gym.Env if gym else object):
    """
    Entorno de RL para simular rondas de Crazy Time.
    """
    metadata = {"render_modes": ["human"]}

    def __init__(self, bankroll_inicial: float = 100_000.0, perfil: str = "moderado", historical_data: Optional[list[str]] = None):
        super().__init__()
        
        if spaces is None:
            raise ImportError("gymnasium no está instalado.")

        # Observación: vector continuo de tamaño STATE_DIM (gaps, freqs, devs, etc.)
        self.observation_space = spaces.Box(
            low=-2.0, high=10.0, shape=(STATE_DIM,), dtype=np.float32
        )
        
        # Acción: vector de tamaño ACTION_DIM. Fracción de bankroll por cada de los 8 símbolos.
        # [0, 1] pero luego se recorta al max_bet_pct del perfil.
        self.action_space = spaces.Box(
            low=0.0, high=1.0, shape=(ACTION_DIM,), dtype=np.float32
        )

        self.perfil_config = PERFILES.get(perfil, PERFILES["moderado"])
        self.bankroll_inicial = bankroll_inicial
        
        # Datos históricos para offline replay
        self.offline_data = historical_data if historical_data else []
        self.offline_index = 0
        
        self.historial: list[str] = []
        self.bankroll = self.bankroll_inicial
        self.session_pnl = 0.0
        self.rondas_jugadas = 0
        
        self.estado_dict: Dict = {}

    def reset(self, seed: Optional[int] = None, options: Optional[dict] = None) -> Tuple[np.ndarray, dict]:
        super().reset(seed=seed)
        if seed is not None:
            random.seed(seed)
            np.random.seed(seed)

        self.bankroll = self.bankroll_inicial
        self.session_pnl = 0.0
        self.rondas_jugadas = 0
        self.offline_index = 0
        
        if self.offline_data:
            # En modo offline, tomamos un trozo inicial aleatorio de los datos
            # O simplemente empezamos desde el inicio (o un punto aleatorio)
            # Para evitar sobreajustar a la misma secuencia siempre, elegimos un start
            max_start = max(0, len(self.offline_data) - 50)
            self.offline_index = random.randint(0, max_start)
            # Pre-llenamos el historial con contexto
            start_context = max(0, self.offline_index - 100)
            self.historial = self.offline_data[start_context:self.offline_index].copy()
            if not self.historial:
                self.historial = random.choices(list(PROB_TEORICA.keys()), weights=list(PROB_TEORICA.values()), k=100)
        else:
            # Iniciar historial con giros aleatorios puros
            self.historial = random.choices(
                list(PROB_TEORICA.keys()), 
                weights=list(PROB_TEORICA.values()), 
                k=200
            )
        
        return self._get_obs(), {}

    def _get_obs(self) -> np.ndarray:
        self.estado_dict = build_state(
            historial=self.historial,
            bankroll_actual=self.bankroll,
            bankroll_inicial=self.bankroll_inicial,
            session_pnl=self.session_pnl,
            rondas_jugadas=self.rondas_jugadas,
        )
        return state_to_numpy(self.estado_dict)

    def _simular_giro(self) -> str:
        """Retorna el símbolo ganador basado en probabilidades reales o datos históricos."""
        if self.offline_data:
            if self.offline_index < len(self.offline_data):
                res = self.offline_data[self.offline_index]
                self.offline_index += 1
                return res
            # Si nos quedamos sin datos en medio de un episodio, fallback a aleatorio
        
        return random.choices(
            list(PROB_TEORICA.keys()), 
            weights=list(PROB_TEORICA.values()), 
            k=1
        )[0]

    def _calcular_pago(self, simbolo: str, apuesta_fiat: float) -> float:
        """Paga la apuesta ganadora. Usamos multiplicadores conservadores para bonus."""
        if apuesta_fiat <= 0:
            return 0.0
            
        if simbolo == "1": return apuesta_fiat * 1.0 + apuesta_fiat
        if simbolo == "2": return apuesta_fiat * 2.0 + apuesta_fiat
        if simbolo == "5": return apuesta_fiat * 5.0 + apuesta_fiat
        if simbolo == "10": return apuesta_fiat * 10.0 + apuesta_fiat
        if simbolo == "coin_flip": return apuesta_fiat * 15.0
        if simbolo == "cash_hunt": return apuesta_fiat * 25.0
        if simbolo == "pachinko": return apuesta_fiat * 15.0
        if simbolo == "crazy_time": return apuesta_fiat * 50.0
        return 0.0

    def step(self, action: np.ndarray) -> Tuple[np.ndarray, float, bool, bool, dict]:
        # 1. Transformar acción raw (0..1) a fracciones permitidas por el perfil
        apuestas_pct = {}
        total_raw = sum(action)
        
        max_pct_total = self.perfil_config["max_bet_pct"]
        max_pct_single = self.perfil_config["max_single_bet_pct"]
        
        scale = 1.0
        if total_raw > 1.0: 
            scale = 1.0 / total_raw # Normalizar a suma 1
            
        for i, sym in enumerate(SIMBOLOS):
            # Limitar cada apuesta al máximo individual
            val = min((action[i] * scale) * max_pct_total, max_pct_single)
            
            # Solo apostar si está permitido en el perfil y es un valor mínimo
            if val >= 0.0005 and sym in self.perfil_config["simbolos_permitidos"]:
                apuestas_pct[sym] = val
            else:
                apuestas_pct[sym] = 0.0

        # 2. Ejecutar apuestas (descontar bankroll)
        bankroll_antes = self.bankroll
        total_apostado_fiat = 0.0
        apuestas_fiat = {}
        
        for sym, pct in apuestas_pct.items():
            fiat = pct * self.bankroll
            apuestas_fiat[sym] = fiat
            total_apostado_fiat += fiat
            
        self.bankroll -= total_apostado_fiat

        # 3. Simular resultado del giro
        resultado = self._simular_giro()
        self.historial.append(resultado)
        if len(self.historial) > 1000:
            self.historial = self.historial[-500:] # Mantener buffer razonable
            
        # 4. Pagar ganancias
        ganancia_bruta = self._calcular_pago(resultado, apuestas_fiat.get(resultado, 0.0))
        self.bankroll += ganancia_bruta
        
        ganancia_neta = self.bankroll - bankroll_antes
        self.session_pnl += ganancia_neta
        self.rondas_jugadas += 1

        # 5. Calcular recompensa
        skip = (total_apostado_fiat == 0)
        reward = calcular_reward(
            resultado=resultado,
            apuestas=apuestas_pct,
            bankroll_antes=bankroll_antes,
            bankroll_despues=self.bankroll,
            estado=self.estado_dict,
            skip_round=skip
        )

        # 6. Chequear terminación (Stop loss o Quiebra o mucha longitud)
        terminated = False
        truncated = False
        
        bankroll_ratio = self.bankroll / self.bankroll_inicial
        
        if bankroll_ratio <= (1.0 - self.perfil_config["stop_loss"]) or self.bankroll <= 0:
            terminated = True
            reward -= 100.0 # Castigo masivo por quebrar (Reward Myopia Fix)
            
        elif bankroll_ratio >= (1.0 + self.perfil_config["take_profit"]):
            terminated = True
            reward += 5.0 # Fuerte premio por llegar al take profit
            
        elif self.rondas_jugadas >= 500: # Episodio largo
            truncated = True

        info = {
            "resultado": resultado,
            "ganancia_neta": ganancia_neta,
            "bankroll": self.bankroll
        }

        # Generar nuevo estado para el siguiente step
        obs = self._get_obs()

        return obs, reward, terminated, truncated, info
