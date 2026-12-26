# Production image of the Odie API, for Google Cloud Run. See docs/deploy.md.
# Build from backend/, for example with `make docker-build-backend`. The build stops at the
# COPY of data/models/ if the quant model is missing; `make quant-bootstrap` creates it.

# --- Stage 1: dependencies in a virtual environment, and the models from Hugging Face ---
FROM python:3.11-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/opt/huggingface

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install -r requirements.txt

# The defaults of app/services/embeddings.py and RAG_RERANK_MODEL. Without them in the image,
# every new container would download them. The xet folder is only a download cache.
RUN python -c "from sentence_transformers import CrossEncoder, SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2'); CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2')" \
    && rm -rf /opt/huggingface/xet

# --- Stage 2: runtime image without build leftovers ---
FROM python:3.11-slim

# xgboost needs the OpenMP runtime (libgomp1), which the slim image does not include. curl is
# for the health check.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 user

# HF_HUB_OFFLINE: only the models in the image are used, without asking Hugging Face for updates.
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app \
    HF_HOME=/home/user/.cache/huggingface \
    HF_HUB_OFFLINE=1

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY --from=builder --chown=user:user /opt/huggingface /home/user/.cache/huggingface

# The app cannot change its own code: these files belong to root.
COPY alembic.ini ./
COPY alembic/ ./alembic/
COPY evals/ ./evals/
COPY data/models/quant_v1.json data/models/quant_v1.meta.json ./data/models/
# The API starts scripts/mcp_entrypoint.py as its MCP server. Without it, every analysis ends
# in NO_SIGNAL.
COPY scripts/ ./scripts/
COPY app/ ./app/

USER user
EXPOSE 7860

# For Docker. Cloud Run ignores it and checks the port instead.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD curl -fsS http://localhost:7860/api/v1/healthz || exit 1

# One worker: rate limits and the lock for analyses are kept in its memory.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860", "--workers", "1", "--timeout-keep-alive", "75"]
