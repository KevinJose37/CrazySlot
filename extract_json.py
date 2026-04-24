import cloudscraper
from bs4 import BeautifulSoup
import re
import json

html = cloudscraper.create_scraper().get('https://gamblingcounting.com/es/crazy-time').text
soup = BeautifulSoup(html, 'html.parser')
scripts = soup.find_all('script')

for sc in scripts:
    if sc.string and 'window.__INITIAL_STATE__=' in sc.string:
        text = sc.string
        start = text.find('window.__INITIAL_STATE__=') + len('window.__INITIAL_STATE__=')
        # Buscamos el final asumiendo que después del JSON hay un ; o algo más
        # Podríamos buscar el final del JSON con un parser recursivo.
        
        json_str = text[start:]
        # Intenta parsear iterativamente cortando desde el final
        parsed = None
        for i in range(len(json_str), 0, -1):
            if json_str[i-1] == '}':
                try:
                    parsed = json.loads(json_str[:i])
                    break
                except json.JSONDecodeError:
                    continue
        
        if parsed:
            with open('scratch.json', 'w', encoding='utf-8') as f:
                json.dump(parsed, f, indent=2)
            print("Extracted correctly")
            break
