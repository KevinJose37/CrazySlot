"""
analisis_god_model.py
==============================
Analisis forense de los dias viernes 24/04 y sabado 25/04 (mediodia)
para entender por que los modelos crazytime_ppo_v1_god funcionaron bien.
"""
import json
from datetime import datetime, timezone, timedelta
from collections import Counter

UTC5 = timezone(timedelta(hours=-5))

def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))

# Cargar historial
registros = []
with open("data/historial_caidas.jsonl", encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if line:
            r = json.loads(line)
            r["_dt"] = ts(r["ts"])
            registros.append(r)

registros.sort(key=lambda x: x["_dt"])

# Cargar experience buffer para cruzar con sesiones ganadoras
buffer = []
with open("data/experience_buffer.jsonl", encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if line:
            r = json.loads(line)
            r["_dt"] = ts(r["timestamp"])
            buffer.append(r)

buffer.sort(key=lambda x: x["_dt"])

# Probabilidades teoricas de Crazy Time (porcentaje)
TEORICO = {
    "1":         45.6,
    "2":         25.3,
    "5":         11.3,
    "10":         6.8,
    "coin_flip":  5.1,
    "pachinko":   3.0,
    "cash_hunt":  2.0,
    "crazy_time": 1.0,
}
BONOS = {"coin_flip", "pachinko", "cash_hunt", "crazy_time"}

# Ventanas de tiempo
# Viernes UTC-5: 24/04 00:00 - 23:59  =>  UTC 05:00 - 05:00+1d
v_start = datetime(2026, 4, 24,  5, 0, 0, tzinfo=timezone.utc)
v_end   = datetime(2026, 4, 25,  5, 0, 0, tzinfo=timezone.utc)

# Sesion ganadora del viernes: SES_1777083419 inicio 21:20 UTC-5 => UTC 02:20+1 = 25/04 02:20 UTC
ses_win_start = datetime(2026, 4, 25,  2, 0, 0, tzinfo=timezone.utc)   # margen
ses_win_end   = datetime(2026, 4, 25,  4, 0, 0, tzinfo=timezone.utc)

# Sabado mediodia UTC-5: 10:00-15:00 => UTC 15:00-20:00
s_start = datetime(2026, 4, 25, 15, 0, 0, tzinfo=timezone.utc)
s_end   = datetime(2026, 4, 25, 20, 0, 0, tzinfo=timezone.utc)

viernes    = [r for r in registros if v_start <= r["_dt"] < v_end]
ses_win    = [r for r in registros if ses_win_start <= r["_dt"] < ses_win_end]
sabado_md  = [r for r in registros if s_start <= r["_dt"] < s_end]

# ─── funcion de analisis ─────────────────────────────────────────────────────
def analizar(nombre, data):
    n = len(data)
    if n == 0:
        print(f"\n  {nombre}: SIN DATOS en este rango")
        return
    print()
    print("=" * 62)
    print(f"  {nombre}  ({n} rondas)")
    print("=" * 62)

    c = Counter(r["resultado"] for r in data)

    # Tabla de frecuencias vs teorico
    print()
    print(f"  {'Simbolo':<16} | {'Obs':>4} | {'Obs%':>6} | {'Teor%':>6} | {'Desv pp':>8}")
    print(f"  {'-'*16}-+-{'-'*4}-+-{'-'*6}-+-{'-'*6}-+-{'-'*8}")
    for sym, teo_pct in sorted(TEORICO.items(), key=lambda x: -x[1]):
        obs = c.get(sym, 0)
        obs_pct = obs / n * 100
        desv    = obs_pct - teo_pct
        flag    = " <<<" if abs(desv) > 3 else ""
        signo   = "+" if desv >= 0 else ""
        print(f"  {sym:<16} | {obs:>4} | {obs_pct:>5.1f}% | {teo_pct:>5.1f}% | {signo}{desv:>6.1f} pp{flag}")

    # Bonos totales
    n_bonos = sum(c.get(b, 0) for b in BONOS)
    freq_bono = n_bonos / n * 100
    teo_bono  = sum(TEORICO[b] for b in BONOS)
    print()
    print(f"  Bonos totales   : {n_bonos}/{n}  = {freq_bono:.1f}%  (teorico: {teo_bono:.1f}%)")

    # Detalle de cada bono con multiplicador
    bonos_data = [r for r in data if r["resultado"] in BONOS]
    if bonos_data:
        print()
        print(f"  {'Tipo':<16} | {'Multi':>5} | Hora (UTC-5)")
        print(f"  {'-'*16}-+-{'-'*5}-+-------------")
        for b in bonos_data:
            hora  = b["_dt"].astimezone(UTC5).strftime("%H:%M:%S")
            multi = b.get("multiplicador")
            multi_str = str(multi) if multi is not None else "  -"
            print(f"  {b['resultado']:<16} | {multi_str:>5} | {hora}")

    # Gaps entre bonos (cuantas rondas sin bono entre cada bono)
    print()
    print("  Gaps entre bonos (rondas sin bono entre uno y otro):")
    prev_bono_idx = None
    gaps = []
    for i, r in enumerate(data):
        if r["resultado"] in BONOS:
            if prev_bono_idx is not None:
                gaps.append(i - prev_bono_idx - 1)
            prev_bono_idx = i
    if gaps:
        print(f"    Min gap  : {min(gaps)}")
        print(f"    Max gap  : {max(gaps)}")
        print(f"    Avg gap  : {sum(gaps)/len(gaps):.1f}")
        print(f"    Gaps     : {gaps}")

    # Racha maxima de numeros sin bono
    max_sin_bono = cur = 0
    for r in data:
        if r["resultado"] not in BONOS:
            cur += 1
            max_sin_bono = max(max_sin_bono, cur)
        else:
            cur = 0
    print(f"  Racha max sin bono : {max_sin_bono} rondas consecutivas")

    # Bonos por hora
    print()
    print("  Bonos por hora (UTC-5):")
    bonos_hora = Counter(r["_dt"].astimezone(UTC5).strftime("%H:xx") for r in data if r["resultado"] in BONOS)
    for hora, cnt in sorted(bonos_hora.items()):
        bar = "#" * cnt
        print(f"    {hora}  {cnt:3d}  {bar}")

    # Patron: bono doble (dos bonos seguidos)
    resultados_lista = [r["resultado"] for r in data]
    dobles = sum(
        1 for i in range(1, len(resultados_lista))
        if resultados_lista[i] in BONOS and resultados_lista[i-1] in BONOS
    )
    print(f"  Bonos consecutivos : {dobles} veces")

    # Apariciones de crazy_time
    idx_ct = [i for i, r in enumerate(data) if r["resultado"] == "crazy_time"]
    print()
    print(f"  Crazy Time: {len(idx_ct)} apariciones")
    if idx_ct:
        prev = -1
        for i in idx_ct:
            gap  = i - prev - 1
            hora = data[i]["_dt"].astimezone(UTC5).strftime("%H:%M")
            multi = data[i].get("multiplicador")
            print(f"    Ronda {i:4d}  hora={hora}  gap={gap} sin CT  multi={multi}")
            prev = i

    # Top 5 numeros mas repetidos
    print()
    print("  Top simbolos mas frecuentes del periodo:")
    for sym, cnt in c.most_common(5):
        pct = cnt / n * 100
        print(f"    {sym:<16}  {cnt:4d} veces  {pct:.1f}%")


# ─── ANALISIS COMPLETO ───────────────────────────────────────────────────────
analizar("VIERNES 24 ABR COMPLETO (UTC-5)", viernes)
analizar("SESION GANADORA DEL VIERNES ~21:20 UTC-5", ses_win)
analizar("SABADO 25 ABR MEDIODIA 10:00-15:00 (UTC-5)", sabado_md)

# ─── COMPARACION VIERNES VS TEORICO Y VS SABADO ──────────────────────────────
print()
print("=" * 62)
print("  RESUMEN COMPARATIVO")
print("=" * 62)

datasets = [
    ("Viernes completo", viernes),
    ("Ses. ganadora ~21h", ses_win),
    ("Sabado mediodia", sabado_md),
]

print(f"\n  {'Periodo':<22} | {'Rondas':>6} | {'Bonos':>5} | {'Bono%':>5} | {'CF%':>4} | {'CT%':>4} | {'1%':>5}")
print(f"  {'-'*22}-+-{'-'*6}-+-{'-'*5}-+-{'-'*5}-+-{'-'*4}-+-{'-'*4}-+-{'-'*5}")
for nombre, data in datasets:
    if not data:
        continue
    n    = len(data)
    cnt  = Counter(r["resultado"] for r in data)
    nb   = sum(cnt.get(b, 0) for b in BONOS)
    print(
        f"  {nombre:<22} | {n:>6} | {nb:>5} | {nb/n*100:>4.1f}% "
        f"| {cnt.get('coin_flip',0)/n*100:>3.1f}% "
        f"| {cnt.get('crazy_time',0)/n*100:>3.1f}% "
        f"| {cnt.get('1',0)/n*100:>4.1f}%"
    )

# ─── HISTORIAL INMEDIATAMENTE ANTES DE LA SESION GANADORA ────────────────────
print()
print("=" * 62)
print("  HISTORIAL INMEDIATO ANTES DE LA SESION GANADORA")
print("  (ultimas 50 rondas antes de SES_1777083419 a las 21:20)")
print("=" * 62)

# La sesion ganadora empezo ~ 02:20 UTC (21:20 UTC-5)
ses_inicio_utc = datetime(2026, 4, 25,  2, 20, 5, tzinfo=timezone.utc)
pre_sesion = [r for r in registros if r["_dt"] < ses_inicio_utc][-50:]
cnt_pre = Counter(r["resultado"] for r in pre_sesion)

print(f"\n  Ultimas 50 rondas antes de que la sesion ganadora comenzara:")
print(f"  {'Simbolo':<16} | {'Obs':>4} | {'%':>5}")
print(f"  {'-'*16}-+-{'-'*4}-+------")
for sym, teo_pct in sorted(TEORICO.items(), key=lambda x: -x[1]):
    obs = cnt_pre.get(sym, 0)
    print(f"  {sym:<16} | {obs:>4} | {obs/50*100:>4.1f}%")

print()
print("  Secuencia de los ultimos 30 resultados previos a la sesion:")
seq = [r["resultado"] for r in pre_sesion[-30:]]
for i, s in enumerate(seq, 1):
    marca = " <BONO>" if s in BONOS else ""
    print(f"    {i:2d}. {s}{marca}")
