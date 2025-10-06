from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    app_name: str = "Shopify-Agent"
    host: str = "0.0.0.0"
    port: int = 8000
    debug: bool = True

    class Config:
        env_file = ".env"

settings = Settings()