# syntax=docker/dockerfile:1
FROM python:3.12-slim@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f AS builder

WORKDIR /build
ENV PIP_NO_CACHE_DIR=1

COPY libs/schemas /build/libs/schemas
COPY jobs/ingestion/requirements.txt /build/requirements.txt

RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip==25.0.1 \
    && /opt/venv/bin/pip install -r /build/requirements.txt \
    && /opt/venv/bin/pip install /build/libs/schemas \
    && FASTEMBED_CACHE_PATH=/opt/fastembed-cache /opt/venv/bin/python -c "from fastembed import TextEmbedding; list(TextEmbedding(model_name='BAAI/bge-small-en-v1.5').embed(['warm cache']))"

FROM python:3.12-slim@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f AS runtime

RUN groupadd -r appuser && useradd -r -g appuser -m -d /home/appuser appuser

WORKDIR /app
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH="/app" \
    HF_HOME="/home/appuser/.cache/huggingface" \
    HF_HUB_OFFLINE=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    FASTEMBED_CACHE_PATH="/home/appuser/.cache/fastembed"

COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /opt/fastembed-cache /home/appuser/.cache/fastembed
COPY jobs/__init__.py /app/jobs/__init__.py
COPY jobs/ingestion /app/jobs/ingestion
COPY data/raw /app/seed-data

RUN mkdir -p /app/data/raw /app/data/snapshot /app/eval/results /home/appuser/.cache \
    && chown -R appuser:appuser /app /home/appuser

USER appuser

ENTRYPOINT ["python", "-m", "jobs.ingestion.src.cli"]
