"""
Utilidad para reportar estadísticas de la última sesión.
"""

from pathlib import Path
import json
import os
import glob
from typing import Dict, Any

def generar_reporte(sesiones_dir: Path = Path("data/sessions/")) -> None:
    if not sesiones_dir.exists():
        print(f"❌ Directorio no encontrado: {sesiones_dir}")
        return
        
    archivos = glob.glob(str(sesiones_dir / "*.jsonl"))
    if not archivos:
        print("❌ No hay sesiones registradas.")
        return
        
    # Obtener el más reciente
    ultimo_archivo = max(archivos, key=os.path.getmtime)
    
    print(f"📊 Generando reporte para: {Path(ultimo_archivo).name}")
    print("=" * 40)
    
    inicio: Dict[str, Any] = {}
    fin: Dict[str, Any] = {}
    
    with open(ultimo_archivo, "r", encoding="utf-8") as f:
        for linea in f:
            try:
                data = json.loads(linea.strip())
                if data.get("tipo") == "inicio_sesion":
                    inicio = data
                elif data.get("tipo") == "fin_sesion":
                    fin = data
            except:
                pass
                
    if not inicio:
        print("❌ Archivo de sesión corrupto o incompleto.")
        return
        
    print(f"ID Sesión:       {inicio.get('sesion_id')}")
    print(f"Perfil:          {inicio.get('perfil')}")
    print(f"Bankroll Inicial: ${inicio.get('bankroll_inicial', 0):,.0f}")
    
    if fin:
        print(f"Bankroll Final:   ${fin.get('bankroll_final', 0):,.0f}")
        print(f"Rondas Jugadas:   {fin.get('rondas', 0)}")
        pnl = fin.get('pnl', 0)
        pnl_str = f"+${pnl:,.0f}" if pnl >= 0 else f"-${abs(pnl):,.0f}"
        print(f"P&L Neto:         {pnl_str}")
        print(f"ROI:              {fin.get('roi_pct', 0)}%")
    else:
        print("⚠️ La sesión parece no haber cerrado correctamente (forzada).")

if __name__ == "__main__":
    generar_reporte()
