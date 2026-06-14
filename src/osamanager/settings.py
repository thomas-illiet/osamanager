from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables and optional `.env`."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = Field(default="", validation_alias="OSAM_DATABASE_URL")
    kubeconfig: str | None = Field(default=None, validation_alias="KUBECONFIG")
    kube_context: str | None = Field(default=None, validation_alias="KUBE_CONTEXT")
    celery_broker_url: str = Field(
        default="redis://localhost:6379/0",
        validation_alias="OSAM_CELERY_BROKER_URL",
    )
    celery_result_backend: str = Field(
        default="redis://localhost:6379/1",
        validation_alias="OSAM_CELERY_RESULT_BACKEND",
    )
    celery_queue: str = Field(default="osamanager", validation_alias="OSAM_CELERY_QUEUE")
    kubernetes_retry_attempts: int = Field(
        default=3,
        ge=1,
        validation_alias="OSAM_KUBERNETES_RETRY_ATTEMPTS",
    )
    kubernetes_retry_backoff_seconds: float = Field(
        default=0.2,
        ge=0,
        validation_alias="OSAM_KUBERNETES_RETRY_BACKOFF_SECONDS",
    )

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        """Require an explicit database URL for the PostgreSQL source of truth."""

        if not value.strip():
            message = "OSAM_DATABASE_URL must be set"
            raise ValueError(message)
        return value
