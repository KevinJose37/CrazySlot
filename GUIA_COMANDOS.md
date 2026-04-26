# 🎡 Guía Maestra de Comandos — Crazy Time RL

Esta guía contiene todas las formas de ejecutar, entrenar y testear tu IA de Reinforcement Learning.

---

## 1. 🧠 Uso del Asesor (advisor.py)

El script principal para recibir recomendaciones en vivo o en modo fantasma.

### A. Modo "Fantasma" Total (Sin riesgo real)
La IA apuesta solo en su "mente" y tú solo observas los resultados.
```bash
python advisor.py --perfil moderado --bankroll-fantasma 200000 --auto
```

### B. Modo Híbrido (Real + Fantasma)
La IA te da recomendaciones para tu dinero real, pero también lleva su bankroll fantasma.
```bash
python advisor.py --perfil conservador --bankroll 500000 --bankroll-fantasma 100000 --auto
```

### C. Modo Manual (Sin Scraper)
Si el scraper falla o quieres meter los datos a mano.
```bash
python advisor.py --perfil moderado --bankroll 200000
```

### D. Modo Intercalado (Testear varios modelos)
Útil para dejar corriendo el bot y probar varios modelos en una misma noche. Se intercala automáticamente cada vez que se reinicia (por `reset-cada` o por quebrar el fantasma).
```bash
python advisor.py --perfil moderado --bankroll 200000 --bankroll-fantasma 50000 --reset-cada 50 --auto --modelos models/crazytime_ppo_v1_god_v1.zip models/v1_adapted.zip
```

### Parámetros útiles:
* `--perfil [conservador|moderado|agresivo]`: Define qué tan arriesgada es la IA.
* `--auto`: Activa el scraper automático (no tienes que escribir los resultados).
* `--bankroll`: Tu dinero real en COP.
* `--bankroll-fantasma`: Dinero de práctica para la IA.
* `--reset-cada N`: Reinicia los bankrolls cada N rondas (ideal para sesiones largas).
* `--modelos`: Permite pasar varios `.zip` separados por espacios para intercalarlos tras cada reinicio.

---

## 2. 🏋️ Entrenamiento (train.py)

Para mejorar el "cerebro" de la IA con datos nuevos o simulados.

### A. Pre-entrenamiento (Simulación)
Entrenar desde cero con las probabilidades teóricas del casino.
```bash
python train.py --fase simulacion --steps 500000
```

### B. Fine-Tuning (Re-entrenar modelo existente)
Coger un modelo que ya es bueno (como `v1_god_v1`) y darle más experiencia real.
```bash
python train.py --fase real --modelo models/crazytime_ppo_v1_god_v1.zip --steps 50000
```

### C. Entrenamiento "Flash" (Desde cero con datos recientes)
Ideal para cuando la ruleta cambia de comportamiento y quieres un modelo que solo conozca la tendencia actual (el que mejor resultado nos dio hoy).
```bash
# Entrenar un modelo nuevo con solo las últimas 500 rondas
python train.py --fase real --steps 20000 --n_history 500 --output models/nuevo_flash_500.zip
```

### D. Fine-Tuning Específico (Evolucionar con ventana de datos)
Especializa un modelo existente usando solo una cantidad específica de datos recientes.
```bash
# Cargar un modelo base y darle 1000 rondas de práctica extra
python train.py --fase real --steps 15000 --modelo models/v1_adapted.zip --n_history 1000 --output models/v1_evolved.zip
```

---

## 3. 🔬 Testeo y Validación (Scripts Avanzados)

Para saber qué modelo es el que de verdad gana dinero antes de arriesgarte.

### A. Comparar TODOS tus modelos
Escanea la carpeta `models/` y los enfrenta a las últimas 300 rondas reales.
```bash
python scripts/compare_models.py
```

### B. Test Limpio (Examen Ciego)
El test definitivo. Entrena modelos sin que vean las últimas 500 rondas y luego las usa para examinarlos. Si ganan aquí, son "Talento Real".
```bash
# 1. Ejecutar el entrenamiento masivo limpio
python scripts/batch_train_clean.py

# 2. Ver el veredicto final
python scripts/final_showdown.py
```

---

## 4. 📂 Mantenimiento y Logs

### Ver reporte de la última sesión
```bash
python -m src.utils.session_report
```

### Exportar historial a Excel/CSV
```bash
python -m src.data.export --formato csv --salida data/mi_historial.csv
```

