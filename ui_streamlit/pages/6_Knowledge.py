import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from core.db import create_db, get_engine
from core.rag import (
    add_uploaded_document,
    delete_knowledge_document,
    ingest_knowledge_base,
    list_knowledge_documents,
)


st.set_page_config(page_title="Knowledge Base | GOVINDA", layout="wide")
st.title("Knowledge Base")
st.caption(
    "PDF, TXT, and Markdown documents are stored and searched locally. "
    "Vehicle specifications should be answered only from cited source documents."
)


@st.cache_resource
def get_database_engine():
    engine = get_engine()
    create_db(engine)
    return engine


engine = get_database_engine()
uploaded_file = st.file_uploader(
    "Upload a knowledge document",
    type=["pdf", "txt", "md"],
)
if uploaded_file is not None and st.button("Upload and Ingest", type="primary"):
    try:
        document = add_uploaded_document(
            uploaded_file.name,
            uploaded_file.getvalue(),
            engine=engine,
        )
    except (OSError, ValueError, SQLAlchemyError):
        st.error("Document could not be ingested. Check that it is a readable PDF, TXT, or MD file.")
    else:
        st.success(
            f"Ingested {document['filename']} ({document['chunk_count']:,} chunks)."
        )
        st.rerun()

if st.button("Ingest Documents in knowledge_base"):
    try:
        ingested = ingest_knowledge_base(engine=engine)
    except (OSError, ValueError, SQLAlchemyError):
        st.error("One or more knowledge documents could not be ingested.")
    else:
        st.success(f"Indexed {len(ingested):,} documents.")
        st.rerun()

documents = list_knowledge_documents(engine=engine)
if documents:
    st.subheader("Ingested documents")
    for document in documents:
        columns = st.columns([5, 1, 2])
        columns[0].write(document["filename"])
        columns[1].write(f"{document['chunk_count']:,} chunks")
        confirm_key = f"confirm_delete_document_{document['id']}"
        confirmed = columns[2].checkbox("Confirm delete", key=confirm_key)
        if columns[2].button(
            "Delete",
            key=f"delete_document_{document['id']}",
            disabled=not confirmed,
        ):
            try:
                delete_knowledge_document(document["id"], engine=engine)
            except (OSError, ValueError, SQLAlchemyError):
                st.error(f"{document['filename']} could not be deleted.")
            else:
                st.success(f"Deleted {document['filename']}.")
                st.rerun()
else:
    st.info("No knowledge documents have been ingested yet.")
