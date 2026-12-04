FROM python:3.12-slim AS build
WORKDIR /app

COPY services/profile/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12-slim
RUN useradd --create-home --shell /bin/sh app
WORKDIR /app

COPY --from=build /install /usr/local
COPY libs/ ./libs/
COPY services/__init__.py ./services/__init__.py
COPY services/profile/__init__.py ./services/profile/__init__.py
COPY services/profile/alembic.ini ./services/profile/alembic.ini
COPY services/profile/migrations/ ./services/profile/migrations/
COPY services/profile/src/ ./services/profile/src/

ENV PYTHONPATH=/app \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

USER app
EXPOSE 8000
CMD ["sh", "-c", "alembic -c services/profile/alembic.ini upgrade head && uvicorn services.profile.src.main:app --host 0.0.0.0 --port 8000"]
