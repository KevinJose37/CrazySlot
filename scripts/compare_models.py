import sys
sys.path.append('.')
import json
from pathlib import Path
import numpy as np
from stable_baselines3 import PPO
from src.env.crazytime_env import CrazyTimeEnv
from src.data.ingester import get_resultados
from src.constants import SIMBOLOS

def run_backtest(model_path, history_data, name="Model"):
    print(f"\n--- Testing {name} ({model_path}) ---")
    
    # Usamos un bankroll de 1,000,000 para que se note el PnL
    env = CrazyTimeEnv(bankroll_inicial=1000000.0, historical_data=history_data)
    model = PPO.load(model_path)
    
    obs, _ = env.reset()
    done = False
    truncated = False
    
    total_reward = 0
    wins = 0
    losses = 0
    
    while not (done or truncated):
        action, _states = model.predict(obs, deterministic=True)
        obs, reward, done, truncated, info = env.step(action)
        
        total_reward += reward
        if info["ganancia_neta"] > 0:
            wins += 1
        elif info["ganancia_neta"] < 0:
            losses += 1
            
    pnl = env.bankroll - env.bankroll_inicial
    pnl_pct = (pnl / env.bankroll_inicial) * 100
    wr = (wins / (wins + losses)) * 100 if (wins + losses) > 0 else 0
    
    print(f"Resultados Finales:")
    print(f"  PnL: ${pnl:,.0f} ({pnl_pct:+.2f}%)")
    print(f"  Win Rate: {wr:.1f}% ({wins}W / {losses}L)")
    print(f"  Rondas Jugadas: {env.rondas_jugadas}")
    print(f"  Bankroll Final: ${env.bankroll:,.0f}")
    
    return {
        "name": name,
        "pnl": pnl,
        "pnl_pct": pnl_pct,
        "wr": wr,
        "rondas": env.rondas_jugadas
    }

def main():
    history_path = Path("data/historial_caidas.jsonl")
    all_results = get_resultados(history_path)
    
    # Probar en los últimos 300 resultados (el meta actual)
    test_data = all_results[-300:]
    print(f"Cargadas {len(test_data)} rondas de historial para el test.")
    
    results = []
    
    # Test V1 Adapted
    if Path("models/v1_adapted.zip").exists():
        results.append(run_backtest("models/v1_adapted.zip", test_data, "V1 Adapted (God v1 Base)"))
    
    # Test V2 Adapted
    if Path("models/v2_adapted.zip").exists():
        results.append(run_backtest("models/v2_adapted.zip", test_data, "V2 Adapted (God v2 Base)"))

    # Comparación
    if len(results) == 2:
        print("\n" + "="*30)
        print("GANADOR:")
        winner = max(results, key=lambda x: x["pnl"])
        print(f"El modelo {winner['name']} es el ganador con PnL de {winner['pnl_pct']:+.2f}%")
        print("="*30)

if __name__ == "__main__":
    main()
