FROM python:3.12-slim

WORKDIR /project

COPY pyproject.toml ./
COPY app/ ./app/
COPY scripts/ ./scripts/
COPY tests/ ./tests/
COPY alembic.ini ./
COPY migrations/ ./migrations/

RUN pip install --no-cache-dir ".[dev]"

EXPOSE 8000

CMD ["uvicorn", "app.main:app", \
     "--host", "0.0.0.0", \
     "--port", "8000"]
