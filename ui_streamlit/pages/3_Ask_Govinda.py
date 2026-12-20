import hashlib
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, Iterable, List

import streamlit as st
from sqlalchemy.orm import Session

from core.assistant import (
    AssistantRequestError,
    run_govinda_agent,
    summarize_tool_result,
)
from core.coaching import save_coaching_insight as persist_coaching_insight
from core.db import Conversation, create_db, get_engine
from core.memory import save_memory
from core.tools import TOOL_FUNCTIONS
from core.voice import synthesize_speech, transcribe_audio


st.set_page_config(page_title="Ask GOVINDA", layout="wide")
st.title("Ask GOVINDA")
st.caption(
    "Imperial Chevrolet Assistant. Keep customer SSNs, full names, addresses, account numbers, "
    "credit applications, passwords, and API keys out of chat."
)
st.caption(
    "Ask about loan or lease estimates, trade equity, vehicle-cost break-even, VIN decoding, "
    "recalls, or locally imported inventory."
)


@st.cache_resource
def get_database_engine():
    engine = get_engine()
    create_db(engine)
    return engine


@st.cache_resource
def get_voice_executor() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(max_workers=1, thread_name_prefix="govinda-voice")


@st.fragment(run_every=1)
def render_voice_output() -> None:
    future = st.session_state.get("voice_output_future")
    if future is not None:
        if not future.done():
            if st.session_state.get("voice_output_audio") is None:
                st.caption("Preparing voice response...")
        else:
            try:
                st.session_state["voice_output_audio"] = future.result()
            except Exception as error:
                st.session_state.pop("voice_output_audio", None)
                st.warning(f"Voice output could not be generated: {error}")
            finally:
                st.session_state.pop("voice_output_future", None)
    audio = st.session_state.get("voice_output_audio")
    if audio is not None:
        st.audio(audio, format="audio/wav", autoplay=True)
        if st.button("Clear voice output", key="clear_voice_output"):
            st.session_state.pop("voice_output_audio", None)
            st.rerun()


def queue_voice_output(text: str) -> None:
    if st.session_state.get("voice_output_enabled", False):
        st.session_state.pop("voice_output_audio", None)
        st.session_state["voice_output_future"] = get_voice_executor().submit(
            synthesize_speech,
            text,
        )


def load_conversation(conversation_id: str) -> tuple[int, List[Dict[str, str]]]:
    with Session(get_database_engine()) as session:
        conversation = session.get(Conversation, int(conversation_id))
        if conversation is None:
            return 0, []
        stored_messages = conversation.messages
        if not isinstance(stored_messages, list):
            return conversation.id, []
        messages = [
            {
                "role": item["role"],
                "content": item["content"],
                "tools_used": item.get("tools_used", []),
            }
            for item in stored_messages
            if isinstance(item, dict)
            and item.get("role") in {"user", "assistant"}
            and isinstance(item.get("content"), str)
        ]
        return conversation.id, messages


def save_conversation(
    conversation_id: int,
    messages: List[Dict[str, str]],
) -> int:
    title = next(
        (message["content"].strip()[:100] for message in messages if message["role"] == "user"),
        "GOVINDA conversation",
    )
    with Session(get_database_engine()) as session:
        with session.begin():
            conversation = (
                session.get(Conversation, conversation_id) if conversation_id else None
            )
            if conversation is None:
                conversation = Conversation(title=title, messages=messages)
                session.add(conversation)
                session.flush()
                conversation_id = conversation.id
            else:
                conversation.title = title
                conversation.messages = messages
    return conversation_id


def delete_conversation(conversation_id: int) -> None:
    with Session(get_database_engine()) as session:
        with session.begin():
            conversation = session.get(Conversation, conversation_id)
            if conversation is not None:
                session.delete(conversation)


def text_chunks(stream: Iterable[Any]) -> Iterable[str]:
    for chunk in stream:
        if not chunk.choices:
            continue
        content = chunk.choices[0].delta.content
        if content:
            yield content


if "chat_messages" not in st.session_state:
    query_conversation_id = st.query_params.get("conversation_id")
    st.session_state["conversation_id"] = 0
    st.session_state["chat_messages"] = []
    if query_conversation_id:
        try:
            loaded_id, loaded_messages = load_conversation(query_conversation_id)
        except (TypeError, ValueError):
            loaded_id, loaded_messages = 0, []
        st.session_state["conversation_id"] = loaded_id
        st.session_state["chat_messages"] = loaded_messages

with st.sidebar:
    st.subheader("Conversation")
    st.session_state["voice_output_enabled"] = st.checkbox(
        "🔊 Enable Voice Output",
        value=st.session_state.get("voice_output_enabled", False),
        key="voice_output_toggle",
    )
    if not st.session_state["voice_output_enabled"]:
        st.session_state.pop("voice_output_future", None)
        st.session_state.pop("voice_output_audio", None)
    if st.button("Log Deal via Form", use_container_width=True):
        st.switch_page("pages/1_Deal_Entry.py")
    if st.button("Clear Chat", use_container_width=True):
        current_id = st.session_state.get("conversation_id", 0)
        if current_id:
            delete_conversation(current_id)
        st.session_state["conversation_id"] = 0
        st.session_state["chat_messages"] = []
        st.session_state["pending_actions"] = []
        st.query_params.clear()
        st.rerun()
    st.caption("Conversation history is stored locally in GOVINDA's SQLite database.")
    st.caption("Voice recordings are sent to Google for transcription. Avoid speaking customer PII.")

