from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql://minis3:minis3@localhost:5433/minis3"
    blob_root: str = "/tmp/minis3/blobs"
    max_chunk_bytes: int = 16 * 1024 * 1024
    default_upload_ttl_hours: int = 24

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
