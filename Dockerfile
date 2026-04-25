FROM mcr.microsoft.com/playwright/python:v1.40.0-jammy

WORKDIR /app

# Instalar dependencias de Python
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt playwright==1.40.0

# Copiar el resto del código
COPY . .

# Comando por defecto para iniciar el scraper automático
CMD ["python", "advisor.py", "--auto", "--perfil", "moderado", "--bankroll", "200000", "--bankroll-fantasma", "50000", "--stop", "50"]
