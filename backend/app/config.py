from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://bookkeeping:bookkeeping@localhost:55432/bookkeeping"
    jwt_secret: str = ""
    jwt_expire_days: int = Field(default=30, gt=0)
    cors_allow_origins: str = (
        "https://localhost,capacitor://localhost,http://localhost,http://localhost:5173,http://127.0.0.1:5173"
    )
    tz: str = "Asia/Shanghai"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    @property
    def cors_origins(self) -> list[str]:
        values = [part.strip() for part in self.cors_allow_origins.replace(";", ",").split(",")]
        return list(dict.fromkeys(value for value in values if value))

    def validate_startup(self) -> None:
        problems: list[str] = []
        if len(self.jwt_secret) < 32:
            problems.append("JWT_SECRET must be at least 32 characters")
        if self.tz != "Asia/Shanghai":
            problems.append("TZ must be Asia/Shanghai")
        if "*" in self.cors_origins:
            problems.append("CORS_ALLOW_ORIGINS must not contain wildcard origin")
        if problems:
            raise RuntimeError("; ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return Settings()


def database_url_for_sqlalchemy(url: str) -> str:
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url
