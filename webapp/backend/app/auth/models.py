from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from .usernames import normalize_username


class LoginRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)

    username: str = Field(min_length=3, max_length=64, repr=False)
    password: SecretStr = Field(description="8 à 128 unités UTF-16, espaces conservés")

    @field_validator("username", mode="before")
    @classmethod
    def canonical_username(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Identifiant invalide")
        return normalize_username(value)

    @field_validator("password")
    @classmethod
    def angular_length(cls, value: SecretStr) -> SecretStr:
        password = value.get_secret_value()
        if len(password) > 128 or not 8 <= len(password.encode("utf-16-le")) // 2 <= 128:
            raise ValueError("Longueur invalide")
        return value


class LoginResponse(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)

    username: str = Field(pattern=r"^[a-z0-9._-]{3,64}$", repr=False)
    role: Literal["ADMIN"]
    token_type: Literal["Bearer"]
    access_token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$", repr=False)
    expires_in: Literal[900]


class LoginError(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    detail: str
