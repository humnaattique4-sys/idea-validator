FROM python:3.12-slim AS build
WORKDIR /app

COPY services/scouts/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12-slim
RUN useradd --create-home --shell /bin/sh app
WORKDIR /app

COPY --from=build /install /usr/local
COPY services/__init__.py ./services/__init__.py
COPY services/scouts/__init__.py ./services/scouts/__init__.py
COPY services/scouts/src/ ./services/scouts/src/

RUN mkdir -p /app/data/raw && chown -R app:app /app

ENV PYTHONPATH=/app \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RAW_DATA_DIR=/app/data/raw

USER app
EXPOSE 8000
CMD ["uvicorn", "services.scouts.src.main:app", "--host", "0.0.0.0", "--port", "8000"]
