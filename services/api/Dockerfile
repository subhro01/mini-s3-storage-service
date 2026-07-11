FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml README.md ./
COPY services/api ./services/api

RUN pip install --no-cache-dir .

EXPOSE 8081

CMD ["uvicorn", "services.api.app.main:app", "--host", "0.0.0.0", "--port", "8081"]

