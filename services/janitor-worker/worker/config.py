from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    blob_root: str = "/tmp/minis3/blobs"
    sweep_interval_seconds: int = 60
    grace_minutes: int = 30

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()

