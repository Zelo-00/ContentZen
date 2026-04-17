from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    telegram_bot_token: str
    claude_api_key: str
    encryption_key: str

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