---

## 5. 🎯 Detector de Patrón (patron_apuesta.py)

Analiza las últimas N rondas del historial y dice si es buen momento para apostar o no.
Basado en el análisis de por qué ganó el modelo `god` el viernes 24/04.

### Señales que emite:
- 🟢 **APOSTAR** — Baja frecuencia de bonos + deuda estadística acumulada
- 🟡 **ESPERAR** — Señales mixtas, observar más rondas
- 🔴 **NO APOSTAR** — Alta concentración de bonos recientes (la ruleta ya pagó)

### A. Análisis rápido (últimas 50 rondas)
```bash
python scripts/patron_apuesta.py
```

### B. Ventana personalizada
```bash
python scripts/patron_apuesta.py --n 30    # últimas 30
python scripts/patron_apuesta.py --n 80    # últimas 80
```

### C. Con secuencia completa de rondas
```bash
python scripts/patron_apuesta.py --n 50 --verbose
```

### D. Modo Monitor (actualiza automático)
Se relanza solo cada N segundos mientras el historial se va actualizando en vivo.
```bash
python scripts/patron_apuesta.py --n 50 --watch
python scripts/patron_apuesta.py --n 50 --watch --intervalo 20   # cada 20 segundos
```

### Factores que analiza:
| Factor | 🟢 Apostar | 🔴 No apostar |
|--------|-----------|--------------|
| Bonos en ventana | <8% (deuda) | >18% (ya pagó) |
| Crazy Time | >20 rondas sin CT | CT hace <5 rondas |
| Cash Hunt | >15 rondas sin CH | CH hace <3 rondas |
| "1" dominante | >42% | <25% |
| Racha sin bono | ≥8 consecutivos | — |
| Bonos dobles | — | ≥3 seguidos |

---

## 6. 📊 Análisis de Sesiones (scripts avanzados)

### Análisis PnL Fantasma por sesión
```bash
python scripts/analisis_sesiones_pnl_fantasma.py
python scripts/analisis_sesiones_pnl_fantasma.py --solo-positivas
python scripts/analisis_sesiones_pnl_fantasma.py --detalle
```

### Análisis forense del modelo god
```bash
python scripts/analisis_god_model.py
```

---

## 💡 Consejos de Oro:
1. **Antes de jugar real:** Corre `python scripts/patron_apuesta.py --n 50`. Si dice 🔴 NO APOSTAR, espera.
2. **Ventana óptima de entrenamiento:** El modelo god ganó con ~379 rondas de historial. Usa `--ventana 300` o `--ventana 400` para replicar ese contexto.
3. **El punto dulce:** El historial entre 300-700 rondas correlaciona con los mejores resultados. Con >1000, el modelo se confunde.
4. **Si el modelo empieza a perder:** Crea uno nuevo con `--ventana 300 --steps 15000`. No fintetunees el que ya perdió.
5. **El modelo "Dios":** Ganó porque entró cuando había 0% CT y 0% CH en las 50 rondas previas. Replica eso con el detector de patrón.

---

## 7. 🧬 Modelo Patrón (train_patron.py)

Un tipo nuevo de modelo que "ve" el patrón estadístico en tiempo real. Estado de **46 dimensiones** = 36 base + 10 de patrón.

### A. Entrenar desde cero (ventana óptima: 300 rondas)
```bash
python train_patron.py --fase real --ventana 300 --steps 15000 --output models/patron_v1.zip
```

### B. Fine-tuning de modelo patrón existente
```bash
python train_patron.py --fase real --modelo models/patron_v1.zip --ventana 300 --steps 5000
```

### C. Usar en el FANTASMA en vivo
```bash
# Solo modelo patrón en el fantasma
python advisor.py --perfil moderado --bankroll 200000 --bankroll-fantasma 200000 --auto --modelo-patron models/patron_v1.zip

# Combinado: god para el asesor real + patrón para el fantasma
python advisor.py --perfil moderado --bankroll 200000 --bankroll-fantasma 200000 --auto --modelos models/crazytime_ppo_v1_god_v1.zip --modelo-patron models/patron_v1.zip
```

Las 10 features de patrón que el modelo ve en cada ronda: `% bonos`, `desviación vs teórico`, `gap CT`, `gap CH`, `gap CF`, `gap PA`, `racha sin bono`, `tendencia bonos`, `% "1"`, `score señal`.
