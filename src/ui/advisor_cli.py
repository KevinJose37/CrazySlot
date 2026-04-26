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

    # 3. Razonamiento
    razones = []
    for sym in señales["top_apuestas"][:2]:
        info = señales["señales"][sym]
        if info["score"] >= 0.2:
            name = NOMBRE_DISPLAY[sym]
            r_gap = f"lleva {info['gap_actual']} rondas sin caer (esperado: ~{info['gap_esperado']}). "
            if info["señal_gap"] != "normal":
                r_gap += f"[bold yellow]Gap {info['señal_gap'].replace('_', ' ')}[/bold yellow]. "
            r_dev = ""
            if abs(info["dev_50"]) > 0.03:
                sign = "+" if info["dev_50"] > 0 else ""
                r_dev = f"Dev. frecuencia: {sign}{info['dev_50_pct']}% sobre lo teórico."
            razones.append(f"• [bold]{name}[/bold] {r_gap}{r_dev}")

    if señales["cluster_bonus"]:
        razones.append("• [bold red]🔥 Modo Caliente de Bonus[/bold red]: >=3 bonus recientes.")

    if not razones:
        razones.append("• Sin anomalías fuertes detectadas en esta ronda.")

    texto_razones = "\n".join(razones)

    # 4. Confianza
    score = señales["max_score"]
    color_confianza = "green" if score >= 0.6 else "yellow" if score >= 0.35 else "red"
    barra = f"[{color_confianza}]{_bar_confianza(score)}[/] {int(score*100)}%"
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
