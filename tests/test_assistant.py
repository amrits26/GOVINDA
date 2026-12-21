from types import SimpleNamespace

import core.assistant as assistant
import pytest
from core.tools import TOOL_FUNCTIONS
from httpx import Request, Response
from openai import APIStatusError, RateLimitError


class FakeCompletions:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.kwargs = None
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        self.kwargs = kwargs
        if self.error is not None:
            raise self.error
        return self.response


class FakeOpenAI:
    completions = None
    init_kwargs = None

    def __init__(self, **kwargs):
        type(self).init_kwargs = kwargs
        self.chat = SimpleNamespace(completions=type(self).completions)


def test_call_llm_returns_content_and_uses_configured_gemini_endpoint(monkeypatch):
    FakeOpenAI.completions = FakeCompletions(
        SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="Hello."))])
    )
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(assistant, "load_config", lambda: {"assistant": {"model": "gemini-test"}})
    monkeypatch.setattr(assistant, "OpenAI", FakeOpenAI)

    result = assistant.call_llm([{"role": "user", "content": "Hi"}])

    assert result == {
        "content": "Hello.",
        "stream": None,
        "tool_calls": [],
        "error": None,
    }
    assert FakeOpenAI.init_kwargs["base_url"] == assistant.GEMINI_BASE_URL
    assert FakeOpenAI.init_kwargs["max_retries"] == 0
    assert FakeOpenAI.completions.kwargs["model"] == "gemini-test"
    assert FakeOpenAI.completions.kwargs["messages"][0] == {
        "role": "system",
        "content": assistant.SYSTEM_PROMPT,
    }


def test_call_llm_reports_missing_api_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(assistant, "load_dotenv", lambda *args, **kwargs: False)

    result = assistant.call_llm([{"role": "user", "content": "Hi"}])

    assert result["content"] is None
    assert result["stream"] is None
    assert "GEMINI_API_KEY is missing" in result["error"]


def test_call_llm_handles_provider_errors_without_leaking_details(monkeypatch, caplog):
    FakeOpenAI.completions = FakeCompletions(error=RuntimeError("private provider detail"))
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(assistant, "load_config", lambda: {"assistant": {"model": "gemini-test"}})
    monkeypatch.setattr(assistant, "OpenAI", FakeOpenAI)

    result = assistant.call_llm([{"role": "user", "content": "Hi"}])

    assert result["content"] is None
    assert result["stream"] is None
    assert "could not complete" in result["error"]
    assert "private provider detail" not in result["error"]
    assert "private provider detail" in caplog.text
    assert "Unexpected error during Gemini request" in caplog.text


def test_summarize_tool_result_raises_when_gemini_request_fails(monkeypatch):
    monkeypatch.setattr(
        assistant,
        "call_llm",
        lambda *_args, **_kwargs: {
            "content": None,
            "error": "Gemini request failed. Retry.",
        },
    )

    try:
        assistant.summarize_tool_result("saved deal", [])
    except assistant.AssistantRequestError as error:
        assert str(error) == "Gemini request failed. Retry."
    else:
        raise AssertionError("Expected an assistant request error")


def test_call_llm_can_set_timeout_and_reraise_full_provider_error(monkeypatch):
    FakeOpenAI.completions = FakeCompletions(error=RuntimeError("provider detail"))
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(assistant, "load_config", lambda: {"assistant": {"model": "gemini-test"}})
    monkeypatch.setattr(assistant, "OpenAI", FakeOpenAI)

    try:
        assistant.call_llm(
            [{"role": "user", "content": "Hi"}],
            timeout=10,
            raise_exceptions=True,
        )
    except RuntimeError as error:
        assert str(error) == "provider detail"
    else:
        raise AssertionError("Expected the provider error to be re-raised")

    assert FakeOpenAI.init_kwargs["timeout"] == 10
    assert FakeOpenAI.init_kwargs["max_retries"] == 0
    assert "tools" not in FakeOpenAI.completions.kwargs


def test_call_llm_handles_rate_limits(monkeypatch):
    response = Response(429, request=Request("POST", "https://example.test"))
    FakeOpenAI.completions = FakeCompletions(
        error=RateLimitError("private rate-limit detail", response=response, body=None)
    )
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(assistant, "load_config", lambda: {"assistant": {"model": "gemini-test"}})
    monkeypatch.setattr(assistant, "OpenAI", FakeOpenAI)
    monkeypatch.setattr(assistant.time, "sleep", lambda _delay: None)

    result = assistant.call_llm([{"role": "user", "content": "Hi"}])

    assert result["content"] is None
    assert result["error"] == "Gemini rate limit reached. Wait a moment and retry."
    assert FakeOpenAI.completions.calls == 5


