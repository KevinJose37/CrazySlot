"""
Script principal de entrenamiento (PPO)

Permite simular rondas para pre-entrenar al agente o hacer fine-tuning
con el buffer de experiencias reales.
"""

import argparse
from pathlib import Path
import os
import time

def parse_args():
    parser = argparse.ArgumentParser(description="Entrenar Agente Crazy Time RL")
    parser.add_argument("--fase", type=str, choices=["simulacion", "real"], default="simulacion")
    parser.add_argument("--steps", type=int, default=10000)
    parser.add_argument("--perfil", type=str, default="moderado")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--modelo", type=str, default=None, help="Cargar modelo existente")
    parser.add_argument("--output", type=str, default=None, help="Ruta de salida. Si no se especifica, se autogenera.")
    parser.add_argument("--n_history", type=int, default=None, help="Cantidad de últimas caídas reales a usar")
    return parser.parse_args()

def train():
    try:
        from stable_baselines3 import PPO
    except ImportError:
        print("Error: stable-baselines3 no está instalado.")
        print("Ejecuta: pip install stable-baselines3 gymnasium")
        return

    from src.env.crazytime_env import CrazyTimeEnv
    from src.agent.ppo_agent import CrazyTimeAgent
    
    args = parse_args()
    
    if not args.output:
        timestamp_hash = int(time.time())
        if args.modelo:
            base_name = Path(args.modelo).stem
            args.output = f"models/{base_name}_ft_{timestamp_hash}.zip"
        else:
            args.output = f"models/crazytime_ppo_{timestamp_hash}.zip"
            

    print(f"Iniciando entrenamiento - Fase: {args.fase}")
    print(f"Pasos: {args.steps} | Perfil: {args.perfil} | Seed: {args.seed}")
    
    # 1. Configurar entorno
    def make_env():
        # Para simulación, usamos CrazyTimeEnv
        # Para fine-tuning real, pasamos historical_data
        if args.fase == "real":
            from src.data.ingester import get_resultados
            from pathlib import Path
            try:
                historial_real = get_resultados(Path("data/historial_caidas.jsonl"), n=args.n_history)
                if args.n_history:
                    print(f"Usando las últimas {len(historial_real)} rondas del historial.")
            except Exception as e:
                print(f"Error cargando historial: {e}. Usando simulación.")
                historial_real = None
            return CrazyTimeEnv(bankroll_inicial=100_000, perfil=args.perfil, historical_data=historial_real)
        else:
            return CrazyTimeEnv(bankroll_inicial=100_000, perfil=args.perfil)
        
    # 2. Inicializar Agente
    agente = CrazyTimeAgent(args.modelo)
    
    if not agente.exists():
        print("Creando nuevo modelo PPO desde cero...")
        agente.crear_nuevo_modelo(make_env)
    else:
        print(f"Modelo {args.modelo} cargado correctamente.")
        # Re-asociar entorno para fine-tuning
        from stable_baselines3.common.env_util import make_vec_env
        vec_env = make_vec_env(make_env, n_envs=4)
        agente.model.set_env(vec_env)
        
    # 3. Entrenar
    t_start = time.time()
    try:
        agente.entrenar(total_timesteps=args.steps)
    except KeyboardInterrupt:
        print("\nEntrenamiento interrumpido por el usuario.")
        
    t_end = time.time()
    print(f"Tiempo de entrenamiento: {t_end - t_start:.2f} segundos.")
    
    # 4. Guardar
    out_path = Path(args.output)
    agente.guardar(out_path)
    print(f"Modelo guardado en: {out_path}")

if __name__ == "__main__":
    train()