for message in st.session_state["chat_messages"]:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message["role"] == "assistant" and message.get("tools_used"):
            with st.expander("🛠️ Tool Used: " + ", ".join(message["tools_used"])):
                st.write("GOVINDA used the listed tool to calculate or retrieve information.")

audio_recording = st.audio_input("Record a message")
st.caption("Record a voice message to transcribe it with Google Speech Recognition.")
prompt = None
if st.session_state.get("pending_coaching_prompt"):
    with st.form("coaching_request"):
        coaching_request = st.text_area(
            "Coaching request",
            value=st.session_state["pending_coaching_prompt"],
            key="coaching_request_text",
        )
        send_coaching_request = st.form_submit_button("Send coaching request")
    if send_coaching_request:
        prompt = coaching_request.strip()
        st.session_state.pop("pending_coaching_prompt", None)

typed_prompt = st.chat_input("Ask GOVINDA", key="chat_prompt")
if prompt is None:
    prompt = typed_prompt
if audio_recording is not None:
    audio_bytes = audio_recording.getvalue()
    audio_digest = hashlib.sha256(audio_bytes).hexdigest()
    if audio_digest != st.session_state.get("last_voice_recording_digest"):
        st.session_state["last_voice_recording_digest"] = audio_digest
        try:
            with st.spinner("Transcribing your voice message..."):
                prompt = transcribe_audio(audio_bytes)
        except (OSError, RuntimeError, ValueError) as error:
            st.error(str(error))
            prompt = None
        else:
            st.info(f"Voice transcript: {prompt}")

if prompt:
    previous_history = [
        {"role": message["role"], "content": message["content"]}
        for message in st.session_state["chat_messages"]
        if message["role"] in {"user", "assistant"}
    ]
    with st.spinner("GOVINDA is thinking and checking local data..."):
        agent_result = run_govinda_agent(prompt, previous_history)
    user_message = {"role": "user", "content": prompt}
    assistant_message = {
        "role": "assistant",
        "content": agent_result["response"],
        "tools_used": agent_result["tools_used"],
    }
    history = [*st.session_state["chat_messages"], user_message, assistant_message]
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        for tool_error in agent_result.get("tool_errors", []):
            st.error(tool_error)
        if agent_result.get("error"):
            st.error(agent_result["error"])
        else:
            st.markdown(agent_result["response"])
        if agent_result["tools_used"]:
            with st.expander("🛠️ Tool Used: " + ", ".join(agent_result["tools_used"])):
                st.write("GOVINDA used the listed tool to calculate or retrieve information.")
    queue_voice_output(agent_result["response"])

    st.session_state["chat_messages"] = history
    st.session_state["pending_actions"] = agent_result["pending_actions"]
    try:
        conversation_id = save_conversation(
            st.session_state.get("conversation_id", 0), history
        )
    except Exception:
        st.warning("This response is in the current session but could not be saved locally.")
    else:
        st.session_state["conversation_id"] = conversation_id
        st.query_params["conversation_id"] = str(conversation_id)

if st.session_state.get("voice_output_enabled") and (
    st.session_state.get("voice_output_future")
    or st.session_state.get("voice_output_audio") is not None
):
    render_voice_output()

