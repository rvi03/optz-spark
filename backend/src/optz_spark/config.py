"""Typed runtime settings loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_JWT_LOCAL_SECRET = "optz-spark-local-dev-jwt-secret-change-in-prod"
DEFAULT_DEMO_PASSWORD = "optz-demo-pass"


class Settings(BaseSettings):
    """Application settings with AWS-compatible local defaults."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["local", "staging", "prod"] = Field(default="local")

    s3_endpoint_url: str = Field(default="http://127.0.0.1:8333")
    s3_region: str = Field(default="us-east-1")
    s3_access_key_id: str = Field(default="optz_local_key")
    s3_secret_access_key: str = Field(default="optz_local_secret")
    s3_logs_bucket: str = Field(default="optz-spark-logs")
    s3_data_bucket: str = Field(default="optz-spark-data")
    s3_parquet_bucket: str = Field(default="optz-spark-parquet")

    postgres_host: str = Field(default="127.0.0.1")
    postgres_port: int = Field(default=5432)
    postgres_user: str = Field(default="optz")
    postgres_password: str = Field(default="optz_local_postgres")
    postgres_db: str = Field(default="optz_spark")
    db_pool_size: int = Field(default=10)
    db_max_overflow: int = Field(default=20)
    db_pool_recycle_seconds: int = Field(default=1800)
    db_statement_timeout_ms: int = Field(default=30000)

    neo4j_uri: str = Field(default="bolt://127.0.0.1:7687")
    neo4j_http_url: str = Field(default="http://127.0.0.1:7474")
    neo4j_user: str = Field(default="neo4j")
    neo4j_password: str = Field(default="optz_local_neo4j")
    neo4j_connection_timeout_seconds: float = Field(default=5.0)
    neo4j_query_timeout_seconds: float = Field(default=15.0)

    qdrant_url: str = Field(default="http://127.0.0.1:6333")
    qdrant_collection: str = Field(default="spark_35_docs")
    qdrant_timeout_seconds: int = Field(default=15)

    redis_url: str = Field(default="redis://127.0.0.1:6379/0")
    redis_cache_ttl_seconds: int = Field(default=86400)
    redis_socket_timeout_seconds: float = Field(default=2.0)
    otel_otlp_endpoint: str = Field(default="")
    tracing_enabled: bool = Field(default=True)

    litellm_url: str = Field(default="http://127.0.0.1:4000")
    litellm_master_key: str = Field(default="sk-optz-local-dev")
    litellm_timeout_seconds: float = Field(default=30.0)
    llm_mode: str = Field(default="auto")
    llm_fast_model: str = Field(default="gpt-4.1-nano")
    llm_reasoning_model: str = Field(default="gpt-4.1-mini")
    openai_api_key: str = Field(default="sk-mock-disabled")
    max_cost_per_run_usd: float = Field(default=0.05)
    max_eval_cost_usd: float = Field(default=0.25)
    max_tokens_per_run: int = Field(default=20000)
    max_agent_steps: int = Field(default=10)

    api_host: str = Field(default="127.0.0.1")
    api_port: int = Field(default=8000)
    cors_origins: str = Field(
        default="http://127.0.0.1:3000,http://localhost:3000"
    )
    allowed_hosts: str = Field(default="127.0.0.1,localhost,testserver")
    max_request_body_bytes: int = Field(default=1_048_576)
    rate_limit_enabled: bool = Field(default=True)
    rate_limit_login_per_min: int = Field(default=10)
    rate_limit_runs_per_min: int = Field(default=30)
    rate_limit_ask_ai_per_min: int = Field(default=30)
    rate_limit_global_per_min: int = Field(default=240)
    max_concurrent_sse_per_user: int = Field(default=5)
    sse_ticket_ttl_seconds: int = Field(default=30)

    celery_broker_url: str = Field(default="redis://127.0.0.1:6379/1")
    celery_result_backend: str = Field(default="redis://127.0.0.1:6379/2")
    celery_task_always_eager: bool = Field(default=False)
    celery_soft_time_limit_seconds: int = Field(default=300)
    celery_time_limit_seconds: int = Field(default=360)

    auth_mode: str = Field(default="local_dev")
    oidc_issuer_url: str = Field(default="")
    oidc_jwks_url: str = Field(default="")
    oidc_audience: str = Field(default="")
    jwt_local_secret: str = Field(default=DEFAULT_JWT_LOCAL_SECRET)
    jwt_exp_minutes: int = Field(default=480)
    demo_username: str = Field(default="demo")
    demo_password: str = Field(default=DEFAULT_DEMO_PASSWORD)
    default_tenant_id: str = Field(default="tenant-demo")

    spark_master_url: str = Field(default="spark://spark-master:7077")
    spark_master_ui_url: str = Field(default="http://127.0.0.1:28080")
    spark_executor_instances: int = Field(default=2, ge=1, le=8)

    fastembed_cache_dir: str = Field(default=".cache/fastembed")
    fastembed_dense_model: str = Field(default="BAAI/bge-base-en-v1.5")
    fastembed_sparse_model: str = Field(default="Qdrant/bm25")
    fastembed_reranker_model: str = Field(default="BAAI/bge-reranker-base")

    @property
    def postgres_dsn(self) -> str:
        """Return libpq/psycopg PostgreSQL connection string."""
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def sqlalchemy_database_url(self) -> str:
        """Return SQLAlchemy 2.0 psycopg3 PostgreSQL URL."""
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def effective_llm_mode(self) -> str:
        """Resolve effective LLM mode ('mock' or 'live') safely."""
        mode = self.llm_mode.strip().lower()
        if mode in ("mock", "live"):
            return mode
        key = self.openai_api_key.strip()
        if not key or key == "sk-mock-disabled" or key.startswith("sk-mock"):
            return "mock"
        return "live"

    @property
    def repo_root(self) -> Path:
        """Return repository root directory resolved from this module."""
        return Path(__file__).resolve().parents[3]

    @property
    def parsed_cors_origins(self) -> list[str]:
        """Return trimmed list of configured CORS origins."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def parsed_allowed_hosts(self) -> list[str]:
        """Return trimmed list of allowed Host header values."""
        hosts = [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]
        return hosts or ["127.0.0.1", "localhost"]

    def validate_production_security(self) -> None:
        """Enforce fail-closed security invariants in non-local environments.

        Raises:
            ValueError: If insecure defaults, wildcard CORS, or non-OIDC auth
                are detected when ``app_env`` is ``staging`` or ``prod``.
        """
        if self.app_env == "local":
            return

        errors: list[str] = []
        origins = self.parsed_cors_origins
        if not origins or any(o == "*" or "*" in o for o in origins):
            errors.append(
                "Wildcard or empty CORS_ORIGINS is forbidden outside local."
            )
        if any(h == "*" for h in self.parsed_allowed_hosts):
            errors.append("Wildcard ALLOWED_HOSTS is forbidden outside local.")
        if (
            self.jwt_local_secret == DEFAULT_JWT_LOCAL_SECRET
            or len(self.jwt_local_secret.strip()) < 32
        ):
            errors.append(
                "Default or weak JWT_LOCAL_SECRET is forbidden outside local."
            )
        if self.demo_password == DEFAULT_DEMO_PASSWORD:
            errors.append("Default DEMO_PASSWORD is forbidden outside local.")
        mode = self.auth_mode.strip().lower()
        if mode not in {"cognito_oidc", "local_jwt"}:
            errors.append(
                "AUTH_MODE must be 'cognito_oidc' or 'local_jwt' outside local."
            )
        if mode == "local_jwt" and len(self.demo_password.strip()) < 16:
            errors.append(
                "DEMO_PASSWORD must be at least 16 characters in local_jwt."
            )
        if mode == "cognito_oidc":
            if not self.oidc_jwks_url.startswith("https://"):
                errors.append(
                    "OIDC_JWKS_URL must be an https:// URL outside local."
                )
            if not self.oidc_issuer_url.startswith("https://"):
                errors.append(
                    "OIDC_ISSUER_URL must be an https:// URL outside local."
                )
        if errors:
            raise ValueError(
                "Production security configuration failed: " + "; ".join(errors)
            )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton runtime settings.

    Returns:
        Loaded Settings instance.
    """
    return Settings()
