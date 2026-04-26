import sys
sys.path.append('.')
from pathlib import Path
from stable_baselines3 import PPO
from src.env.crazytime_env import CrazyTimeEnv
from src.data.ingester import get_resultados

def run_backtest(model_path, history_data, name="Model"):
    try:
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
            if info["ganancia_neta"] > 0: wins += 1
            elif info["ganancia_neta"] < 0: losses += 1
                
        pnl_pct = ((env.bankroll - env.bankroll_inicial) / env.bankroll_inicial) * 100
        wr = (wins / (wins + losses)) * 100 if (wins + losses) > 0 else 0
        return {"name": name, "pnl": pnl_pct, "wr": wr}
    except Exception as e:
        # print(f"Error en {name}: {e}")
        return None

def main():
    test_path = Path("data/historial_blind_test.jsonl")
    if not test_path.exists():
        print("Error: No se encuentra data/historial_blind_test.jsonl")
        return
        
    test_data = get_resultados(test_path)
    print(f"--- LA GRAN FINAL: TEST LIMPIO (500 rondas desconocidas) ---")
    
    results = []
    
    # 1. Probar los modelos LIMPIOS
    clean_dir = Path("models/test_limpio")
    for m_file in clean_dir.glob("*.zip"):
        res = run_backtest(m_file, test_data, f"CLEAN: {m_file.stem.replace('clean_', '')}")
        if res: results.append(res)
            
    # 2. Probar el modelo ACTUAL (el que sospechamos que tiene ventaja)
    actual = run_backtest(Path("models/v1_adapted.zip"), test_data, "ACTUAL: v1_adapted (Con ventaja)")
    if actual: results.append(actual)
    
    # Ordenar y mostrar
    results.sort(key=lambda x: x["pnl"], reverse=True)
    
    print("\n" + "="*85)
    print(f"{'RANK':<5} | {'MODELO':<50} | {'PnL %':<10} | {'WIN RATE'}")
    print("-" * 85)
    for i, res in enumerate(results, 1):
        status = "[+]" if res["pnl"] > 0 else "[-]"
        print(f"{i:<5} | {res['name'][:50]:<50} | {res['pnl']:>+9.2f}% | {res['wr']:>8.1f}%  {status}")
    print("="*85)
    
    if results:
        winner = results[0]
        print(f"\nEL MEJOR MODELO PREDICTIVO ES: {winner['name']}")
        if "CLEAN" in winner['name']:
            print("ESTO ES GENIAL: El modelo ganó sin conocer los datos. Es talento real.")
        else:
            print("El modelo ACTUAL ganó, posiblemente por tener ventaja de datos previos.")

if __name__ == "__main__":
    main()
