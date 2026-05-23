# Multi-stage Dockerfile for Agent Orchestrator
FROM python:3.12-slim AS builder

WORKDIR /app

# Install dependencies using uv
RUN pip install --no-cache-dir uv

# Copy only dependency definition (narrow copy pattern)
COPY pyproject.toml ./

# Install packages
RUN uv pip install --system --no-cache -r pyproject.toml || true

# Production stage
FROM python:3.12-slim

WORKDIR /app

# Copy dependencies from builder
COPY --from=builder /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Narrow COPY patterns to avoid importing local environment/secret files
COPY src/ /app/src/
COPY pyproject.toml /app/

EXPOSE 8000

CMD ["uvicorn", "src.api.server:create_app", "--host", "0.0.0.0", "--port", "8000"]