def test_call_llm_does_not_retry_other_status_errors(monkeypatch):
    response = Response(500, request=Request("POST", "https://example.test"))
    FakeOpenAI.completions = FakeCompletions(
        error=APIStatusError("provider error", response=response, body=None)
    )
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(assistant, "load_config", lambda: {"assistant": {"model": "gemini-test"}})
    monkeypatch.setattr(assistant, "OpenAI", FakeOpenAI)

    result = assistant.call_llm([{"role": "user", "content": "Hi"}])

    assert result["error"] == (
        "Gemini request failed. Check your connection or provider status and retry."
    )
    assert FakeOpenAI.completions.calls == 1


@pytest.mark.parametrize("status_code", [429, 503])
def test_call_llm_retries_transient_status_errors(monkeypatch, status_code):
    response = Response(status_code, request=Request("POST", "https://example.test"))
    if status_code == 429:
        error = RateLimitError("temporary error", response=response, body=None)
    else:
        error = APIStatusError("temporary error", response=response, body=None)

    success = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="Recovered."))]
    )

    class FlakyCompletions:
        def __init__(self):
            self.calls = 0

        def create(self, **_kwargs):
            self.calls += 1
            if self.calls < 3:
                raise error
            return success

    completions = FlakyCompletions()
    FakeOpenAI.completions = completions
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(assistant, "load_config", lambda: {"assistant": {"model": "gemini-test"}})
    monkeypatch.setattr(assistant, "OpenAI", FakeOpenAI)
    delays = []
    monkeypatch.setattr(assistant.time, "sleep", delays.append)
    monkeypatch.setattr(assistant.random, "uniform", lambda _low, high: high)

    result = assistant.call_llm([{"role": "user", "content": "Hi"}])

    assert result["content"] == "Recovered."
    assert result["error"] is None
    assert completions.calls == 3
    assert delays == [2.0, 4.0]


def test_call_llm_returns_stream_and_forwards_tools(monkeypatch):
    stream = iter(["mock chunk"])
    tools = [{"type": "function", "function": {"name": "lookup"}}]
    FakeOpenAI.completions = FakeCompletions(response=stream)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(assistant, "load_config", lambda: {"assistant": {"model": "gemini-test"}})
    monkeypatch.setattr(assistant, "OpenAI", FakeOpenAI)

    result = assistant.call_llm(
        [{"role": "user", "content": "Hi"}], tools=tools, stream=True
    )

    assert result["stream"] is stream
    assert result["content"] is None
    assert result["error"] is None
    assert FakeOpenAI.completions.kwargs["stream"] is True
    assert FakeOpenAI.completions.kwargs["tools"] == tools


def test_agent_executes_tool_and_returns_tool_result_in_history(monkeypatch):
    responses = iter(
        [
            {
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-recent",
                        "type": "function",
                        "function": {"name": "get_recent_deals", "arguments": "{\"limit\": 1}"},
                    }
                ],
                "error": None,
            },
            {"content": "Your latest deal was a Trax.", "tool_calls": [], "error": None},
        ]
    )
    monkeypatch.setattr(assistant, "call_llm", lambda *args, **kwargs: next(responses))
    monkeypatch.setitem(
        TOOL_FUNCTIONS,
        "get_recent_deals",
        lambda limit=5: [{"model": "Trax", "total_gross": 1200.0}],
    )

    result = assistant.run_govinda_agent("What was my latest deal?", [])

    assert result["response"] == "Your latest deal was a Trax."
    assert result["tools_used"] == ["get_recent_deals"]
    assert result["pending_actions"] == []
    tool_message = next(message for message in result["history"] if message["role"] == "tool")
    assert tool_message["tool_call_id"] == "call-recent"
    assert "Trax" in tool_message["content"]


def test_agent_reports_tool_exceptions_without_exposing_exception_text(monkeypatch):
    responses = iter(
        [
            {
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-loan",
                        "type": "function",
                        "function": {
                            "name": "calculate_loan_payment",
                            "arguments": '{"principal":10000,"annual_apr":-1,"term_months":60}',
                        },
                    }
                ],
                "error": None,
            },
            {
                "content": "The calculation could not be completed.",
                "tool_calls": [],
                "error": None,
            },
        ]
    )
    monkeypatch.setattr(assistant, "call_llm", lambda *args, **kwargs: next(responses))

    def failed_calculation(**_kwargs):
        raise ValueError("private calculation details")

    monkeypatch.setitem(TOOL_FUNCTIONS, "calculate_loan_payment", failed_calculation)
    result = assistant.run_govinda_agent("Calculate a loan payment.", [])

    assert result["tool_errors"] == [
        "Calculate loan payment could not complete the request. "
        "Check the supplied values or retry."
    ]
    tool_message = next(message for message in result["history"] if message["role"] == "tool")
    assert "private calculation details" not in tool_message["content"]


