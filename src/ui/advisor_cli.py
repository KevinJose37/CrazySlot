"""
UI CLI con Rich.

Maneja la visualización en consola del estado, recomendaciones y captura
de inputs del usuario en Modo Real interactivo.
"""

from __future__ import annotations

from typing import Dict, Any, Optional, List
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich.columns import Columns
from rich import box
import os

from src.constants import ALIAS_SIMBOLO, NOMBRE_DISPLAY

console = Console()

def clear_screen():
    """Limpia la consola multiplataforma."""
    os.system('cls' if os.name == 'nt' else 'clear')

def render_header(
    sesion_id: str,
    bankroll: float,
    pnl: float,
    ronda: int,
    phantom_stats: Dict[str, int] = None,
    bankroll_fantasma: float = None,
    pnl_fantasma: float = None,
    max_pnl: float = 0.0,
    min_pnl: float = 0.0,
    max_pnl_f: float = 0.0,
    min_pnl_f: float = 0.0,
) -> None:
    """Imprime el encabezado de la sesión actual."""
    pnl_str = f"+${pnl:,.0f}" if pnl >= 0 else f"-${abs(pnl):,.0f}"
    pnl_color = "green" if pnl >= 0 else "red"

    header = Text()
    header.append(f"BANKROLL: ", style="bold")
    header.append(f"${bankroll:,.0f} COP", style="bold cyan")
    header.append(f" │ SESIÓN: ", style="bold")
    header.append(f"{pnl_str}", style=pnl_color)
    header.append(f" │ Ronda: ", style="bold")
    header.append(f"#{ronda}", style="bold yellow")
    
    # Picos Real
    if max_pnl > 0 or min_pnl < 0:
        header.append(f" │ [Máx: ", style="dim")
        header.append(f"+${max_pnl:,.0f}", style="green dim")
        header.append(f" │ Mín: ", style="dim")
        header.append(f"-${abs(min_pnl):,.0f}", style="red dim")
        header.append("]", style="dim")

    if phantom_stats:
        aciertos = phantom_stats.get("aciertos", 0)
        fallos = phantom_stats.get("fallos", 0)
        header.append(f" │ En mente: ", style="bold")
        header.append(f"{aciertos} ✅ / {fallos} ❌", style="bold cyan")

    # Bankroll fantasma (mundo paralelo)
    if bankroll_fantasma is not None:
        pnl_f = pnl_fantasma if pnl_fantasma is not None else 0.0
        pnl_f_str = f"+${pnl_f:,.0f}" if pnl_f >= 0 else f"-${abs(pnl_f):,.0f}"
        pnl_f_color = "green" if pnl_f >= 0 else "red"
        header.append(f"\n👻 FANTASMA: ", style="bold dim")
        header.append(f"${bankroll_fantasma:,.0f} COP", style="bold magenta")
        header.append(f" │ PnL Fantasma: ", style="bold dim")
        header.append(f"{pnl_f_str}", style=pnl_f_color)
        
        # Picos Fantasma
        header.append(f" │ [Máx: ", style="dim")
        header.append(f"+${max_pnl_f:,.0f}", style="green dim")
        header.append(f" │ Mín: ", style="dim")
        header.append(f"-${abs(min_pnl_f):,.0f}", style="red dim")
        header.append("]", style="dim")

    panel = Panel(
        header,
        title=f"[bold magenta]🎡 CRAZY TIME RL ADVISOR - Sesión {sesion_id}[/bold magenta]",
        border_style="magenta",
        box=box.DOUBLE
    )
    console.print(panel)


def _bar_confianza(score: float) -> str:
    """Genera una barra de progreso visual para el score (0.0 a 1.0)"""
    total_blocks = 10
    filled = int(round(score * total_blocks))
    empty = total_blocks - filled
    return "█" * filled + "░" * empty


