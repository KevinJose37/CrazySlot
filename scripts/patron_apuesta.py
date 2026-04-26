"""
patron_apuesta.py
==================
Analiza las últimas N rondas del historial para determinar si es buen momento
para apostar o no, basándose en patrones estadísticos de Crazy Time.

Uso:
    python scripts/patron_apuesta.py                    # últimas 50 rondas
    python scripts/patron_apuesta.py --n 30             # últimas 30 rondas
    python scripts/patron_apuesta.py --n 100 --verbose  # detalle completo
    python scripts/patron_apuesta.py --n 50 --watch     # modo monitor (actualiza cada 30s)

Lógica de señales:
    🟢 APOSTAR  → Baja frecuencia de bonos recientes + deuda estadística acumulada
    🟡 ESPERAR  → Señales mixtas o situación neutral
    🔴 NO APOSTAR → Alta concentración de bonos recientes (ruleta ya pagó)
"""

import json
import sys
import os
import time
import argparse
from datetime import datetime, timezone, timedelta
from collections import Counter

# ─── Config ──────────────────────────────────────────────────────────────────
BASE_DIR      = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HISTORIAL     = os.path.join(BASE_DIR, "data", "historial_caidas.jsonl")
UTC5          = timezone(timedelta(hours=-5))

# Probabilidades teóricas Crazy Time (%)
TEORICO = {
    "1":          45.6,
    "2":          25.3,
    "5":          11.3,
    "10":          6.8,
    "coin_flip":   5.1,
    "pachinko":    3.0,
    "cash_hunt":   2.0,
    "crazy_time":  1.0,
}
BONOS   = {"coin_flip", "pachinko", "cash_hunt", "crazy_time"}
NUMEROS = {"1", "2", "5", "10"}

TEORICO_BONOS_PCT   = sum(TEORICO[b] for b in BONOS)      # 11.1%
TEORICO_NUM_PCT     = sum(TEORICO[n] for n in NUMEROS)     # 88.9%

# ─── Umbrales de señal ───────────────────────────────────────────────────────
# Ajustados con el análisis del modelo god:
#   - Sesión ganadora tuvo 0% CT/CH en las 50 previas → deuda → 🟢
#   - Sesión ganadora en curso: 26.9% bonos → ya pagó → 🔴

UMBRAL_BONOS_ALTO   = 18.0   # % bonos en ventana → ya pagó mucho → 🔴
UMBRAL_BONOS_BAJO   = 8.0    # % bonos en ventana → deuda acumulada → 🟢
UMBRAL_NUM1_ALTO    = 42.0   # % "1" en ventana → muy por encima del normal → deuda de bonos
UMBRAL_CT_AUSENTE   = 20     # rondas sin crazy_time → señal de deuda CT
UMBRAL_CH_AUSENTE   = 15     # rondas sin cash_hunt → señal de deuda CH
UMBRAL_DOBLES_BONO  = 3      # bonos consecutivos en ventana → ya pagó → 🔴

# ─── Helpers ─────────────────────────────────────────────────────────────────
def ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))

