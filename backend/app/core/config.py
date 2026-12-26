"""Typed application settings, loaded from the environment and `.env` files."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import NonNegativeInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent

DEFAULT_GUEST_TOKEN_SECRET = "odie-dev-guest-secret-change-me"
DEFAULT_INTERNAL_API_TOKEN = "odie-dev-internal-token"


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
    # Allowed browser origins, separated by commas. FRONTEND_ORIGIN is the older name for a
    # single one and is still added to the list.
    frontend_origins: str = "http://localhost:5173,https://odie.vercel.app"
    frontend_origin: str = "http://localhost:5173"
    # Vercel gives every preview deployment its own address.
    cors_allow_origin_regex: str = r"https://[a-z0-9-]+\.vercel\.app"
    sse_heartbeat_seconds: int = 15

    # Postgres (pgvector)
    database_url: SecretStr = SecretStr("postgresql+psycopg://odie:odie_dev_pw@localhost:5432/odie")

    # Applies the migrations when the API starts. For production, where nobody runs them by hand.
    auto_migrate_on_startup: bool = False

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

    # Risk appetite: a VALUE verdict needs an expected value (in percent) and a movement
    # confidence above these limits.
    risk_conservative_min_ev_pct: float = 3.0
    risk_conservative_min_conf: float = 0.7
    risk_balanced_min_ev_pct: float = 2.0
    risk_balanced_min_conf: float = 0.6
    risk_aggressive_min_ev_pct: float = 1.0
    risk_aggressive_min_conf: float = 0.5

    # Claim check: when news resembles the claim (0 to 1), which line moves are significant or
    # partial (in percent), how many hours may lie between news and move, and until what age
    # in hours news is recent.
    claim_news_top_k: int = 8
    claim_news_min_similarity: float = 0.55
    claim_move_threshold_pct: float = 2.0
    claim_partial_move_threshold_pct: float = 0.5
    claim_timeline_window_hours: int = 24
    claim_news_max_age_hours: int = 48

    # Board refresh: which matches it covers, how many of them (3 LLM calls per market), the
    # market shown on the board, and how old an analysis must be to be repeated.
    board_refresh_window_hours: int = 24
    board_refresh_max_matches: int = 8
    board_refresh_default_market: str = "1x2_home"
    board_refresh_skip_if_fresh_minutes: int = 30
    # Minimum time between two alerts for the same watchlist item
    watchlist_notify_cooldown_minutes: int = 60

    # Reserved for the bet slip. app/services/bet_slip.py has its own copy of these values, so
    # changing them here has no effect yet.
    kelly_conservative_multiplier: float = 0.25
    kelly_balanced_multiplier: float = 0.5
    kelly_aggressive_multiplier: float = 1.0
    bankroll_small_representative: float = 200.0
    bankroll_medium_representative: float = 1000.0
    bankroll_large_representative: float = 5000.0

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

    # Evals of the whole pipeline. The paths are relative to backend/.
    eval_dataset_path: str = "evals/full_eval_dataset.json"
    eval_baseline_path: str = "evals/baseline_scores.json"
    # How far the pass rate may fall below the baseline (0.05 is 5 percentage points)
    eval_regression_max_drop: float = 0.05
    # Score that the LLM-graded metrics need
    eval_llm_judge_threshold: float = 0.7

    # Auth (Keycloak OIDC)
    oidc_issuer: str = "http://localhost:8080/realms/odie"
    oidc_audience: str = "odie-web"
    oidc_client_id: str = "odie-web"
    auth_leeway_seconds: int = 30
    auth_jwks_cache_ttl_seconds: int = 3600
    # Signs guest tokens. The API does not start in production with this default.
    guest_token_secret: SecretStr = SecretStr(DEFAULT_GUEST_TOKEN_SECRET)
    guest_token_ttl_seconds: int = 7200
    # Expected in X-Internal-Token by /internal routes. Not allowed in production either.
    internal_api_token: SecretStr = SecretStr(DEFAULT_INTERNAL_API_TOKEN)
    # Requests without a token act as this user, only with APP_ENV=local.
    dev_auth_bypass_user: str | None = None

    # Rate limits. The guest limits apply per token and per IP address.
    rate_limit_guest_quick_per_hour: int = 3
    rate_limit_guest_deep_per_hour: int = 1
    rate_limit_user_quick_per_hour: int = 30
    rate_limit_user_deep_per_hour: int = 20
    rate_limit_guest_token_per_hour: int = 10
    # How many proxies in front of the API add the caller's address to X-Forwarded-For. With 0
    # the header is ignored. A number that is too high lets callers fake their address.
    trusted_proxy_count: NonNegativeInt = 0

    # Guardrails
    guardrails_enabled: bool = True
    # Also checks claims with the quick model. Costs two small LLM calls per analysis with a claim.
    guardrails_llm_classifier_enabled: bool = False

    # Observability (Langfuse)
    langfuse_database_url: SecretStr = SecretStr(
        "postgresql://langfuse:langfuse@localhost:5433/langfuse"
    )
    langfuse_public_key: str = "pk-lf-local-dev-odie"
    langfuse_secret_key: SecretStr = SecretStr("sk-lf-local-dev-odie")
    langfuse_host: str = "http://localhost:3000"
    # Tracing is also off if a key or the host is empty.
    langfuse_enabled: bool = True
    # Share of the analyses that are traced, from 0 to 1
    langfuse_sampling_rate: float = 1.0
    langfuse_debug: bool = False
    langfuse_timeout_seconds: int = 5


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, reading the environment only once."""
    return Settings()
