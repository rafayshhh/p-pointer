"""Gemini Computer Use Agent integration (Interactions API) for P-Pointer."""

import base64
import json
import os
from dotenv import load_dotenv
from google import genai

# Load local environment variables from .env located at the project root
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(dotenv_path=os.path.join(BASE_DIR, ".env"))

DEFAULT_MODEL = "gemini-4-hydrogen"
DEFAULT_THINKING_LEVEL = "medium"
DEFAULT_SYSTEM_INSTRUCTION = (
    "You are P-Pointer, a careful desktop automation assistant on Windows. "
    "Examine the desktop screenshot and fulfill the user's instruction step by step "
    "using the available Computer Use desktop actions. Always provide a concise intent, "
    "verify screen state after each action, and finish with a brief text summary once "
    "the goal is achieved or if human takeover is required."
)


def get_api_key() -> str:
    """Retrieve, sanitize, and validate the Gemini API key from the environment.

    Strips any accidental surrounding quotation marks or whitespace.
    """
    api_key = os.getenv("GEMINI_API_KEY")
    if api_key:
        api_key = api_key.strip().strip('"').strip("'")

    if not api_key or api_key == "your_gemini_api_key_here":
        raise ValueError(
            "GEMINI_API_KEY is not configured!\n"
            "Please create a .env file in the project directory with your real Gemini API key:\n"
            "  GEMINI_API_KEY=AIzaSy..."
        )
    return api_key


def get_default_model(model: str | None = None) -> str:
    """Resolve the active Gemini model ID from argument, env var, or default."""
    env_model = os.getenv("GEMINI_MODEL", "").strip()
    return (model.strip() if model else "") or env_model or DEFAULT_MODEL


def get_default_thinking_level(thinking_level: str | None = None) -> str:
    """Resolve thinking level from argument, env var, or default."""
    env_level = os.getenv("GEMINI_THINKING_LEVEL", "").strip().lower()
    return (thinking_level.strip().lower() if thinking_level else "") or env_level or DEFAULT_THINKING_LEVEL


def get_gemini_client(api_key: str | None = None) -> genai.Client:
    """Create and return an initialized Gemini client.

    Args:
        api_key: Optional explicit API key. If omitted, retrieves from environment.
    """
    key = api_key if api_key is not None else get_api_key()
    return genai.Client(api_key=key)


def _parse_interaction(interaction) -> dict:
    """Parse an Interaction response into normalized text, actions, and metadata."""
    text_parts: list[str] = []
    actions: list[dict] = []

    steps = getattr(interaction, "steps", None) or []
    for step in steps:
        step_type = getattr(step, "type", None)
        if step_type == "model_output":
            for block in getattr(step, "content", None) or []:
                if getattr(block, "type", None) == "text" and getattr(block, "text", None):
                    text_parts.append(block.text)
        elif step_type == "function_call":
            raw_args = getattr(step, "arguments", None)
            if raw_args is None:
                raw_args = getattr(step, "args", None)
            actions.append({
                "id": getattr(step, "id", None),
                "name": getattr(step, "name", ""),
                "args": dict(raw_args) if raw_args else {},
            })

    text = " ".join(text_parts).strip()
    if not text:
        fallback_text = getattr(interaction, "output_text", None)
        if isinstance(fallback_text, str):
            text = fallback_text.strip()

    status = getattr(interaction, "status", None)
    return {
        "text": text,
        "actions": actions,
        "interaction_id": getattr(interaction, "id", None),
        "status": str(status) if status is not None else None,
        "errors": getattr(interaction, "errors", None),
        "raw_response": interaction,
    }


