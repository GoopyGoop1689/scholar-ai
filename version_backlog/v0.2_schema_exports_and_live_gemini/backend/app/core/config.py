from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional

class Settings(BaseSettings):
    ENVIRONMENT: str = "development"
    PORT: int = 8000
    
    # AI Gateways (Free & Paid options)
    GEMINI_API_KEY: Optional[str] = None    # FREE via Google AI Studio (https://aistudio.google.com/apikey)
    GROQ_API_KEY: Optional[str] = None      # FREE via Groq Console (https://console.groq.com/keys)
    OPENAI_API_KEY: Optional[str] = None    # Paid OpenAI Platform Key
    PERPLEXITY_API_KEY: Optional[str] = None
    
    OPENAI_MODEL: str = "gpt-4o"
    GEMINI_MODEL: str = "gemini-3-flash-preview"
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    PERPLEXITY_MODEL: str = "sonar"
    
    USE_MOCK_AI: bool = True
    DATABASE_URL: str = "sqlite:///./scholar_ai.db"
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