def render_last_round_status(
    ultimo_resultado: Optional[str],
    ultimo_multiplicador: Optional[float],
    ultimo_pnl_real: Optional[float],
    ultimo_pnl_fantasma: Optional[float],
) -> None:
    """
    Muestra un mini-panel con el resultado de la última ronda mientras
    se espera la siguiente. Se llama dentro del loop de espera en advisor.py.
    """
    if ultimo_resultado is None:
        return

    from src.constants import NOMBRE_DISPLAY
    nombre = NOMBRE_DISPLAY.get(ultimo_resultado, ultimo_resultado.upper())
    mult_txt = f" ×{ultimo_multiplicador:.0f}" if ultimo_multiplicador and ultimo_multiplicador > 1 else ""

    pnl_r = ultimo_pnl_real or 0.0
    pnl_f = ultimo_pnl_fantasma or 0.0

    real_color = "green" if pnl_r >= 0 else "red"
    fant_color = "green" if pnl_f >= 0 else "red"
    real_sign  = "+" if pnl_r >= 0 else "-"
    fant_sign  = "+" if pnl_f >= 0 else "-"

    t = Table(show_header=False, box=None, padding=(0, 2))
    t.add_row(
        f"🎯 [bold white]Último resultado:[/bold white]",
        f"[bold yellow]{nombre}{mult_txt}[/bold yellow]",
    )
    t.add_row(
        f"💰 [bold]Real:[/bold]",
        f"[{real_color}]{real_sign}${abs(pnl_r):,.0f}[/{real_color}]",
    )
    t.add_row(
        f"👻 [bold]Fantasma:[/bold]",
        f"[{fant_color}]{fant_sign}${abs(pnl_f):,.0f}[/{fant_color}]",
    )
    panel = Panel(
        t,
        title="[dim]⏳ Última Ronda[/dim]",
        border_style="dim",
        box=box.SIMPLE,
    )
    console.print(panel)


