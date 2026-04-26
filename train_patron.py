"""
train_patron.py
================
Script de entrenamiento del modelo "patrón" (PPO + features estadísticas).

Usa CrazyTimeEnvPatron en lugar de CrazyTimeEnv.
El estado tiene 46 dimensiones: 36 base + 10 de patrón.

Los modelos generados son INCOMPATIBLES con advisor.py estándar.
Para usarlos, arranca el advisor con --modelo-patron.

Ejemplos:
  # Desde cero con datos reales, ventana de patrón 50
  python train_patron.py --fase real --ventana 300 --steps 15000

  # Fine-tuning de un modelo patrón existente
  python train_patron.py --fase real --modelo models/patron_v1.zip --ventana 300 --steps 5000

  # Solo simulación (sin historial real)
  python train_patron.py --fase simulacion --steps 20000
"""

import argparse
import time
from pathlib import Path


# ─── Argumentos ──────────────────────────────────────────────────────────────

def parse_args():
    p = argparse.ArgumentParser(
        description="Entrenar modelo PPO con features de patrón estadístico",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    # Básicos
    p.add_argument("--fase",            type=str, choices=["simulacion", "real"],
                   default="simulacion",
                   help="Fuente: simulacion | real (historial_caidas.jsonl)")
    p.add_argument("--steps",           type=int, default=15000,
                   help="Pasos PPO (default: 15000)")
    p.add_argument("--perfil",          type=str, default="moderado",
                   help="Perfil de riesgo: conservador | moderado | agresivo")
    p.add_argument("--seed",            type=int, default=42)
    p.add_argument("--modelo",          type=str, default=None,
                   help="Ruta a modelo .zip existente para fine-tuning")
    p.add_argument("--output",          type=str, default=None,
                   help="Ruta de salida. Si no se especifica, se autogenera.")

    # Ventana de historial (idéntico a train.py)
    p.add_argument("--ventana",         type=int, default=None,
                   help="Últimas N rondas del historial (descarta historial viejo)")
    p.add_argument("--skip-first",      type=int, default=None, dest="skip_first",
                   help="Descartar primeras N rondas")
    p.add_argument("--desde",           type=int, default=None,
                   help="Índice de inicio del slice")
    p.add_argument("--hasta",           type=int, default=None,
                   help="Índice de fin del slice")

    # Config específica del patrón
    p.add_argument("--ventana-patron",  type=int, default=50, dest="ventana_patron",
                   help="Rondas para calcular el patrón en cada step (default: 50)")

    return p.parse_args()


# ─── Ventana de historial (igual que train.py) ───────────────────────────────

def resolver_ventana(args, total: int) -> tuple:
    ventana = args.ventana
    if args.desde is not None or args.hasta is not None:
        inicio = args.desde if args.desde is not None else 0
        fin    = args.hasta if args.hasta is not None else total
    elif ventana is not None:
        inicio = max(0, total - ventana)
        fin    = total
    elif args.skip_first is not None:
        inicio = min(args.skip_first, total)
        fin    = total
    else:
        inicio = 0
        fin    = total
    inicio = max(0, min(inicio, total))
    fin    = max(inicio, min(fin, total))
    return inicio, fin


# ─── Entrenamiento ───────────────────────────────────────────────────────────

def train():
    try:
        from stable_baselines3 import PPO
        from stable_baselines3.common.env_util import make_vec_env
    except ImportError:
        print("Error: stable-baselines3 no está instalado.")
        print("Ejecuta: pip install stable-baselines3 gymnasium")
        return

    from src.env.crazytime_env_patron import CrazyTimeEnvPatron, STATE_DIM_PATRON
    from src.features.patron_features import PATRON_FEATURE_DIM

    args = parse_args()

    # Autogenerar output
    if not args.output:
        ts = int(time.time())
        if args.modelo:
            base = Path(args.modelo).stem
            args.output = f"models/{base}_patron_{ts}.zip"
        else:
            args.output = f"models/patron_ppo_{ts}.zip"

    print(f"\n{'='*62}")
    print(f"  Entrenamiento PATRÓN — Crazy Time RL")
    print(f"{'='*62}")
    print(f"  Fase            : {args.fase}")
    print(f"  Pasos           : {args.steps}")
    print(f"  Perfil          : {args.perfil}")
    print(f"  Ventana patrón  : {args.ventana_patron} rondas")
    print(f"  Estado total    : {STATE_DIM_PATRON}d (36 base + {PATRON_FEATURE_DIM} patrón)")
    print(f"  Output          : {args.output}")

    # ── Cargar historial ─────────────────────────────────────────────────
    historial_real = None

    if args.fase == "real":
        from src.data.ingester import cargar_historial

        hist_path = Path("data/historial_caidas.jsonl")
        registros = cargar_historial(hist_path)
        total     = len(registros)
        inicio, fin = resolver_ventana(args, total)
        slice_reg   = registros[inicio:fin]
        historial_real = [r["resultado"] for r in slice_reg]

        print(f"\n  Historial total      : {total} rondas")
        print(f"  Ventana seleccionada : [{inicio} → {fin}) = {len(historial_real)} rondas")

        if not historial_real:
            print("\n  La ventana quedó vacía. Revisa --desde/--hasta/--ventana.")
            return

    # ── Fábrica de entorno ───────────────────────────────────────────────
    vp = args.ventana_patron

    def make_env():
        return CrazyTimeEnvPatron(
            bankroll_inicial=100_000,
            perfil=args.perfil,
            historical_data=historial_real,
            ventana_patron=vp,
        )

    # ── Inicializar modelo ───────────────────────────────────────────────
    if args.modelo and Path(args.modelo).exists():
        print(f"\n  Cargando modelo patrón: {args.modelo}")
        model = PPO.load(args.modelo)
        vec_env = make_vec_env(make_env, n_envs=4)
        model.set_env(vec_env)
        print(f"  Observación del modelo: {model.observation_space.shape}")
        # Verificar compatibilidad de dimensiones
        if model.observation_space.shape[0] != STATE_DIM_PATRON:
            print(f"\n  AVISO: el modelo tiene {model.observation_space.shape[0]}d "
                  f"pero el entorno tiene {STATE_DIM_PATRON}d.")
            print(f"  Creando modelo nuevo desde cero con {STATE_DIM_PATRON}d...")
            model = PPO(
                "MlpPolicy",
                make_vec_env(make_env, n_envs=4),
                learning_rate=3e-4,
                n_steps=2048,
                batch_size=64,
                n_epochs=10,
                gamma=0.99,
                clip_range=0.2,
                verbose=1,
            )
    else:
        print(f"\n  Creando nuevo modelo PPO desde cero ({STATE_DIM_PATRON}d)...")
        model = PPO(
            "MlpPolicy",
            make_vec_env(make_env, n_envs=4),
            learning_rate=3e-4,
            n_steps=2048,
            batch_size=64,
            n_epochs=10,
            gamma=0.99,
            clip_range=0.2,
            verbose=1,
        )

    # ── Entrenar ─────────────────────────────────────────────────────────
    print(f"\n  Entrenando {args.steps} pasos...\n")
    t_start = time.time()
    try:
        model.learn(total_timesteps=args.steps, reset_num_timesteps=False)
    except KeyboardInterrupt:
        print("\n  Entrenamiento interrumpido.")

    t_end = time.time()
    print(f"\n  Tiempo: {t_end - t_start:.2f}s")

    # ── Guardar ──────────────────────────────────────────────────────────
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    model.save(out_path)
    print(f"  Modelo patrón guardado en: {out_path}")
    print(f"\n  Para usarlo en el fantasma:")
    print(f"  python advisor.py --perfil {args.perfil} --bankroll 200000 "
          f"--bankroll-fantasma 200000 --auto --modelo-patron {out_path}")
    print(f"{'='*62}\n")


if __name__ == "__main__":
    train()
