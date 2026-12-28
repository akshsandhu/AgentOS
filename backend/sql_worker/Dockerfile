FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

RUN pip install --no-cache-dir "duckdb>=1.4,<3"

WORKDIR /app

COPY worker.py /app/worker.py

USER 65534:65534

ENTRYPOINT ["python", "-I", "/app/worker.py"]