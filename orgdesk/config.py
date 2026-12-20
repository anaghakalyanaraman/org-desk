"""Settings read from environment variables (and a local .env file).

Secrets never live in code. Locally they come from .env; on AWS they come from
SSM Parameter Store and get injected as environment variables.
"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://orgdesk:orgdesk@localhost:5432/orgdesk"

    llm_provider: str = "anthropic"  # anthropic | ollama | fake
    llm_model: str = "claude-opus-5-5"
    llm_effort: str = "low"
    llm_max_tokens: int = 2000
    anthropic_api_key: str | None = None  # the SDK also reads ANTHROPIC_API_KEY itself
    ollama_url: str = "http://localhost:11434"
    # Only used to report cost per answer in evals. 0 for a local model.
    llm_price_input_per_mtok: float = 0.0
    llm_price_output_per_mtok: float = 0.0

    embeddings_provider: str = "fastembed"  # fastembed | hash
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384

    top_k: int = 5
    min_score: float = 0.55

    slack_bot_token: str | None = None
    slack_app_token: str | None = None
    # Channel for questions the handbook can't answer, by name (people-ops) or ID. Empty: no escalation.
    escalation_channel: str | None = None

    api_key: str | None = None

    customer_config: str = "config/customer.yaml"
    handbook_pages: str = "config/handbook_pages.yaml"
    handbook_dir: str = "data/handbook"

    # Where the documents come from: "local" reads handbook_dir, "drive" reads drive_dir,
    # which `orgdesk sync-drive` fills from the Google Drive folders in the customer config.
    documents_source: str = "local"  # local | drive
    drive_dir: str = "data/drive"
    google_credentials_file: str = "secrets/drive-service-account.json"

    @property
    def documents_dir(self) -> str:
        return self.drive_dir if self.documents_source == "drive" else self.handbook_dir


@lru_cache
def get_settings() -> Settings:
    return Settings()
