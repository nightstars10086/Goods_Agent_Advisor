from pathlib import Path
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8",
        extra="ignore", hide_input_in_errors=True,
    )
    deepseek_api_key: SecretStr = SecretStr("")
    deepseek_model: str = "deepseek-chat"
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_thinking: bool = False
    reply_max_tokens: int = Field(default=1400, ge=256, le=8192)
    model_timeout: float = Field(default=60, gt=0)
    model_max_retries: int = Field(default=1, ge=0, le=3)
    turn_timeout: float = Field(default=180, gt=0)
    data_dir: Path = BACKEND_DIR / "data"
    frontend_dist: Path = ROOT_DIR / "frontend" / "dist"
    commerce_enabled: bool = True
    commerce_extension: bool = True
    commerce_python: Path = ROOT_DIR / ".local-tools" / "validation-env" / "Scripts" / "python.exe"
    langsmith_tracing: bool = False
    langsmith_api_key: SecretStr = SecretStr("")
    langsmith_endpoint: str = "https://api.smith.langchain.com"
    langsmith_workspace_id: str | None = None
    langsmith_agent_id: str | None = None
    langsmith_agent_environment: str = "local"
    langsmith_project: str | None = None

    @model_validator(mode="after")
    def tracing_destination(self):
        if self.langsmith_agent_id and self.langsmith_project:
            raise ValueError("LANGSMITH_AGENT_ID 与 LANGSMITH_PROJECT 只能配置一个")
        return self

    @property
    def database_path(self) -> Path:
        directory = self.data_dir
        if not directory.is_absolute():
            directory = BACKEND_DIR / directory
        return directory / "checkpoints.sqlite"

    @property
    def business_database_path(self) -> Path:
        return self.database_path.with_name("business.sqlite")

    @property
    def model_ready(self) -> bool:
        return bool(self.deepseek_api_key.get_secret_value().strip())
