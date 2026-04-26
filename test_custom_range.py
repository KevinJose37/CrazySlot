import sys
from pathlib import Path
sys.path.append('.')

from scripts.compare_models import run_backtest
from src.data.ingester import get_resultados

def test_custom_range():
    history_path = Path("data/historial_caidas.jsonl")
    if not history_path.exists():
        print(f"Error: No se encuentra el historial en {history_path}")
        return

    all_results = get_resultados(history_path)
    
    # Lineas 1649 hasta 2167 inclusive (indices 1648 a 2167 en python para incluir 2167)
    test_data = all_results[1648:2167]
    
    print(f"--- TEST DE EFICIENCIA (Líneas 1649 a 2167) ---")
    print(f"Total de rondas en test: {len(test_data)}")
    
    # Probar solo los dos modelos actuales
    models_to_test = [
        Path("models/v1_adapted.zip"),
        Path("models/crazytime_ppo_v1_god_v1.zip")
    ]
    
    results = []
    for m_file in models_to_test:
        if m_file.exists():
            res = run_backtest(m_file, test_data, m_file.stem)
            if res:
                results.append(res)
        else:
            print(f"Modelo no encontrado: {m_file}")
            
    # Ordenar por PnL
    results.sort(key=lambda x: x["pnl"], reverse=True)
    
    print("\n" + "="*85)
    print(f"{'RANK':<5} | {'MODELO':<45} | {'PnL %':<10} | {'WIN RATE':<10}")
    print("-" * 85)
    
    for i, res in enumerate(results, 1):
        status = "[+]" if res["pnl"] > 0 else "[-]"
        print(f"{i:<5} | {res['name'][:45]:<45} | {res['pnl_pct']:>+9.2f}% | {res['wr']:>8.1f}%  {status}")
    
    print("="*85)

if __name__ == "__main__":
    test_custom_range()