class ComputerUseSession:
    """Manages a stateful multi-turn Gemini Computer Use loop via the Interactions API."""

    def __init__(
        self,
        model: str | None = None,
        thinking_level: str | None = None,
        system_instruction: str | None = None,
        enable_prompt_injection_detection: bool = True,
        client: genai.Client | None = None,
    ):
        self.model = get_default_model(model)
        self.thinking_level = get_default_thinking_level(thinking_level)
        self.system_instruction = system_instruction or DEFAULT_SYSTEM_INSTRUCTION
        self.enable_prompt_injection_detection = enable_prompt_injection_detection
        self._client = client
        self.interaction_id: str | None = None

    @property
    def client(self) -> genai.Client:
        if self._client is None:
            self._client = get_gemini_client()
        return self._client

    def _build_tools(self) -> list[dict]:
        return [
            {
                "type": "computer_use",
                "environment": "desktop",
                "enable_prompt_injection_detection": self.enable_prompt_injection_detection,
            }
        ]

    def _build_generation_config(self) -> dict | None:
        if self.thinking_level:
            return {"thinking_level": self.thinking_level}
        return None

    def start(self, instruction: str, screenshot_bytes: bytes) -> dict:
        """Start a new Computer Use interaction with an initial instruction and screenshot."""
        if not instruction or not instruction.strip():
            raise ValueError("Instruction must not be empty.")
        if not screenshot_bytes:
            raise ValueError("Screenshot bytes must not be empty.")

        b64_img = base64.b64encode(screenshot_bytes).decode("utf-8")
        kwargs = {
            "model": self.model,
            "system_instruction": self.system_instruction,
            "input": [
                {"type": "text", "text": instruction},
                {"type": "image", "data": b64_img, "mime_type": "image/png"},
            ],
            "tools": self._build_tools(),
        }
        gen_cfg = self._build_generation_config()
        if gen_cfg:
            kwargs["generation_config"] = gen_cfg

        interaction = self.client.interactions.create(**kwargs)
        parsed = _parse_interaction(interaction)
        self.interaction_id = parsed["interaction_id"]
        return parsed

    def send_function_results(
        self,
        action_results: list[dict],
        screenshot_bytes: bytes,
    ) -> dict:
        """Send executed action results and the updated desktop screenshot back to Gemini."""
        if not self.interaction_id:
            raise RuntimeError("Cannot send function results before starting a session.")
        if not screenshot_bytes:
            raise ValueError("Screenshot bytes must not be empty.")

        b64_img = base64.b64encode(screenshot_bytes).decode("utf-8")
        function_responses: list[dict] = []

        for entry in action_results:
            call_id = entry.get("call_id") or ""
            name = entry.get("name") or ""
            outcome = dict(entry.get("result") or {})
            is_error = outcome.get("status") in ("error", "unsupported_action", "blocked_by_safety")

            payload: dict = {"status": outcome.get("status", "executed")}
            if outcome.get("error"):
                payload["error"] = outcome["error"]
            if outcome.get("safety_acknowledgement"):
                payload["safety_acknowledgement"] = True

            function_responses.append({
                "type": "function_result",
                "call_id": call_id,
                "name": name,
                "is_error": is_error,
                "result": [
                    {"type": "text", "text": json.dumps(payload)},
                    {"type": "image", "data": b64_img, "mime_type": "image/png"},
                ],
            })

        kwargs = {
            "model": self.model,
            "previous_interaction_id": self.interaction_id,
            "input": function_responses,
            "tools": self._build_tools(),
        }
        gen_cfg = self._build_generation_config()
        if gen_cfg:
            kwargs["generation_config"] = gen_cfg

        interaction = self.client.interactions.create(**kwargs)
        parsed = _parse_interaction(interaction)
        self.interaction_id = parsed["interaction_id"]
        return parsed


def request_action(
    screenshot_path: str,
    instruction: str,
    model: str | None = None,
    client: genai.Client | None = None,
    thinking_level: str | None = None,
) -> dict:
    """Send a screenshot and instruction to Gemini Computer Use and receive proposed UI actions.

    Args:
        screenshot_path: Path to the screenshot PNG.
        instruction: What you want the agent to do.
        model: Gemini model identifier (default: GEMINI_MODEL env var or 'gemini-4-hydrogen').
        client: Optional pre-configured genai.Client instance.
        thinking_level: Thinking depth ('low', 'medium', 'high', 'xhigh').

    Returns:
        dict containing 'text', 'actions', 'interaction_id', 'status', and 'raw_response'.
    """
    if not os.path.exists(screenshot_path):
        raise FileNotFoundError(f"Screenshot file not found: {screenshot_path}")

    if os.path.getsize(screenshot_path) == 0:
        raise ValueError(f"Screenshot file is empty (0 bytes): {screenshot_path}")

    with open(screenshot_path, "rb") as f:
        img_bytes = f.read()

    session = ComputerUseSession(
        model=model,
        thinking_level=thinking_level,
        client=client,
    )
    return session.start(instruction=instruction, screenshot_bytes=img_bytes)
