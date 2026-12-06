# syntax=docker/dockerfile:1
FROM python:3.12-slim@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f AS builder

WORKDIR /build
ENV PIP_NO_CACHE_DIR=1

COPY libs/schemas /build/libs/schemas
COPY jobs/evaluation/requirements.txt /build/requirements.txt

RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip==25.0.1 \
    && /opt/venv/bin/pip install -r /build/requirements.txt \
    && /opt/venv/bin/pip install /build/libs/schemas

FROM python:3.12-slim@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f AS runtime

RUN groupadd -r appuser && useradd -r -g appuser -m -d /home/appuser appuser

WORKDIR /app
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH="/app"

COPY --from=builder /opt/venv /opt/venv
COPY shared /app/shared
COPY config/verdict.yaml /app/config/verdict.yaml
COPY eval /app/eval
COPY services/__init__.py /app/services/__init__.py
COPY services/verdict /app/services/verdict
COPY jobs/__init__.py /app/jobs/__init__.py
COPY jobs/evaluation /app/jobs/evaluation

RUN mkdir -p /app/eval/results /home/appuser \
    && chown -R appuser:appuser /app /home/appuser

USER appuser

ENTRYPOINT ["python", "-m", "jobs.evaluation.run_eval_job"]
