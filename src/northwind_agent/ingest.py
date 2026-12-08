"""Load documents, split them into chunks, embed them and store them in Qdrant."""

import re
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import frontmatter
from fastembed.common.utils import remove_non_alphanumeric
from langchain_text_splitters import Language, RecursiveCharacterTextSplitter
from qdrant_client import QdrantClient, models
from tokenizers import Tokenizer

from northwind_agent.access import LEVELS
from northwind_agent.config import DOCS_DIR, Settings
from northwind_agent.store import COLLECTION, DENSE, SPARSE, dense_model, open_client, sparse_model


@dataclass(frozen=True)
class Document:
    source: str
    title: str
    department: str
    access_level: str
    body: str
    superseded_by: str | None = None


@dataclass(frozen=True)
class Chunk:
    title: str
    department: str
    access_level: str
    source: str
    chunk_index: int
    text: str
    superseded_by: str | None = None


def load_documents(docs_dir: Path = DOCS_DIR) -> list[Document]:
    """Read every markdown file. One bad file stops the run before anything is stored."""
    documents = []
    for path in sorted(docs_dir.glob("*.md")):
        post = frontmatter.load(path)
        missing = [k for k in ("title", "department", "access_level") if not post.get(k)]
        if missing:
            raise ValueError(f"{path.name}: missing front matter: {', '.join(missing)}")
        if post["access_level"] not in LEVELS:
            raise ValueError(f"{path.name}: invalid access_level {post['access_level']!r}")
        documents.append(
            Document(
                source=path.name,
                title=post["title"],
                department=post["department"],
                access_level=post["access_level"],
                body=post.content,
                superseded_by=post.get("superseded_by"),
            )
        )
    if not documents:
        raise ValueError(f"No markdown documents found in {docs_dir}")
    titles = {d.title for d in documents}
    for document in documents:
        if document.superseded_by and document.superseded_by not in titles:
            raise ValueError(
                f"{document.source}: superseded_by names unknown {document.superseded_by!r}"
            )
    return documents


def token_counter(settings: Settings) -> Callable[[str], int]:
    # Copy the tokenizer so that turning truncation off does not affect embedding.
    tokenizer = Tokenizer.from_str(dense_model(settings).model.tokenizer.to_str())
    tokenizer.no_truncation()
    tokenizer.no_padding()
    return lambda text: len(tokenizer.encode(text, add_special_tokens=False).ids)


def split_document(
    document: Document, settings: Settings, count: Callable[[str], int]
) -> list[Chunk]:
    """Split at headings where possible. Each chunk starts with its title and section."""
    body = re.sub(r"\A# .*\n+", "", document.body)
    # Leave room for the title and section line added below.
    prefix_budget = count(document.title) + 20
    splitter = RecursiveCharacterTextSplitter(
        separators=RecursiveCharacterTextSplitter.get_separators_for_language(Language.MARKDOWN),
        is_separator_regex=True,
        chunk_size=settings.chunk_tokens - prefix_budget,
        chunk_overlap=settings.chunk_overlap_tokens,
        length_function=count,
        add_start_index=True,
    )
    chunks = []
    for index, piece in enumerate(splitter.create_documents([body])):
        text = piece.page_content
        header = document.title
        # A chunk that starts mid-section would lose its heading, so add it back.
        if not text.startswith("## "):
            earlier = re.findall(r"^## (.+)$", body[: piece.metadata["start_index"]], re.MULTILINE)
            if earlier:
                header += f" > {earlier[-1]}"
        chunks.append(
            Chunk(
                title=document.title,
                department=document.department,
                access_level=document.access_level,
                source=document.source,
                chunk_index=index,
                text=f"{header}\n\n{text}",
                superseded_by=document.superseded_by,
            )
        )
    return chunks


def ingest(client: QdrantClient, settings: Settings, docs_dir: Path = DOCS_DIR) -> dict[str, int]:
    """Rebuild the collection from scratch and return the number of chunks per source file."""
    documents = load_documents(docs_dir)
    count = token_counter(settings)
    chunks = [chunk for doc in documents for chunk in split_document(doc, settings, count)]
    texts = [chunk.text for chunk in chunks]

    dense_vectors = list(dense_model(settings).embed(texts))

    # BM25 penalises long texts relative to the average length, so measure the real average.
    bm25 = sparse_model(settings)
    words = [bm25.model.tokenizer.tokenize(remove_non_alphanumeric(t)) for t in texts]
    bm25.model.avg_len = sum(len(bm25.model._stem(w)) for w in words) / len(texts)
    sparse_vectors = list(bm25.embed(texts))

    if client.collection_exists(COLLECTION):
        client.delete_collection(COLLECTION)
    client.create_collection(
        COLLECTION,
        vectors_config={
            DENSE: models.VectorParams(size=len(dense_vectors[0]), distance=models.Distance.COSINE)
        },
        # IDF makes rare words count for more than common ones.
        sparse_vectors_config={SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)},
    )
    client.upsert(
        COLLECTION,
        points=[
            models.PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{chunk.source}#{chunk.chunk_index}")),
                vector={
                    DENSE: dense.tolist(),
                    SPARSE: models.SparseVector(
                        indices=sparse.indices.tolist(), values=sparse.values.tolist()
                    ),
                },
                payload=asdict(chunk),
            )
            for chunk, dense, sparse in zip(chunks, dense_vectors, sparse_vectors, strict=True)
        ],
    )
    return dict(Counter(chunk.source for chunk in chunks))


def main() -> None:
    settings = Settings()
    client = open_client(settings)
    try:
        per_document = ingest(client, settings)
    finally:
        client.close()
    for source, count in sorted(per_document.items()):
        print(f"{count:3}  {source}")
    total = sum(per_document.values())
    print(f"Stored {total} chunks from {len(per_document)} documents in {settings.qdrant_path}")


if __name__ == "__main__":
    main()
