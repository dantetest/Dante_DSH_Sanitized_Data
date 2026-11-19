FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN groupadd --system analytics && useradd --system --gid analytics analytics

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py logic.py schema.sql ./
COPY templates ./templates

USER analytics

EXPOSE 8791/tcp 5514/udp

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8791/healthz', timeout=3).read()" || exit 1

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8791", "--no-access-log"]
