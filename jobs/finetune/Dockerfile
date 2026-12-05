FROM python:3.12-slim@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f

RUN groupadd --system app && useradd --system --gid app --create-home app
WORKDIR /app
COPY jobs/model_import.py /app/jobs/model_import.py
RUN chown -R app:app /app
USER app
ENTRYPOINT ["python", "/app/jobs/model_import.py"]