def render_recomendacion(
    apuestas: Dict[str, Any],
    señales: Dict[str, Any],
    perfil: str,
    apuestas_fantasma: Optional[Dict[str, Any]] = None,
    historial_sesion: Optional[List[Dict]] = None,
) -> None:
    """
    Imprime la recomendación completa según el formato del prompt.
    Siempre incluye la sección de APUESTAS EN MENTE del mundo fantasma.
    Incluye historial de rondas de la sesión si se proporciona.
    """
    # 1. Apuestas Recomendadas (mundo real)
    table_apuestas = Table(show_header=False, box=None, padding=(0, 2))

    if apuestas.get("skip_round", False):
        table_apuestas.add_row("[bold red]❌ NO APOSTAR ESTA RONDA[/bold red]")
        table_apuestas.add_row(f"[dim]{apuestas.get('alerta', '')}[/dim]")
    else:
        sorted_bets = sorted(
            apuestas["apuestas_fiat"].items(),
            key=lambda x: x[1],
            reverse=True
        )
        for sym, fiat in sorted_bets:
            pct = apuestas["apuestas_pct"][sym] * 100
            name = NOMBRE_DISPLAY[sym]
            table_apuestas.add_row(
                f"[bold cyan][{name}][/bold cyan]",
                f"→ [bold green]${fiat:,.0f}[/bold green]",
                f"[dim](Kelly: {pct:.2f}%)[/dim]"
            )

    # 2. Apuestas Fantasma (siempre se muestra)
    table_fantasma = Table(show_header=False, box=None, padding=(0, 2))

    if apuestas_fantasma is None or apuestas_fantasma.get("sin_fondos"):
        table_fantasma.add_row("[dim]Sin fondos en el mundo fantasma.[/dim]")
    elif not apuestas_fantasma.get("apuestas_fiat"):
        table_fantasma.add_row("[dim]Kelly no justifica ninguna apuesta esta ronda.[/dim]")
    else:
        sorted_f = sorted(
            apuestas_fantasma["apuestas_fiat"].items(),
            key=lambda x: x[1],
            reverse=True
        )
        for sym, fiat in sorted_f:
            name = NOMBRE_DISPLAY.get(sym, sym)
            score = señales["señales"][sym]["score"]
            table_fantasma.add_row(
                f"[bold magenta][{name}][/bold magenta]",
                f"→ [bold cyan]${fiat:,.0f}[/bold cyan]",
                f"[dim](Score: {int(score*100)}%)[/dim]"
            )
        total_f = apuestas_fantasma.get("total_fiat", 0)
        table_fantasma.add_row(
            "[dim]─────────────────────────────────[/dim]"
        )
        table_fantasma.add_row(
            f"[dim]Total en mente:[/dim]",
            f"[bold magenta]${total_f:,.0f}[/bold magenta]"
        )

    # 3. Razonamiento (usar el pre-calculado en bias_detector)
    razonamiento = señales.get("razonamiento", ["• Analizando patrones..."])
    texto_razones = "\n".join(razonamiento)

    # 4. Confianza
    score = señales["max_score"]
    confianza_pct = señales.get("confianza", int(score * 100))
    color_confianza = "green" if score >= 0.6 else "yellow" if score >= 0.35 else "red"
    barra = f"[{color_confianza}]{_bar_confianza(score)}[/] {confianza_pct}%"
    señal_txt = señales["señal_global"].upper()

    # ── Historial de rondas de la sesión ───────────────────────────────
    table_hist = None
    if historial_sesion and len(historial_sesion) > 0:
        table_hist = Table(
            show_header=True,
            header_style="bold dim",
            box=box.SIMPLE_HEAD,
            padding=(0, 1),
        )
        table_hist.add_column("Rnd",        style="dim", width=4,  justify="right")
        table_hist.add_column("Resultado",              width=14, justify="left")
        table_hist.add_column("Mult",                   width=7,  justify="right")
        table_hist.add_column("Apuesta 👻",              width=14, justify="right")
        table_hist.add_column("PnL 👻",                  width=14, justify="right")

        # Mostrar las últimas 10 rondas (más reciente abajo)
        for r in historial_sesion[-10:]:
            num       = str(r.get("ronda", "-"))
            resultado = NOMBRE_DISPLAY.get(r.get("resultado", ""), r.get("resultado", "-").upper())
            mult      = r.get("multiplicador")
            mult_s    = f"[×{mult:.0f}]" if mult and mult > 1 else "-"

            # Apuesta fantasma
            apuesta_f = r.get("total_apostado_f", 0)
            apuesta_s = (
                f"[magenta]${apuesta_f:,.0f}[/magenta]"
                if apuesta_f > 0
                else "[dim]skip[/dim]"
            )

            pnl_f = r.get("pnl_fantasma_ronda", 0.0)
            color_f = "green" if pnl_f >= 0 else "red"
            sign_f  = "+" if pnl_f >= 0 else "-"
            pnl_f_s = f"[{color_f}]{sign_f}${abs(pnl_f):,.0f}[/{color_f}]"

            # Resultado en negrita amarilla si es bonus
            is_bonus = r.get("resultado", "") in ["coin_flip", "cash_hunt", "pachinko", "crazy_time"]
            res_s = f"[bold yellow]{resultado}[/bold yellow]" if is_bonus else resultado

            # Mult en amarillo si es bonus
            mult_display = f"[yellow]{mult_s}[/yellow]" if is_bonus and mult_s != "-" else f"[dim]{mult_s}[/dim]"

            table_hist.add_row(num, res_s, mult_display, apuesta_s, pnl_f_s)

    # ── Construcción final del panel ────────────────────────────────────
    inner_table = Table.grid(padding=1)
    inner_table.add_column(justify="left")

    # Historial de rondas (si hay datos)
    if table_hist:
        inner_table.add_row("[bold]📋 HISTORIAL DE RONDAS (sesión):[/bold]")
        inner_table.add_row(table_hist)
        inner_table.add_row("-" * 50)

    inner_table.add_row("[bold]APUESTAS REALES:[/bold]")
    inner_table.add_row(table_apuestas)
    inner_table.add_row("-" * 50)

    inner_table.add_row("[bold]👻 APUESTAS EN MENTE (Bankroll Fantasma):[/bold]")
    inner_table.add_row(table_fantasma)
    inner_table.add_row("-" * 50)

    inner_table.add_row("[bold]RAZONAMIENTO:[/bold]")
    inner_table.add_row(texto_razones)
    inner_table.add_row("-" * 50)

    inner_table.add_row(f"CONFIANZA: {barra}    PERFIL: [cyan]{perfil.capitalize()}[/cyan]")
    inner_table.add_row(f"SEÑAL DE SESGO: [bold {color_confianza}]{señal_txt}[/bold {color_confianza}]")

    if apuestas.get("skip_round") and "STOP LOSS" in apuestas.get("alerta", ""):
        inner_table.add_row("")
        inner_table.add_row(f"⚠️ [bold red]{apuestas.get('alerta')}[/bold red]")

    panel = Panel(
        inner_table,
        title="[bold yellow]RECOMENDACIÓN — RONDA ACTUAL[/bold yellow]",
        border_style="yellow",
        box=box.ROUNDED
    )
    console.print(panel)


