from ipaddress import IPv4Address, IPv6Address, ip_address
from typing import Annotated, Literal

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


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
    activity_mode: Literal["disabled", "direct", "proxy"] = "disabled"
    activity_direct_ips: Annotated[frozenset[IPv4Address | IPv6Address], NoDecode] = Field(
        default_factory=frozenset, repr=False,
    )
    activity_proxy_ips: Annotated[frozenset[IPv4Address | IPv6Address], NoDecode] = Field(
        default_factory=frozenset, repr=False,
    )

    @field_validator("activity_direct_ips", mode="before")
    @classmethod
    def parse_direct_ips(cls, value) -> frozenset[IPv4Address | IPv6Address]:
        return cls.parse_ip_addresses(value)

    @field_validator("activity_proxy_ips", mode="before")
    @classmethod
    def parse_proxy_ips(cls, value) -> frozenset[IPv4Address | IPv6Address]:
        return cls.parse_ip_addresses(value)

    @staticmethod
    def parse_ip_addresses(value) -> frozenset[IPv4Address | IPv6Address]:
        if not value:
            return frozenset()
        if not isinstance(value, str) or "%" in value:
            raise ValueError("Adresses hôtes attendues")
        addresses = [host.strip() for host in value.split(",")]
        if any(not address for address in addresses):
            raise ValueError("Adresses hôtes attendues")
        # Pas de plages, de noms DNS ou de valeur générique.
        return frozenset(ip_address(address) for address in addresses)


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as exc:
        fields = sorted({str(e["loc"][0]).upper() for e in exc.errors(include_input=False)})
        raise RuntimeError("Configuration invalide pour " + ", ".join(fields)) from None