def test_agent_reports_structured_nhtsa_errors(monkeypatch):
    responses = iter(
        [
            {
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-vin",
                        "type": "function",
                        "function": {
                            "name": "decode_vin",
                            "arguments": '{"vin":"not-a-valid-vin"}',
                        },
                    }
                ],
                "error": None,
            },
            {
                "content": "The VIN could not be decoded.",
                "tool_calls": [],
                "error": None,
            },
        ]
    )
    monkeypatch.setattr(assistant, "call_llm", lambda *args, **kwargs: next(responses))
    monkeypatch.setitem(
        TOOL_FUNCTIONS,
        "decode_vin",
        lambda vin: {"status": "error", "error": "VIN must be 17 characters."},
    )

    result = assistant.run_govinda_agent("Decode this VIN.", [])

    assert result["tool_errors"] == ["VIN must be 17 characters."]


def test_agent_keeps_new_deal_as_pending_until_user_confirmation(monkeypatch):
    responses = iter(
        [
            {
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-log",
                        "type": "function",
                        "function": {
                            "name": "log_new_deal",
                            "arguments": "{\"stock_number\":\"S-1\",\"year\":2026,\"model\":\"Equinox\",\"sale_price\":40000,\"cost\":37000}",
                        },
                    }
                ],
                "error": None,
            },
            {
                "content": "I prepared the deal draft. Please review it before saving.",
                "tool_calls": [],
                "error": None,
            },
        ]
    )
    monkeypatch.setattr(assistant, "call_llm", lambda *args, **kwargs: next(responses))
    monkeypatch.setitem(
        TOOL_FUNCTIONS,
        "log_new_deal",
        lambda **kwargs: '{"status":"confirmation_required","projected_deal_pay":200}',
    )

    result = assistant.run_govinda_agent("Log a new Equinox deal.", [])

    assert result["tools_used"] == ["log_new_deal"]
    assert len(result["pending_actions"]) == 1
    assert result["pending_actions"][0]["draft"]["status"] == "confirmation_required"


def test_agent_keeps_memory_proposal_pending_for_ui_approval(monkeypatch):
    responses = iter(
        [
            {
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-memory",
                        "type": "function",
                        "function": {
                            "name": "remember_fact",
                            "arguments": (
                                '{"content":"My manager is Dave",'
                                '"category":"personal"}'
                            ),
                        },
                    }
                ],
                "error": None,
            },
            {
                "content": "Should I save this to memory?",
                "tool_calls": [],
                "error": None,
            },
        ]
    )
    monkeypatch.setattr(assistant, "call_llm", lambda *args, **kwargs: next(responses))

    result = assistant.run_govinda_agent("Remember that my manager is Dave.", [])

    assert result["response"] == "Should I save this to memory?"
    assert result["tools_used"] == ["remember_fact"]
    assert result["pending_actions"][0]["draft"]["status"] == "confirmation_required"


def test_agent_keeps_coaching_insight_pending_for_ui_approval(monkeypatch):
    responses = iter(
        [
            {
                "content": None,
                "tool_calls": [
                    {
                        "id": "call-insight",
                        "type": "function",
                        "function": {
                            "name": "save_coaching_insight",
                            "arguments": (
                                '{"category":"skill",'
                                '"content":"Ask for the next step after a demo."}'
                            ),
                        },
                    }
                ],
                "error": None,
            },
            {
                "content": "Would you like me to save this coaching insight?",
                "tool_calls": [],
                "error": None,
            },
        ]
    )
    monkeypatch.setattr(assistant, "call_llm", lambda *args, **kwargs: next(responses))

    result = assistant.run_govinda_agent("Save this coaching insight.", [])

    assert result["tools_used"] == ["save_coaching_insight"]
    assert result["pending_actions"][0]["draft"]["status"] == "confirmation_required"


def test_system_prompt_requires_data_grounded_coaching():
    assert (
        "When the user asks for a review or says 'coach me,' use the "
        "get_coaching_insights tool first, then ask one focused question. "
        "Do not give generic advice."
    ) in assistant.SYSTEM_PROMPT


def test_system_prompt_requires_inventory_lookup():
    assert (
        "When the user asks about available vehicles, use search_inventory. "
        "Do not guess inventory. If the inventory table is empty, say so and "
        "suggest importing a CSV."
    ) in assistant.SYSTEM_PROMPT