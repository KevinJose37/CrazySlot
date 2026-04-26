"""
Script principal de entrenamiento (PPO)

Permite simular rondas para pre-entrenar al agente o hacer fine-tuning
con el buffer de experiencias reales.

Ventana de historial
--------------------
  --ventana  N         Usa solo las últimas N rondas (descarta historial viejo)
  --skip-first N       Descarta las primeras N rondas del historial
  --desde  IDX         Slice desde el índice IDX (0-based)
  --hasta  IDX         Slice hasta el índice IDX (0-based, excluido)
  (sin argumento)      Usa todo el historial disponible

Prioridad: --desde/--hasta > --ventana > --skip-first > todo

Ejemplos
--------
  # Nuevos modelos frescos con solo las últimas 100 rondas
  python train.py --fase real --ventana 100 --steps 10000

  # Descartar las primeras 800 rondas (historial donde el modelo era malo)
  python train.py --fase real --skip-first 800 --steps 10000

  # Slice exacto: rondas 300 a 600
  python train.py --fase real --desde 300 --hasta 600 --steps 10000

  # Fine-tuning de modelo existente con ventana fresca
  python train.py --fase real --modelo models/mi_modelo.zip --ventana 200 --steps 5000
"""

import argparse
from pathlib import Path
import time


# ─── Argumentos ──────────────────────────────────────────────────────────────

def parse_args():
    parser = argparse.ArgumentParser(
        description="Entrenar Agente Crazy Time RL",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    # Básicos
    parser.add_argument("--fase",      type=str, choices=["simulacion", "real"],
                        default="simulacion",
                        help="Fuente: simulacion (generada) | real (historial_caidas.jsonl)")
    parser.add_argument("--steps",     type=int, default=10000,
                        help="Pasos PPO de entrenamiento (default: 10000)")
    parser.add_argument("--perfil",    type=str, default="moderado",
                        help="Perfil de riesgo: conservador | moderado | agresivo")
    parser.add_argument("--seed",      type=int, default=42)
    parser.add_argument("--modelo",    type=str, default=None,
                        help="Ruta a .zip existente para fine-tuning")
    parser.add_argument("--output",    type=str, default=None,
                        help="Ruta de salida del modelo entrenado")

    # Ventana de historial
    parser.add_argument("--ventana",    type=int, default=None,
                        help="Usar solo las últimas N rondas del historial")
    parser.add_argument("--skip-first", type=int, default=None, dest="skip_first",
                        help="Descartar las primeras N rondas del historial")
    parser.add_argument("--desde",      type=int, default=None,
                        help="Índice de inicio del slice de historial (0-based)")
    parser.add_argument("--hasta",      type=int, default=None,
                        help="Índice de fin del slice de historial (0-based, excluido)")

    # Compat. legado
    parser.add_argument("--n_history",  type=int, default=None,
                        help="[Obsoleto] Alias de --ventana")

    return parser.parse_args()


# ─── Lógica de ventana ───────────────────────────────────────────────────────

def resolver_ventana(args, total: int) -> tuple:
    """
    Devuelve (inicio, fin) para indexar historial[inicio:fin].
    Prioridad: --desde/--hasta > --ventana/--n_history > --skip-first > todo
    """
    ventana = args.ventana or args.n_history  # compat. legado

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

    # Sanity
    inicio = max(0, min(inicio, total))
    fin    = max(inicio, min(fin, total))
    return inicio, fin


# ─── Entrenamiento ───────────────────────────────────────────────────────────

def train():
    try:
        from stable_baselines3 import PPO  # noqa: F401 — solo para verificar instalación
    except ImportError:
        print("Error: stable-baselines3 no está instalado.")
        print("Ejecuta: pip install stable-baselines3 gymnasium")
        return

    from src.env.crazytime_env import CrazyTimeEnv
    from src.agent.ppo_agent import CrazyTimeAgent

    args = parse_args()

    # ── Autogenerar ruta de salida ──────────────────────────────────────────
    if not args.output:
        ts = int(time.time())
        if args.modelo:
            base = Path(args.modelo).stem
            args.output = f"models/{base}_ft_{ts}.zip"
        else:
            args.output = f"models/crazytime_ppo_{ts}.zip"

    print(f"\n{'='*60}")
    print(f"  Entrenamiento Crazy Time RL")
    print(f"{'='*60}")
    print(f"  Fase    : {args.fase}")
    print(f"  Pasos   : {args.steps}")
    print(f"  Perfil  : {args.perfil}")
    print(f"  Output  : {args.output}")

    # ── Cargar y cortar historial (solo fase=real) ──────────────────────────
    historial_real = None

    if args.fase == "real":
        from src.data.ingester import cargar_historial

        hist_path = Path("data/historial_caidas.jsonl")
        registros  = cargar_historial(hist_path)
        total      = len(registros)

        inicio, fin = resolver_ventana(args, total)
        slice_reg   = registros[inicio:fin]
        historial_real = [r["resultado"] for r in slice_reg]

        print(f"\n  Historial total      : {total} rondas")
        print(f"  Ventana seleccionada : [{inicio} → {fin}) = {len(historial_real)} rondas")

        # Descripción legible de la ventana
        ventana_desc = "historial completo"
        if args.desde is not None or args.hasta is not None:
            ventana_desc = f"slice [{args.desde or 0}:{args.hasta or total}]"
        elif args.ventana or args.n_history:
            ventana_desc = f"últimas {len(historial_real)} rondas"
        elif args.skip_first is not None:
            ventana_desc = f"descartando primeras {args.skip_first} rondas"
        print(f"  Modo               : {ventana_desc}")

        if not historial_real:
            print("\n  ⚠️  La ventana quedó vacía. Revisa --desde/--hasta/--ventana/--skip-first.")
            return

    # ── Fábrica de entorno ──────────────────────────────────────────────────
    def make_env():
        if args.fase == "real" and historial_real:
            return CrazyTimeEnv(
                bankroll_inicial=100_000,
                perfil=args.perfil,
                historical_data=historial_real,
            )
        return CrazyTimeEnv(bankroll_inicial=100_000, perfil=args.perfil)

    # ── Inicializar agente ──────────────────────────────────────────────────
    agente = CrazyTimeAgent(args.modelo)

    if not agente.exists():
        print("\n  Creando nuevo modelo PPO desde cero...")
        agente.crear_nuevo_modelo(make_env)
    else:
        print(f"\n  Modelo cargado: {args.modelo}")
        from stable_baselines3.common.env_util import make_vec_env
        vec_env = make_vec_env(make_env, n_envs=4)
        agente.model.set_env(vec_env)

    # ── Entrenar ────────────────────────────────────────────────────────────
    print(f"\n  Iniciando {args.steps} pasos de entrenamiento...\n")
    t_start = time.time()
    try:
        agente.entrenar(total_timesteps=args.steps)
    except KeyboardInterrupt:
        print("\n  Entrenamiento interrumpido por el usuario.")

    t_end = time.time()
    print(f"\n  Tiempo: {t_end - t_start:.2f}s")

    # ── Guardar ─────────────────────────────────────────────────────────────
    out_path = Path(args.output)
    agente.guardar(out_path)
    print(f"  Modelo guardado en: {out_path}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    train()
