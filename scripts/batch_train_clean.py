import os
import subprocess
from pathlib import Path
import json

def prepare_data():
    history_path = Path("data/historial_caidas.jsonl")
    if not history_path.exists():
        print("Error: No se encuentra historial_caidas.jsonl")
        return False
        
    with open(history_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    
    total = len(lines)
    if total < 600:
        print("Error: No hay suficientes datos para dejar 500 fuera.")
        return False
        
    train_lines = lines[:-500]
    test_lines = lines[-500:]
    
    print(f"Total rondas: {total}")
    print(f"Rondas para entrenamiento: {len(train_lines)}")
    print(f"Rondas para examen ciego: {len(test_lines)}")
    
    with open("data/historial_entrenamiento.jsonl", 'w', encoding='utf-8') as f:
        f.writelines(train_lines)
    
    with open("data/historial_blind_test.jsonl", 'w', encoding='utf-8') as f:
        f.writelines(test_lines)
    return True

def train_all():
    models_dir = Path("models")
    output_dir = Path("models/test_limpio")
    output_dir.mkdir(parents=True, exist_ok=True)
    
    model_files = list(models_dir.glob("*.zip"))
    python_exe = r".\venv\Scripts\python.exe"
    
    # Backup temporal para que train.py use el archivo de entrenamiento
    backup_path = Path("data/historial_caidas_ORIGINAL.jsonl")
    main_path = Path("data/historial_caidas.jsonl")
    train_path = Path("data/historial_entrenamiento.jsonl")
    
    print("\n--- INICIANDO ENTRENAMIENTO MASIVO LIMPIO ---")
    
    if main_path.exists():
        os.rename(main_path, backup_path)
    os.rename(train_path, main_path)
    
    try:
        for m_file in model_files:
            # Saltamos modelos que ya son fine-tuned o temporales
            if "ft_" in m_file.name or "test_limpio" in str(m_file): 
                continue
            
            output_name = output_dir / f"clean_{m_file.name}"
            print(f"\n>>> Entrenando modelo LIMPIO: {m_file.name}")
            
            cmd = [
                python_exe, "train.py",
                "--fase", "real",
                "--modelo", str(m_file),
                "--steps", "30000",
                "--output", str(output_name)
            ]
            subprocess.run(cmd)
    finally:
        # Restaurar archivos originales pase lo que pase
        if main_path.exists():
            os.remove(main_path)
        os.rename(backup_path, main_path)
        print("\n--- PROCESO COMPLETADO Y ARCHIVOS RESTAURADOS ---")

if __name__ == "__main__":
    if prepare_data():
        train_all()
