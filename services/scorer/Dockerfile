FROM python:3.12-slim AS build
WORKDIR /app

COPY services/scorer/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12-slim
RUN useradd --create-home --shell /bin/sh app
WORKDIR /app

COPY --from=build /install /usr/local
COPY shared/ ./shared/
COPY config/scorer.yaml ./config/scorer.yaml
COPY services/__init__.py ./services/__init__.py
COPY services/scorer/__init__.py ./services/scorer/__init__.py
COPY services/scorer/src/ ./services/scorer/src/

ENV PYTHONPATH=/app \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

USER app
EXPOSE 8000
CMD ["uvicorn", "services.scorer.src.main:app", "--host", "0.0.0.0", "--port", "8000"]
