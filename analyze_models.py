import json
from collections import defaultdict
import statistics

def analyze_performance(filepath):
    models = defaultdict(lambda: {'pnl_fantasma': [], 'winrate_fantasma': [], 'rondas_jugadas': [], 'bankruptcies': 0, 'sessions': 0})
    
    with open(filepath, 'r') as f:
        for line in f:
            if not line.strip():
                continue
            try:
                data = json.loads(line.strip())
                model = data['modelo_usado']
                pnl = data.get('pnl_fantasma', 0)
                winrate = data.get('winrate_fantasma', 0)
                rondas = data.get('rondas_jugadas', 0)
                
                models[model]['pnl_fantasma'].append(pnl)
                models[model]['winrate_fantasma'].append(winrate)
                models[model]['rondas_jugadas'].append(rondas)
                models[model]['sessions'] += 1
                
                # Consider bankruptcy if pnl is exactly or very close to -200000 (initial bankroll)
                if pnl <= -199000:
                    models[model]['bankruptcies'] += 1
                    
            except json.JSONDecodeError:
                pass

    print("=== Análisis de Rendimiento de Modelos ===\n")
    
    best_model = None
    best_avg_pnl = float('-inf')

    for model, stats in models.items():
        avg_pnl = statistics.mean(stats['pnl_fantasma']) if stats['pnl_fantasma'] else 0
        total_pnl = sum(stats['pnl_fantasma'])
        avg_winrate = statistics.mean(stats['winrate_fantasma']) if stats['winrate_fantasma'] else 0
        total_rondas = sum(stats['rondas_jugadas'])
        bankruptcies = stats['bankruptcies']
        sessions = stats['sessions']
        
        print(f"Modelo: {model}")
        print(f"  - Sesiones analizadas: {sessions}")
        print(f"  - Rondas jugadas (total): {total_rondas}")
        print(f"  - PnL Fantasma Total: ${total_pnl:,.2f}")
        print(f"  - PnL Fantasma Promedio por sesión: ${avg_pnl:,.2f}")
        print(f"  - Winrate Fantasma Promedio: {avg_winrate:.2f}%")
        print(f"  - Quiebras (Bankruptcies): {bankruptcies} ({(bankruptcies/sessions)*100:.1f}% de las sesiones)")
        print("-" * 40)
        
        if avg_pnl > best_avg_pnl:
            best_avg_pnl = avg_pnl
            best_model = model

    print(f"\nModelo Recomendado: {best_model} (basado en PnL Promedio: ${best_avg_pnl:,.2f})")

if __name__ == '__main__':
    analyze_performance('data/model_performance.jsonl')
