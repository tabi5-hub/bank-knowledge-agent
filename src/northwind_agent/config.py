"""Settings loaded from environment variables and .env."""

from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]
DOCS_DIR = ROOT / "data" / "docs"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    llm_base_url: str = ""
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = ""
    # Scores answers in evals/. Not used by the app.
    judge_model: str = ""
    judge_fallback_model: str = "gemma-4-31b-it"

    langfuse_public_key: str = ""
    langfuse_secret_key: SecretStr = SecretStr("")
    langfuse_base_url: str = "https://cloud.langfuse.com"

    qdrant_path: Path = ROOT / "data" / "qdrant"
    fastembed_cache_path: Path = ROOT / ".cache" / "fastembed"

    dense_model: str = "BAAI/bge-small-en-v1.5"
    sparse_model: str = "Qdrant/bm25"
    rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"

    # Sizes are in tokens of the dense model. Embedder and reranker both stop reading at 512.
    chunk_tokens: int = 400
    chunk_overlap_tokens: int = 50
    candidates: int = 20
    top_k: int = 5

    @field_validator("qdrant_path", "fastembed_cache_path")
    @classmethod
    def _from_project_root(cls, path: Path) -> Path:
        # An absolute path is returned unchanged by the / operator.
        return ROOT / path
