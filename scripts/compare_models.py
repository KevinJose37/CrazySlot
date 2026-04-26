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
    print(f"Testing: {name[:40]:<40}...", end=" ", flush=True)
    
    try:
        # Usamos un bankroll de 1,000,000 para que se note el PnL
        env = CrazyTimeEnv(bankroll_inicial=1000000.0, historical_data=history_data)
        model = PPO.load(model_path)
        
        obs, _ = env.reset()
        done = False
        truncated = False
        
        wins = 0
        losses = 0
        
        while not (done or truncated):
            action, _states = model.predict(obs, deterministic=True)
            obs, reward, done, truncated, info = env.step(action)
            
            if info["ganancia_neta"] > 0:
                wins += 1
            elif info["ganancia_neta"] < 0:
                losses += 1
                
        pnl = env.bankroll - env.bankroll_inicial
        pnl_pct = (pnl / env.bankroll_inicial) * 100
        wr = (wins / (wins + losses)) * 100 if (wins + losses) > 0 else 0
        
        print(f"Done. PnL: {pnl_pct:+.2f}%")
        
        return {
            "name": name,
            "filename": model_path.name,
            "pnl": pnl,
            "pnl_pct": pnl_pct,
            "wr": wr,
            "rondas": env.rondas_jugadas
        }
    except Exception as e:
        print(f"Error testing {name}: {e}")
        return None

def main():
    history_path = Path("data/historial_caidas.jsonl")
    if not history_path.exists():
        print(f"Error: No se encuentra el historial en {history_path}")
        return

    all_results = get_resultados(history_path)
    
    # Probar en los últimos 300 resultados (el meta actual)
    test_data = all_results[-300:]
    print(f"--- COMPARACION DE TODOS LOS MODELOS ({len(test_data)} rondas) ---")
    
    models_dir = Path("models")
    model_files = list(models_dir.glob("*.zip"))
    
    results = []
    for m_file in model_files:
        res = run_backtest(m_file, test_data, m_file.stem)
        if res:
            results.append(res)
    
    # Ordenar por PnL (de mejor a peor)
    results.sort(key=lambda x: x["pnl"], reverse=True)
    
    print("\n" + "="*85)
    print(f"{'RANK':<5} | {'MODELO':<45} | {'PnL %':<10} | {'WIN RATE':<10}")
    print("-" * 85)
    
    for i, res in enumerate(results, 1):
        status = "[+]" if res["pnl"] > 0 else "[-]"
        print(f"{i:<5} | {res['name'][:45]:<45} | {res['pnl_pct']:>+9.2f}% | {res['wr']:>8.1f}%  {status}")
    
    print("="*85)
    
    if results:
        winner = results[0]
        print(f"\n GANADOR ABSOLUTO: {winner['name']}")
        print(f"Recomendacion: Usa este modelo en config.yaml")

if __name__ == "__main__":
    main()
