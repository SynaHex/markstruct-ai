FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src/ ./src/
COPY samples/ ./samples/

RUN pip install --upgrade pip && pip install ".[api]"

EXPOSE 8000

CMD ["sh", "-c", "uvicorn markstruct.api.app:app --host 0.0.0.0 --port ${PORT:-8000}"]
