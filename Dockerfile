# The CodeGraph app image: backend (FastAPI), chat screen (Streamlit) and first-run setup.
# docker compose builds it; see docker-compose.yml.
FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 app

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .
COPY ui ./ui
COPY eval ./eval
COPY seed ./seed
RUN mkdir -p data && chown app:app data

USER app
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/app
