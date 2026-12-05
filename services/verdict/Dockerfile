FROM python:3.12-slim AS build
WORKDIR /app

COPY services/verdict/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12-slim
RUN useradd --create-home --shell /bin/sh app
WORKDIR /app

COPY --from=build /install /usr/local
COPY shared/ ./shared/
COPY config/ ./config/
COPY services/__init__.py ./services/__init__.py
COPY services/verdict/__init__.py ./services/verdict/__init__.py
COPY services/verdict/src/ ./services/verdict/src/

ENV PYTHONPATH=/app \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

USER app
EXPOSE 8000
CMD ["uvicorn", "services.verdict.src.main:app", "--host", "0.0.0.0", "--port", "8000"]
