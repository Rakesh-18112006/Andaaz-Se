"""Application configuration for Andaaz Se."""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Andaaz Se API"
    pipeline_mode: str = "auto"  # auto | aws | local
    aws_region: str = "ap-south-1"
    s3_bucket: str = ""
    bedrock_model_id: str = "apac.amazon.nova-pro-v1:0"
    transcribe_languages: list[str] = ["te-IN", "hi-IN", "en-IN"]

    videos_dir: Path = ROOT_DIR / "test_videos"
    artifacts_dir: Path = BACKEND_DIR / "artifacts"
    recipes_dir: Path = BACKEND_DIR / "artifacts" / "recipes"

    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]


settings = Settings()
settings.videos_dir.mkdir(parents=True, exist_ok=True)
settings.artifacts_dir.mkdir(parents=True, exist_ok=True)
settings.recipes_dir.mkdir(parents=True, exist_ok=True)
