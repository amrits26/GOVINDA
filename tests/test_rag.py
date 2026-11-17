from unittest.mock import MagicMock

from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session

from core.db import KnowledgeChunk, KnowledgeDocument, create_db
from core.rag import (
    chunk_text,
    delete_knowledge_document,
    embed_text,
    ingest_document,
    list_knowledge_documents,
    search_knowledge,
)


def test_chunk_text_obeys_size_and_overlap():
    text = " ".join(f"word{index}" for index in range(120))

    chunks = chunk_text(text, chunk_size=100, overlap=20)

    assert len(chunks) > 1
    assert all(len(chunk) <= 100 for chunk in chunks)
    assert any(
        set(chunks[index].split()) & set(chunks[index + 1].split())
        for index in range(len(chunks) - 1)
    )


def test_document_is_embedded_retrieved_with_citation_and_deleted(tmp_path):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "rag.db")))
    create_db(engine)
    knowledge_dir = tmp_path / "knowledge_base"
    knowledge_dir.mkdir()
    document_path = knowledge_dir / "silverado.md"
    document_path.write_text(
        "Silverado 1500 towing capacity varies by configuration. "
        "Consult the official trailering guide for the exact rating.",
        encoding="utf-8",
    )

    embedded = embed_text("Silverado 1500 towing capacity")
    assert len(embedded) > 0
    assert abs(sum(value * value for value in embedded) - 1.0) < 1e-6

    document = ingest_document(
        str(document_path),
        engine=engine,
        knowledge_dir=knowledge_dir,
    )
    with Session(engine) as session:
        assert session.query(KnowledgeChunk).filter_by(document_id=document["id"]).count() == 1
        assert session.query(KnowledgeDocument).count() == 1

    results = search_knowledge(
        "Silverado 1500 towing capacity",
        engine=engine,
        knowledge_dir=knowledge_dir,
    )
    assert results
    assert results[0]["source"] == "silverado.md"
    assert results[0]["citation"] == "[silverado.md]"
    assert "towing capacity" in results[0]["content"]

    delete_knowledge_document(
        document["id"],
        engine=engine,
        knowledge_dir=knowledge_dir,
    )
    assert list_knowledge_documents(engine=engine) == []
    assert not document_path.exists()
    with Session(engine) as session:
        assert session.query(KnowledgeChunk).count() == 0
    engine.dispose()


def test_pdf_document_text_is_extracted_and_indexed(tmp_path, monkeypatch):
    engine = create_engine(URL.create("sqlite", database=str(tmp_path / "pdf-rag.db")))
    create_db(engine)
    knowledge_dir = tmp_path / "knowledge_base"
    knowledge_dir.mkdir()
    pdf_path = knowledge_dir / "trailering.pdf"
    pdf_path.write_bytes(b"mock pdf bytes")
    page = MagicMock()
    page.extract_text.return_value = "Silverado towing capacity depends on configuration."
    pdf = MagicMock()
    pdf.__enter__.return_value.pages = [page]
    monkeypatch.setattr("core.rag.pdfplumber.open", lambda _: pdf)

    document = ingest_document(
        str(pdf_path),
        engine=engine,
        knowledge_dir=knowledge_dir,
    )
    results = search_knowledge(
        "Silverado towing capacity",
        engine=engine,
        knowledge_dir=knowledge_dir,
    )

    assert document["filename"] == "trailering.pdf"
    assert results[0]["source"] == "trailering.pdf"
    assert "towing capacity" in results[0]["content"]
    engine.dispose()
