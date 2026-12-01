from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional

class Settings(BaseSettings):
    ENVIRONMENT: str = "development"
    PORT: int = 8000
    
    OPENAI_API_KEY: Optional[str] = None
    PERPLEXITY_API_KEY: Optional[str] = None
    
    OPENAI_MODEL: str = "gpt-4o"
    PERPLEXITY_MODEL: str = "sonar"
    
    USE_MOCK_AI: bool = True
    DATABASE_URL: str = "sqlite:///./scholar_ai.db"
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