if st.session_state.get("pending_actions"):
    for action_index, action in enumerate(st.session_state["pending_actions"]):
        if action["tool_name"] == "remember_fact":
            draft = action["draft"]
            with st.expander("Review Memory Proposal", expanded=True):
                st.write(draft["content"])
                st.caption(f"Category: {draft['category']} | Source: {draft['source']}")
                approved = st.checkbox(
                    "I approve saving this memory",
                    key=f"approve_memory_{action_index}",
                )
                if st.button(
                    "Save Memory",
                    key=f"save_memory_{action_index}",
                    disabled=not approved,
                ):
                    try:
                        saved = save_memory(**action["arguments"])
                    except (OSError, ValueError):
                        st.error("Memory could not be saved. Check the content and local database.")
                    else:
                        st.session_state["pending_actions"] = [
                            pending
                            for pending in st.session_state["pending_actions"]
                            if pending is not action
                        ]
                        message = f"Saved memory: {saved['content']}"
                        st.session_state["chat_messages"].append(
                            {
                                "role": "assistant",
                                "content": message,
                                "tools_used": ["remember_fact"],
                            }
                        )
                        queue_voice_output(message)
                        try:
                            st.session_state["conversation_id"] = save_conversation(
                                st.session_state.get("conversation_id", 0),
                                st.session_state["chat_messages"],
                            )
                            st.query_params["conversation_id"] = str(
                                st.session_state["conversation_id"]
                            )
                        except Exception:
                            st.warning(
                                "The memory was saved, but this chat update could not be persisted."
                            )
                        st.rerun()
                if st.button("Discard Proposal", key=f"discard_memory_{action_index}"):
                    st.session_state["pending_actions"] = [
                        pending
                        for pending in st.session_state["pending_actions"]
                        if pending is not action
                    ]
                    st.rerun()
            continue
        if action["tool_name"] == "save_coaching_insight":
            draft = action["draft"]
            with st.expander("Review Coaching Insight", expanded=True):
                st.write(draft["content"])
                st.caption(f"Category: {draft['category']}")
                approved = st.checkbox(
                    "I approve saving this coaching insight",
                    key=f"approve_coaching_insight_{action_index}",
                )
                if st.button(
                    "Save Coaching Insight",
                    key=f"save_coaching_insight_{action_index}",
                    disabled=not approved,
                ):
                    saved = persist_coaching_insight(
                        **action["arguments"],
                        source="user_saved",
                    )
                    st.session_state["pending_actions"] = [
                        pending
                        for pending in st.session_state["pending_actions"]
                        if pending is not action
                    ]
                    message = (
                        f"Saved coaching insight ({saved['category']}): "
                        f"{saved['content']}"
                    )
                    st.session_state["chat_messages"].append(
                        {
                            "role": "assistant",
                            "content": message,
                            "tools_used": ["save_coaching_insight"],
                        }
                    )
                    try:
                        st.session_state["conversation_id"] = save_conversation(
                            st.session_state.get("conversation_id", 0),
                            st.session_state["chat_messages"],
                        )
                        st.query_params["conversation_id"] = str(
                            st.session_state["conversation_id"]
                        )
                    except Exception:
                        st.warning(
                            "The insight was saved, but this chat update could not be persisted."
                        )
                    st.rerun()
                if st.button(
                    "Discard Insight",
                    key=f"discard_coaching_insight_{action_index}",
                ):
                    st.session_state["pending_actions"] = [
                        pending
                        for pending in st.session_state["pending_actions"]
                        if pending is not action
                    ]
                    st.rerun()
            continue
        draft = action["draft"]
        with st.expander("Review Deal Draft", expanded=True):
            st.write(
                f"{draft['year']} {draft['model']} | Stock {draft['stock_number']}"
            )
            st.write(f"Sale price: ${draft['sale_price']:,.2f}")
            st.write(f"Cost: ${draft['cost']:,.2f}")
            st.write(f"Pack estimate: ${draft['pack']:,.2f}")
            st.write(
                f"Trade allowance / ACV: ${draft['trade_allowance']:,.2f} / "
                f"${draft['trade_acv']:,.2f}"
            )
            st.write(f"Back gross: ${draft['back_gross']:,.2f}")
            st.write(f"House Holdback (Not Commissionable): ${draft['house_holdback']:,.2f}")
            st.write(f"Formula front estimate: ${draft['formula_front_estimate']:,.2f}")
            if draft["desk_commissionable_front"] is not None:
                st.write(
                    "Desk Commissionable Front: "
                    f"${draft['desk_commissionable_front']:,.2f}"
                )
            st.write(f"Total gross: ${draft['total_gross']:,.2f}")
            st.write(f"Projected deal pay: ${draft['projected_deal_pay']:,.2f}")
            st.caption(f"Pay basis: {draft['pay_basis']}")
            confirmed = st.checkbox(
                "I reviewed this draft and confirm it may be saved",
                key=f"confirm_deal_draft_{action_index}",
            )
            if st.button(
                "Confirm and Save Deal",
                key=f"confirm_save_deal_{action_index}",
                disabled=not confirmed,
            ):
                tool_result = TOOL_FUNCTIONS["log_new_deal"](
                    **action["arguments"], confirmed=True
                )
                with st.spinner("GOVINDA is summarizing the saved deal..."):
                    try:
                        summary = summarize_tool_result(
                            tool_result,
                            [
                                {"role": message["role"], "content": message["content"]}
                                for message in st.session_state["chat_messages"]
                            ],
                        )
                    except AssistantRequestError:
                        st.error(
                            "Deal saved, but GOVINDA could not summarize it. "
                            "Retry by asking about the saved deal."
                        )
                        summary = (
                            "Deal saved. The assistant summary failed; "
                            "you can retry by asking about the saved deal."
                        )
                saved_message = {
                    "role": "assistant",
                    "content": summary,
                    "tools_used": ["log_new_deal"],
                }
                st.session_state["chat_messages"].append(saved_message)
                queue_voice_output(summary)
                st.session_state["pending_actions"] = []
                try:
                    st.session_state["conversation_id"] = save_conversation(
                        st.session_state.get("conversation_id", 0),
                        st.session_state["chat_messages"],
                    )
                    st.query_params["conversation_id"] = str(
                        st.session_state["conversation_id"]
                    )
                except Exception:
                    st.warning("The deal was saved, but this chat update could not be persisted.")
                st.rerun()