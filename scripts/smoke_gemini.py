"""Send one no-tools smoke-test prompt through GOVINDA's Gemini assistant."""

import sys
import traceback
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from core.assistant import _load_api_key, call_llm


def main() -> int:
    if not _load_api_key():
        print("GEMINI_API_KEY not set", file=sys.stderr)
        return 1

    try:
        result = call_llm(
            [{"role": "user", "content": "Reply with exactly: GOVINDA smoke test OK."}],
            timeout=10,
            raise_exceptions=True,
        )
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return 1

    if result["error"]:
        print(result["error"], file=sys.stderr)
        return 1
    if result.get("tool_calls"):
        print("Unexpected tool call returned; no tools were executed.", file=sys.stderr)
        return 1

    print(result["content"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
