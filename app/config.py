from pydantic import BaseModel
import os


class Settings(BaseModel):
    API_V1_STR: str = "/api/v1"
    SECRET_KEY: str = os.environ.get("SECRET_KEY", "your-secret-key-change-in-production")
    REFRESH_SECRET_KEY: str = os.environ.get("REFRESH_SECRET_KEY", "your-refresh-secret-key-change-in-production")
    ALGORITHM: str = os.environ.get("ALGORITHM", "HS256")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.environ.get("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
    REFRESH_TOKEN_EXPIRE_DAYS: int = int(os.environ.get("REFRESH_TOKEN_EXPIRE_DAYS", "7"))
    DATABASE_URL: str = os.environ.get("DATABASE_URL", "sqlite:///./incident_postmortem.db")
    REMINDER_CHECK_INTERVAL: int = int(os.environ.get("REMINDER_CHECK_INTERVAL", "3600"))
    REMINDER_BACKOFF_BASE: int = int(os.environ.get("REMINDER_BACKOFF_BASE", "3600"))
    REMINDER_BACKOFF_MAX_ATTEMPTS: int = int(os.environ.get("REMINDER_BACKOFF_MAX_ATTEMPTS", "5"))
    SIMILARITY_THRESHOLD: float = float(os.environ.get("SIMILARITY_THRESHOLD", "0.2"))
    DEFAULT_TIMEZONE: str = os.environ.get("DEFAULT_TIMEZONE", "Asia/Shanghai")
    FORCE_DEFAULT_PASSWORD_CHANGE: bool = os.environ.get("FORCE_DEFAULT_PASSWORD_CHANGE", "true").lower() == "true"
    DEFAULT_ADMIN_USERNAME: str = os.environ.get("DEFAULT_ADMIN_USERNAME", "admin")
    DEFAULT_ADMIN_PASSWORD: str = os.environ.get("DEFAULT_ADMIN_PASSWORD", "admin123")


settings = Settings()
