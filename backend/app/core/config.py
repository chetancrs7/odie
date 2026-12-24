"""Typed application settings, loaded from the environment and `.env` files."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Application settings.

    Precedence, highest first: environment variables, `backend/.env`, the repo-root
    `.env`, then the local-development defaults below.
    """

    model_config = SettingsConfigDict(
        # Later files win, so backend/.env overrides the repo-root .env.
        env_file=(REPO_ROOT / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_env: Literal["local", "staging", "production"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    frontend_origin: str = "http://localhost:5173"

    # Postgres (pgvector)
    database_url: SecretStr = SecretStr("postgresql+psycopg://odie:odie_dev_pw@localhost:5432/odie")

    # AWS (LocalStack)
    aws_endpoint_url: str = "http://localhost:4566"
    aws_access_key_id: str = "test"
    aws_secret_access_key: SecretStr = SecretStr("test")
    aws_default_region: str = "us-east-1"

    # External APIs
    groq_api_key: SecretStr = SecretStr("replace_me")
    odds_api_key: SecretStr = SecretStr("replace_me")

    # Odds ingestion. ingest_core.py reads the same names from the environment.
    odds_ssm_param_name: str = "/odie/local/odds_api_key"
    odds_table_name: str = "odie-odds-ticks"
    odds_api_base_url: str = "https://api.the-odds-api.com/v4"
    odds_sport_keys: str = (
        "soccer_epl,soccer_spain_la_liga,soccer_italy_serie_a,"
        "soccer_germany_bundesliga,soccer_france_ligue_one"
    )
    odds_regions: str = "eu"
    # `btts` is only available per event, not from the endpoint that ingestion uses.
    odds_markets: str = "h2h,totals"
    odds_use_synthetic_fallback: bool = True
    odds_synthetic_match_count: int = 3
    odds_ttl_days: int = 30

    # Quant model. The local paths are relative to backend/.
    quant_model_local_path: str = "data/models/quant_v1.json"
    quant_model_metadata_local_path: str = "data/models/quant_v1.meta.json"
    quant_model_s3_bucket: str = "odie-models"
    quant_model_s3_key: str = "models/quant_v1.json"
    quant_model_metadata_s3_key: str = "models/quant_v1.meta.json"

    # LLMs. These are reasoning models: their reasoning counts toward the token limits.
    groq_model_deep: str = "openai/gpt-oss-120b"
    groq_model_quick: str = "openai/gpt-oss-20b"
    groq_model_judge: str = "openai/gpt-oss-20b"
    groq_reasoning_effort: Literal["low", "medium", "high"] = "low"
    groq_temperature_deep: float = 0.1
    groq_temperature_quick: float = 0.2
    groq_max_tokens_deep: int = 2048
    groq_max_tokens_quick: int = 1024
    groq_timeout_seconds: int = 25
    groq_timeout_seconds_quick: int = 15

    # Agent graph. A movement of 0.02 is 2%.
    movement_no_signal_threshold: float = 0.02
    movement_min_ticks: int = 2
    langgraph_recursion_limit: int = 25
    line_analyst_max_ticks_in_prompt: int = 20

    # MCP server, through which the graph reads its data
    mcp_server_enabled: bool = True
    mcp_startup_timeout_seconds: int = 20
    # Must match how the precedents were seeded: true for `make db-seed-fast`.
    embedding_fast: bool = True

    # Retrieval of precedents and related news
    rag_top_k_precedents: int = 5
    rag_top_k_news: int = 5
    rag_rerank_enabled: bool = True
    rag_rerank_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    # Search results per kind before filtering and reranking
    rag_rerank_pool_size: int = 20
    # Search results that are less similar than this (0 to 1) are ignored.
    rag_min_similarity: float = 0.35
    rag_keyword_hybrid_enabled: bool = True
    # Relative to backend/
    rag_eval_dataset_path: str = "evals/rag_dataset.json"
    rag_faithfulness_threshold: float = 0.7

    # Auth (Keycloak OIDC)
    oidc_issuer: str = "http://localhost:8080/realms/odie"
    oidc_audience: str = "odie-web"
    oidc_client_id: str = "odie-web"

    # Observability (Langfuse)
    langfuse_database_url: SecretStr = SecretStr(
        "postgresql://langfuse:langfuse@localhost:5433/langfuse"
    )
    langfuse_public_key: str = "pk-lf-local-dev-odie"
    langfuse_secret_key: SecretStr = SecretStr("sk-lf-local-dev-odie")
    langfuse_host: str = "http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, reading the environment only once."""
    return Settings()
