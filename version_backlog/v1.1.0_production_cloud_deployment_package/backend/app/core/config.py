from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional

class Settings(BaseSettings):
    ENVIRONMENT: str = "development"
    PORT: int = 8000
    
    # AI Gateways (Free & Paid options)
    GEMINI_API_KEY: Optional[str] = None      # FREE via Google AI Studio (https://aistudio.google.com/apikey)
    GROQ_API_KEY: Optional[str] = None        # FREE via Groq Console (https://console.groq.com/keys) -> runs openai/gpt-oss-120b!
    OPENROUTER_API_KEY: Optional[str] = None  # FREE :free models via OpenRouter (https://openrouter.ai/settings/keys)
    XAI_API_KEY: Optional[str] = None         # xAI Grok API Key (https://console.x.ai)
    OPENAI_API_KEY: Optional[str] = None      # OpenAI Platform Key (https://platform.openai.com)
    PERPLEXITY_API_KEY: Optional[str] = None

    @field_validator(
        "GEMINI_API_KEY",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
        "XAI_API_KEY",
        "OPENAI_API_KEY",
        "PERPLEXITY_API_KEY",
        mode="before"
    )
    @classmethod
    def strip_inline_comments(cls, v: Optional[str]) -> Optional[str]:
        if isinstance(v, str):
            cleaned = v.split("#")[0].strip()
            return cleaned if cleaned else None
        return v
    
    # Default Model Selections per Provider
    OPENAI_MODEL: str = "gpt-4o"
    GEMINI_MODEL: str = "gemini-3-flash-preview"
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    OPENROUTER_MODEL: str = "nvidia/nemotron-3-ultra-550b-a55b:free"
    XAI_MODEL: str = "grok-3-mini"
    PERPLEXITY_MODEL: str = "sonar"
    
    USE_MOCK_AI: bool = True
    DATABASE_URL: str = "sqlite:///./scholar_ai.db"

    # Security & Auth Hardening (Proposal Page 17)
    JWT_SECRET_KEY: Optional[str] = None
    VAULT_MASTER_KEY: Optional[str] = None
    JWT_EXPIRE_MINUTES: int = 1440
    CORS_ORIGINS: str = "*"

    @property
    def cors_origins_list(self) -> list[str]:
        raw = (self.CORS_ORIGINS or "*").strip()
        if raw == "*":
            return ["*"]
        return [o.strip() for o in raw.split(",") if o.strip()]
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
