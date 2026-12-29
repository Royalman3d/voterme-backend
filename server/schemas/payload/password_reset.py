from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator


class ForgotPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    code: SecretStr
    password: SecretStr = Field(min_length=8, max_length=72)

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: SecretStr) -> SecretStr:
        code = value.get_secret_value()
        return value

    @field_validator("password")
    @classmethod
    def validate_password_bytes(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().encode("utf-8")) > 72:
            raise ValueError("Password is too long.")
        return value


class RecoveryRequestedResponse(BaseModel):
    message: str = (
        "If that account can receive a recovery email, a code will be sent."
    )
