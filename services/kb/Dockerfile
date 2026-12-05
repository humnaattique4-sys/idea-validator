# syntax=docker/dockerfile:1
FROM python:3.12-slim AS builder

WORKDIR /build
ENV PIP_NO_CACHE_DIR=1

COPY libs/schemas /build/libs/schemas
COPY services/kb/requirements.txt /build/requirements.txt

RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install -r /build/requirements.txt \
    && /opt/venv/bin/pip install /build/libs/schemas

FROM python:3.12-slim AS runtime

RUN groupadd -r appuser && useradd -r -g appuser -m -d /home/appuser appuser

WORKDIR /app
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH="/app" \
    HF_HOME="/home/appuser/.cache/huggingface" \
    FASTEMBED_CACHE_PATH="/home/appuser/.cache/fastembed"

COPY --from=builder /opt/venv /opt/venv
COPY services/__init__.py /app/services/__init__.py
COPY services/kb /app/services/kb

RUN mkdir -p /home/appuser/.cache && chown -R appuser:appuser /app /home/appuser

USER appuser
EXPOSE 8000

CMD ["uvicorn", "services.kb.src.main:app", "--host", "0.0.0.0", "--port", "8000"]
