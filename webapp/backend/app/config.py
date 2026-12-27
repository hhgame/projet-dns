from typing import Literal

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class DatabaseSettings(BaseSettings):
    """Paramètres communs injectés par le processus, sans lecture de fichier local."""

    model_config = SettingsConfigDict(hide_input_in_errors=True)

    db_host: str = Field(pattern=r"^\S+$")
    db_port: int = Field(ge=1, le=65535)
    db_name: str = Field(pattern=r"\S")
    db_password: SecretStr

    @field_validator("db_password")
    @classmethod
    def require_password(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("Mot de passe vide")
        return value


class Settings(DatabaseSettings):
    app_env: Literal["development", "production"] = "production"
    db_user: Literal["dns_backend"]


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as exc:
        fields = sorted({str(e["loc"][0]).upper() for e in exc.errors(include_input=False)})
        raise RuntimeError("Configuration invalide pour " + ", ".join(fields)) from None
