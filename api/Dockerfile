# Servicio API del ejecutable MWX APP (independiente del bot/dashboard).
# Build desde la RAIZ del repo:
#   docker build -f api/Dockerfile -t mwx-api .
# Dokploy: Application del repo thejoegom/mwx-app con Dockerfile path
# `/api/Dockerfile` (contexto = raiz del repo), puerto 8000. Variables:
# DATABASE_URL, SECRET_KEY, OPENAI_API_KEY, MWX_TOKEN_HORAS, etc.
# Dominio: host `mwx.app` con path `/v1` (y `/health`) al puerto 8000, o un
# subdominio propio. El ejecutable usa `api_url = https://mwx.app`.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements-api.txt /app/requirements-api.txt
RUN pip install --no-cache-dir -r /app/requirements-api.txt

# Solo lo que la API necesita (core es de SOLO LECTURA para esta API).
COPY core /app/core
COPY api /app/api
# Versiones de los ejecutables (solo __init__.py) para `version_actual(app)`.
COPY mwx_app/__init__.py /app/mwx_app/__init__.py
COPY mwx_branding/__init__.py /app/mwx_branding/__init__.py
COPY mwx_coordinador/__init__.py /app/mwx_coordinador/__init__.py

EXPOSE 8000

CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
