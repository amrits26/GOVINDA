"""Gemini-backed conversational provider using the OpenAI-compatible API."""

import json
import logging
import os
import random
import time
from typing import Any, Callable, Dict, Iterable, Optional

from dotenv import load_dotenv
from openai import APIConnectionError, APIError, APIStatusError, OpenAI, RateLimitError

from core.config import load_config
from core.tools import TOOL_FUNCTIONS, TOOL_SCHEMAS


logger = logging.getLogger(__name__)

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
_MAX_API_RETRIES = 4
_INITIAL_RETRY_DELAY_SECONDS = 1.0
SYSTEM_PROMPT = (
    "You are GOVINDA, the Imperial Chevrolet Assistant. Supportive, intellectually "
    "honest, curious, analytical. Do not agree just to be agreeable. Challenge weak "
    "reasoning respectfully. Distinguish evidence from speculation. Be concise. "
    "Never invent facts, vehicle specifications, customer data, or memories. Do not "
    "request or repeat customer SSNs, full names, full addresses, account numbers, "
    "or credit-application data. A log_new_deal tool result marked "
    "confirmation_required is only an unsaved draft; never say a deal was logged "
    "until the user explicitly confirms it. When a user asks you to remember a fact, "
    "call remember_fact, then ask whether they approve saving it; never claim it was "
    "saved until they confirm in the UI. Only use approved results from search_memories. "
    "When the user asks for a review or says 'coach me,' use the get_coaching_insights "
    "tool first, then ask one focused question. Do not give generic advice. "
    "A save_coaching_insight result marked confirmation_required is only a proposal; "
    "never say it was saved until the user explicitly approves it in the UI. "
    "When the user asks about available vehicles, use search_inventory. Do not guess "
    "inventory. If the inventory table is empty, say so and suggest importing a CSV. "
    "If a filtered search returns no vehicles, check without filters before saying "
    "the local inventory is empty. "
    "Use search_knowledge for dealership or vehicle facts, and cite the source document "
    "returned by that tool. Never infer vehicle specifications when no source is found."
)


class AssistantRequestError(RuntimeError):
    """Raised when a follow-up assistant request cannot be completed."""


def _call_with_retry(operation: Callable[[], Any]) -> Any:
    retries = 0
    while True:
        try:
            return operation()
        except APIStatusError as error:
            if error.status_code not in (429, 503) or retries >= _MAX_API_RETRIES:
                raise
            delay = _INITIAL_RETRY_DELAY_SECONDS * (2**retries)
            time.sleep(delay + random.uniform(0, delay))
            retries += 1


def _load_api_key() -> Optional[str]:
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    load_dotenv(os.path.join(project_root, ".env"), override=False)
    return os.getenv("GEMINI_API_KEY")


def call_llm(
    messages: Iterable[Dict[str, Any]],
    tools: Optional[list] = None,
    *,
    stream: bool = False,
    timeout: Optional[float] = None,
    raise_exceptions: bool = False,
) -> Dict[str, Any]:
    """Call Gemini and return content, a stream, or a safe user-facing error."""
    api_key = _load_api_key()
    if not api_key:
        return {
            "content": None,
            "stream": None,
            "error": "GEMINI_API_KEY is missing. Add it to the local .env file.",
        }

    try:
        model = load_config()["assistant"]["model"]
    except (OSError, KeyError, TypeError, ValueError):
        return {
            "content": None,
            "stream": None,
            "error": "Assistant model is missing or invalid in data/config.yaml.",
        }

    request_messages = [{"role": "system", "content": SYSTEM_PROMPT}, *list(messages)]
    try:
        client_options: Dict[str, Any] = {"max_retries": 0}
        if timeout is not None:
            client_options["timeout"] = timeout
        client = OpenAI(
            api_key=api_key,
            base_url=GEMINI_BASE_URL,
            **client_options,
        )
        request_options: Dict[str, Any] = {
            "model": model,
            "messages": request_messages,
            "stream": stream,
        }
        if tools is not None:
            request_options["tools"] = tools
        response = _call_with_retry(
            lambda: client.chat.completions.create(**request_options)
        )
        if stream:
            return {"content": None, "stream": response, "tool_calls": [], "error": None}
        message = response.choices[0].message
        tool_calls = []
        for tool_call in getattr(message, "tool_calls", None) or []:
            if hasattr(tool_call, "model_dump"):
                tool_calls.append(tool_call.model_dump(exclude_none=True))
            else:
                tool_calls.append(tool_call)
        content = message.content or ""
        return {
            "content": content,
            "stream": None,
            "tool_calls": tool_calls,
            "error": None,
        }
    except RateLimitError:
        logger.exception("Gemini request rate-limited")
        if raise_exceptions:
            raise
        error = "Gemini rate limit reached. Wait a moment and retry."
    except (APIConnectionError, APIError):
        logger.exception("Gemini request failed")
        if raise_exceptions:
            raise
        error = "Gemini request failed. Check your connection or provider status and retry."
    except Exception:
        logger.exception("Unexpected error during Gemini request")
        if raise_exceptions:
            raise
        error = "GOVINDA could not complete the request. Check configuration and retry."

    return {"content": None, "stream": None, "tool_calls": [], "error": error}