def input_resultado_ronda() -> Optional[str]:
    """Solicita al usuario el resultado de la ronda real."""
    while True:
        console.print("\n[bold cyan]¿Qué símbolo cayó realmente?[/bold cyan] (1, 2, 5, 10, cf, ch, pa, ct) o 'Q' para salir:")
        user_in = input(">> ").strip().lower()
        
        if user_in in ('q', 'quit', 'exit'):
            return None
            
        if user_in in ALIAS_SIMBOLO:
            return ALIAS_SIMBOLO[user_in]
            
        console.print("[red]❌ Símbolo no reconocido. Intenta de nuevo.[/red]")

def input_multiplicador(simbolo: str) -> Optional[float]:
    """Si cayó un bonus, pregunta el multiplicador obtenido."""
    from src.constants import BONUS_SIMBOLOS
    if simbolo not in BONUS_SIMBOLOS:
        return None
        
    while True:
        console.print(f"\n[bold magenta]Cayó {NOMBRE_DISPLAY[simbolo]}![/bold magenta] ¿Qué multiplicador pagó? (ej: 25)")
        user_in = input(">> x").strip()
        
        if not user_in:
            return 0.0  # Asumir que se perdió o no se sabe
            
        try:
            return float(user_in)
        except ValueError:
            console.print("[red]❌ Ingresa un número válido.[/red]")


# ─── Mapa Visual de la Rueda ─────────────────────────────────────────────────

# Colores por tipo de símbolo
_COLOR_SIMBOLO = {
    "crazy_time": "bold red",
    "coin_flip":  "bold yellow",
    "cash_hunt":  "bold yellow",
    "pachinko":   "bold yellow",
    "10":         "bold cyan",
    "5":          "cyan",
    "2":          "white",
    "1":          "dim white",
}

# Abreviaciones cortas para el mapa (máx 2 chars)
_ABREV = {
    "crazy_time": "CT",
    "coin_flip":  "CF",
    "cash_hunt":  "CH",
    "pachinko":   "PA",
    "10": "10",
    "5":  " 5",
    "2":  " 2",
    "1":  " 1",
}


