
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import AliasChoices, Field, SecretStr


_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def _postgres_url_with_psycopg(url: str) -> str:
    """Use the PostgreSQL driver installed by requirements.txt."""
    if url.startswith("postgresql+psycopg2://"):
        return url.replace("postgresql+psycopg2://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


class Settings(BaseSettings):
    app_name: str = "In4-Backend"
    environment: str = "development"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,https://in4-webapp.vercel.app,https://in4-web.vercel.app"
    # Keep production origins explicit; a broad wildcard would allow any hosted
    # preview to make credentialed requests to the API.
    cors_origin_regex: str | None = None
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/in4_db"
    jwt_secret_key: SecretStr | None = None
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60
    refresh_token_days: int = 7
    supabase_url: str | None = None
    supabase_secret_key: SecretStr | None = None
    supabase_service_role_key: SecretStr | None = None
    supabase_profile_bucket: str = "profile-image"
    supabase_article_bucket: str = "avatars_uploads"
    daraja_environment: str = "sandbox"
    daraja_consumer_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("MPESA_CONSUMER_KEY", "DARAJA_CONSUMER_KEY"),
    )
    daraja_consumer_secret: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("MPESA_CONSUMER_SECRET", "DARAJA_CONSUMER_SECRET"),
    )
    daraja_shortcode: str | None = Field(
        default=None,
        validation_alias=AliasChoices("MPESA_SHORTCODE", "DARAJA_SHORTCODE"),
    )
    daraja_passkey: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("MPESA_PASSKEY", "DARAJA_PASSKEY"),
    )
    daraja_callback_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("MPESA_CALLBACK_URL", "DARAJA_CALLBACK_URL"),
    )
    mpesa_base_url: str | None = None
    mpesa_transaction_type: str = "CustomerPayBillOnline"
    expert_verification_fee_kes: int = 0
    public_app_url: str = "http://localhost:5173"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from_email: str = "no-reply@in4.example"
    smtp_use_tls: bool = True

    model_config = SettingsConfigDict(
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
settings.database_url = _postgres_url_with_psycopg(settings.database_url)
