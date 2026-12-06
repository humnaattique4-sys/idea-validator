FROM python:3.12-slim@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f AS build
WORKDIR /app

COPY services/tools/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12-slim@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f
RUN useradd --create-home --shell /bin/sh app
WORKDIR /app

COPY --from=build /install /usr/local
COPY config/tools.yaml ./config/tools.yaml
COPY services/__init__.py ./services/__init__.py
COPY services/tools/__init__.py ./services/tools/__init__.py
COPY services/tools/src/ ./services/tools/src/

ENV PYTHONPATH=/app \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TOOLS_CONFIG_PATH=/app/config/tools.yaml

USER app
EXPOSE 8000
CMD ["uvicorn", "services.tools.src.main:app", "--host", "0.0.0.0", "--port", "8000"]
