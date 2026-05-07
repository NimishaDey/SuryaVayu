# ── Build stage ─────────────────────────────────────────────────────────────
FROM python:3.11-slim AS builder

WORKDIR /build

# System libs needed to compile LightGBM / SHAP C extensions
RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc g++ libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src/ ./src/

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir .

# ── Runtime stage ────────────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

# libgomp is needed at runtime for LightGBM
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# Copy application source, models, and data
COPY src/ ./src/
COPY models/ ./models/
COPY data/ ./data/

ENV MODELS_DIR=models
ENV DATA_DIR=data/synthetic
ENV PYTHONPATH=/app/src

EXPOSE 8000

CMD ["uvicorn", "suryavayu.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
