import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from core.db import create_db, get_engine
from core.memory import delete_memory, list_memories, save_memory, update_memory


st.set_page_config(page_title="Memory Management | GOVINDA", layout="wide")
st.title("Memory Management")
st.caption("Memories are saved only after you explicitly approve them.")


@st.cache_resource
def get_database_engine():
    engine = get_engine()
    create_db(engine)
    return engine


engine = get_database_engine()

with st.expander("Add a memory", expanded=False):
    with st.form("new_memory_form"):
        new_content = st.text_area("Memory content")
        new_category = st.text_input("Category", value="personal")
        new_approved = st.checkbox("I approve saving this memory")
        new_submitted = st.form_submit_button("Save Memory")
    if new_submitted:
        if not new_approved:
            st.error("Approve the memory before saving it.")
        else:
            try:
                save_memory(new_content, new_category, engine=engine)
            except (ValueError, SQLAlchemyError, OSError):
                st.error("Memory could not be saved. Check the content and local database.")
            else:
                st.success("Memory saved.")
                st.rerun()

memories = list_memories(engine=engine)
if not memories:
    st.info("No approved memories have been saved.")
else:
    selected_id = st.selectbox(
        "Saved memories",
        options=[memory["id"] for memory in memories],
        format_func=lambda memory_id: next(
            f"{item['category']}: {item['content'][:80]}"
            for item in memories
            if item["id"] == memory_id
        ),
    )
    selected = next(memory for memory in memories if memory["id"] == selected_id)
    st.caption(
        f"Source: {selected['source']} | Created: {selected['created_at'] or 'Unknown'}"
    )
    with st.form("edit_memory_form"):
        edited_content = st.text_area("Content", value=selected["content"])
        edited_category = st.text_input("Category", value=selected["category"])
        edit_submitted = st.form_submit_button("Save Changes")
    if edit_submitted:
        try:
            update_memory(
                selected_id,
                edited_content,
                edited_category,
                engine=engine,
            )
        except (ValueError, SQLAlchemyError, OSError):
            st.error("Memory could not be updated. Check the content and local database.")
        else:
            st.success("Memory updated.")
            st.rerun()

    confirm_delete = st.checkbox("I confirm deleting this memory")
    if st.button("Delete Memory", disabled=not confirm_delete):
        try:
            delete_memory(selected_id, engine=engine)
        except (SQLAlchemyError, OSError):
            st.error("Memory could not be deleted. Check the local database.")
        else:
            st.success("Memory deleted.")
            st.rerun()
