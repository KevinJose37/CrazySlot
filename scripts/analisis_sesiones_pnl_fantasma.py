"""
analisis_sesiones_pnl_fantasma.py
===================================
Analiza el experience_buffer.jsonl y historial_caidas.jsonl para:
- Agrupar sesiones donde hay PnL fantasma (bankroll_antes != bankroll_despues en alguna ronda)
- Por sesión: historial usado (caídas antes de la sesión), PnL fantasma, winrate, horario (UTC-5)
- Comparar bloques cortos vs largos de sesiones
- Identificar qué cantidad de historial usaron las mejores sesiones del viernes

WinRate ponderado por fichas
-----------------------------
  Si el agente apuesta a 4 símbolos y solo 1 acierta, el winrate de esa
  ronda es 1/4 = 25%, NO 100%. Se mide:
      fichas_acertadas_total / fichas_apostadas_total
  donde cada apuesta individual cuenta como 1 ficha, sin importar el monto.

Uso:
    python scripts/analisis_sesiones_pnl_fantasma.py
    python scripts/analisis_sesiones_pnl_fantasma.py --detalle
    python scripts/analisis_sesiones_pnl_fantasma.py --solo-positivas
"""

import json
import sys
import os
from datetime import datetime, timezone, timedelta
from collections import defaultdict

# ───────────────────────── Config ─────────────────────────
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXPERIENCE_BUFFER = os.path.join(BASE_DIR, "data", "experience_buffer.jsonl")
HISTORIAL_CAIDAS  = os.path.join(BASE_DIR, "data", "historial_caidas.jsonl")

UTC_MINUS_5 = timezone(timedelta(hours=-5))

DETALLE     = "--detalle"     in sys.argv
SOLO_POS    = "--solo-positivas" in sys.argv
SIN_CERO    = "--sin-cero"    in sys.argv   # excluye sesiones con PnL exactamente 0
TOP_N       = 15  # top sesiones ganadoras

# ───────────────────────── Helpers ────────────────────────
def parse_ts(ts_str: str) -> datetime:
    """Parsea timestamp ISO con offset o Z."""
    ts_str = ts_str.replace("Z", "+00:00")
    return datetime.fromisoformat(ts_str)

def to_local(dt: datetime) -> datetime:
    return dt.astimezone(UTC_MINUS_5)

def fmt_local(dt: datetime) -> str:
    return to_local(dt).strftime("%Y-%m-%d %H:%M:%S (UTC-5)")

def fmt_local_short(dt: datetime) -> str:
    return to_local(dt).strftime("%m/%d %H:%M")

# ───────────────────────── Carga ──────────────────────────
print("=" * 70)
print("  ANÁLISIS PnL FANTASMA — EXPERIENCE BUFFER + HISTORIAL CAÍDAS")
print("=" * 70)

