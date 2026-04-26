"""
Advisor — Modo Real (Interactivo).

Entry point para usar el sistema durante el juego en vivo.
Flujo:
 1. Carga historial real de caídas pasadas.
 2. Calcula estado.
 3. Muestra recomendación.
 4. Pide input del resultado de la ronda.
 5. Guarda en historial_caidas.jsonl y experience_buffer.jsonl
 6. Repite.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from src.constants import PERFILES
from src.data.ingester import cargar_historial, agregar_caida, get_resultados
from src.data.preprocessor import build_state
from src.agent.bias_detector import analizar_estado
from src.agent.bankroll_manager import (
    calcular_apuestas,
    calcular_apuestas_fantasma,
    resolver_ganancia_fantasma,
)
from src.agent.ppo_agent import CrazyTimeAgent
from src.data.collector import guardar_experiencia, iniciar_sesion, cerrar_sesion, calcular_reward, registrar_ronda_sesion
from src.ui.advisor_cli import (
    clear_screen, render_header, render_recomendacion,
    render_last_round_status,
    input_resultado_ronda, input_multiplicador, console
)

def run_advisor(
    bankroll_inicial: float,
    perfil: str,
    historial_path: Path,
    buffer_path: Path,
    ventanas: dict,
    auto_mode: bool = False,
    bankroll_fantasma_inicial: float = 50000.0,
    stop_after: int = 0,
):
    if perfil not in PERFILES:
        console.print(f"[red]❌ Perfil '{perfil}' no existe.[/red]")
        return

    sesion_id = f"SES_{int(time.time())}"
    log_sesion = iniciar_sesion(sesion_id, bankroll_inicial, perfil)

    bankroll = bankroll_inicial
    rondas = 0
    pnl = 0.0
    max_pnl = 0.0
    ronda_max_pnl = 0
    min_pnl = 0.0
    ronda_min_pnl = 0
    phantom_stats = {"aciertos": 0, "fallos": 0, "racha_aciertos": 0}
    rondas_reales_hechas = 0
    rondas_skip_hechas = 0

    # ── Historial en memoria para la UI ────────────────────────────────
    historial_sesion: list = []          # registros de cada ronda para la tabla
    ultimo_resultado_ui: str | None = None
    ultimo_mult_ui: float | None = None
    ultimo_pnl_real_ui: float | None = None
    ultimo_pnl_fantasma_ui: float | None = None

    # ─── Estado del Mundo Fantasma ───────────────────────────────────────
    bankroll_fantasma = bankroll_fantasma_inicial
    pnl_fantasma = 0.0
    max_pnl_fantasma = 0.0
    ronda_max_pnl_fantasma = 0
    min_pnl_fantasma = 0.0
    ronda_min_pnl_fantasma = 0
    phantom_wins = 0     # rondas donde la IA acertó AL MENOS UN símbolo en mente
    phantom_losses = 0   # rondas donde la IA falló todos los símbolos en mente
    
    # ─── Inicializar Agente RL ───────────────────────────────────────────
    agente_rl = CrazyTimeAgent("models/crazytime_ppo_v1.zip")
    if agente_rl.exists():
        console.print("[green]🧠 Cerebro PPO cargado para el mundo fantasma.[/green]")
    else:
        console.print("[yellow]⚠️ Modelo PPO no encontrado. Fantasma usará heurística.[/yellow]")
    
    console.print(f"[green]✅ Sesión {sesion_id} iniciada.[/green]")
    console.print(f"[dim]Bankroll Fantasma inicial: ${bankroll_fantasma_inicial:,.0f} COP[/dim]")
    
    if not auto_mode:
        console.print("Presiona ENTER para comenzar...")
        input()
    else:
        from src.data.scraper import CrazyTimeScraper
        global _scraper
        _scraper = CrazyTimeScraper()
        with console.status("[bold cyan]Iniciando navegador persistente...[/bold cyan]", spinner="dots"):
            if not _scraper.start():
                console.print("[red]❌ No se pudo iniciar el scraper automático.[/red]")
                return
        console.print("[green]🚀 Scraper automático listo y persistente.[/green]")
        time.sleep(1)

    try:
        while True:
            if stop_after > 0 and rondas >= stop_after:
                console.print(f"\n[bold yellow]🛑 Límite de {stop_after} rondas alcanzado. Deteniendo para guardar sesión...[/bold yellow]")
                break
                
            clear_screen()
            render_header(
                sesion_id, bankroll, pnl, rondas, phantom_stats,
                bankroll_fantasma=bankroll_fantasma,
                pnl_fantasma=pnl_fantasma,
                max_pnl=max_pnl,
                min_pnl=min_pnl,
                max_pnl_f=max_pnl_fantasma,
                min_pnl_f=min_pnl_fantasma,
            )
            
            # 1. Preparar datos
            historial_crudo = cargar_historial(historial_path)
            resultados = get_resultados(historial_path)
            
            # 2. Calcular estado
            estado = build_state(
                historial=resultados,
                bankroll_actual=bankroll,
                bankroll_inicial=bankroll_inicial,
                session_pnl=pnl,
                rondas_jugadas=rondas,
                ventana_50=ventanas["larga"],
                ventana_10=ventanas["corta"]
            )
            
            # 3. Analizar sesgos
            señales = analizar_estado(estado, resultados, phantom_stats)

            # 4. Decidir apuestas REALES
            apuestas = calcular_apuestas(
                señales=señales,
                bankroll_actual=bankroll,
                bankroll_inicial=bankroll_inicial,
                perfil_nombre=perfil
            )

            # 4b. Obtener predicción del agente RL para el Fantasma
            from src.data.preprocessor import state_to_numpy
            estado_numpy = state_to_numpy(estado)
            accion_rl = agente_rl.predecir(estado_numpy) if agente_rl.exists() else None

            # 4c. Decidir apuestas FANTASMA (siempre, impulsado por RL si existe)
            apuestas_fantasma = calcular_apuestas_fantasma(
                señales=señales,
                bankroll_fantasma=bankroll_fantasma,
                accion_rl=accion_rl,
            )

            # 5. Mostrar a usuario (con sección fantasma + historial)
            render_recomendacion(apuestas, señales, perfil, apuestas_fantasma, historial_sesion)
            
            # 6. Esperar resultado real
            if auto_mode:
                from src.data.scraper import BONUS_SIMBOLOS
                from src.constants import NOMBRE_DISPLAY
                from rich.status import Status

                with Status("[bold cyan]Escaneando DOM...[/bold cyan]", spinner="dots", console=console) as status:
                    # Mini-panel con resultado de la última ronda
                    render_last_round_status(
                        ultimo_resultado_ui, ultimo_mult_ui,
                        ultimo_pnl_real_ui, ultimo_pnl_fantasma_ui
                    )

                    # ─ FASE 1: Detectar inicio de ronda (rápido, no bloqueante) ─
                    r_norm = None
                    while r_norm is None:
                        det = _scraper.obtener_nuevo_resultado()
                        if det:
                            r_norm, _ = det
                        else:
                            estado_live = _scraper._live_state
                            if estado_live == "spinner":
                                status.update("[bold cyan]Escaneando DOM...[/bold cyan] [dim]🎡 Girando...[/dim]")
                            else:
                                status.update("[bold cyan]Escaneando DOM...[/bold cyan] [dim]Esperando nueva ronda...[/dim]")
                            time.sleep(2)

                    # ─ FASE 2: Esperar multiplicador del historial ─
                    nombre_ronda = NOMBRE_DISPLAY.get(r_norm, r_norm)
                    if r_norm in BONUS_SIMBOLOS:
                        status.update(
                            f"[bold yellow]🎰 {nombre_ronda} en curso...[/bold yellow] "
                            f"[dim]Esperando resultado del bonus (puede tardar minutos)[/dim]"
                        )
                    else:
                        status.update(
                            f"[bold cyan]✓ {nombre_ronda} detectado.[/bold cyan] "
                            f"[dim]Confirmando en historial...[/dim]"
                        )

                    r_mult = _scraper.esperar_multiplicador_confirmado(r_norm)

                    # Resultado final listo
                    resultado_ronda = r_norm
                    multiplicador   = r_mult if r_mult else 0.0
                    mult_text       = f" ×{r_mult:.0f}" if r_mult else ""
                    console.print(
                        f"\n[bold green]✨ {nombre_ronda}{mult_text}[/bold green]"
                        + (" — [dim]bonus terminado[/dim]" if r_norm in BONUS_SIMBOLOS else "")
                    )
            else:
                resultado_ronda = input_resultado_ronda()
                if not resultado_ronda:
                    break # Salir si el usuario presionó Q
                    
                multiplicador = input_multiplicador(resultado_ronda)
            
            # Actualizar stats de apuestas reales vs skip
            if apuestas.get("skip_round", False):
                rondas_skip_hechas += 1
            else:
                rondas_reales_hechas += 1

            # Actualizar phantom_stats para el header (basado en apuestas fantasma)
            if apuestas_fantasma and apuestas_fantasma.get("apuestas_fiat"):
                acerto_alguno = resultado_ronda in apuestas_fantasma["apuestas_fiat"]
                if acerto_alguno:
                    phantom_stats["aciertos"] += 1
                    phantom_stats["racha_aciertos"] += 1
                    phantom_wins += 1
                else:
                    phantom_stats["fallos"] += 1
                    phantom_stats["racha_aciertos"] = 0
                    phantom_losses += 1
            
            # 7. Registrar nueva caída
            agregar_caida(
                resultado=resultado_ronda,
                multiplicador=multiplicador,
                sesion_id=sesion_id,
                path=historial_path
            )
            
            # 8. Actualizar finanzas (asumiendo que el usuario siguió la recomendación)
            # Descontamos lo apostado
            total_apostado = apuestas["total_fiat"]
            bankroll_antes = bankroll
            bankroll -= total_apostado
            
            # Sumamos lo ganado (si ganamos)
            if resultado_ronda in apuestas["apuestas_fiat"]:
                apuesta_ganadora = apuestas["apuestas_fiat"][resultado_ronda]
                
                # Pago base o multiplicador custom
                if multiplicador is not None and multiplicador > 0:
                    ganancia = apuesta_ganadora * multiplicador
                else:
                    # Fallback a multiplicador base si no es bonus
                    from src.agent.bankroll_manager import get_multiplicador_base
                    mult = get_multiplicador_base(resultado_ronda)
                    ganancia = apuesta_ganadora * mult
                    
                    if resultado_ronda in ["1", "2", "5", "10"]:
                        ganancia += apuesta_ganadora # se devuelve la apuesta base en números
                        
                bankroll += ganancia
                
            pnl = bankroll - bankroll_inicial
            rondas += 1

            # ── Actualizar variables de UI de última ronda ──────────────────────
            ultimo_resultado_ui = resultado_ronda
            ultimo_mult_ui      = multiplicador if multiplicador else None
            if pnl > max_pnl:
                max_pnl = pnl
                ronda_max_pnl = rondas
            if pnl < min_pnl:
                min_pnl = pnl
                ronda_min_pnl = rondas
            
            # 9. Guardar experiencia para PPO
            reward = calcular_reward(
                resultado=resultado_ronda,
                apuestas=apuestas["apuestas_pct"],
                bankroll_antes=bankroll_antes,
                bankroll_despues=bankroll,
                estado=estado,
                skip_round=apuestas.get("skip_round", False)
            )
            
            guardar_experiencia(
                estado=estado,
                accion=apuestas,
                resultado=resultado_ronda,
                reward=reward,
                bankroll_antes=bankroll_antes,
                bankroll_despues=bankroll,
                sesion_id=sesion_id,
                path=buffer_path
            )
            
            # 8b. Actualizar bankroll FANTASMA
            ganancia_f = 0.0
            if apuestas_fantasma and apuestas_fantasma.get("total_fiat", 0) > 0:
                ganancia_f = resolver_ganancia_fantasma(
                    resultado_ronda=resultado_ronda,
                    apuestas_fantasma=apuestas_fantasma,
                    multiplicador=multiplicador,
                )
                bankroll_fantasma += ganancia_f
                bankroll_fantasma = max(bankroll_fantasma, 0.0)  # No puede ser negativo
                pnl_fantasma = bankroll_fantasma - bankroll_fantasma_inicial
                if pnl_fantasma > max_pnl_fantasma:
                    max_pnl_fantasma = pnl_fantasma
                    ronda_max_pnl_fantasma = rondas
                if pnl_fantasma < min_pnl_fantasma:
                    min_pnl_fantasma = pnl_fantasma
                    ronda_min_pnl_fantasma = rondas

                # Feedback visual del resultado fantasma
                if ganancia_f > 0:
                    console.print(f"[bold magenta]👻 Mundo Fantasma: +${ganancia_f:,.0f} ✅[/bold magenta]")
                else:
                    console.print(f"[dim]👻 Mundo Fantasma: ${ganancia_f:,.0f} ❌[/dim]")

            # Actualizar PnL UI de última ronda (ahora que ya sabemos ganancia_f)
            ultimo_pnl_real_ui     = bankroll - bankroll_antes
            ultimo_pnl_fantasma_ui = ganancia_f

            # Añadir al historial de sesión para la tabla
            historial_sesion.append({
                "ronda":              rondas,
                "resultado":          resultado_ronda,
                "multiplicador":      multiplicador if multiplicador and multiplicador > 1 else None,
                "total_apostado":     total_apostado,
                "total_apostado_f":   apuestas_fantasma.get("total_fiat", 0) if apuestas_fantasma else 0,
                "pnl_real_ronda":     bankroll - bankroll_antes,
                "pnl_fantasma_ronda": ganancia_f,
            })

            # Log de la ronda individual en la sesión
            registrar_ronda_sesion(
                log_path=log_sesion,
                ronda=rondas,
                resultado=resultado_ronda,
                multiplicador=multiplicador,
                pnl_real_ronda=bankroll - bankroll_antes,
                pnl_real_acumulado=pnl,
                pnl_fantasma_ronda=ganancia_f,
                pnl_fantasma_acumulado=pnl_fantasma,
            )

            # Pausa breve antes de limpiar
            console.print("[dim]Datos registrados. Preparando siguiente ronda...[/dim]")
            time.sleep(1)
            
    except KeyboardInterrupt:
        pass
    finally:
        # Cierre de sesión seguro
        # Detener scraper si existe
        try:
            if auto_mode and '_scraper' in globals():
                _scraper.stop()
        except:
            pass
            
        cerrar_sesion(
            log_sesion, bankroll, rondas, pnl,
            max_pnl, ronda_max_pnl, min_pnl, ronda_min_pnl,
            max_pnl_fantasma, ronda_max_pnl_fantasma, min_pnl_fantasma, ronda_min_pnl_fantasma
        )
        console.print(f"\n[bold green]✅ Sesión finalizada.[/bold green] Log guardado en {log_sesion}")
        console.print(f"Bankroll final: ${bankroll:,.0f} (PnL: {pnl:+,.0f})")
        
        # Resumen extra solicitado por el usuario
        console.print("\n[bold]📊 Resumen de la Sesión:[/bold]")
        console.print(f" • Rondas totales jugadas: {rondas}")
        console.print(f" • Apuestas reales realizadas: {rondas_reales_hechas}")
        console.print(f" • Rondas sin apuesta real (skip): {rondas_skip_hechas}")
        if max_pnl > 0:
            console.print(f" • Pico máximo Real:          +${max_pnl:,.0f} (en ronda {ronda_max_pnl})")
        if min_pnl < 0:
            console.print(f" • Pico mínimo Real (Drawdown): -${abs(min_pnl):,.0f} (en ronda {ronda_min_pnl})")
        console.print("")
        console.print("[bold]👻 Mundo Fantasma:[/bold]")
        console.print(f" • Bankroll inicial fantasma: ${bankroll_fantasma_inicial:,.0f}")
        console.print(f" • Bankroll final fantasma:   ${bankroll_fantasma:,.0f}")
        pnl_f_str = f"+${pnl_fantasma:,.0f}" if pnl_fantasma >= 0 else f"-${abs(pnl_fantasma):,.0f}"
        console.print(f" • PnL Fantasma:              {pnl_f_str}")
        if max_pnl_fantasma > 0:
            console.print(f" • Pico máximo Fantasma:      +${max_pnl_fantasma:,.0f} (en ronda {ronda_max_pnl_fantasma})")
        if min_pnl_fantasma < 0:
            console.print(f" • Pico mínimo Fantasma:      -${abs(min_pnl_fantasma):,.0f} (en ronda {ronda_min_pnl_fantasma})")
        console.print(f" • Rondas acertadas en mente: {phantom_wins} ✅ / {phantom_losses} ❌")
        total_ph = phantom_wins + phantom_losses
        if total_ph > 0:
            wr = phantom_wins / total_ph * 100
            console.print(f" • Win rate en mente:         {wr:.1f}%")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="CrazyTime RL Advisor - Modo Vivo")
    parser.add_argument("--perfil", type=str, default="conservador", help="Perfil de riesgo")
    parser.add_argument("--bankroll", type=float, default=200000, help="Bankroll inicial en COP")
    parser.add_argument("--bankroll-fantasma", type=float, default=50000,
                        help="Bankroll inicial del mundo fantasma en COP (default: 50000)")
    parser.add_argument("--auto", action="store_true", help="Obtiene los resultados automáticamente de la web")
    parser.add_argument("--stop", type=int, default=0, help="Detener después de N rondas (0 = infinito)")

    args = parser.parse_args()

    import yaml
    try:
        with open("config.yaml", "r") as f:
            config = yaml.safe_load(f)
    except FileNotFoundError:
        config = {"rutas": {"historial": "data/historial_caidas.jsonl", "buffer": "data/experience_buffer.jsonl"},
                  "entrenamiento": {"ventana_larga": 50, "ventana_corta": 10}}

    rutas = config.get("rutas", {})
    hist_path = Path(rutas.get("historial", "data/historial_caidas.jsonl"))
    buff_path = Path(rutas.get("buffer", "data/experience_buffer.jsonl"))

    # El bankroll fantasma puede venir del CLI o del config.yaml
    bf_config = config.get("bankroll_fantasma", {}).get("inicial", 50000)
    bankroll_fantasma_arg = getattr(args, "bankroll_fantasma", bf_config)

    ventanas = {
        "larga": config.get("entrenamiento", {}).get("ventana_larga", 50),
        "corta": config.get("entrenamiento", {}).get("ventana_corta", 10),
    }

    run_advisor(
        args.bankroll, args.perfil, hist_path, buff_path, ventanas,
        args.auto, bankroll_fantasma_inicial=bankroll_fantasma_arg, stop_after=args.stop
    )
