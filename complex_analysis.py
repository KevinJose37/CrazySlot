import pandas as pd
import json
from datetime import datetime, timedelta
import matplotlib.pyplot as plt
from pathlib import Path

def load_jsonl(path):
    data = []
    if not Path(path).exists():
        return pd.DataFrame()
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            if line.strip():
                try:
                    data.append(json.loads(line))
                except:
                    continue
    return pd.DataFrame(data)

def analyze():
    print("Cargando datos...")
    df_exp = load_jsonl('data/experience_buffer.jsonl')
    df_hist = load_jsonl('data/historial_caidas.jsonl')

    if df_exp.empty or df_hist.empty:
        print("Error: No se encontraron datos suficientes.")
        return

    # Convertir timestamps
    df_exp['timestamp'] = pd.to_datetime(df_exp['timestamp'])
    df_hist['ts'] = pd.to_datetime(df_hist['ts'])
    
    # Ordenar historial para búsqueda eficiente
    df_hist = df_hist.sort_values('ts')

    # Agrupar por sesión
    sessions = []
    
    for ses_id, group in df_exp.groupby('sesion_id'):
        group = group.sort_values('timestamp')
        start_time = group['timestamp'].min()
        end_time = group['timestamp'].max()
        
        # PnL y Bankroll
        initial_br = group['bankroll_antes'].iloc[0]
        final_br = group['bankroll_despues'].iloc[-1]
        pnl = final_br - initial_br
        
        # Winrate (rondas con reward > 0)
        total_rounds = len(group)
        wins = len(group[group['reward'] > 0.01]) # 0.01 es el reward base de skip en algunos modelos? 
        # Ajustamos: si reward > 0.01 (asumiendo que 0.01 es el reward neutro o skip pequeño)
        # O mejor, si bankroll_despues > bankroll_antes
        wins_real = len(group[group['bankroll_despues'] > group['bankroll_antes']])
        
        # Calcular historial disponible al inicio de la sesión
        hist_before = df_hist[df_hist['ts'] < start_time]
        hist_count = len(hist_before)
        
        if hist_count > 0:
            hist_duration_hours = (start_time - hist_before['ts'].min()).total_seconds() / 3600
        else:
            hist_duration_hours = 0
            
        sessions.append({
            'sesion_id': ses_id,
            'start_time': start_time,
            'day': start_time.strftime('%Y-%m-%d'),
            'hour': start_time.hour,
            'pnl': pnl,
            'rounds': total_rounds,
            'wins': wins_real,
            'win_rate': (wins_real / total_rounds) * 100 if total_rounds > 0 else 0,
            'hist_count': hist_count,
            'hist_hours': hist_duration_hours,
            'max_pnl_peak': (group['bankroll_despues'] - initial_br).max()
        })

    df_ses = pd.DataFrame(sessions).sort_values('start_time')

    print("\n=== RESUMEN GLOBAL DE SESIONES ===")
    print(f"Total Sesiones: {len(df_ses)}")
    print(f"Total PnL: ${df_ses['pnl'].sum():,.2f}")
    print(f"Promedio PnL por sesión: ${df_ses['pnl'].mean():,.2f}")
    print(f"Mejor sesión: ${df_ses['pnl'].max():,.2f}")
    print(f"Peor sesión: ${df_ses['pnl'].min():,.2f}")

    # Análisis de Rachas de Sesiones
    df_ses['is_win'] = df_ses['pnl'] > 0
    df_ses['streak_id'] = (df_ses['is_win'] != df_ses['is_win'].shift()).cumsum()
    streaks = df_ses.groupby('streak_id').agg(
        is_win=('is_win', 'first'),
        length=('is_win', 'count'),
        total_pnl=('pnl', 'sum'),
        start_time=('start_time', 'first')
    )
    
    win_streaks = streaks[streaks['is_win']]
    if not win_streaks.empty:
        longest_win_streak = win_streaks.sort_values('length', ascending=False).iloc[0]
        print(f"\nRacha más larga de SESIONES ganadoras: {longest_win_streak['length']} sesiones")
        print(f"  - Iniciada el: {longest_win_streak['start_time']}")
        print(f"  - PnL total en la racha: ${longest_win_streak['total_pnl']:,.2f}")
    
    # Análisis de Rachas de Rondas (Global)
    df_exp['is_win'] = df_exp['bankroll_despues'] > df_exp['bankroll_antes']
    df_exp['round_streak_id'] = (df_exp['is_win'] != df_exp['is_win'].shift()).cumsum()
    round_streaks = df_exp.groupby('round_streak_id').agg(
        is_win=('is_win', 'first'),
        length=('is_win', 'count'),
        timestamp=('timestamp', 'first')
    )
    win_round_streaks = round_streaks[round_streaks['is_win']]
    if not win_round_streaks.empty:
        longest_round_win_streak = win_round_streaks.sort_values('length', ascending=False).iloc[0]
        print(f"Racha más larga de RONDAS ganadoras: {longest_round_win_streak['length']} rondas")

    # Análisis por Horas
    hourly = df_ses.groupby('hour')['pnl'].sum()
    print("\n=== PnL POR HORA DEL DÍA ===")
    print(hourly.to_string())

    # Análisis de Historial vs Rendimiento
    print("\n=== CORRELACIÓN HISTORIAL VS RENDIMIENTO ===")
    # Dividir en cuartiles de historial
    df_ses['hist_bin'] = pd.qcut(df_ses['hist_count'], q=min(4, len(df_ses)), duplicates='drop')
    hist_perf = df_ses.groupby('hist_bin', observed=False).agg({
        'pnl': 'mean',
        'win_rate': 'mean',
        'sesion_id': 'count'
    }).rename(columns={'pnl': 'PnL Promedio', 'win_rate': 'Winrate Promedio', 'sesion_id': 'Num Sesiones'})
    print(hist_perf)

    # El punto del usuario: "cuántas horas de historial es necesario para replicar ese winrate"
    print("\n--- Rendimiento en las primeras 5 sesiones (Historial corto) ---")
    print(df_ses.head(5)[['sesion_id', 'hist_hours', 'pnl', 'win_rate']])
    
    print("\n--- Rendimiento en las últimas 5 sesiones (Historial largo) ---")
    print(df_ses.tail(5)[['sesion_id', 'hist_hours', 'pnl', 'win_rate']])

    # Guardar reporte detallado
    df_ses.to_csv('data/reporte_detallado_sesiones.csv', index=False)
    print("\nReporte detallado guardado en: data/reporte_detallado_sesiones.csv")

if __name__ == "__main__":
    analyze()
