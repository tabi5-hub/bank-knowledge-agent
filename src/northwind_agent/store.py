"""The Qdrant client and the three local models, shared by ingestion and retrieval."""

from functools import lru_cache

from fastembed import SparseTextEmbedding, TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder
from qdrant_client import QdrantClient

from northwind_agent.config import Settings

COLLECTION = "northwind_docs"
DENSE = "dense"
SPARSE = "bm25"


def open_client(settings: Settings) -> QdrantClient:
    """Local mode: Qdrant runs inside this process. Only one process may open the folder."""
    return QdrantClient(path=str(settings.qdrant_path))


@lru_cache
def _load(cls, model_name: str, cache_dir: str):
    return cls(model_name=model_name, cache_dir=cache_dir)


def dense_model(settings: Settings) -> TextEmbedding:
    return _load(TextEmbedding, settings.dense_model, str(settings.fastembed_cache_path))


def sparse_model(settings: Settings) -> SparseTextEmbedding:
    return _load(SparseTextEmbedding, settings.sparse_model, str(settings.fastembed_cache_path))


def rerank_model(settings: Settings) -> TextCrossEncoder:
    return _load(TextCrossEncoder, settings.rerank_model, str(settings.fastembed_cache_path))
