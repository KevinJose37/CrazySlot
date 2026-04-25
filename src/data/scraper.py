from playwright.sync_api import sync_playwright
from typing import Optional, Tuple, Dict, List
import logging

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

def _parse_sector(sector_element) -> Optional[Tuple[str, Optional[float]]]:
    """Extrae el resultado y multiplicador de un elemento del DOM."""
    try:
        # Extraer img
        img = sector_element.query_selector("img")
        if not img:
            return None
            
        alt_text = img.get_attribute("alt")
        if not alt_text:
            return None
            
        resultado_normalizado = NORMALIZACION.get(alt_text)
        if not resultado_normalizado:
            return None
            
        # Buscar multiplicador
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
        logging.warning(f"Error parseando sector: {e}")
        return None

def obtener_ultimo_resultado() -> Optional[Tuple[str, Optional[float], str]]:
    """Extrae el último resultado usando Playwright."""
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"]
            )
            page = browser.new_page(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
            
            # Bloquear imágenes y fuentes para ahorrar recursos en el VPS
            page.route("**/*.{png,jpg,jpeg,gif,webp,svg,woff,woff2,ttf}", lambda route: route.abort())
            
            # Aumentamos timeout para el VPS
            page.goto(URL, wait_until="domcontentloaded", timeout=30000)
            
            # Esperar a que carguen los sectores dinámicos (aumentado a 20s)
            page.wait_for_selector(".crazy-time-sector", timeout=20000)
            
            sectores = page.query_selector_all(".crazy-time-sector")
            if not sectores:
                logging.warning("No se encontraron sectores")
                return None
                
            ultimo_sector = sectores[0]
            resultado = _parse_sector(ultimo_sector)
            raw_id = ultimo_sector.inner_html()
            
            browser.close()
            
            if resultado:
                res, mult = resultado
                return res, mult, raw_id
            return None
            
    except Exception as e:
        logging.error(f"Error extrayendo con Playwright: {e}")
        return None

def obtener_historial_reciente(limite: int = 50) -> List[Tuple[str, Optional[float]]]:
    """Extrae los últimos N resultados."""
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage", "--disable-gpu"]
            )
            page = browser.new_page(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
            
            # Bloquear imágenes y fuentes para ahorrar recursos en el VPS
            page.route("**/*.{png,jpg,jpeg,gif,webp,svg,woff,woff2,ttf}", lambda route: route.abort())
            
            page.goto(URL, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_selector(".crazy-time-sector", timeout=30000)
            
            sectores = page.query_selector_all(".crazy-time-sector")
            resultados = []
            
            for sector in sectores[:limite]:
                res = _parse_sector(sector)
                if res:
                    resultados.append(res)
                    
            browser.close()
            return resultados
            
    except Exception as e:
        logging.error(f"Error en historial con Playwright: {e}")
        return []

if __name__ == "__main__":
    print("Obteniendo último resultado...")
    ultimo = obtener_ultimo_resultado()
    print(f"Último: {ultimo}")
    
    print("\nObteniendo historial reciente (top 5)...")
    historial = obtener_historial_reciente(5)
    for i, res in enumerate(historial):
        print(f"{i}: {res}")
