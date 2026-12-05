# syntax=docker/dockerfile:1
FROM python:3.12-slim@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f AS builder

WORKDIR /build
ENV PIP_NO_CACHE_DIR=1

COPY libs/schemas /build/libs/schemas
COPY services/kb/requirements.txt /build/requirements.txt

RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip==25.0.1 \
    && /opt/venv/bin/pip install -r /build/requirements.txt \
    && /opt/venv/bin/pip install /build/libs/schemas \
    && FASTEMBED_CACHE_PATH=/opt/fastembed-cache /opt/venv/bin/python -c "from fastembed import TextEmbedding; from fastembed.rerank.cross_encoder import TextCrossEncoder; list(TextEmbedding(model_name='BAAI/bge-small-en-v1.5').embed(['warm cache'])); TextCrossEncoder(model_name='Xenova/ms-marco-MiniLM-L-6-v2')"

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
COPY services/__init__.py /app/services/__init__.py
COPY services/kb /app/services/kb
COPY eval/__init__.py /app/eval/__init__.py
COPY eval/retrieval/ /app/eval/retrieval/

RUN mkdir -p /app/eval/results && chown -R appuser:appuser /app /home/appuser

USER appuser
EXPOSE 8000

CMD ["uvicorn", "services.kb.src.main:app", "--host", "0.0.0.0", "--port", "8000"]
