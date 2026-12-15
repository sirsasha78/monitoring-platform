from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", extra="ignore")

    app_name: str
    app_env: Literal["dev", "prod"] = "dev"
    debug: bool = True
    log_level: Literal[
        "CRITICAL",
        "ERROR",
        "WARNING",
        "INFO",
        "DEBUG",
    ] = "DEBUG"

    postgres_user: str
    postgres_password: str
    postgres_db: str
    postgres_host: str
    postgres_port: int

    jwt_secret: str
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 30

    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0

    scheduler_batch_size: int = 100
    scheduler_sleep_seconds: int = 5

    incident_min_duration_seconds: int = 300

    rabbitmq_exchange: str = "notifications"
    rabbitmq_user: str
    rabbitmq_password: str
    rabbitmq_host: str
    rabbitmq_port: int

    outbox_publisher_batch_size: int = 100
    outbox_publisher_sleep_seconds: int = 5

    worker_lock_ttl: int = 60

    rate_limit_login_per_minute: int = 5
    rate_limit_register_per_minute: int = 3
    rate_limit_services_per_minute: int = 20
    rate_limit_dashboard_per_minute: int = 60

    resend_api_key: str
    email_from: str = "onboarding@resend.dev"
    notification_queue: str = "notifications"

    jwt_refresh_token_expire_days: int = 7

    @property
    def database_url(self) -> str:
        return f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"

    @property
    def redis_url(self) -> str:
        return f"redis://{self.redis_host}:{self.redis_port}/{self.redis_db}"

    @property
    def rabbitmq_url(self) -> str:
        return f"amqp://{self.rabbitmq_user}:{self.rabbitmq_password}@{self.rabbitmq_host}:{self.rabbitmq_port}/"


settings = Settings()  # pyright: ignore[reportCallIssue]
