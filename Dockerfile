FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    EASE_HOST=0.0.0.0 \
    EASE_PORT=8000 \
    EASE_DB_PATH=/data/ease.sqlite3 \
    EASE_LOG_LEVEL=INFO

WORKDIR /app
COPY ease/ ./ease/
COPY web/ ./web/
COPY main.py ./
COPY serve.py ./

RUN useradd --create-home --uid 10001 ease \
    && mkdir -p /data \
    && chown -R ease:ease /app /data

USER ease
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/api/health', timeout=2)" || exit 1

CMD ["python", "main.py", "serve", "--host", "0.0.0.0", "--port", "8000"]
