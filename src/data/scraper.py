from playwright.sync_api import sync_playwright
from typing import Optional, Tuple, Dict, List
import logging
import time
import hashlib

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

URL = "https://gamblingcounting.com/es/crazy-time"

NORMALIZACION: Dict[str, str] = {
    "Crazy Time 1": "1",
    "Crazy Time 2": "2",
    "Crazy Time 5": "5",
    "Crazy Time 10": "10",
    "Crazy Time CoinFlip": "coin_flip",
    "Crazy Time CashHunt": "cash_hunt",
    "Crazy Time Pachinko": "pachinko",
    "Crazy Time CrazyBonus": "crazy_time",
}

# Bonuses que requieren un juego adicional antes de conocer el multiplicador
BONUS_SIMBOLOS: set = {"coin_flip", "cash_hunt", "pachinko", "crazy_time"}

class CrazyTimeScraper:
    def __init__(self):
        self.playwright = None
        self.browser = None
        self.page = None
        self._last_raw_id = None
        # Estado interno para detectar ciclo spinner→imagen en el Live
        self._live_state = "unknown"  # "spinner" | "result" | "unknown"
        self._live_result_count = 0   # Contador de resultados vistos (no de rondas únicas)

    def start(self):
        """Inicia el navegador y carga la página una sola vez."""
        try:
            self.playwright = sync_playwright().start()
            self.browser = self.playwright.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox", 
                    "--disable-setuid-sandbox", 
                    "--disable-dev-shm-usage", 
                    "--disable-gpu",
                    "--disable-extensions",
                    "--blink-settings=imagesEnabled=false" # Desactivar imágenes a nivel motor
                ]
            )
            # Crear contexto con ahorro de recursos
            self.context = self.browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
            self.page = self.context.new_page()
            
            # Bloquear recursos pesados
            self.page.route("**/*.{png,jpg,jpeg,gif,webp,svg,woff,woff2,ttf,css}", 
                            lambda route: route.abort() if route.request.resource_type in ["image", "font"] else route.continue_())
            
            logging.info(f"Conectando a {URL}...")
            self.page.goto(URL, wait_until="domcontentloaded", timeout=60000)
            
            # Esperar carga inicial
            self.page.wait_for_selector(".crazy-time-sector", timeout=30000)
            logging.info("Scraper persistente iniciado correctamente.")
            return True
        except Exception as e:
            logging.error(f"Error iniciando Scraper: {e}")
            self.stop()
            return False

    def stop(self):
        """Cierra el navegador."""
        try:
            if self.page: self.page.close()
            if self.browser: self.browser.close()
            if self.playwright: self.playwright.stop()
        except:
            pass

    def _parse_sector(self, sector_element) -> Optional[Tuple[str, Optional[float]]]:
        """
        Extrae el resultado y multiplicador de un elemento del historial DOM.

        El historial puede tener dos tipos de bloques:
          - .multiplication-block (sin clase wheel): pago base del bonus (ej. 60x para CoinFlip)
          - .multiplication-block.crazy-time-sector__wheel-multiplier: multiplicador de rueda aplicado (ej. ×4)

        El multiplicador final = base_payout × wheel_mult.
        Para números normales sin bonus, ambos son None → retorna None.
        """
        try:
            img = sector_element.query_selector("img")
            if not img: return None

            alt_text = img.get_attribute("alt")
            if not alt_text: return None

            resultado_normalizado = NORMALIZACION.get(alt_text)
            if not resultado_normalizado: return None

            # Leer pago base: bloque sin clase wheel-multiplier
            base_mult = None
            wheel_mult = None

            todos_bloques = sector_element.query_selector_all(".multiplication-block")
            for bloque in todos_bloques:
                clases = bloque.get_attribute("class") or ""
                raw = bloque.inner_text().strip().replace('X', '').replace('x', '')
                try:
                    valor = float(raw)
                except ValueError:
                    continue
                if "wheel-multiplier" in clases:
                    wheel_mult = valor
                else:
                    base_mult = valor

            # Combinar: si hay wheel_mult, el total es base × wheel
            if base_mult is not None and wheel_mult is not None:
                multiplicador = base_mult * wheel_mult
            elif base_mult is not None:
                multiplicador = base_mult
            elif wheel_mult is not None:
                # Solo wheel sin base (ej. número con multiplicador de rueda)
                multiplicador = wheel_mult
            else:
                multiplicador = None

            return resultado_normalizado, multiplicador
        except Exception as e:
            logging.error(f"Error en _parse_sector: {e}")
            return None

    def _leer_live_element(self) -> Optional[Tuple[str, str, Optional[float]]]:
        """
        Lee el elemento Live principal (.ct-live-result__value-main).
        Retorna: (estado, resultado_norm, multiplicador)
          estado: "spinner" si está girando, "result" si ya cayó
          resultado_norm: el valor normalizado (solo cuando estado=="result")
          multiplicador: solo para bonuses, None para números
        """
        try:
            live_el = self.page.query_selector(".ct-live-result__value.ct-live-result__value-main")
            if not live_el:
                return None

            # Verificar si hay spinner activo (ronda en progreso)
            spinner = live_el.query_selector(".ct-live-result__spinner")
            if spinner:
                return "spinner", None, None

            # No hay spinner: verificar si hay imagen con resultado
            img = live_el.query_selector("img")
            if not img:
                return "unknown", None, None

            alt_text = img.get_attribute("alt")
            resultado_norm = NORMALIZACION.get(alt_text)
            if not resultado_norm:
                return "unknown", None, None

            # Multiplicador (solo en bonuses)
            multiplicador = None
            mult_block = live_el.query_selector(".multiplication-block")
            if mult_block:
                mult_text = mult_block.inner_text().strip().replace('X', '').replace('x', '')
                try:
                    multiplicador = float(mult_text)
                except ValueError:
                    pass

            return "result", resultado_norm, multiplicador

        except Exception as e:
            logging.error(f"Error leyendo elemento Live: {e}")
            return None

    def obtener_nuevo_resultado(self) -> Optional[Tuple[str, str]]:
        """
        Fase 1: Detecta el inicio de una nueva ronda.

        Monitorea la transición spinner→imagen en el elemento Live.
        Retorna (símbolo_normalizado, raw_id) cuando hay nueva ronda, None si no.
        NO bloquea ni espera multiplicadores.
        """
        if not self.page:
            if not self.start(): return None
        try:
            lectura = self._leer_live_element()
            if not lectura:
                logging.warning("Elemento Live no encontrado, recargando...")
                self.page.reload(wait_until="domcontentloaded")
                self.page.wait_for_selector(".ct-live-result__value-main", timeout=20000)
                self._live_state = "unknown"
                return None

            estado_actual, resultado_norm, _ = lectura

            if estado_actual == "spinner":
                self._live_state = "spinner"
                return None

            elif estado_actual == "result":
                if self._live_state == "spinner":
                    # ✅ Transición spinner→result: NUEVA RONDA detectada
                    self._live_result_count += 1
                    self._live_state = "result"
                    raw_id = f"{resultado_norm}_{self._live_result_count}"
                    logging.info(f"Ronda #{self._live_result_count} detectada: {resultado_norm}")
                    return resultado_norm, raw_id
                else:
                    self._live_state = "result"
                    return None

            return None
        except Exception as e:
            logging.error(f"Error en obtener_nuevo_resultado: {e}")
            return None

    def esperar_multiplicador_confirmado(self, resultado_esperado: str) -> Optional[float]:
        """
        Fase 2: Espera a que el historial DOM confirme el multiplicador.

        Para NÚMEROS (1, 2, 5, 10):
          - El historial actualiza casi instantáneamente.
          - 8 reintentos de 0.5s (4s max). El multiplicador de rueda es opcional.
          - Si no hay multiplicador en 4s, retorna None sin problema.

        Para BONUSES (coin_flip, cash_hunt, pachinko, crazy_time):
          - El juego de bonus puede durar varios minutos.
          - Espera hasta que el historial DOM muestre el símbolo correcto
            CON un bloque de multiplicador (indica que el juego terminó).
          - 900 reintentos de 1s = 15 minutos máximo.
        """
        es_bonus = resultado_esperado in BONUS_SIMBOLOS

        if es_bonus:
            max_intentos = 900   # 15 minutos máx
            intervalo    = 1.0
        else:
            max_intentos = 8     # 4s máx
            intervalo    = 0.5

        for intento in range(max_intentos):
            try:
                sectores = self.page.query_selector_all(".crazy-time-sector")
                if sectores:
                    res = self._parse_sector(sectores[0])
                    if res:
                        sym, mult = res
                        if sym == resultado_esperado:
                            if not es_bonus:
                                # Número: aceptamos con o sin wheel-multiplier
                                if mult:
                                    logging.info(f"Confirmado {sym} ×{mult:.0f} en historial (intento {intento+1})")
                                else:
                                    logging.info(f"Confirmado {sym} sin multiplicador (intento {intento+1})")
                                return mult
                            else:
                                # Bonus: esperamos hasta que mult != None (juego terminado)
                                if mult is not None:
                                    logging.info(
                                        f"✅ Bonus {sym} confirmado con ×{mult:.0f} "
                                        f"(intento {intento+1}/{max_intentos})"
                                    )
                                    return mult
                                else:
                                    if intento % 30 == 0:  # Log cada 30s
                                        logging.info(
                                            f"⏳ {sym} en historial pero sin mult aún... "
                                            f"({intento}s esperados)"
                                        )
                        elif intento < 3:
                            logging.debug(
                                f"Historial: esperado={resultado_esperado}, visto={sym} "
                                f"(intento {intento+1})"
                            )
            except Exception as e:
                logging.error(f"Error esperando multiplicador (intento {intento+1}): {e}")
            time.sleep(intervalo)

        logging.warning(f"Timeout esperando multiplicador para '{resultado_esperado}'")
        return None

    def obtener_ultimo_resultado(self) -> Optional[Tuple[str, Optional[float], str]]:
        """
        Facade que combina deteccion de ronda + espera de multiplicador.
        Usado para compatibilidad con código existente que espera un solo resultado.
        NOTA: Para flujos con bonus, se recomienda usar obtener_nuevo_resultado() +
        esperar_multiplicador_confirmado() por separado para mostrar estado intermedio.
        """
        res = self.obtener_nuevo_resultado()
        if res:
            symbol, raw_id = res
            mult = self.esperar_multiplicador_confirmado(symbol)
            return symbol, mult, raw_id
        return None

    def obtener_historial_reciente(self, limite: int = 50) -> List[Tuple[str, Optional[float]]]:
        """Extrae los últimos N resultados del DOM actual."""
        if not self.page:
            if not self.start(): return []
            
        try:
            sectores = self.page.query_selector_all(".crazy-time-sector")
            resultados = []
            for sector in sectores[:limite]:
                res = self._parse_sector(sector)
                if res:
                    resultados.append(res)
            return resultados
        except Exception as e:
            logging.error(f"Error en historial: {e}")
            return []

# Singleton para compatibilidad con código existente
_instancia_scraper = None

def obtener_ultimo_resultado():
    global _instancia_scraper
    if _instancia_scraper is None:
        _instancia_scraper = CrazyTimeScraper()
        if not _instancia_scraper.start():
            _instancia_scraper = None
            return None
    return _instancia_scraper.obtener_ultimo_resultado()

def obtener_historial_reciente(limite: int = 50):
    global _instancia_scraper
    if _instancia_scraper is None:
        _instancia_scraper = CrazyTimeScraper()
        if not _instancia_scraper.start():
            _instancia_scraper = None
            return []
    return _instancia_scraper.obtener_historial_reciente(limite)
