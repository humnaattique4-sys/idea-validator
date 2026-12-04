FROM python:3.12-slim AS build
WORKDIR /app

COPY services/agentops/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12-slim
RUN useradd --create-home --shell /bin/sh app
WORKDIR /app

COPY --from=build /install /usr/local
COPY libs/ ./libs/
COPY services/__init__.py ./services/__init__.py
COPY services/agentops/__init__.py ./services/agentops/__init__.py
COPY services/agentops/src/ ./services/agentops/src/

RUN mkdir -p /app/traces /app/prompts /app/rubrics && chown -R app:app /app

ENV PYTHONPATH=/app \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TRACES_DIR=/app/traces \
    PROMPTS_DIR=/app/prompts \
    RUBRICS_DIR=/app/rubrics

USER app
EXPOSE 8000
CMD ["uvicorn", "services.agentops.src.main:app", "--host", "0.0.0.0", "--port", "8000"]
