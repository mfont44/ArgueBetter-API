from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    supabase_url: str
    supabase_service_role_key: str
    groq_api_key: str
    groq_model: str = "llama-3.3-70b-versatile"
    groq_context_limit: int = 8192
    groq_max_completion_tokens: int = 2048
    cors_origins: str = "http://localhost:3000"
    frontend_url: str = "http://localhost:3000"

    stripe_secret_key: str
    stripe_webhook_secret: str
    stripe_price_premium_monthly: str
    stripe_price_premium_yearly: str

    @model_validator(mode="after")
    def _validate_stripe_prefixes(self) -> "Settings":
        # Fail fast on common env mixups (secret vs publishable, webhook secret vs API key).
        if not self.stripe_secret_key.startswith("sk_"):
            raise ValueError(
                "Invalid STRIPE_SECRET_KEY: expected prefix 'sk_' (secret key), "
                f"got prefix '{self.stripe_secret_key[:3]}'"
            )
        if not self.stripe_webhook_secret.startswith("whsec_"):
            raise ValueError(
                "Invalid STRIPE_WEBHOOK_SECRET: expected prefix 'whsec_' (webhook signing secret)."
            )
        if not self.stripe_price_premium_monthly.startswith("price_"):
            raise ValueError(
                "Invalid STRIPE_PRICE_PREMIUM_MONTHLY: expected prefix 'price_'"
            )
        if not self.stripe_price_premium_yearly.startswith("price_"):
            raise ValueError(
                "Invalid STRIPE_PRICE_PREMIUM_YEARLY: expected prefix 'price_'"
            )
        return self

settings = Settings()
