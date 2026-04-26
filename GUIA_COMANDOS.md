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

## 💡 Consejos de Oro:
1. **Antes de jugar real:** Corre siempre `scripts/compare_models.py`. Usa el modelo que esté en el **Rank 1**.
2. **Si el modelo empieza a perder:** Haz un Fine-Tuning con `--fase real` usando tus últimas 20,000 rondas.
3. **El modelo "Dios":** Tu modelo `crazytime_ppo_v1_god_v1.zip` ha demostrado ser el más capaz de predecir datos que no conoce. Cuídalo como oro.
