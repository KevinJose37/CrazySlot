"""
PPO Agent Wrapper — Abstracción sobre stable_baselines3.PPO.

Si el modelo no existe, cae back a un agente aleatorio (o permite usar las
heurísticas de bankroll_manager desde fuera).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional, Dict
import numpy as np

try:
    from stable_baselines3 import PPO
    from stable_baselines3.common.env_util import make_vec_env
except ImportError:
    PPO = None

from src.constants import STATE_DIM, ACTION_DIM


class CrazyTimeAgent:
    """Wrapper para el modelo PPO."""

    def __init__(self, model_path: Optional[str | Path] = None):
        self.model_path = Path(model_path) if model_path else None
        self.model: Optional[PPO] = None
        self._cargar_modelo()

    def _cargar_modelo(self) -> None:
        """Carga el modelo de disco si existe y SB3 está instalado."""
        if PPO is None:
            print("⚠️ stable-baselines3 no instalado. RL desactivado.")
            return

        if self.model_path and self.model_path.exists():
            try:
                self.model = PPO.load(self.model_path)
            except Exception as e:
                print(f"❌ Error cargando modelo {self.model_path}: {e}")
        else:
            # Modelo no existe aún
            self.model = None

    def exists(self) -> bool:
        """True si hay un modelo PPO cargado."""
        return self.model is not None

    def predecir(self, estado_numpy: np.ndarray, deterministic: bool = True) -> np.ndarray:
        """
        Dada una observación, predice la acción (fracciones de apuesta).
        Si no hay modelo, retorna 0.
        """
        if not self.exists():
            return np.zeros(ACTION_DIM, dtype=np.float32)

        # SB3 predecir:
        accion, _states = self.model.predict(estado_numpy, deterministic=deterministic)
        return accion

    def crear_nuevo_modelo(self, env_fn, learning_rate: float = 3e-4) -> None:
        """Instancia un nuevo PPO desde cero sobre el entorno dado."""
        if PPO is None:
            raise ImportError("stable-baselines3 requerido para entrenar.")
        
        vec_env = make_vec_env(env_fn, n_envs=4)
        self.model = PPO(
            "MlpPolicy",
            vec_env,
            learning_rate=learning_rate,
            n_steps=2048,
            batch_size=64,
            n_epochs=10,
            gamma=0.99,
            clip_range=0.2,
            verbose=1,
        )

    def entrenar(self, total_timesteps: int) -> None:
        """Ejecuta el ciclo de entrenamiento."""
        if not self.exists():
            raise RuntimeError("Modelo no instanciado. Llama a crear_nuevo_modelo primero o carga uno.")
        self.model.learn(total_timesteps=total_timesteps, reset_num_timesteps=False)

    def guardar(self, path: Optional[str | Path] = None) -> None:
        """Guarda el modelo a disco."""
        if not self.exists():
            return
        
        target = Path(path) if path else self.model_path
        if not target:
            raise ValueError("No se especificó ruta para guardar el modelo.")
        
        target.parent.mkdir(parents=True, exist_ok=True)
        self.model.save(target)
