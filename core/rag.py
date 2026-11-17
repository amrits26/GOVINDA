"""Local document ingestion and retrieval with a lightweight SQLite vector store."""

import hashlib
import math
import os
import re
from pathlib import Path
from typing import Optional

import pdfplumber
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from core.db import KnowledgeChunk, KnowledgeDocument, create_db, get_engine


SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md"}
EMBEDDING_DIMENSIONS = 512
DEFAULT_CHUNK_SIZE = 500
DEFAULT_CHUNK_OVERLAP = 50


def get_knowledge_directory() -> Path:
    return Path(__file__).resolve().parents[1] / "knowledge_base"


def chunk_text(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list:
    """Split normalized text on word boundaries with a bounded character overlap."""
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("chunk_size must be positive and overlap smaller than chunk_size.")
    normalized = re.sub(r"\s+", " ", text).strip()
    if not normalized:
        return []

    chunks = []
    start = 0
    while start < len(normalized):
        end = min(start + chunk_size, len(normalized))
        if end < len(normalized):
            boundary = normalized.rfind(" ", start + chunk_size // 2, end)
            if boundary > start:
                end = boundary
        chunk = normalized[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(normalized):
            break
        start = max(start + 1, end - overlap)
        while start < len(normalized) and normalized[start] == " ":
            start += 1
    return chunks


def embed_text(text: str) -> list:
    """Create a normalized, deterministic local feature-hash embedding."""
    tokens = re.findall(r"\w+", text.casefold())
    vector = [0.0] * EMBEDDING_DIMENSIONS
    features = [(token, 1.0) for token in tokens]
    features.extend(
        (f"{first} {second}", 0.6)
        for first, second in zip(tokens, tokens[1:])
    )
    for feature, weight in features:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        value = int.from_bytes(digest, "big")
        index = value % EMBEDDING_DIMENSIONS
        vector[index] += weight if value & (1 << 63) else -weight
    magnitude = math.sqrt(sum(value * value for value in vector))
    if magnitude:
        vector = [value / magnitude for value in vector]
    return vector


def _read_document(path: Path) -> str:
    suffix = path.suffix.casefold()
    if suffix in {".txt", ".md"}:
        return path.read_text(encoding="utf-8")
    if suffix == ".pdf":
        with pdfplumber.open(str(path)) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)
    raise ValueError(f"Unsupported knowledge document type: {path.suffix or '(none)'}")


def _ensure_under_directory(path: Path, directory: Path) -> Path:
    resolved_path = path.resolve()
    resolved_directory = directory.resolve()
    try:
        common_path = Path(os.path.commonpath([resolved_path, resolved_directory]))
    except ValueError as error:
        raise ValueError("Knowledge document must be inside the knowledge base folder.") from error
    if common_path != resolved_directory:
        raise ValueError("Knowledge document must be inside the knowledge base folder.")
    return resolved_path


def ingest_document(
    file_path: str,
    *,
    engine: Optional[Engine] = None,
    knowledge_dir: Optional[Path] = None,
) -> dict:
    """Read, chunk, embed, and persist a document under the local knowledge folder."""
    directory = Path(knowledge_dir) if knowledge_dir is not None else get_knowledge_directory()
    path = _ensure_under_directory(Path(file_path), directory)
    if path.suffix.casefold() not in SUPPORTED_EXTENSIONS:
        raise ValueError("Only PDF, TXT, and MD documents can be ingested.")
    if not path.is_file():
        raise FileNotFoundError(f"Knowledge document not found: {path.name}")
    text = _read_document(path)
    chunks = chunk_text(text)
    if not chunks:
        raise ValueError(f"No text could be extracted from {path.name}.")

    content_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session, session.begin():
        document = (
            session.query(KnowledgeDocument)
            .filter(KnowledgeDocument.file_path == str(path))
            .one_or_none()
        )
        if document is not None and document.content_hash == content_hash:
            return knowledge_document_to_dict(document)
        if document is None:
            document = KnowledgeDocument(
                filename=path.name,
                file_path=str(path),
                content_hash=content_hash,
                chunk_count=0,
            )
            session.add(document)
            session.flush()
        else:
            session.query(KnowledgeChunk).filter(
                KnowledgeChunk.document_id == document.id
            ).delete()
            document.filename = path.name
            document.content_hash = content_hash
        document.chunk_count = len(chunks)
        session.flush()
        session.add_all(
            [
                KnowledgeChunk(
                    document_id=document.id,
                    chunk_index=index,
                    content=chunk,
                    embedding=embed_text(chunk),
                )
                for index, chunk in enumerate(chunks)
            ]
        )
        session.flush()
        return knowledge_document_to_dict(document)


def ingest_knowledge_base(
    *,
    engine: Optional[Engine] = None,
    knowledge_dir: Optional[Path] = None,
) -> list:
    directory = Path(knowledge_dir) if knowledge_dir is not None else get_knowledge_directory()
    directory.mkdir(parents=True, exist_ok=True)
    ingested = []
    for path in sorted(directory.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        if path.suffix.casefold() in SUPPORTED_EXTENSIONS:
            ingested.append(
                ingest_document(str(path), engine=engine, knowledge_dir=directory)
            )
    return ingested


def add_uploaded_document(
    filename: str,
    content: bytes,
    *,
    engine: Optional[Engine] = None,
    knowledge_dir: Optional[Path] = None,
) -> dict:
    directory = Path(knowledge_dir) if knowledge_dir is not None else get_knowledge_directory()
    if not isinstance(filename, str):
        raise ValueError("A document filename is required.")
    safe_name = os.path.basename(filename.replace("\\", "/")).strip()
    if not safe_name or Path(safe_name).suffix.casefold() not in SUPPORTED_EXTENSIONS:
        raise ValueError("Only PDF, TXT, and MD documents can be uploaded.")
    if not isinstance(content, bytes) or not content:
        raise ValueError("The uploaded document is empty.")
    upload_directory = directory / "uploads"
    upload_directory.mkdir(parents=True, exist_ok=True)
    path = upload_directory / safe_name
    if path.exists() and hashlib.sha256(path.read_bytes()).digest() != hashlib.sha256(content).digest():
        stem = path.stem
        suffix = path.suffix
        path = directory / f"{stem}_{hashlib.sha256(content).hexdigest()[:8]}{suffix}"
    if not path.exists():
        path.write_bytes(content)
    return ingest_document(str(path), engine=engine, knowledge_dir=directory)


def knowledge_document_to_dict(document: KnowledgeDocument) -> dict:
    return {
        "id": document.id,
        "filename": document.filename,
        "file_path": document.file_path,
        "content_hash": document.content_hash,
        "chunk_count": document.chunk_count,
        "created_at": document.created_at.isoformat() if document.created_at else None,
    }


def list_knowledge_documents(*, engine: Optional[Engine] = None) -> list:
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session:
        documents = (
            session.query(KnowledgeDocument)
            .order_by(KnowledgeDocument.filename.asc())
            .all()
        )
        return [knowledge_document_to_dict(document) for document in documents]


def delete_knowledge_document(
    document_id: int,
    *,
    engine: Optional[Engine] = None,
    knowledge_dir: Optional[Path] = None,
) -> None:
    directory = Path(knowledge_dir) if knowledge_dir is not None else get_knowledge_directory()
    engine = engine or get_engine()
    create_db(engine)
    with Session(engine) as session, session.begin():
        document = session.get(KnowledgeDocument, document_id)
        if document is None:
            raise ValueError("Knowledge document was not found.")
        path = _ensure_under_directory(Path(document.file_path), directory)
        session.query(KnowledgeChunk).filter(
            KnowledgeChunk.document_id == document.id
        ).delete()
        session.delete(document)
    if path.exists():
        path.unlink()


def search_knowledge(
    query: str,
    limit: int = 5,
    *,
    engine: Optional[Engine] = None,
    knowledge_dir: Optional[Path] = None,
) -> list:
    """Search local embeddings and return matching snippets with source citations."""
    if not isinstance(query, str) or not query.strip():
        return []
    limit = max(1, min(int(limit), 20))
    engine = engine or get_engine()
    ingest_knowledge_base(engine=engine, knowledge_dir=knowledge_dir)
    query_embedding = embed_text(query)
    with Session(engine) as session:
        rows = (
            session.query(KnowledgeChunk, KnowledgeDocument.filename)
            .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
            .all()
        )
    matches = []
    for chunk, filename in rows:
        score = sum(
            query_value * chunk_value
            for query_value, chunk_value in zip(query_embedding, chunk.embedding)
        )
        if score > 0:
            matches.append(
                {
                    "source": filename,
                    "content": chunk.content,
                    "score": round(score, 6),
                    "citation": f"[{filename}]",
                }
            )
    return sorted(matches, key=lambda item: item["score"], reverse=True)[:limit]