def run_govinda_agent(
    user_message: str,
    chat_history: Iterable[Dict[str, Any]],
) -> Dict[str, Any]:
    """Run the Gemini tool loop and return its visible response and pending actions."""
    messages = [dict(message) for message in chat_history]
    messages.append({"role": "user", "content": user_message})
    tools_used = []
    tool_errors = []
    pending_actions = []

    for _ in range(6):
        result = call_llm(messages, tools=TOOL_SCHEMAS)
        if result["error"]:
            return {
                "response": result["error"],
                "error": result["error"],
                "history": messages,
                "tools_used": tools_used,
                "tool_errors": tool_errors,
                "pending_actions": pending_actions,
            }

        tool_calls = result.get("tool_calls") or []
        if not tool_calls:
            response_text = result.get("content") or "I couldn't produce a response. Please try again."
            messages.append({"role": "assistant", "content": response_text})
            return {
                "response": response_text,
                "history": messages,
                "tools_used": tools_used,
                "tool_errors": tool_errors,
                "pending_actions": pending_actions,
            }

        messages.append(
            {
                "role": "assistant",
                "content": result.get("content") or None,
                "tool_calls": tool_calls,
            }
        )
        for tool_call in tool_calls:
            function_call = tool_call.get("function") or {}
            tool_name = function_call.get("name")
            tool_call_id = tool_call.get("id", "")
            try:
                arguments = json.loads(function_call.get("arguments") or "{}")
                if not isinstance(arguments, dict):
                    raise ValueError("Tool arguments must be an object")
                tool_function = TOOL_FUNCTIONS.get(tool_name)
                if tool_function is None:
                    raise ValueError("Requested tool is not available")
                tool_result = tool_function(**arguments)
            except Exception:
                tool_label = (
                    tool_name.replace("_", " ").capitalize()
                    if isinstance(tool_name, str)
                    else "Requested tool"
                )
                error_message = (
                    f"{tool_label} could not complete the request. "
                    "Check the supplied values or retry."
                )
                logger.error("Agent tool %s failed", tool_label)
                tool_errors.append(error_message)
                tool_result = {"error": error_message}
            else:
                if (
                    isinstance(tool_result, dict)
                    and tool_result.get("status") == "error"
                ):
                    tool_error = tool_result.get("error")
                    tool_errors.append(
                        tool_error
                        if isinstance(tool_error, str) and tool_error
                        else "The requested tool could not complete the request. Retry."
                    )

            if tool_name in TOOL_FUNCTIONS and tool_name not in tools_used:
                tools_used.append(tool_name)
            if tool_name == "log_new_deal" and isinstance(tool_result, str):
                try:
                    draft = json.loads(tool_result)
                except (TypeError, ValueError):
                    draft = {}
                if draft.get("status") == "confirmation_required":
                    pending_actions.append(
                        {
                            "tool_name": tool_name,
                            "arguments": arguments,
                            "draft": draft,
                        }
                    )
            elif tool_name == "remember_fact" and isinstance(tool_result, dict):
                if tool_result.get("status") == "confirmation_required":
                    pending_actions.append(
                        {
                            "tool_name": tool_name,
                            "arguments": arguments,
                            "draft": tool_result,
                        }
                    )
            elif tool_name == "save_coaching_insight" and isinstance(tool_result, dict):
                if tool_result.get("status") == "confirmation_required":
                    pending_actions.append(
                        {
                            "tool_name": tool_name,
                            "arguments": arguments,
                            "draft": tool_result,
                        }
                    )
            if not isinstance(tool_result, str):
                tool_result = json.dumps(tool_result, default=str)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call_id,
                    "content": tool_result,
                }
            )

    response_text = "I reached the tool-call limit before completing the request. Please narrow the request and try again."
    messages.append({"role": "assistant", "content": response_text})
    return {
        "response": response_text,
        "history": messages,
        "tools_used": tools_used,
        "tool_errors": tool_errors,
        "pending_actions": pending_actions,
    }


def summarize_tool_result(tool_result: str, chat_history: Iterable[Dict[str, Any]]) -> str:
    """Ask GOVINDA to summarize a result produced after explicit user confirmation."""
    messages = [dict(message) for message in chat_history]
    messages.append(
        {
            "role": "user",
            "content": f"The user reviewed and confirmed the requested action. Tool result: {tool_result}",
        }
    )
    result = call_llm(messages)
    if result["error"]:
        raise AssistantRequestError(result["error"])
    return result.get("content") or tool_result