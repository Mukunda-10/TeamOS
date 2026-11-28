"""Environment-backed application configuration."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    app_name: str = "TeamOS API"
    app_env: str = "development"
    db_host: str = "127.0.0.1"
    db_port: int = Field(default=3306, ge=1, le=65535)
    db_name: str = "teamos_db"
    db_user: str = ""
    db_password: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_active_key_id: str = ""
    jwt_signing_keys: dict[str, str] = Field(default_factory=dict)
    jwt_issuer: str = "teamos-api"
    jwt_audience: str = "teamos-client"
    access_token_minutes: int = Field(default=15, ge=1, le=15)
    refresh_token_days: int = Field(default=30, ge=1, le=30)
    auth_cookie_secure: bool = False
    auth_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    auth_cookie_domain: str | None = None
    auth_cookie_path: str = "/api/v1/auth"
    refresh_cookie_name: str = "teamos_refresh"
    csrf_cookie_name: str = "teamos_csrf"
    csrf_header_name: str = "X-CSRF-Token"
    websocket_access_cookie_name: str = "teamos_ws_access"
    login_email_ip_limit: int = Field(default=5, ge=1)
    login_ip_limit: int = Field(default=30, ge=1)
    registration_ip_limit: int = Field(default=5, ge=1)
    organization_lookup_ip_limit: int = Field(default=60, ge=1)
    organization_join_request_ip_limit: int = Field(default=10, ge=1)
    organization_join_request_user_limit: int = Field(default=3, ge=1)
    auth_rate_limit_window_minutes: int = Field(default=15, ge=1, le=1440)
    auth_rate_limit_hash_key: str = ""
    trusted_proxy_ips: str = ""
    document_storage_dir: str = ""
    document_max_upload_bytes: int = Field(default=10_485_760, ge=1_024, le=104_857_600)
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_chat_model: str = "llama3.2:3b"
    ollama_embedding_model: str = "embeddinggemma"
    chroma_persist_directory: str = ".chroma_data"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @model_validator(mode="after")
    def validate_auth_configuration(self) -> "Settings":
        if self.auth_rate_limit_hash_key and len(self.auth_rate_limit_hash_key.encode("utf-8")) < 32:
            raise ValueError("AUTH_RATE_LIMIT_HASH_KEY must contain at least 32 bytes")
        if self.app_env.lower() in {"production", "prod"} and not self.auth_rate_limit_hash_key:
            raise ValueError("AUTH_RATE_LIMIT_HASH_KEY is required in production")
        if not self.jwt_signing_keys and not self.jwt_active_key_id:
            if self.app_env.lower() in {"production", "prod"}:
                raise ValueError("JWT_SIGNING_KEYS and JWT_ACTIVE_KEY_ID are required in production")
        else:
            if not self.jwt_active_key_id or self.jwt_active_key_id not in self.jwt_signing_keys:
                raise ValueError("JWT_ACTIVE_KEY_ID must reference a configured signing key")
            minimum_bytes = {"HS256": 32, "HS384": 48, "HS512": 64}[self.jwt_algorithm]
            for key_id, key_value in self.jwt_signing_keys.items():
                if not key_id or len(key_value.encode("utf-8")) < minimum_bytes:
                    raise ValueError(
                        f"JWT signing key {key_id!r} is too short for {self.jwt_algorithm}"
                    )
        if self.app_env.lower() in {"production", "prod"} and not self.auth_cookie_secure:
            raise ValueError("AUTH_COOKIE_SECURE must be true in production")
        if self.app_env.lower() in {"production", "prod"} and not self.document_storage_dir:
            raise ValueError("DOCUMENT_STORAGE_DIR is required in production")
        if self.auth_cookie_samesite == "none" and not self.auth_cookie_secure:
            raise ValueError("SameSite=None requires AUTH_COOKIE_SECURE=true")
        if "*" in self.cors_origin_list:
            raise ValueError("CORS_ORIGINS must list explicit origins when credentials are enabled")
        return self

    @property
    def trusted_proxy_ip_list(self) -> list[str]:
        return [value.strip() for value in self.trusted_proxy_ips.split(",") if value.strip()]

    @property
    def database_url(self) -> URL:
        """Build a safely escaped SQLAlchemy URL from the configured credentials."""
        return URL.create(
            drivername="mysql+pymysql",
            username=self.db_user or None,
            password=self.db_password or None,
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
            query={"charset": "utf8mb4"},
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