def cargar_historial() -> list[dict]:
    registros = []
    with open(HISTORIAL, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            r["_dt"] = ts(r["ts"])
            registros.append(r)
    registros.sort(key=lambda x: x["_dt"])
    return registros

def limpiar_pantalla():
    os.system("cls" if os.name == "nt" else "clear")

# ─── Análisis principal ───────────────────────────────────────────────────────
def analizar(ventana: list[dict], n_total: int, verbose: bool = False):
    """Ejecuta el análisis sobre las últimas N rondas y retorna la señal."""
    n = len(ventana)
    if n == 0:
        print("  ⚠️  Sin rondas disponibles para analizar.")
        return

    c = Counter(r["resultado"] for r in ventana)
    ahora_local = datetime.now(UTC5).strftime("%Y-%m-%d %H:%M:%S")

    # ── Métricas base
    n_bonos   = sum(c.get(b, 0) for b in BONOS)
    n_numeros = sum(c.get(nu, 0) for nu in NUMEROS)
    pct_bonos = n_bonos / n * 100
    pct_num   = n_numeros / n * 100

    # ── Rondas desde el último de cada bono
    resultados_lista = [r["resultado"] for r in ventana]
    def rondas_desde_ultimo(sym):
        for i in range(len(resultados_lista) - 1, -1, -1):
            if resultados_lista[i] == sym:
                return len(resultados_lista) - 1 - i
        return n  # nunca apareció en la ventana

    gap_ct = rondas_desde_ultimo("crazy_time")
    gap_ch = rondas_desde_ultimo("cash_hunt")
    gap_cf = rondas_desde_ultimo("coin_flip")
    gap_pa = rondas_desde_ultimo("pachinko")

    # ── Racha actual de números (desde el último bono)
    racha_nums = 0
    for r in reversed(resultados_lista):
        if r in NUMEROS:
            racha_nums += 1
        else:
            break

    # ── Racha de bonos al final de la ventana (último tramo)
    racha_bonos_final = 0
    for r in reversed(resultados_lista):
        if r in BONOS:
            racha_bonos_final += 1
        else:
            break

    # ── Bonos consecutivos (en cualquier punto de la ventana)
    max_bono_consec = cur = 0
    for r in resultados_lista:
        if r in BONOS:
            cur += 1
            max_bono_consec = max(max_bono_consec, cur)
        else:
            cur = 0

    # ── Tendencia: comparar primera mitad vs segunda mitad
    mitad = n // 2
    primera_mitad = ventana[:mitad]
    segunda_mitad = ventana[mitad:]
    bonos_1 = sum(1 for r in primera_mitad if r["resultado"] in BONOS)
    bonos_2 = sum(1 for r in segunda_mitad if r["resultado"] in BONOS)
    tendencia_bonos = bonos_2 - bonos_1  # positivo = acelerando bonos

    # ── Número más dominante en la ventana
    num_dom = max(NUMEROS, key=lambda x: c.get(x, 0))
    pct_dom = c.get(num_dom, 0) / n * 100
    desv_dom = pct_dom - TEORICO.get(num_dom, 0)

    # ── Sistema de puntuación de señal
    # Puntos positivos → apostar; negativos → no apostar
    puntos = 0
    razones_pos = []
    razones_neg = []

    # Factor 1: Concentración de bonos reciente
    desv_bonos = pct_bonos - TEORICO_BONOS_PCT  # positivo = más bonos de lo normal
    if pct_bonos < UMBRAL_BONOS_BAJO:
        puntos += 3
        razones_pos.append(f"Bonos escasos: {pct_bonos:.1f}% vs teórico {TEORICO_BONOS_PCT:.1f}%  → deuda de {TEORICO_BONOS_PCT - pct_bonos:.1f} pp")
    elif pct_bonos > UMBRAL_BONOS_ALTO:
        puntos -= 3
        razones_neg.append(f"Bonos en exceso: {pct_bonos:.1f}% vs teórico {TEORICO_BONOS_PCT:.1f}%  → ya pagó {pct_bonos - TEORICO_BONOS_PCT:.1f} pp de más")

    # Factor 2: Ausencia de Crazy Time
    if gap_ct >= UMBRAL_CT_AUSENTE:
        puntos += 2
        razones_pos.append(f"Crazy Time ausente: {gap_ct} rondas sin CT (umbral={UMBRAL_CT_AUSENTE})")
    elif gap_ct < 5:
        puntos -= 2
        razones_neg.append(f"Crazy Time reciente: hace solo {gap_ct} rondas")

    # Factor 3: Ausencia de Cash Hunt
    if gap_ch >= UMBRAL_CH_AUSENTE:
        puntos += 1
        razones_pos.append(f"Cash Hunt ausente: {gap_ch} rondas sin CH (umbral={UMBRAL_CH_AUSENTE})")
    elif gap_ch < 3:
        puntos -= 1
        razones_neg.append(f"Cash Hunt reciente: hace solo {gap_ch} rondas")

    # Factor 4: Dominancia del "1" (gran deuda de diversidad)
    pct_1 = c.get("1", 0) / n * 100
    if pct_1 > UMBRAL_NUM1_ALTO:
        puntos += 2
        razones_pos.append(f"\"1\" sobredominante: {pct_1:.1f}% (teórico 45.6%)  → espacio para bonos")
    elif pct_1 < 25:
        puntos -= 1
        razones_neg.append(f"\"1\" infrecuente: {pct_1:.1f}% (teórico 45.6%)  → ya compensó")

    # Factor 5: Racha de números consecutivos al final (sin bono)
    if racha_nums >= 8:
        puntos += 2
        razones_pos.append(f"Racha actual de {racha_nums} números sin bono → presión acumulada")
    elif racha_nums >= 5:
        puntos += 1
        razones_pos.append(f"Racha de {racha_nums} números consecutivos recientes")

    # Factor 6: Bonos consecutivos al final (ya pagó)
    if racha_bonos_final >= 2:
        puntos -= 2
        razones_neg.append(f"Últimas {racha_bonos_final} rondas fueron bonos seguidos → clúster reciente")

    # Factor 7: Tendencia creciente/decreciente de bonos
    if tendencia_bonos < -2:
        puntos += 1
        razones_pos.append(f"Tendencia bonos decreciente: {bonos_1}→{bonos_2} (primera→segunda mitad)")
    elif tendencia_bonos > 2:
        puntos -= 1
        razones_neg.append(f"Tendencia bonos acelerada: {bonos_1}→{bonos_2} (primera→segunda mitad)")

    # Factor 8: Bonos dobles (consecutivos) en la ventana
    if max_bono_consec >= UMBRAL_DOBLES_BONO:
        puntos -= 2
        razones_neg.append(f"Clúster de {max_bono_consec} bonos consecutivos en la ventana")

    # ── Determinar señal final
    if puntos >= 4:
        signal_emoji = "🟢"
        signal_text  = "APOSTAR"
        signal_desc  = "Las condiciones estadísticas son favorables."
    elif puntos <= -2:
        signal_emoji = "🔴"
        signal_text  = "NO APOSTAR"
        signal_desc  = "La ruleta acaba de pagar. Esperar nueva deuda."
    else:
        signal_emoji = "🟡"
        signal_text  = "ESPERAR"
        signal_desc  = "Señales mixtas. Observar más rondas."

    # ─── OUTPUT ─────────────────────────────────────────────────────────────
    W = 66
    print("═" * W)
    print(f"  DETECTOR DE PATRÓN — CRAZY TIME          {ahora_local}")
    print(f"  Analizando últimas {n} rondas  (total historial: {n_total})")
    print("═" * W)

    # Tabla de frecuencias
    print()
    print(f"  {'SÍMBOLO':<16} │ {'OBS':>4} │ {'OBS%':>6} │ {'TEOR%':>6} │ {'DESV':>8} │ GAP")
    print(f"  {'─'*16}─┼─{'─'*4}─┼─{'─'*6}─┼─{'─'*6}─┼─{'─'*8}─┼────")
    for sym, teo in sorted(TEORICO.items(), key=lambda x: -x[1]):
        obs     = c.get(sym, 0)
        obs_pct = obs / n * 100
        desv    = obs_pct - teo
        signo   = "+" if desv >= 0 else ""
        flag    = " ◄◄" if abs(desv) > 5 else ""
        es_bono = "★ " if sym in BONOS else "  "
        gap_sym = rondas_desde_ultimo(sym)
        gap_str = f"{gap_sym} r." if gap_sym < n else f">{n} r."
        print(
            f"  {es_bono}{sym:<14} │ {obs:>4} │ {obs_pct:>5.1f}% │ {teo:>5.1f}% │ "
            f"{signo}{desv:>6.1f} pp │ {gap_str}{flag}"
        )
    print(f"  {'─'*16}─┼─{'─'*4}─┼─{'─'*6}─┼─{'─'*6}─┼─{'─'*8}─┼────")
    print(f"  ★ BONOS (total)   │ {n_bonos:>4} │ {pct_bonos:>5.1f}% │ {TEORICO_BONOS_PCT:>5.1f}% │ {pct_bonos - TEORICO_BONOS_PCT:>+6.1f} pp │")

    # Métricas de patrón
    print()
    print(f"  {'─'*W}")
    print(f"  MÉTRICAS DE PATRÓN")
    print(f"  {'─'*W}")
    print(f"  Racha actual sin bono      : {racha_nums:>3} rondas    {'⚠️  PRESIÓN ACUMULADA' if racha_nums >= 8 else ''}")
    print(f"  Racha bonos al final       : {racha_bonos_final:>3} rondas    {'⚠️  CLÚSTER RECIENTE' if racha_bonos_final >= 2 else ''}")
    print(f"  Max bonos consecutivos     : {max_bono_consec:>3}")
    print(f"  Gap Crazy Time             : {gap_ct:>3} rondas    {'🚨 AUSENTE' if gap_ct >= UMBRAL_CT_AUSENTE else ''}")
    print(f"  Gap Cash Hunt              : {gap_ch:>3} rondas    {'🚨 AUSENTE' if gap_ch >= UMBRAL_CH_AUSENTE else ''}")
    print(f"  Gap Coin Flip              : {gap_cf:>3} rondas")
    print(f"  Gap Pachinko               : {gap_pa:>3} rondas")
    print(f"  Tendencia bonos (1a→2a mi.): {bonos_1}→{bonos_2}         {'↓ bajando' if tendencia_bonos < 0 else ('↑ subiendo' if tendencia_bonos > 0 else '= estable')}")
    print(f"  Número dominante           : \"{num_dom}\" al {pct_dom:.1f}%  (desv {desv_dom:+.1f} pp)")
    print(f"  Puntuación señal           : {puntos:+d}")

    # Razones
    if razones_pos or razones_neg:
        print()
        print(f"  {'─'*W}")
        print(f"  FACTORES DETECTADOS")
        print(f"  {'─'*W}")
        for r in razones_pos:
            print(f"  ✅  {r}")
        for r in razones_neg:
            print(f"  ❌  {r}")

    # Señal final
    print()
    print("═" * W)
    print(f"  {signal_emoji}  SEÑAL: {signal_text}  (score={puntos:+d})")
    print(f"     {signal_desc}")
    print("═" * W)

    # Últimas N rondas visualizadas si verbose
    if verbose:
        print()
        print(f"  {'─'*W}")
        print(f"  SECUENCIA ÚLTIMAS {n} RONDAS (más antiguo → más reciente)")
        print(f"  {'─'*W}")
        for i, r in enumerate(ventana, 1):
            hora   = r["_dt"].astimezone(UTC5).strftime("%H:%M")
            sym    = r["resultado"]
            multi  = r.get("multiplicador")
            multi_str = f" ×{multi}" if multi else ""
            marca  = " ◄ BONO" if sym in BONOS else ""
            print(f"  {i:>3}. [{hora}] {sym:<16}{multi_str:<8}{marca}")

    return signal_text


# ─── Entry point ─────────────────────────────────────────────────────────────
def parse_args():
    p = argparse.ArgumentParser(
        description="Detecta si es buen momento para apostar en Crazy Time",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos:
  python scripts/patron_apuesta.py                   # últimas 50 rondas
  python scripts/patron_apuesta.py --n 30            # últimas 30 rondas
  python scripts/patron_apuesta.py --n 100 --verbose # con detalle de rondas
  python scripts/patron_apuesta.py --n 50 --watch    # modo monitor (auto-refresh)
  python scripts/patron_apuesta.py --n 50 --watch --intervalo 20
"""
    )
    p.add_argument("--n",          type=int, default=50,
                   help="Número de últimas rondas a analizar (default: 50)")
    p.add_argument("--verbose",    action="store_true",
                   help="Mostrar la secuencia completa de rondas")
    p.add_argument("--watch",      action="store_true",
                   help="Modo monitor: relee el historial cada N segundos")
    p.add_argument("--intervalo",  type=int, default=30,
                   help="Segundos entre actualizaciones en modo --watch (default: 30)")
    return p.parse_args()


def main():
    args = parse_args()

    if args.watch:
        print(f"  Modo WATCH — actualizando cada {args.intervalo}s. Ctrl+C para salir.")
        time.sleep(1)

    while True:
        if args.watch:
            limpiar_pantalla()

        registros  = cargar_historial()
        n_total    = len(registros)
        ventana    = registros[-args.n:] if n_total >= args.n else registros

        analizar(ventana, n_total, verbose=args.verbose)

        if not args.watch:
            break

        print(f"\n  Próxima actualización en {args.intervalo}s...  [Ctrl+C para salir]")
        try:
            time.sleep(args.intervalo)
        except KeyboardInterrupt:
            print("\n  Monitor detenido.")
            break


if __name__ == "__main__":
    main()