# 1. Cargar historial_caidas completo (cronológico)
caidas_global: list[dict] = []
with open(HISTORIAL_CAIDAS, encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        r["_dt"] = parse_ts(r["ts"])
        caidas_global.append(r)

caidas_global.sort(key=lambda x: x["_dt"])
print(f"\n📁 historial_caidas.jsonl → {len(caidas_global)} registros cargados")

# 2. Cargar experience_buffer
buffer_rows: list[dict] = []
with open(EXPERIENCE_BUFFER, encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        r["_dt"] = parse_ts(r["timestamp"])
        buffer_rows.append(r)

buffer_rows.sort(key=lambda x: x["_dt"])
print(f"📁 experience_buffer.jsonl → {len(buffer_rows)} registros cargados")

# ───────────────────── Construir sesiones ─────────────────
# Agrupamos por sesion_id manteniendo orden cronológico de sesiones
sesiones_orden: list[str] = []
sesiones: dict[str, list[dict]] = defaultdict(list)

for r in buffer_rows:
    sid = r["sesion_id"]
    if sid not in sesiones:
        sesiones_orden.append(sid)
    sesiones[sid].append(r)

print(f"📊 Sesiones únicas encontradas: {len(sesiones_orden)}")

# ───────────────────── Análisis por sesión ────────────────
resultados: list[dict] = []

for idx, sid in enumerate(sesiones_orden):
    rows = sesiones[sid]
    rows.sort(key=lambda x: x["_dt"])

    inicio_dt = rows[0]["_dt"]
    fin_dt    = rows[-1]["_dt"]

    # ── Cuántas caídas del historial conocía el modelo AL INICIO de la sesión
    # (caídas registradas ANTES del timestamp de inicio de la sesión)
    caidas_previas = [c for c in caidas_global if c["_dt"] < inicio_dt]
    n_historial = len(caidas_previas)

    # ── PnL fantasma: diferencia bankroll al final vs inicio
    bankroll_inicio = rows[0]["bankroll_antes"]
    bankroll_fin    = rows[-1]["bankroll_despues"]
    pnl_fantasma    = bankroll_fin - bankroll_inicio

    # ── También calculamos el PnL acumulado ronda por ronda
    pnl_por_ronda: list[float] = []
    for r in rows:
        delta = r["bankroll_despues"] - r["bankroll_antes"]
        pnl_por_ronda.append(delta)

    pnl_acum_total = sum(pnl_por_ronda)

    # ── Rondas apostadas (skip_round=False)
    rondas_apostadas = [r for r in rows if not r["accion_tomada"].get("skip_round", True)]
    n_rondas_total   = len(rows)
    n_apostadas      = len(rondas_apostadas)

    # ── Winrate PONDERADO POR FICHAS
    # Por cada ronda apostada contamos cuántas apuestas individuales hizo el agente
    # y cuántas de esas apuestas correspondían al símbolo que cayó.
    # Ejemplo: agente apuesta a {"1": 5000, "coin_flip": 3000} → 2 fichas apostadas.
    # Si cae "1"  → 1 ficha acertada / 2 fichas totales = 50%.
    # Si cae "2"  → 0 fichas acertadas / 2 fichas totales = 0%.
    fichas_acertadas = 0
    fichas_apostadas = 0
    for r in rondas_apostadas:
        apuestas = r["accion_tomada"].get("apuestas_pct", {})
        if not apuestas:
            apuestas = r["accion_tomada"].get("apuestas_fiat", {})
        n_fichas_ronda = len(apuestas)          # cuántos símbolos apostó
        if n_fichas_ronda == 0:
            continue
        resultado_ronda = str(r.get("resultado", ""))
        # Acertó si el símbolo que cayó estaba en las apuestas
        acierto = 1 if resultado_ronda in apuestas else 0
        fichas_apostadas += n_fichas_ronda
        fichas_acertadas += acierto

    winrate = fichas_acertadas / fichas_apostadas if fichas_apostadas > 0 else 0.0

    # Mantenemos también la métrica de "rondas donde hubo ganancia" para PnL
    rondas_ganadoras = [r for r in rondas_apostadas if r["bankroll_despues"] > r["bankroll_antes"]]

    # ── Duracion
    duracion_min = (fin_dt - inicio_dt).total_seconds() / 60

    # ── Reward total (proxy de confianza RL)
    reward_total = sum(r.get("reward", 0) for r in rows)

    resultados.append({
        "idx":                idx + 1,
        "sesion_id":          sid,
        "inicio_utc":         inicio_dt,
        "fin_utc":            fin_dt,
        "inicio_local":       fmt_local(inicio_dt),
        "fin_local":          fmt_local(fin_dt),
        "n_historial":        n_historial,
        "n_rondas":           n_rondas_total,
        "n_apostadas":        n_apostadas,
        "n_ganadoras":        len(rondas_ganadoras),   # rondas con PnL > 0
        "fichas_apostadas":   fichas_apostadas,         # total fichas individuales
        "fichas_acertadas":   fichas_acertadas,         # fichas que cayeron correcto
        "winrate":            winrate,                  # fichas_acertadas / fichas_apostadas
        "pnl_fantasma":       pnl_fantasma,
        "pnl_acum":           pnl_acum_total,
        "bankroll_ini":       bankroll_inicio,
        "bankroll_fin":       bankroll_fin,
        "duracion_min":       duracion_min,
        "reward_total":       reward_total,
    })

# ───────────────────── Filtros opcionales ─────────────────
mostrar = resultados[:]
if SOLO_POS:
    mostrar = [s for s in mostrar if s["pnl_fantasma"] > 0]
if SIN_CERO:
    mostrar = [s for s in mostrar if s["pnl_fantasma"] != 0]

# ───────────────────── Secciones con PnL fantasma ─────────
print("\n")
print("━" * 70)
print("  📌 SESIONES CON PnL FANTASMA (bancroll cambia durante la sesión)")
print("━" * 70)

sesiones_con_pnl = [s for s in resultados if s["pnl_fantasma"] != 0 or s["n_apostadas"] > 0]

HEADER = (
    f"{'#':>3} │ {'Sesión':^18} │ {'Inicio (UTC-5)':^19} │ "
    f"{'Historial':>9} │ {'Rondas':>6} │ {'Apost':>5} │ "
    f"{'WinRate':>7} │ {'PnL Fantasma':>13} │ {'Bankroll Fin':>12}"
)
SEP = "─" * len(HEADER)

print(SEP)
print(HEADER)
print(SEP)

for s in mostrar:
    signo = "🟢" if s["pnl_fantasma"] > 0 else ("🔴" if s["pnl_fantasma"] < 0 else "⚪")
    wr_str = f"{s['winrate']*100:.1f}%" if s["n_apostadas"] > 0 else "  N/A"
    pnl_str = f"{s['pnl_fantasma']:+,.0f}"
    bl_str = f"{s['bankroll_fin']:,.0f}"
    hist_str = f"{s['n_historial']:,}"

    print(
        f"{s['idx']:>3} │ {s['sesion_id']:^18} │ "
        f"{s['inicio_local'][:19]:^19} │ "
        f"{hist_str:>9} │ {s['n_rondas']:>6} │ {s['n_apostadas']:>5} │ "
        f"{wr_str:>7} │ {signo}{pnl_str:>12} │ {bl_str:>12}"
    )

print(SEP)

# ───────────────────── Resumen global ────────────────────
total_pnl         = sum(s["pnl_fantasma"]    for s in resultados)
total_fichas_ap   = sum(s["fichas_apostadas"] for s in resultados)
total_fichas_ac   = sum(s["fichas_acertadas"] for s in resultados)
total_rondas_ap   = sum(s["n_apostadas"]      for s in resultados)
wr_global_fichas  = total_fichas_ac / total_fichas_ap if total_fichas_ap > 0 else 0

print(f"\nRESUMEN GLOBAL ({len(resultados)} sesiones):")
print(f"   PnL Fantasma Total   : {total_pnl:+,.0f}")
print(f"   Rondas apostadas tot : {total_rondas_ap}")
print(f"   Fichas apostadas tot : {total_fichas_ap}  (símbolos individuales)")
print(f"   Fichas acertadas tot : {total_fichas_ac}")
print(f"   WinRate por fichas   : {wr_global_fichas*100:.1f}%  ← ponderado por apuesta")
print(f"   Sesiones positivas   : {sum(1 for s in resultados if s['pnl_fantasma'] > 0)}")
print(f"   Sesiones negativas   : {sum(1 for s in resultados if s['pnl_fantasma'] < 0)}")
print(f"   Sesiones neutras     : {sum(1 for s in resultados if s['pnl_fantasma'] == 0)}")

# ───────────── Análisis: historial vs rendimiento ─────────
print("\n")
print("━" * 70)
print("  📈 CORRELACIÓN: TAMAÑO DE HISTORIAL vs PnL FANTASMA")
print("━" * 70)

# Agrupar por rangos de historial
rangos = [
    (0,    50,   "0-50    rondas (modelo frío)"),
    (50,   100,  "50-100  rondas"),
    (100,  200,  "100-200 rondas"),
    (200,  300,  "200-300 rondas"),
    (300,  500,  "300-500 rondas"),
    (500,  1000, "500-1000 rondas"),
    (1000, 2000, "1000-2000 rondas"),
    (2000, 9999, "2000+   rondas (modelo maduro)"),
]

for lo, hi, label in rangos:
    grupo = [s for s in resultados if lo <= s["n_historial"] < hi and s["n_apostadas"] > 0]
    if not grupo:
        continue
    pnl_grupo = sum(s["pnl_fantasma"]    for s in grupo)
    fap       = sum(s["fichas_apostadas"] for s in grupo)
    fac       = sum(s["fichas_acertadas"] for s in grupo)
    wr_grupo  = fac / fap if fap > 0 else 0
    n_pos     = sum(1 for s in grupo if s["pnl_fantasma"] > 0)
    print(
        f"  {label:30s} │ n={len(grupo):3d} │ PnL={pnl_grupo:>+10,.0f} │ "
        f"WR(fichas)={wr_grupo*100:5.1f}% │ Pos/Total={n_pos}/{len(grupo)}"
    )

# ───────────── Top sesiones ganadoras ────────────────────
print("\n")
print("━" * 70)
print(f"  🏆 TOP {TOP_N} SESIONES POR PnL FANTASMA POSITIVO")
print("━" * 70)

top_pos = sorted(resultados, key=lambda x: x["pnl_fantasma"], reverse=True)[:TOP_N]

for i, s in enumerate(top_pos, 1):
    wr_str = f"{s['winrate']*100:.1f}%" if s["n_apostadas"] > 0 else "N/A"
    print(
        f"  {i:>2}. {s['sesion_id']:20s} | "
        f"Historial={s['n_historial']:>5} | "
        f"PnL={s['pnl_fantasma']:>+10,.0f} | "
        f"WR={wr_str:>6} | "
        f"Inicio: {fmt_local_short(s['inicio_utc'])}"
    )

# ───────────── Análisis VIERNES específicamente ───────────
print("\n")
print("━" * 70)
print("  📅 SESIONES DEL VIERNES (2026-04-24) UTC-5")
print("━" * 70)

viernes_local = [
    s for s in resultados
    if to_local(s["inicio_utc"]).date().isoformat().startswith("2026-04-24")
    or to_local(s["inicio_utc"]).date().isoformat().startswith("2026-04-25")
    and to_local(s["inicio_utc"]).hour < 6  # noche del viernes
]

# Más preciso: día viernes = 2026-04-25 en Colombia si aplicamos -5
# (UTC 2026-04-25 00:xx = 2026-04-24 19:xx en UTC-5)
# Ajuste: viernes en UTC-5 va de 2026-04-25T05:00 UTC a 2026-04-26T05:00 UTC
viernes_utc_start = datetime(2026, 4, 24, 5, 0, 0, tzinfo=timezone.utc)   # viernes UTC-5 00:00
viernes_utc_end   = datetime(2026, 4, 25, 5, 0, 0, tzinfo=timezone.utc)   # sábado UTC-5 00:00

viernes = [
    s for s in resultados
    if viernes_utc_start <= s["inicio_utc"] < viernes_utc_end
]

if viernes:
    print(f"\n  Sesiones del viernes: {len(viernes)}")
    HEADER2 = (
        f"  {'Sesión':^18} │ {'Hora local':^19} │ "
        f"{'Historial':>9} │ {'PnL Fantasma':>13} │ {'WR':>6} │ {'Rondas':>6}"
    )
    print(HEADER2)
    print("  " + "─" * (len(HEADER2) - 2))
    for s in sorted(viernes, key=lambda x: x["pnl_fantasma"], reverse=True):
        wr_str = f"{s['winrate']*100:.1f}%" if s["n_apostadas"] > 0 else "  N/A"
        signo = "🟢" if s["pnl_fantasma"] > 0 else ("🔴" if s["pnl_fantasma"] < 0 else "⚪")
        print(
            f"  {s['sesion_id']:^18} │ "
            f"{s['inicio_local'][:19]:^19} │ "
            f"{s['n_historial']:>9,} │ "
            f"{signo}{s['pnl_fantasma']:>+12,.0f} │ "
            f"{wr_str:>6} │ {s['n_rondas']:>6}"
        )
    # Estadística viernes
    pnl_v = sum(s["pnl_fantasma"] for s in viernes)
    hist_v = [s["n_historial"] for s in viernes if s["pnl_fantasma"] > 0]
    print(f"\n  PnL total viernes      : {pnl_v:+,.0f}")
    print(f"  Sesiones positivas     : {sum(1 for s in viernes if s['pnl_fantasma']>0)}/{len(viernes)}")
    if hist_v:
        print(f"  Historial sesiones +   : mín={min(hist_v)} | máx={max(hist_v)} | "
              f"promedio={sum(hist_v)/len(hist_v):.0f}")
else:
    print("  ⚠️  No se encontraron sesiones del viernes en ese rango")

# ───────────── Análisis: Sesiones cortas vs largas ────────
print("\n")
print("━" * 70)
print("  ⏱️  SESIONES CORTAS vs LARGAS (por cantidad de rondas)")
print("━" * 70)

cortas  = [s for s in resultados if s["n_rondas"] <= 30]
medias  = [s for s in resultados if 30 < s["n_rondas"] <= 100]
largas  = [s for s in resultados if s["n_rondas"] > 100]

def stats_grupo(nombre, grupo):
    if not grupo:
        print(f"  {nombre}: sin datos")
        return
    pnl_total = sum(s["pnl_fantasma"]    for s in grupo)
    pnl_prom  = pnl_total / len(grupo)
    fap       = sum(s["fichas_apostadas"] for s in grupo)
    fac       = sum(s["fichas_acertadas"] for s in grupo)
    wr_fichas = fac / fap if fap > 0 else 0
    pos       = sum(1 for s in grupo if s["pnl_fantasma"] > 0)
    hist_prom = sum(s["n_historial"] for s in grupo) / len(grupo)
    print(f"\n  {nombre} ({len(grupo)} sesiones)")
    print(f"     PnL total      : {pnl_total:+,.0f}")
    print(f"     PnL promedio   : {pnl_prom:+,.0f} por sesion")
    print(f"     WR por fichas  : {wr_fichas*100:.1f}%  ({fac}/{fap} fichas)")
    print(f"     Sesiones +     : {pos}/{len(grupo)} ({pos/len(grupo)*100:.0f}%)")
    print(f"     Historial prom : {hist_prom:.0f} rondas al inicio")

stats_grupo("CORTAS  (≤30 rondas)", cortas)
stats_grupo("MEDIAS  (31-100 rondas)", medias)
stats_grupo("LARGAS  (>100 rondas)", largas)

# ───────────── Detalle por sesión si se pide ──────────────
if DETALLE:
    print("\n")
    print("━" * 70)
    print("  🔍 DETALLE POR SESIÓN (modo --detalle)")
    print("━" * 70)
    for s in resultados:
        wr_str = f"{s['winrate']*100:.1f}%" if s["n_apostadas"] > 0 else "N/A"
        print(
            f"\n  [{s['idx']:>3}] {s['sesion_id']}"
            f"\n        Inicio : {s['inicio_local']}"
            f"\n        Fin    : {s['fin_local']}"
            f"\n        Historial al inicio : {s['n_historial']} rondas en historial_caidas"
            f"\n        Rondas totales      : {s['n_rondas']}"
            f"\n        Rondas apostadas    : {s['n_apostadas']}"
            f"\n        Winrate             : {wr_str}"
            f"\n        PnL Fantasma        : {s['pnl_fantasma']:+,.0f}"
            f"\n        Bankroll fin        : {s['bankroll_fin']:,.0f}"
            f"\n        Duración            : {s['duracion_min']:.0f} min"
        )

# ───────────── Recomendación ─────────────────────────────
print("\n")
print("━" * 70)
print("  💡 RECOMENDACIÓN: ¿MODELOS NUEVOS vs FINETUNEADOS?")
print("━" * 70)

# Comparar sesiones con historial bajo (<100) vs alto (≥300)
bajo  = [s for s in resultados if s["n_historial"] < 100 and s["n_apostadas"] > 0]
medio = [s for s in resultados if 100 <= s["n_historial"] < 300 and s["n_apostadas"] > 0]
alto  = [s for s in resultados if s["n_historial"] >= 300 and s["n_apostadas"] > 0]

def ratio_pos(grupo):
    if not grupo:
        return 0.0
    return sum(1 for s in grupo if s["pnl_fantasma"] > 0) / len(grupo)

def wr_grupo(grupo):
    """WinRate ponderado por fichas (no por rondas)."""
    fap = sum(s["fichas_apostadas"] for s in grupo)
    fac = sum(s["fichas_acertadas"] for s in grupo)
    return fac / fap if fap > 0 else 0

print(f"""
  Historial < 100  (modelo nuevo / pocos datos)
    Sesiones       : {len(bajo)}
    % positivas    : {ratio_pos(bajo)*100:.1f}%
    WinRate        : {wr_grupo(bajo)*100:.1f}%
    PnL total      : {sum(s['pnl_fantasma'] for s in bajo):+,.0f}

  Historial 100-299 (modelo en desarrollo)
    Sesiones       : {len(medio)}
    % positivas    : {ratio_pos(medio)*100:.1f}%
    WinRate        : {wr_grupo(medio)*100:.1f}%
    PnL total      : {sum(s['pnl_fantasma'] for s in medio):+,.0f}

  Historial ≥ 300  (modelo maduro / finetuneado)
    Sesiones       : {len(alto)}
    % positivas    : {ratio_pos(alto)*100:.1f}%
    WinRate        : {wr_grupo(alto)*100:.1f}%
    PnL total      : {sum(s['pnl_fantasma'] for s in alto):+,.0f}

  → Si el grupo con historial BAJO tiene mayor % positivas → conviene
    empezar modelos frescos con 50-100 rondas y rotar.
  → Si el grupo ALTO tiene mejor WR → el finetuning vale la pena.
  → El "punto dulce" es el rango donde la combinación
    % positivas × PnL/sesión es máxima.
""")

print("=" * 70)
print("  Análisis completado. Usa --detalle para ver ronda a ronda.")
print("  Usa --solo-positivas para filtrar solo sesiones rentables.")
print("=" * 70)
