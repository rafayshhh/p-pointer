"""Gemini Computer Use Agent integration for P-Pointer."""

import os
from dotenv import load_dotenv
from google import genai
from google.genai import types

# Load local environment variables from .env located at the project root
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(dotenv_path=os.path.join(BASE_DIR, ".env"))


def get_api_key():
    """Retrieve and validate the Gemini API key from the environment."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or api_key == "your_gemini_api_key_here":
        raise ValueError(
            "GEMINI_API_KEY is not configured!\n"
            "Please create a .env file in the project directory with your real Gemini API key:\n"
            "  GEMINI_API_KEY=AIzaSy..."
        )
    return api_key


def get_gemini_client():
    """Create and return an initialized Gemini client."""
    api_key = get_api_key()
    return genai.Client(api_key=api_key)


def request_action(
    screenshot_path: str,
    instruction: str,
    model: str = "gemini-3.8-flash",
) -> dict:
    """Send a screenshot and instruction to Gemini Computer Use and receive proposed UI action.

    Args:
        screenshot_path: Path to the screenshot PNG.
        instruction: What you want the agent to do.
        model: Gemini model identifier (default: gemini-3.8-flash).

    Returns:
        dict containing 'text' (model thoughts/intent) and 'actions' (list of action dicts).
    """
    if not os.path.exists(screenshot_path):
        raise FileNotFoundError(f"Screenshot file not found: {screenshot_path}")

    # Read screenshot image bytes
    with open(screenshot_path, "rb") as f:
        img_bytes = f.read()

    image_part = types.Part.from_bytes(data=img_bytes, mime_type="image/png")

    client = get_gemini_client()

    # Configure the Computer Use tool for a desktop environment
    computer_use_tool = types.Tool(
        computer_use=types.ComputerUse(
            environment=types.Environment.ENVIRONMENT_DESKTOP
        )
    )

    config = types.GenerateContentConfig(
        tools=[computer_use_tool],
        system_instruction=(
            "You are P-Pointer, a desktop automation assistant on Windows. "
            "Examine the screen screenshot and return the appropriate computer action "
            "to fulfill the user's instruction."
        ),
    )

    response = client.models.generate_content(
        model=model,
        contents=[image_part, instruction],
        config=config,
    )

    # Safely extract conversational text/reasoning if present
    text = ""
    try:
        text = response.text or ""
    except Exception:
        text = ""

    actions = []
    if response.function_calls:
        for call in response.function_calls:
            actions.append({
                "name": call.name,
                "args": dict(call.args) if call.args else {},
            })

    return {
        "text": text,
        "actions": actions,
        "raw_response": response,
    }
