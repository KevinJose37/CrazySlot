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
import sys
import time
from pathlib import Path

# ── Forzar UTF-8 en Windows para soportar emojis y caracteres especiales ──────
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr.encoding and sys.stderr.encoding.lower() != "utf-8":
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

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
    input_resultado_ronda, input_multiplicador, console,
    render_dealer_panel, input_dealer_pre_giro,
    render_wheel_map, input_corregir_slot,
)
from src import dealer_signature as ds
from src import dealer_model as dm

import json
import threading
import queue
import msvcrt
from http.server import HTTPServer, BaseHTTPRequestHandler

DASHBOARD_COMMANDS = queue.Queue()
DASHBOARD_STATE = {
    "fase": "INICIO", # INICIO, PRE_GIRO, RESULTADO, ESPERANDO
    "sesion": {
        "id": None, "bankroll": 0, "pnl": 0, "ronda": 0,
        "bankroll_f": 0, "pnl_f": 0,
        "max_pnl": 0, "min_pnl": 0,
        "max_pnl_f": 0, "min_pnl_f": 0,
        "phantom_stats": {"aciertos": 0, "fallos": 0, "racha_aciertos": 0}
    },
    "recomendacion": {
        "reales": {}, "fantasma": {},
        "señales": {"razonamiento": [], "sesgos_detectados": []}, "perfil": "..."
    },
    "rueda": {
        "prediccion": {"slot_destino": None, "slot_dist": []},
        "estado": {"slot_actual": None, "simbolo_actual": "1"}
    },
    "dealer": {
        "id": "Cargando...", "confiable": False, "n_obs": 0,
        "dealer_weight": 0.0, "model_status": "INACTIVO", "hot_zone": None,
        "lado_dominante": None, "intensidad_tipica": None,
    },
    "historial": []
}

class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args): return # Silenciar logs en consola
    
    def do_GET(self):
        if self.path == '/state':
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()
            self.wfile.write(json.dumps(DASHBOARD_STATE).encode())
        elif self.path == '/':
            try:
                with open('signature_dashboard.html', 'rb') as f:
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/html')
                    self.end_headers()
                    self.wfile.write(f.read())
            except:
                self.send_error(404)

    def do_POST(self):
        if self.path == '/command':
            try:
                content_length = int(self.headers['Content-Length'])
                post_data = json.loads(self.rfile.read(content_length))
                # Manejar comandos desde el dashboard
                cmd = post_data.get("cmd")
                if cmd in ["fix_slot", "submit_pre_giro", "submit_resultado"]:
                    DASHBOARD_COMMANDS.put(post_data)
                
                self.send_response(200)
                self.send_header('Access-Control-Allow-Origin', '*')
                self.end_headers()
                self.wfile.write(b'{"status":"ok"}')
            except Exception as e:
                self.send_error(500, str(e))

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