def render_wheel_map(
    prediccion: Dict[str, Any],
    estado_rueda: Dict[str, Any],
    simbolo_caido: Optional[str] = None,
) -> None:
    """
    Renderiza el mapa visual de la rueda y la proyección de la PRÓXIMA caída.

    Se llama DESPUÉS de registrar el resultado de la ronda actual.
    El mapa muestra dónde quedó el puntero y hacia dónde va la siguiente tirada.

    Args:
        prediccion:     Dict de predict_next_landing().
        estado_rueda:   Dict de get_estado_rueda().
        simbolo_caido:  Símbolo que acaba de caer en la ronda actual (para el título).
    """
    from src.dealer_signature import RUEDA, N_SLOTS

    slot_actual   = estado_rueda.get("slot_actual")       # donde está ahora el puntero
    simbolo_act   = estado_rueda.get("simbolo_actual")    # símbolo en el puntero
    proximo_lado  = estado_rueda.get("proximo_lado", "?")  # lado predicho
    hist_lados    = estado_rueda.get("historial_lados", [])
    n_giros       = estado_rueda.get("n_giros", 0)

    slot_destino  = prediccion.get("slot_destino")        # slot más probable de caída
    dist_media    = prediccion.get("dist_media")
    confianza     = prediccion.get("confianza", 0.0)
    top5_slots    = prediccion.get("top5_slots", [])      # [(slot, sym, prob), ...]
    top5_simbolos = prediccion.get("top5_simbolos", [])
    slot_dist     = prediccion.get("slot_dist", [1/N_SLOTS]*N_SLOTS)

    # ── Construir el arco visual de la rueda (21 slots centrados en slot_actual) ─
    inner = Text()

    if slot_actual is None:
        inner.append("[sin posición aún — ingresa datos pre-giro]\n", style="dim")
    else:
        # ─── DECISIÓN DE CENTRADO ───
        # Si hay predicción, centramos el mapa en el DESTINO para ver el "futuro"
        # Si no, lo dejamos en el puntero actual.
        centro_visual = slot_destino if slot_destino is not None else slot_actual
        
        window = 10  # ventana de 21 slots
        top5_slot_ids = {s for s, _, _ in top5_slots}

        # Umbral de "zona caliente"
        probs = sorted(slot_dist, reverse=True)
        umbral_caliente = probs[int(N_SLOTS * 0.15)] if probs else 0
        umbral_tibio    = probs[int(N_SLOTS * 0.30)] if len(probs) > int(N_SLOTS*0.30) else 0

        # Fila superior: números de slot
        inner.append("Slot: ", style="dim")
        for offset in range(-window, window + 1):
            i = (centro_visual + offset) % N_SLOTS
            if i == slot_actual:
                inner.append(f"[{i:02d}]", style="bold white on dark_blue")
            elif i == slot_destino:
                inner.append(f"[{i:02d}]", style="bold black on yellow")
            else:
                inner.append(f" {i:02d} ", style="dim")
        inner.append("\n")

        # Fila de símbolos
        inner.append("Sym:  ", style="dim")
        for offset in range(-window, window + 1):
            i = (centro_visual + offset) % N_SLOTS
            sym = RUEDA[i]
            abrev = _ABREV.get(sym, sym[:2])
            color = _COLOR_SIMBOLO.get(sym, "white")
            prob_i = slot_dist[i]

            if i == slot_actual:
                inner.append(f" {abrev} ", style="bold white on dark_blue")
            elif i == slot_destino:
                inner.append(f"▶{abrev}◀", style="bold black on yellow")
            elif prob_i >= umbral_caliente:
                inner.append(f"[{abrev}]", style=f"bold red")
            elif prob_i >= umbral_tibio:
                inner.append(f" {abrev} ", style=f"bold {color}")
            elif i in top5_slot_ids:
                inner.append(f" {abrev} ", style=f"{color}")
            else:
                inner.append(f" {abrev} ", style="dim")
        inner.append("\n")

        # Fila de intensidad (heatmap)
        inner.append("Heat: ", style="dim")
        max_prob = max(slot_dist) or 1.0
        for offset in range(-window, window + 1):
            i = (centro_visual + offset) % N_SLOTS
            rel = slot_dist[i] / max_prob
            if rel >= 0.80:   inner.append(" ██ ", style="bold red")
            elif rel >= 0.55: inner.append(" ▓▓ ", style="yellow")
            elif rel >= 0.30: inner.append(" ▒▒ ", style="cyan dim")
            elif rel >= 0.10: inner.append(" ░░ ", style="dim")
            else:             inner.append(" ·· ", style="dim")
        inner.append("\n")

        # Leyenda de posición
        sym_act_display = NOMBRE_DISPLAY.get(simbolo_act, simbolo_act) if simbolo_act else "?"
        sym_dest_display = NOMBRE_DISPLAY.get(RUEDA[slot_destino], RUEDA[slot_destino]) if slot_destino is not None else "?"
        inner.append(
            f"\n  📍 Puntero en: "
            f"[bold white on dark_blue] slot {slot_actual} [{sym_act_display}] [/]"
            f"   →(~{dist_media or '?'} slots)→   "
            f"[bold black on yellow] slot {slot_destino} [{sym_dest_display}] ▶ [/]\n"
        )

    # ── Panel de alternancia de lados ─────────────────────────────────────────
    lado_color = {"izq": "cyan", "der": "magenta", "centro": "white"}
    lado_sym   = {"izq": "◀", "der": "▶", "centro": "●"}
    hist_txt = Text("  Historial lados: ", style="dim")
    for lado in hist_lados:
        color = lado_color.get(lado, "white")
        sym   = lado_sym.get(lado, lado)
        hist_txt.append(f" {sym} ", style=f"bold {color}")

    proximo_color = lado_color.get(proximo_lado, "white")
    proximo_sym   = lado_sym.get(proximo_lado, proximo_lado)
    hist_txt.append("  →  Predicho: ", style="dim")
    hist_txt.append(f" {proximo_sym} {proximo_lado.upper()} ", style=f"bold {proximo_color} on grey23")
    inner.append(hist_txt)
    inner.append("\n")

    # ── Top 5 símbolos predichos ──────────────────────────────────────────────
    if top5_simbolos:
        inner.append("\n  Top símbolos para próxima tirada:\n", style="bold dim")
        max_prob_sym = top5_simbolos[0][1] if top5_simbolos else 1.0
        for sym, prob in top5_simbolos:
            nombre = NOMBRE_DISPLAY.get(sym, sym)
            bar_filled = int((prob / max_prob_sym) * 16)
            bar = "█" * bar_filled + "░" * (16 - bar_filled)
            pct = prob * 100
            color = _COLOR_SIMBOLO.get(sym, "white")
            inner.append(f"    [{nombre:<10}] ", style="dim")
            inner.append(bar, style=color)
            inner.append(f"  {pct:4.1f}%\n", style="dim")

    # ── Confianza de la predicción ────────────────────────────────────────────
    conf_color = "green" if confianza >= 0.5 else "yellow" if confianza >= 0.25 else "red"
    conf_bar_fill = int(confianza * 10)
    conf_bar = "█" * conf_bar_fill + "░" * (10 - conf_bar_fill)
    inner.append(
        f"\n  Confianza predicción: [{conf_color}]{conf_bar} {int(confianza*100)}%[/{conf_color}]"
        f"   (basada en {prediccion.get('slot_inicio', '?')} → {prediccion.get('slot_destino', '?')} "
        f"vía {proximo_lado})"
    )

    # ── Título dinmico del panel ───────────────────────────────────────────────
    if simbolo_caido:
        nombre_caido = NOMBRE_DISPLAY.get(simbolo_caido, simbolo_caido.upper())
        title = f"[bold green]MAPA DE RUEDA[/bold green] [dim]Cayó: [bold yellow]{nombre_caido}[/bold yellow] → Proyección PROXIMA Tirada[/dim]"
    else:
        title = "[bold green]MAPA DE RUEDA — PROYECCIÓN PRÓXIMA TIRADA[/bold green]"

    panel = Panel(
        inner,
        title=title,
        border_style="green",
        box=box.ROUNDED,
    )
    console.print(panel)


