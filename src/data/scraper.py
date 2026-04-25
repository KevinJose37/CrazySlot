from playwright.sync_api import sync_playwright
from typing import Optional, Tuple, Dict, List
import logging
import time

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

class CrazyTimeScraper:
    def __init__(self):
        self.playwright = None
        self.browser = None
        self.page = None
        self._last_raw_id = None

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
        """Extrae el resultado y multiplicador de un elemento del DOM."""
        try:
            img = sector_element.query_selector("img")
            if not img: return None
                
            alt_text = img.get_attribute("alt")
            if not alt_text: return None
                
            resultado_normalizado = NORMALIZACION.get(alt_text)
            if not resultado_normalizado: return None
                
            multiplicador = None
            mult_block = sector_element.query_selector(".multiplication-block")
            if mult_block:
                mult_text = mult_block.inner_text().strip().replace('X', '').replace('x', '')
                try:
                    multiplicador = float(mult_text)
                except ValueError:
                    pass
            return resultado_normalizado, multiplicador
        except Exception as e:
            return None

    def obtener_ultimo_resultado(self) -> Optional[Tuple[str, Optional[float], str]]:
        """Lee el último resultado del DOM actual (sin recargar si es posible)."""
        if not self.page:
            if not self.start(): return None

        try:
            # No recargamos la página, confiamos en el update live.
            # Solo si el elemento no está presente, intentamos esperar o recargar.
            sectores = self.page.query_selector_all(".crazy-time-sector")
            
            if not sectores:
                logging.warning("No se ven sectores, reintentando recarga...")
                self.page.reload(wait_until="domcontentloaded")
                self.page.wait_for_selector(".crazy-time-sector", timeout=20000)
                sectores = self.page.query_selector_all(".crazy-time-sector")
            
            if not sectores:
                return None
                
            ultimo_sector = sectores[0]
            resultado = self._parse_sector(ultimo_sector)
            raw_id = ultimo_sector.inner_html() # Usamos el HTML interno como ID único
            
            if resultado:
                res, mult = resultado
                return res, mult, raw_id
            return None
            
        except Exception as e:
            logging.error(f"Error leyendo resultado live: {e}")
            # Si hay error (ej. desconexión), intentamos reiniciar en la próxima llamada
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
