"""
Exportador de datos.

Permite convertir el buffer de experiencias (JSONL) en un archivo CSV 
para análisis externo en Excel, R, Pandas, etc.
"""

from __future__ import annotations

import csv
import argparse
from pathlib import Path

from src.data.collector import cargar_buffer

def exportar_a_csv(jsonl_path: Path, csv_path: Path) -> None:
    """Convierte el historial JSONL a un CSV plano."""
    registros = cargar_buffer(jsonl_path)
    if not registros:
        print(f"⚠️ No hay registros en {jsonl_path}")
        return

    # Extraer todas las columnas posibles
    # Aplanamos el diccionario 'estado_previo' y 'accion_tomada'
    
    # Obtener todas las keys del estado de la primera fila
    estado_keys = list(registros[0].get("estado_previo", {}).keys())
    
    headers = [
        "timestamp", "sesion_id", "resultado", "reward", 
        "bankroll_antes", "bankroll_despues"
    ]
    
    # Agregar prefijos para evitar colisiones
    for k in estado_keys:
        headers.append(f"estado_{k}")
        
    headers.extend(["accion_total_pct", "accion_skip"])
    
    try:
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        with open(csv_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=headers, extrasaction='ignore')
            writer.writeheader()
            
            for r in registros:
                row = {
                    "timestamp": r.get("timestamp", ""),
                    "sesion_id": r.get("sesion_id", ""),
                    "resultado": r.get("resultado", ""),
                    "reward": r.get("reward", 0.0),
                    "bankroll_antes": r.get("bankroll_antes", 0.0),
                    "bankroll_despues": r.get("bankroll_despues", 0.0),
                }
                
                # Aplanar estado
                estado = r.get("estado_previo", {})
                for k in estado_keys:
                    row[f"estado_{k}"] = estado.get(k, 0.0)
                    
                # Extraer resumen de accion
                accion = r.get("accion_tomada", {})
                if isinstance(accion, dict):
                    row["accion_total_pct"] = accion.get("total_pct", 0.0)
                    row["accion_skip"] = accion.get("skip_round", False)
                
                writer.writerow(row)
                
        print(f"✅ Exportado exitosamente a: {csv_path}")
        print(f"📊 Total de registros: {len(registros)}")
        
    except Exception as e:
        print(f"❌ Error al exportar: {e}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Exporta el buffer JSONL a CSV")
    parser.add_argument("--jsonl", type=str, default="data/experience_buffer.jsonl", help="Ruta al archivo JSONL")
    parser.add_argument("--csv", type=str, default="data/export.csv", help="Ruta de salida del CSV")
    
    args = parser.parse_args()
    
    exportar_a_csv(Path(args.jsonl), Path(args.csv))