# ─── Dealer Signature UI ──────────────────────────────────────────────────────

def render_dealer_panel(perfil_resumen: Dict[str, Any]) -> None:
    """
    Muestra el panel de la firma del crupier activo.
    Recibe el dict de get_perfil_resumen() del módulo dealer_signature.
    No modifica ningún dato — solo visualización.
    """
    n_obs     = perfil_resumen.get("n_obs", 0)
    confiable = perfil_resumen.get("confiable", False)
    dealer_id = perfil_resumen.get("dealer_id", "?") 
    top3      = perfil_resumen.get("top3_simbolos", [])
    bias_lado = perfil_resumen.get("bias_lado", {})
    intens    = perfil_resumen.get("intensidad_freq", {})
    vuelta_m  = perfil_resumen.get("vuelta_media", 0.0)

    t = Table(show_header=False, box=None, padding=(0, 2))

    # Dealer ID + confianza
    status_color = "green" if confiable else "yellow"
    status_txt   = "✅ Perfil confiable" if confiable else f"⏳ Acumulando ({n_obs}/{10} obs)"
    t.add_row(
        f"[bold]Crupier:[/bold]",
        f"[bold cyan]{dealer_id}[/bold cyan]",
        f"[{status_color}]{status_txt}[/{status_color}]",
    )

    # Top 3 símbolos predichos
    if confiable and top3:
        t.add_row("")  # spacer
        t.add_row("[bold]Top zonas estimadas:[/bold]")
        for sym, prob in top3:
            nombre = NOMBRE_DISPLAY.get(sym, sym)
            bar_len = int(prob * 60)
            bar = "▓" * bar_len + "░" * (20 - min(bar_len, 20))
            t.add_row(
                f"  [bold magenta]{nombre}[/bold magenta]",
                f"[cyan]{bar}[/cyan]",
                f"[dim]{prob*100:.1f}%[/dim]",
            )

    # Estadísticas del perfil
    if n_obs > 0:
        t.add_row("")  # spacer
        lado_dom  = max(bias_lado, key=lambda k: bias_lado[k]) if bias_lado else "?"
        intens_dom = max(intens, key=lambda k: intens[k]) if intens else "?"
        t.add_row(
            f"[dim]Lado dominante:[/dim]",
            f"[dim]{lado_dom} ({bias_lado.get(lado_dom, 0)*100:.0f}%)[/dim]",
        )
        t.add_row(
            f"[dim]Intensidad dominante:[/dim]",
            f"[dim]{intens_dom} ({intens.get(intens_dom, 0)*100:.0f}%)[/dim]",
        )
        t.add_row(
            f"[dim]Vueltas de acomodo prom.:[/dim]",
            f"[dim]{vuelta_m:.1f}[/dim]",
        )

    panel = Panel(
        t,
        title="[bold blue]🎯 FIRMA DEL CRUPIER[/bold blue]",
        border_style="blue",
        box=box.ROUNDED,
    )
    console.print(panel)


