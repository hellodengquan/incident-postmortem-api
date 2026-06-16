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
    REMINDER_ADAPTIVE_ENABLED: bool = os.environ.get("REMINDER_ADAPTIVE_ENABLED", "true").lower() == "true"
    REMINDER_ADAPTIVE_WINDOW_DAYS: int = int(os.environ.get("REMINDER_ADAPTIVE_WINDOW_DAYS", "7"))
    REMINDER_ADAPTIVE_MIN_BACKOFF: int = int(os.environ.get("REMINDER_ADAPTIVE_MIN_BACKOFF", "1800"))
    REMINDER_ADAPTIVE_MAX_BACKOFF: int = int(os.environ.get("REMINDER_ADAPTIVE_MAX_BACKOFF", "86400"))
    REMINDER_ADAPTIVE_HIGH_RATE: float = float(os.environ.get("REMINDER_ADAPTIVE_HIGH_RATE", "0.8"))
    REMINDER_ADAPTIVE_LOW_RATE: float = float(os.environ.get("REMINDER_ADAPTIVE_LOW_RATE", "0.3"))
    SIMILARITY_THRESHOLD: float = float(os.environ.get("SIMILARITY_THRESHOLD", "0.2"))
    SIMILARITY_USE_SEMANTIC: bool = os.environ.get("SIMILARITY_USE_SEMANTIC", "true").lower() == "true"
    DEFAULT_TIMEZONE: str = os.environ.get("DEFAULT_TIMEZONE", "Asia/Shanghai")
    FORCE_DEFAULT_PASSWORD_CHANGE: bool = os.environ.get("FORCE_DEFAULT_PASSWORD_CHANGE", "true").lower() == "true"
    DEFAULT_ADMIN_USERNAME: str = os.environ.get("DEFAULT_ADMIN_USERNAME", "admin")
    DEFAULT_ADMIN_PASSWORD: str = os.environ.get("DEFAULT_ADMIN_PASSWORD", "admin123")
    SLA_ESCALATION_LEVEL1_HOURS: int = int(os.environ.get("SLA_ESCALATION_LEVEL1_HOURS", "24"))
    SLA_ESCALATION_LEVEL2_HOURS: int = int(os.environ.get("SLA_ESCALATION_LEVEL2_HOURS", "72"))
    SLA_ESCALATION_LEVEL3_HOURS: int = int(os.environ.get("SLA_ESCALATION_LEVEL3_HOURS", "168"))
    SLA_AUTO_ESCALATE: bool = os.environ.get("SLA_AUTO_ESCALATE", "true").lower() == "true"
    EXPORT_TEMP_DIR: str = os.environ.get("EXPORT_TEMP_DIR", "./export_temp")
    EXPORT_TEMP_MAX_AGE_HOURS: int = int(os.environ.get("EXPORT_TEMP_MAX_AGE_HOURS", "24"))
    EXPORT_LARGE_FILE_THRESHOLD_BYTES: int = int(os.environ.get("EXPORT_LARGE_FILE_THRESHOLD_BYTES", "10485760"))
    REMINDER_EMA_ALPHA: float = float(os.environ.get("REMINDER_EMA_ALPHA", "0.3"))
    SIMILARITY_LSA_DIMENSIONS: int = int(os.environ.get("SIMILARITY_LSA_DIMENSIONS", "100"))


settings = Settings()
