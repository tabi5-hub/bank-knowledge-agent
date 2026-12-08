"""Role-filtered hybrid search, fused with RRF, then reranked."""

from dataclasses import dataclass, replace

from qdrant_client import QdrantClient, models

from northwind_agent.access import allowed_levels
from northwind_agent.config import Settings
from northwind_agent.store import (
    COLLECTION,
    DENSE,
    SPARSE,
    dense_model,
    rerank_model,
    sparse_model,
)


class IndexMissingError(RuntimeError):
    pass


@dataclass(frozen=True)
class Hit:
    title: str
    source: str
    access_level: str
    text: str
    score: float
    # Title of the replacing document, or None if this document is current.
    superseded_by: str | None = None
    # "file.md#n", the id written to traces.
    chunk_id: str = ""


def _check_filter(hits: list[Hit], allowed: list[str], include_superseded: bool) -> None:
    # Second guard behind the query filter. Fail loudly instead of leaking.
    if any(hit.access_level not in allowed for hit in hits):
        raise RuntimeError("Access filter failed: search returned a disallowed chunk")
    if not include_superseded and any(hit.superseded_by for hit in hits):
        raise RuntimeError("Superseded filter failed: search returned a superseded chunk")


def search_candidates(
    question: str,
    role: str,
    client: QdrantClient,
    settings: Settings,
    include_superseded: bool = False,
) -> list[Hit]:
    """Hybrid search over only the chunks that `role` may read.

    Superseded documents are left out unless `include_superseded` is set, for audits. The option
    never widens what the role may read.
    """
    allowed = allowed_levels(role)
    if not client.collection_exists(COLLECTION):
        raise IndexMissingError("No index found. Run: uv run python -m northwind_agent.ingest")

    conditions: list[models.Condition] = [
        models.FieldCondition(key="access_level", match=models.MatchAny(any=allowed))
    ]
    if not include_superseded:
        conditions.append(
            models.IsEmptyCondition(is_empty=models.PayloadField(key="superseded_by"))
        )
    only_allowed = models.Filter(must=conditions)
    dense = next(iter(dense_model(settings).query_embed(question)))
    sparse = next(iter(sparse_model(settings).query_embed(question)))

    # The filter sits inside both branches, so it applies before ranking and fusion.
    response = client.query_points(
        COLLECTION,
        prefetch=[
            models.Prefetch(
                query=dense.tolist(),
                using=DENSE,
                filter=only_allowed,
                limit=settings.candidates,
            ),
            models.Prefetch(
                query=models.SparseVector(
                    indices=sparse.indices.tolist(), values=sparse.values.tolist()
                ),
                using=SPARSE,
                filter=only_allowed,
                limit=settings.candidates,
            ),
        ],
        query=models.FusionQuery(fusion=models.Fusion.RRF),
        limit=settings.candidates,
    )
    hits = [
        Hit(
            title=point.payload["title"],
            source=point.payload["source"],
            access_level=point.payload["access_level"],
            text=point.payload["text"],
            score=point.score,
            superseded_by=point.payload["superseded_by"],
            chunk_id=f"{point.payload['source']}#{point.payload['chunk_index']}",
        )
        for point in response.points
    ]
    _check_filter(hits, allowed, include_superseded)
    return hits


def rerank(question: str, candidates: list[Hit], settings: Settings) -> list[Hit]:
    """The best `top_k` candidates, scored by the cross-encoder."""
    if not candidates:
        return []
    scores = rerank_model(settings).rerank(question, [hit.text for hit in candidates])
    ranked = sorted(zip(scores, candidates, strict=True), key=lambda pair: pair[0], reverse=True)
    return [replace(hit, score=float(score)) for score, hit in ranked[: settings.top_k]]


def retrieve(
    question: str,
    role: str,
    client: QdrantClient,
    settings: Settings,
    include_superseded: bool = False,
) -> list[Hit]:
    """Search, then rerank."""
    candidates = search_candidates(question, role, client, settings, include_superseded)
    return rerank(question, candidates, settings)