def input_dealer_pre_giro(default_simbolo: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """
    Solicita al usuario los inputs físicos del crupier antes del giro.
    """
    console.print("\n[bold blue]🎯 FIRMA DEL CRUPIER[/bold blue] — Ingresa datos PRE-GIRO (ENTER para saltar):")

    # ── Símbolo en el puntero ──────────────────────────────────────────
    msg = "  [cyan]Símbolo en el puntero[/cyan] (1, 2, 5, 10, cf, ch, pa, ct)"
    if default_simbolo:
        msg += f" [bold yellow][Default: {default_simbolo}][/bold yellow]"
    console.print(f"{msg}:")
    
    raw_sim = input("  >> ").strip().lower()
    
    if not raw_sim:
        if default_simbolo:
            simbolo_inicio = default_simbolo
        else:
            return None   # Saltar todo el registro si no hay default y no escribió nada

    else:
        simbolo_inicio = ALIAS_SIMBOLO.get(raw_sim, raw_sim)
    # Verificar símbolo válido contra la rueda
    from src.dealer_signature import SYMBOL_INDICES
    if simbolo_inicio not in SYMBOL_INDICES:
        console.print(f"[yellow]⚠ Símbolo '{simbolo_inicio}' no reconocido, usando 'indefinido' → saltando registro.[/yellow]")
        return None

    # ── Lado del crupier ───────────────────────────────────────────────
    while True:
        console.print("  [cyan]Lado del crupier[/cyan] (izq / der / centro):")
        lado = input("  >> ").strip().lower()
        if lado in ("izq", "der", "centro", "i", "d", "c"):
            # Normalizar abreviaciones
            lado = {"i": "izq", "d": "der", "c": "centro"}.get(lado, lado)
            break
        console.print("[red]❌ Ingresa: izq, der o centro[/red]")

    # ── Vueltas de acomodo ────────────────────────────────────────────
    while True:
        console.print("  [cyan]Vueltas de acomodo[/cyan] (0-15, ej: 1.5):")
        raw_v = input("  >> ").strip()
        try:
            vueltas = max(0.0, min(15.0, float(raw_v)))
            break
        except ValueError:
            console.print("[red]❌ Ingresa un número (puede ser decimal) entre 0 y 15.[/red]")

    # ── Intensidad del giro ───────────────────────────────────────────
    while True:
        console.print("  [cyan]Intensidad del giro[/cyan] (corto / medio / largo):")
        intens = input("  >> ").strip().lower()
        if intens in ("corto", "medio", "largo", "c", "m", "l"):
            intens = {"c": "corto", "m": "medio", "l": "largo"}.get(intens, intens)
            break
        console.print("[red]❌ Ingresa: corto, medio o largo[/red]")

    return {
        "simbolo_inicio":  simbolo_inicio,
        "lado_crupier":    lado,
        "vueltas_acomodo": vueltas,
        "intensidad":      intens,
    }


def input_corregir_slot() -> Optional[int]:
    """
    Solicita al usuario que corrija manualmente el slot exacto del puntero.

    Usar cuando el sistema marcó el símbolo correcto pero el índice (posición)
    es incorrecto porque hay varios slots del mismo símbolo en la rueda.

    Muestra todos los slots disponibles del símbolo actual para ayudar
    al usuario a elegir el correcto.

    Returns:
        slot_idx (int) si el usuario lo eligió, None si saltó (ENTER).
    """
    from src.dealer_signature import get_estado_rueda, get_slots_para_simbolo, RUEDA

    estado = get_estado_rueda()
    slot_actual   = estado.get("slot_actual")
    simbolo_act   = estado.get("simbolo_actual", "?")

    if slot_actual is None:
        console.print("[yellow]⚠ No hay posición de rueda registrada aun.[/yellow]")
        return None

    # Mostrar todos los slots del símbolo actual
    slots_candidatos = get_slots_para_simbolo(simbolo_act)

    console.print(f"\n[bold yellow]🔧 CORRECCIÓN DE SLOT[/bold yellow]")
    console.print(f"  Símbolo actual: [bold cyan]{simbolo_act}[/bold cyan]  |  Slot actual en memoria: [bold white]{slot_actual}[/bold white]")
    console.print(f"  Todos los slots de '{simbolo_act}' en la rueda:")

    for idx, sym in slots_candidatos:
        marker = " ← [bold green](actual)[/bold green]" if idx == slot_actual else ""
        console.print(f"    [{idx:02d}] {sym}{marker}")

    console.print(f"  Ingresa el número de slot correcto (0-53) o ENTER para cancelar:")
    raw = input("  >> ").strip()

    if not raw:
        return None

    try:
        nuevo_slot = int(raw)
        if not (0 <= nuevo_slot < 54):
            console.print("[red]❌ Slot fuera de rango (0-53)[/red]")
            return None
        # Verificar que es del mismo símbolo
        sym_en_slot = RUEDA[nuevo_slot]
        if sym_en_slot != simbolo_act:
            console.print(
                f"[yellow]⚠ El slot {nuevo_slot} contiene '{sym_en_slot}', "
                f"no '{simbolo_act}'. ¿Seguro que es correcto? (s/N)[/yellow]"
            )
            conf = input("  >> ").strip().lower()
            if conf not in ("s", "si", "y", "yes"):
                return None
        return nuevo_slot
    except ValueError:
        console.print("[red]❌ Ingresa un número entero.[/red]")
        return None
