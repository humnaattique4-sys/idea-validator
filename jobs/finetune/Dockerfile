FROM python:3.12-slim@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f AS build
WORKDIR /build
COPY jobs/finetune/requirements.txt ./requirements.txt
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

FROM python:3.12-slim@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f AS runtime
RUN groupadd --system app && useradd --system --gid app --create-home app
WORKDIR /app
ENV PATH="/opt/venv/bin:$PATH" PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=build /opt/venv /opt/venv
COPY shared/ ./shared/
COPY rubrics/ ./rubrics/
COPY eval/ ./eval/
COPY jobs/__init__.py ./jobs/__init__.py
COPY jobs/model_import.py ./jobs/model_import.py
COPY jobs/finetune/ ./jobs/finetune/
COPY config/finetune.yaml ./config/finetune.yaml
COPY config/scorer.yaml ./config/scorer.yaml
USER app
ENTRYPOINT ["python"]
