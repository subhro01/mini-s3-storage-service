FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml README.md ./
COPY services/janitor-worker ./services/janitor-worker

RUN pip install --no-cache-dir .

ENV PYTHONPATH=/app/services/janitor-worker

CMD ["python", "-m", "worker.main"]