def start_dashboard_server(port=8050):
    try:
        server = HTTPServer(('localhost', port), DashboardHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return port
    except Exception as e:
        print(f"⚠️ Error al iniciar servidor dashboard: {e}")
        return None

def smart_input(prompt: str, fase: str, auto_mode: bool = False) -> str:
    """Espera entrada del teclado o del Dashboard."""
    if auto_mode: return ""
    
    global DASHBOARD_STATE
    DASHBOARD_STATE["fase"] = fase
    
    console.print(f"[bold cyan]{prompt}[/bold cyan]", end="")
    
    while True:
        try:
            cmd_data = DASHBOARD_COMMANDS.get_nowait()
            # Comandos transversales (pueden ocurrir en cualquier fase)
            if cmd_data.get("cmd") == "fix_slot":
                nuevo_slot = cmd_data.get("slot")
                if nuevo_slot is not None:
                    import src.dealer_signature as ds
                    
                    # Si el usuario hace clic en el que ya está marcado (dorado) en fase ESPERANDO, confirmar
                    if fase == "ESPERANDO" and nuevo_slot == ds.get_estado_rueda().get("slot_actual"):
                        console.print(f"\n[green]✅ Posición confirmada desde Dashboard.[/green]")
                        return "confirm"

                    ds.anclar_slot_exacto(nuevo_slot)
                    # Actualizar estado para el dashboard
                    DASHBOARD_STATE["rueda"]["estado"] = ds.get_estado_rueda()
                    console.print(f"\n[green]✅ Slot corregido desde Dashboard a #{nuevo_slot} ({ds.RUEDA[nuevo_slot]})[/green]")
                    # No retornamos, seguimos esperando el input real de la fase
                    console.print(f"[bold cyan]{prompt}[/bold cyan]", end="")
                continue

            if fase == "PRE_GIRO" and cmd_data.get("cmd") == "submit_pre_giro":
                console.print(f"\n[green]📥 Comando recibido desde Dashboard (Pre-Giro)[/green]")
                return json.dumps(cmd_data)
            if fase == "RESULTADO" and cmd_data.get("cmd") == "submit_resultado":
                console.print(f"\n[green]📥 Comando recibido desde Dashboard (Resultado)[/green]")
                return json.dumps(cmd_data)
        except queue.Empty:
            pass
        
        # 2. Revisar Teclado (Windows)
        if msvcrt.kbhit():
            # No consumimos el input aquí, solo avisamos que hay teclado
            return "__KEYBOARD__"
            
        time.sleep(0.1)


def run_advisor(
    bankroll_inicial: float,
    perfil: str,
    historial_path: Path,
    buffer_path: Path,
    modelo_path: Path,
    ventanas: dict,
    auto_mode: bool = False,
    bankroll_fantasma_inicial: float = 50000.0,
    stop_after: int = 0,
    signature_mode: bool = False,
    dealer_id: str = "default",
    use_dashboard: bool = False,
):
    if use_dashboard:
        port = start_dashboard_server()
        console.print(f"[bold green]🌐 Dashboard activo en: http://localhost:{port}[/bold green]")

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
    ultimo_resultado_real: str | None = None     # Para sugerir en dealer signature

    # ─── Estado del Mundo Fantasma ───────────────────────────────────────
    bankroll_fantasma = bankroll_fantasma_inicial
    pnl_fantasma = 0.0
    max_pnl_fantasma = 0.0
    ronda_max_pnl_fantasma = 0
    min_pnl_fantasma = 0.0
    ronda_min_pnl_fantasma = 0
    phantom_wins = 0     # rondas donde la IA acertó AL MENOS UN símbolo en mente
    phantom_losses = 0   # rondas donde la IA falló todos los símbolos en mente
    
    # ─── Dealer Signature: inicializar ─────────────────────────────────────────────────
    ds_buffer_path = Path("data/dealer_signature_buffer.jsonl")
    ds_pre_giro_datos: dict | None = None
    if signature_mode:
        ds.set_dealer(dealer_id)          # también inicializa dm internamente
        dm.iniciar_sesion_dealer(sesion_id)
        console.print(
            f"[blue]🎯 Dealer Signature ACTIVO — Crupier: '[bold]{dealer_id}[/bold]'. "
            f"Buffer: {ds_buffer_path}[/blue]"
        )
        # Info del modelo al arrancar
        dm_info = dm.get_dealer_dashboard_info()
        n_total = dm_info["rondas"]
        if n_total >= 10:
            console.print(
                f"[cyan]🧠 Modelo Bayesiano cargado: {n_total} obs | "
                f"dealer_weight={dm_info['dealer_weight']} | "
                f"Zona caliente: {dm_info['hot_zone']}[/cyan]"
            )
        else:
            console.print(f"[yellow]⚠️ Crupier nuevo o con pocas obs ({n_total}/10). Modo heurística.[/yellow]")
    
    # ─── Inicializar Agente RL ───────────────────────────────────────────
    agente_rl = CrazyTimeAgent(modelo_path)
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
            
            # 3. Analizar sesgos (heurística base)
            señales = analizar_estado(estado, resultados, phantom_stats)

            # 4. Decidir apuestas REALES y FANTASMA (Preliminar)
            apuestas = calcular_apuestas(
                señales=señales,
                bankroll_actual=bankroll,
                bankroll_inicial=bankroll_inicial,
                perfil_nombre=perfil
            )
            from src.data.preprocessor import state_to_numpy
            estado_numpy = state_to_numpy(estado)
            accion_rl = agente_rl.predecir(estado_numpy) if agente_rl.exists() else None
            
            apuestas_fantasma = calcular_apuestas_fantasma(
                señales=señales,
                bankroll_fantasma=bankroll_fantasma,
                accion_rl=accion_rl,
            )

            # ─── ACTUALIZAR ESTADO DEL DASHBOARD (Pre-Input) ───
            if use_dashboard:
                dm_info = dm.get_dealer_dashboard_info() if signature_mode else {}
                DASHBOARD_STATE.update({
                    "sesion": {
                        "id": sesion_id, "bankroll": bankroll, "pnl": pnl, "ronda": rondas,
                        "bankroll_f": bankroll_fantasma, "pnl_f": pnl_fantasma,
                        "max_pnl": max_pnl, "min_pnl": min_pnl,
                        "max_pnl_f": max_pnl_fantasma, "min_pnl_f": min_pnl_fantasma,
                        "phantom_stats": phantom_stats
                    },
                    "recomendacion": {
                        "reales": apuestas, "fantasma": apuestas_fantasma,
                        "señales": señales, "perfil": perfil
                    },
                    "rueda": {
                        "prediccion": ds.predict_next_landing(buffer_path=ds_buffer_path),
                        "estado": ds.get_estado_rueda()
                    },
                    "dealer": {
                        "id": dealer_id,
                        "confiable": dm_info.get("confiable", False),
                        "n_obs": dm_info.get("rondas", 0),
                        "dealer_weight": dm_info.get("dealer_weight", 0.0),
                        "model_status": dm_info.get("model_status", "INACTIVO"),
                        "hot_zone": dm_info.get("hot_zone"),
                        "lado_dominante": dm_info.get("lado_dominante"),
                        "intensidad_tipica": dm_info.get("intensidad_tipica"),
                        "vueltas_prom_izq": dm_info.get("vueltas_prom_izq", 0.0),
                        "vueltas_prom_der": dm_info.get("vueltas_prom_der", 0.0),
                        "top3_simbolos": dm_info.get("top3_simbolos", []),
                    },
                    "historial": historial_sesion[-10:]
                })

            # 5. MOSTRAR RECOMENDACIÓN INICIAL + MAPA DE RUEDA
            # El mapa proyecta la tirada ACTUAL usando la posición donde quedó la ruleta
            # en la ronda anterior y la regla de alternancia izq/der.
            # Aparece aquí para que el usuario lo vea DURANTE la ventana de apuesta.
            render_recomendacion(apuestas, señales, perfil, apuestas_fantasma, historial_sesion)
            if signature_mode:
                _pred_ini = ds.predict_next_landing(buffer_path=ds_buffer_path)
                _est_ini  = ds.get_estado_rueda()
                render_wheel_map(_pred_ini, _est_ini, simbolo_caido=ultimo_resultado_real)
                # Ofrecer corrección de slot si el mapa está mal
                if not auto_mode and _est_ini.get("slot_actual") is not None:
                    _fix_msg = "[dim]  ¿Índice incorrecto? Escribe 'fix' o haz clic en el Dashboard: [/dim]"
                    _fix_input = smart_input(_fix_msg, "ESPERANDO")
                    
                    if _fix_input == "fix":
                        _nuevo_slot = input_corregir_slot()
                        if _nuevo_slot is not None:
                            ds.anclar_slot_exacto(_nuevo_slot)

            # ─── SIGNATURE: capturar pre-giro y REFINAR apuestas ───
            ds_pre_giro_datos = None
            if signature_mode and not auto_mode:
                # Usar smart_input para permitir control desde dashboard
                prompt_txt = "🎯 Firma del Crupier (o ENTER para saltar): "
                raw_input = smart_input(prompt_txt, "PRE_GIRO")
                
                if raw_input:
                    try:
                        if raw_input == "__KEYBOARD__":
                            from src.ui.advisor_cli import input_dealer_pre_giro
                            ds_pre_giro_datos = input_dealer_pre_giro(default_simbolo=ultimo_resultado_real)
                        # Si viene del Dashboard es un JSON
                        elif raw_input.startswith('{'):
                            cmd_data = json.loads(raw_input)
                            if cmd_data.get("data", {}).get("skip"):
                                ds_pre_giro_datos = None
                            else:
                                ds_pre_giro_datos = cmd_data["data"]
                    except Exception as e:
                        console.print(f"[red]Error procesando pre-giro: {e}[/red]")
                        ds_pre_giro_datos = None

                if ds_pre_giro_datos:
                    # 1) Registrar inputs físicos
                    ds.registrar_pre_giro(
                        simbolo_inicio  = ds_pre_giro_datos["simbolo_inicio"],
                        lado_crupier    = ds_pre_giro_datos["lado_crupier"],
                        vueltas_acomodo = ds_pre_giro_datos["vueltas_acomodo"],
                        intensidad      = ds_pre_giro_datos["intensidad"],
                    )
                    # 2) Obtener señal y mezclar
                    ds_perfil_check = ds.get_perfil_resumen(buffer_path=ds_buffer_path)
                    if ds_perfil_check["confiable"]:
                        dealer_signal = ds.get_dealer_signal(
                            simbolo_inicio = ds_pre_giro_datos["simbolo_inicio"],
                            buffer_path    = ds_buffer_path,
                        )
                        señales = ds.mezclar_señal_dealer(señales, dealer_signal, ds_perfil_check["n_obs"])

                        # 3) RE-CALCULAR con la firma refinada
                        apuestas = calcular_apuestas(señales, bankroll, bankroll_inicial, perfil)
                        apuestas_fantasma = calcular_apuestas_fantasma(señales, bankroll_fantasma, accion_rl)

                        # 4) RE-RENDERIZAR con todo refinado: recs + mapa actualizado
                        clear_screen()
                        render_header(
                            sesion_id, bankroll, pnl, rondas, phantom_stats,
                            bankroll_fantasma=bankroll_fantasma, pnl_fantasma=pnl_fantasma,
                            max_pnl=max_pnl, min_pnl=min_pnl,
                            max_pnl_f=max_pnl_fantasma, min_pnl_f=min_pnl_fantasma,
                        )
                        render_recomendacion(apuestas, señales, perfil, apuestas_fantasma, historial_sesion)
                        # Mapa refinado con el símbolo de inicio exacto que el usuario vio
                        _pred_ref = ds.predict_next_landing(buffer_path=ds_buffer_path)
                        _est_ref  = ds.get_estado_rueda()
                        render_wheel_map(_pred_ref, _est_ref, simbolo_caido=ultimo_resultado_real)

                    ds_perfil = ds.get_perfil_resumen(buffer_path=ds_buffer_path)
                    render_dealer_panel(ds_perfil)
                
                # ─── ACTUALIZAR ESTADO DEL DASHBOARD (Post-Signature) ───
                if use_dashboard:
                    DASHBOARD_STATE.update({
                        "recomendacion": {
                            "reales": apuestas, "fantasma": apuestas_fantasma,
                            "señales": señales, "perfil": perfil
                        },
                        "rueda": {
                            "prediccion": ds.predict_next_landing(buffer_path=ds_buffer_path),
                            "estado": ds.get_estado_rueda()
                        }
                    })
            
            elif signature_mode and auto_mode:
                # En modo automático, inferimos que el dealer giró hacia el lado predicho
                pred_lado = ds.get_proximo_lado_predicho()
                # Registramos un pre-giro "fantasma" para que la lógica de alternancia avance
                ds.registrar_pre_giro(
                    simbolo_inicio = ds.get_estado_rueda().get("simbolo_actual", "1"),
                    lado_crupier   = pred_lado,
                    vueltas_acomodo = 2.0, # Valor por defecto
                    intensidad      = "medio"
                )
                console.print(f"[dim]🤖 Auto-Signature: Asumiendo giro desde la [bold]{pred_lado.upper()}[/bold][/dim]")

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
                raw_res = smart_input("¿Qué cayó realmente? (o Q para salir): ", "RESULTADO")
                if not raw_res: break
                
                if raw_res == "__KEYBOARD__":
                    from src.ui.advisor_cli import input_resultado_ronda, input_multiplicador
                    resultado_ronda = input_resultado_ronda()
                    if not resultado_ronda: break
                    multiplicador = input_multiplicador(resultado_ronda)
                elif raw_res.startswith('{'):
                    cmd_data = json.loads(raw_res)
                    resultado_ronda = cmd_data["data"]["resultado"]
                    multiplicador = cmd_data["data"]["multiplicador"]
                else:
                    # Fallback por si acaso
                    if raw_res.lower() == 'q': break
                    resultado_ronda = ds.ALIAS_SIMBOLO.get(raw_res.strip().lower(), raw_res.strip().lower())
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

            # 7b. Cerrar observación del dealer (si había pre-giro registrado)
            if ds_pre_giro_datos is not None:
                reg = ds.registrar_resultado(
                    simbolo_caido = resultado_ronda,
                    buffer_path   = ds_buffer_path,
                )
                # Registrar en el motor Bayesiano/KDE
                if reg is not None and signature_mode:
                    try:
                        dm.registrar_observacion(
                            slot_inicio    = reg["slot_inicio_inf"],
                            lado_crupier   = reg["lado_crupier"],
                            vueltas_acomodo = reg["vueltas_acomodo"],
                            intensidad     = reg["intensidad"],
                            slot_caida     = reg["slot_caida_real"],
                        )
                    except Exception:
                        pass
            else:
                # Aunque no haya pre-giro, actualizar siempre la posición del puntero
                # para que el mapa de rueda y la alternancia funcionen en TODA ronda
                ds.actualizar_posicion_rueda(resultado_ronda)

            # Guardar para sugerir en la siguiente ronda
            ultimo_resultado_real = resultado_ronda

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
            r_record = {
                "ronda":              rondas,
                "resultado":          resultado_ronda,
                "multiplicador":      multiplicador if multiplicador and multiplicador > 1 else None,
                "total_apostado":     total_apostado,
                "total_apostado_f":   apuestas_fantasma.get("total_fiat", 0) if apuestas_fantasma else 0,
                "pnl_real_ronda":     bankroll - bankroll_antes,
                "pnl_fantasma_ronda": ganancia_f,
            }
            historial_sesion.append(r_record)

            # ─── ACTUALIZAR ESTADO DEL DASHBOARD (Fin de Ronda) ───
            if use_dashboard:
                try:
                    dm_info = dm.get_dealer_dashboard_info() if signature_mode else {}
                    ds_perfil = ds.get_perfil_resumen(buffer_path=ds_buffer_path)
                    DASHBOARD_STATE.update({
                        "fase": "ESPERANDO",
                        "sesion": {
                            "id": sesion_id, "bankroll": bankroll, "pnl": pnl, "ronda": rondas,
                            "bankroll_f": bankroll_fantasma, "pnl_f": pnl_fantasma,
                            "max_pnl": max_pnl, "min_pnl": min_pnl,
                            "max_pnl_f": max_pnl_fantasma, "min_pnl_f": min_pnl_fantasma,
                            "wr_f": (phantom_stats.get("wins_f", 0) / rondas * 100) if rondas > 0 else 0
                        },
                        "historial": historial_sesion[-15:],
                        "dealer": {
                            "id": dealer_id,
                            "confiable": dm_info.get("confiable", ds_perfil.get("confiable", False)),
                            "n_obs": dm_info.get("rondas", ds_perfil.get("n_obs", 0)),
                            "dealer_weight": dm_info.get("dealer_weight", 0.0),
                            "model_status": dm_info.get("model_status", "INACTIVO"),
                            "hot_zone": dm_info.get("hot_zone"),
                            "lado_dominante": dm_info.get("lado_dominante"),
                            "intensidad_tipica": dm_info.get("intensidad_tipica"),
                            "vueltas_prom_izq": dm_info.get("vueltas_prom_izq", 0.0),
                            "vueltas_prom_der": dm_info.get("vueltas_prom_der", 0.0),
                            "top3_simbolos": dm_info.get("top3_simbolos", []),
                        },
                        "rueda": {
                            "prediccion": ds.predict_next_landing(buffer_path=ds_buffer_path),
                            "estado": ds.get_estado_rueda()
                        }
                    })
                except Exception as e:
                    pass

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
        # Cerrar sesión del dealer y guardar su JSON
        if signature_mode:
            try:
                dm.cerrar_sesion_dealer(sesion_id)
            except Exception:
                pass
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

        # ─── Resumen Dealer Signature ──────────────────────────────────────────────
        if signature_mode:
            console.print("")
            console.print("[bold blue]🎯 Dealer Signature:[/bold blue]")
            try:
                ds_resumen = ds.get_perfil_resumen(buffer_path=ds_buffer_path)
                n_total = ds_resumen["n_obs"]
                console.print(f" • Crupier registrado:  '{dealer_id}'")
                console.print(f" • Observaciones totales acumuladas: {n_total}")
                if ds_resumen["confiable"]:
                    top3 = ds_resumen["top3_simbolos"]
                    console.print(f" • Perfil: [green]CONFIABLE[/green]")
                    console.print(f" • Zonas de caída más probables:")
                    from src.constants import NOMBRE_DISPLAY
                    for sym, prob in top3:
                        nombre = NOMBRE_DISPLAY.get(sym, sym)
                        console.print(f"   → {nombre}: {prob*100:.1f}%")
                    bl = ds_resumen["bias_lado"]
                    lado_dom = max(bl, key=lambda k: bl[k])
                    il = ds_resumen["intensidad_freq"]
                    intens_dom = max(il, key=lambda k: il[k])
                    console.print(f" • Lado dominante: {lado_dom} ({bl[lado_dom]*100:.0f}%)")
                    console.print(f" • Intensidad dominante: {intens_dom} ({il[intens_dom]*100:.0f}%)")
                    console.print(f" • Vueltas de acomodo prom.: {ds_resumen['vuelta_media']:.1f}")
                else:
                    console.print(f" • Perfil: [yellow]ACUMULANDO[/yellow] ({n_total}/10 obs mín)")
            except Exception as e:
                console.print(f" • [dim]No se pudo leer resumen del dealer: {e}[/dim]")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="CrazyTime RL Advisor - Modo Vivo")
    parser.add_argument("--perfil", type=str, default="conservador", help="Perfil de riesgo")
    parser.add_argument("--bankroll", type=float, default=200000, help="Bankroll inicial en COP")
    parser.add_argument("--bankroll-fantasma", type=float, default=50000,
                        help="Bankroll inicial del mundo fantasma en COP (default: 50000)")
    parser.add_argument("--auto", action="store_true", help="Obtiene los resultados automáticamente de la web")
    parser.add_argument("--stop", type=int, default=0, help="Detener después de N rondas (0 = infinito)")
    parser.add_argument(
        "--signature", action="store_true",
        help="Activa el módulo Dealer Signature: pide datos del crupier "
             "antes de cada giro e influye en las apuestas en tiempo real"
    )
    parser.add_argument(
        "--dealer", type=str, default="default",
        help="ID del crupier a registrar (default: \"default\"). "
             "Usa nombres distintos para separar perfiles por crupier."
    )
    parser.add_argument(
        "--lado", type=str, choices=["izq", "der"],
        help="Lado inicial del crupier (izq/der) para alternancia automática."
    )
    parser.add_argument(
        "--dashboard", action="store_true",
        help="Lanza el dashboard web interactivo en http://localhost:8080"
    )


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
    model_path = Path(rutas.get("modelo", "models/crazytime_ppo_v1.zip"))

    # El bankroll fantasma puede venir del CLI o del config.yaml
    bf_config = config.get("bankroll_fantasma", {}).get("inicial", 50000)
    bankroll_fantasma_arg = getattr(args, "bankroll_fantasma", bf_config)

    ventanas = {
        "larga": config.get("entrenamiento", {}).get("ventana_larga", 50),
        "corta": config.get("entrenamiento", {}).get("ventana_corta", 10),
    }

    if args.signature and args.lado:
        from src.dealer_signature import ds
        ds.set_ultimo_lado(args.lado)

    run_advisor(
        args.bankroll, args.perfil, hist_path, buff_path, model_path, ventanas,
        args.auto,
        bankroll_fantasma_inicial=bankroll_fantasma_arg,
        stop_after=args.stop,
        signature_mode=args.signature,
        dealer_id=args.dealer,
        use_dashboard=args.dashboard,
    )
