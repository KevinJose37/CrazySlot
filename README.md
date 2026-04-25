# 🎡 CrazyTime RL Advisor

> **Herramienta de apoyo estadístico para Crazy Time — basada en Reinforcement Learning**
> Tú juegas. La IA razona, detecta patrones y te recomienda.

---

## ⚠️ Aviso importante

Este proyecto es **meramente recreativo y educativo**. Ningún sistema puede predecir los resultados de un juego de azar con certeza. El agente trabaja con probabilidades estadísticas y gestión de bankroll, no con magia. Usa esta herramienta con criterio y **siempre dentro de los límites de lo que puedes permitirte perder**.

---

## 📋 Tabla de contenidos

1. [¿Qué hace este proyecto?](#qué-hace-este-proyecto)
2. [Arquitectura del sistema](#arquitectura-del-sistema)
3. [Requisitos](#requisitos)
4. [Instalación](#instalación)
5. [Estructura del proyecto](#estructura-del-proyecto)
6. [Cómo usar](#cómo-usar)
7. [Entrenamiento del agente](#entrenamiento-del-agente)
8. [Perfiles de riesgo](#perfiles-de-riesgo)
9. [Sistema de auto-mejora](#sistema-de-auto-mejora)
10. [Apuestas Fantasma (Paper Trading)](#apuestas-fantasma-paper-trading)
11. [Escalabilidad](#escalabilidad)
12. [Glosario técnico](#glosario-técnico)

---

## ¿Qué hace este proyecto?

Este proyecto construye un **agente de RL (Reinforcement Learning)** que actúa como tu asesor en el juego Crazy Time. El flujo es simple:

```
Tú ves el panel de estadísticas en pantalla
        ↓
Introduces los datos en el sistema (gaps, frecuencias)
        ↓
El agente analiza el estado y genera una recomendación
        ↓
Tú decides si sigues la recomendación y ejecutas la apuesta
        ↓
Introduces el resultado al sistema
        ↓
El agente aprende y mejora su modelo
```

El agente **detecta sesgos estadísticos**, **gestiona tu bankroll** con criterio de Kelly y **aprende de cada ronda** para mejorar sus recomendaciones con el tiempo.

---

## Arquitectura del sistema

```
crazytime_rl/
│
├── AGENT_PROMPT.md          ← Prompt maestro del agente (este archivo define su lógica)
│
├── src/
│   ├── env/
│   │   └── crazytime_env.py     ← Entorno de simulación (OpenAI Gym compatible)
│   ├── agent/
│   │   ├── ppo_agent.py         ← Agente PPO con Stable-Baselines3
│   │   ├── bias_detector.py     ← Detector de sesgos y patrones
│   │   └── bankroll_manager.py  ← Criterio de Kelly y gestión de riesgo
│   ├── data/
│   │   ├── collector.py         ← Entrada manual de resultados reales
│   │   └── preprocessor.py      ← Feature engineering del estado
│   └── ui/
│       └── advisor_cli.py       ← Interfaz de consola para uso en vivo
│
├── models/                  ← Modelos entrenados guardados aquí
│   └── crazytime_ppo_v1.zip
│
├── data/
│   ├── experience_buffer.jsonl  ← Historial de rondas reales
│   └── sessions/                ← Logs de sesiones
│
├── logs/
│   └── training_metrics.json
│
├── config.yaml              ← Configuración central (bankroll, perfil, rutas)
├── train.py                 ← Script de entrenamiento
├── advisor.py               ← Script principal (modo asesor en vivo)
└── requirements.txt
```

---

## Requisitos

- Python **3.10+**
- Sistema operativo: Windows, macOS o Linux
- RAM mínima: 4 GB (8 GB recomendados para entrenamiento)
- GPU: opcional (acelera el entrenamiento pero no es necesaria)

---

## Instalación

### 1. Clonar el repositorio

```bash
git clone https://github.com/tu-usuario/crazytime-rl.git
cd crazytime-rl
```

### 2. Crear entorno virtual

```bash
python -m venv venv

# En Windows:
venv\Scripts\activate

# En macOS/Linux:
source venv/bin/activate
```

### 3. Instalar dependencias

```bash
pip install -r requirements.txt
```

**Contenido de `requirements.txt`:**
```
stable-baselines3==2.3.0
gymnasium==0.29.1
torch>=2.0.0
numpy>=1.24.0
pandas>=2.0.0
pyyaml>=6.0
rich>=13.0.0        # Para la UI de consola bonita
matplotlib>=3.7.0   # Para gráficas de performance
scipy>=1.11.0       # Para análisis estadístico
```

### 4. Configurar `config.yaml`

```yaml
# Configuración principal
bankroll:
  inicial: 200000         # en COP
  moneda: "COP"

perfil_riesgo: "conservador"   # ultra_conservador | conservador | moderado | agresivo

entrenamiento:
  ventana_frecuencia: 50       # rondas para calcular frecuencia
  ventana_larga: 100
  umbral_gap_anomalo: 2.5
  umbral_sesgo_moderado: 0.08
  umbral_sesgo_fuerte: 0.12
  auto_retrain_cada_n_rondas: 500

rutas:
  modelo: "models/crazytime_ppo_v1.zip"
  buffer: "data/experience_buffer.jsonl"
  logs: "logs/"
```

---

## Cómo usar

### Modo Asesor en Vivo (uso principal)

Abre el juego en tu navegador. En otra ventana/pantalla corre:

```bash
python advisor.py --perfil conservador --bankroll 200000
```

El sistema te pedirá que ingreses los datos del panel al inicio de cada ronda:

```
════════════════════════════════════
   CRAZY TIME RL ADVISOR — Ronda 47
════════════════════════════════════

Ingresa los gaps actuales (rondas sin caer):
  1 → _    2 → _    5 → _    10 → _
  Coin Flip → _    Cash Hunt → _
  Pachinko → _    Crazy Time → _

[O] Cargar desde imagen (OCR automático)
[S] Saltar ronda
[Q] Terminar sesión
```

Después de ingresar los datos, recibes la recomendación inmediatamente y registras el resultado.

### Modo OCR (captura automática desde pantalla)

Si instalas las dependencias opcionales:

```bash
pip install easyocr pillow pyautogui
```

Puedes usar el modo screenshot:

```bash
python advisor.py --modo ocr
```

El sistema captura la región del panel de estadísticas automáticamente. Deberás configurar las coordenadas de captura la primera vez (`config.yaml → ocr.region`).

---

## Entrenamiento del agente

### Fase 1: Pre-entrenamiento con simulador (sin datos reales)

Entrena el agente en un entorno simulado con las probabilidades reales del juego. Esto le da una base sólida antes de ver datos reales.

```bash
python train.py --fase simulacion --steps 500000
```

Opciones:
```
--steps N          Número de pasos de entrenamiento (default: 500000)
--perfil NAME      Perfil de riesgo a usar durante el entrenamiento
--con-sesgo        Inyectar sesgos artificiales para entrenar la detección
--seed 42          Semilla aleatoria para reproducibilidad
--guardar-cada N   Guardar checkpoint cada N pasos (default: 50000)
```

Esto genera: `models/crazytime_ppo_v1.zip`

### Fase 2: Fine-tuning con datos reales

Una vez tengas sesiones reales registradas en el buffer:

```bash
python train.py --fase real --steps 100000 --cargar models/crazytime_ppo_v1.zip
```

El agente continúa aprendiendo desde donde se quedó, usando la experiencia real acumulada.

### Fase 3: Evaluación del modelo

```bash
python train.py --evaluar --modelo models/crazytime_ppo_v1.zip --episodios 1000
```

Esto genera un reporte en `logs/eval_report.json` con:
- ROI promedio por episodio
- Drawdown máximo
- Tasa de acierto en detección de sesgos
- Comparación vs estrategia aleatoria y vs "apostar siempre al 1"

### Ver curvas de aprendizaje

```bash
python -m src.utils.plot_training --log logs/training_metrics.json
```

---

## Perfiles de riesgo

| Perfil            | Max apuesta/ronda | Stop Loss | Take Profit | Símbolos disponibles                    |
|-------------------|-------------------|-----------|-------------|----------------------------------------|
| ultra_conservador | 0.5% bankroll     | -10%      | +20%        | 1, 2                                   |
| conservador       | 1.0% bankroll     | -15%      | +25%        | 1, 2, 5, Coin Flip                     |
| moderado          | 2.0% bankroll     | -20%      | +35%        | 1, 2, 5, 10, Coin Flip, Cash Hunt      |
| agresivo          | 5.0% bankroll     | -30%      | +50%        | Todos los símbolos                     |

Cambia el perfil en cualquier momento:

```bash
python advisor.py --perfil moderado
```

O en `config.yaml`:
```yaml
perfil_riesgo: "moderado"
```

---

## Sistema de auto-mejora

El agente está diseñado para **mejorar continuamente** de forma autónoma:

### Ciclo de aprendizaje automático

```
Cada N rondas registradas en el buffer:
  1. Se activa el re-entrenamiento automático (background)
  2. Se comparan métricas: nueva versión vs. versión activa
  3. Si nueva versión tiene mejor Sharpe Ratio → se promueve
  4. El modelo antiguo se archiva en models/archive/
```

Activar auto-mejora:
```yaml
# config.yaml
auto_mejora:
  activo: true
  cada_n_rondas: 500
  umbral_mejora: 0.05       # mejora mínima requerida para promover (5%)
  metrica_comparacion: "sharpe_ratio"   # o "roi" o "drawdown_max"
```

### Ver historial de versiones

```bash
python -m src.utils.model_history
```

Salida ejemplo:
```
Versión    Rondas entrenadas    ROI promedio    Sharpe    Estado
v1.0       500,000 (sim)        -2.1%           0.21      archivado
v1.1       500,000 + 200 real   +1.8%           0.44      archivado
v1.2       500,000 + 700 real   +3.2%           0.61      ACTIVO
```

```

---

## Apuestas Fantasma (Paper Trading)

El sistema integra un mecanismo de **Apuestas en Mente** (Paper Trading). Cuando la confianza es demasiado baja para arriesgar dinero real, la IA siempre elegirá un símbolo favorito "en su mente". 

- Se lleva un registro continuo de cuántas veces estas apuestas simuladas aciertan o fallan.
- Si el agente logra una buena racha de aciertos virtuales o un porcentaje de victoria favorable, esto impacta de forma positiva su *Score de Confianza*.
- Este mecanismo ayuda al bot a desbloquearse de estados conservadores donde la confianza baja a menos del 35%, inyectándole confianza artificial basándose puramente en su intuición simulada reciente.

Puedes ver este historial en tiempo real en la parte superior de la interfaz durante el juego, y un resumen al presionar CTRL+C para finalizar la sesión.

---

## Escalabilidad

### Agregar nuevos features al estado

Edita `src/data/preprocessor.py` → función `build_state_vector()`. El entorno y el agente se adaptan automáticamente al nuevo tamaño del vector de observación.

### Múltiples ventanas temporales

Para una detección de sesgos más robusta, puedes activar el análisis multi-ventana:

```yaml
# config.yaml
ventanas_frecuencia: [20, 50, 100, 200]
```

El agente recibirá frecuencias calculadas en todas las ventanas como features adicionales.

### Exportar datos para análisis externo

```bash
python -m src.data.export --formato csv --salida data/export.csv
```

Genera un CSV con todo el historial de rondas, apto para análisis en Excel, R o cualquier herramienta estadística.

### Múltiples perfiles simultáneos

Puedes correr el advisor con varios perfiles y ver qué recomendaría cada uno:

```bash
python advisor.py --comparar-perfiles conservador,moderado
```

---

## Glosario técnico

| Término | Significado |
|---|---|
| **Gap** | Número de rondas consecutivas en que un símbolo no ha caído |
| **Frecuencia observada** | % de veces que cayó un símbolo en las últimas N rondas |
| **Desviación** | Diferencia entre frecuencia observada y probabilidad teórica |
| **Sesgo** | Patrón estadístico donde un símbolo cae más o menos de lo esperado |
| **Kelly Criterion** | Fórmula matemática para determinar el tamaño óptimo de apuesta |
| **PPO** | Proximal Policy Optimization — algoritmo de RL moderno y estable |
| **Bankroll Ratio** | bankroll_actual / bankroll_inicial — mide el estado financiero |
| **Stop Loss** | Pérdida máxima permitida antes de detener la sesión |
| **Take Profit** | Ganancia objetivo antes de detener la sesión |
| **Drawdown** | Caída máxima del bankroll desde su punto más alto en la sesión |
| **Sharpe Ratio** | Métrica de rentabilidad ajustada al riesgo (mayor = mejor) |
| **Fine-tuning** | Continuar entrenando un modelo ya entrenado con nuevos datos |
| **Buffer** | Almacén de experiencias pasadas usadas para el entrenamiento |
| **Apuesta en Mente** | Predicción virtual hecha cuando la confianza es baja para no arriesgar dinero. Sus resultados ajustan la confianza del modelo. |

---

## Flujo completo de un día de uso

```
1. Abre Betplay → Crazy Time

2. Corre el advisor:
   $ python advisor.py --perfil conservador --bankroll 200000

3. Por cada ronda:
   a. Introduces los gaps del panel en el advisor
   b. El advisor te da recomendación + razonamiento
   c. Tú decides si sigues la recomendación
   d. Ejecutas la apuesta (tú, manualmente)
   e. Introduces el resultado al advisor
   f. El advisor registra y aprende

4. Al terminar la sesión:
   $ python -m src.utils.session_report
   → Ver estadísticas de la sesión y performance del modelo

5. Cada 500 rondas: el modelo se re-entrena automáticamente
   con todos los datos acumulados
```

---

## Despliegue 24/7 (VPS con Docker)

El proyecto incluye configuración Docker lista para usar en un servidor VPS, lo que te permite dejar al bot recolectando datos (`historial_caidas.jsonl`) ininterrumpidamente.

1. **Requisitos**: Docker y Docker Compose instalados en tu VPS.
2. **Ejecución**:
   ```bash
   docker-compose up -d --build
   ```
   El bot se ejecutará en segundo plano (modo fantasma) y se reiniciará automáticamente si el VPS se apaga.
3. **Persistencia**: Los directorios `./data` y `./models` están mapeados como volúmenes. Nunca perderás tus datos recopilados aunque actualices o borres el contenedor.

---

## Detalles de la Función de Recompensa (RL)

El agente (PPO) es evaluado constantemente bajo reglas estrictas de Risk Management (Gestión de Riesgo). En versiones recientes, la función de recompensa (`crazytime_env.py`) aplica castigos severos para erradicar la "Miopía de Recompensa":

- **Quebrar Bankroll / Tocar Stop Loss**: **-100.0 puntos**. Es la peor acción posible. El agente debe evitar a toda costa realizar apuestas agresivas que pongan en peligro el capital total, incluso si el pago esperado es inmenso.
- **Tocar Take Profit**: **+5.0 puntos**. Incentiva a llegar al objetivo del perfil y asegurar las ganancias.
- **Regla del Fantasma Constante**: Independientemente de las fracciones que el PPO intente apostar, el mundo Fantasma (Paper Trading) tiene la restricción ineludible de apostar SIEMPRE al menos $500 COP al símbolo con mayor confianza, lo que le permite acumular wins/losses y medir si el "mercado" está predecible o volátil.

---

## Contribuir / extender el proyecto

Áreas donde el proyecto puede crecer:

- **OCR automático**: capturar el panel con screenshot y parsear con EasyOCR
- **Interfaz web**: reemplazar la CLI por una interfaz en navegador (FastAPI + React)
- **Detección de multiplicadores**: leer el multiplicador visible del bonus para ajustar Kelly
- **Modo papel**: simular apuestas reales sin dinero para validar estrategias
- **Exportar a móvil**: app simple que reciba las recomendaciones via API REST

---

*Proyecto creado con fines educativos y de investigación en Reinforcement Learning.*
*Juega siempre con responsabilidad.*
