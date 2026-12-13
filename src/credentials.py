"""Optional OS credential vault; environment variables retain precedence."""
import os


def load_key(provider):
    env = {"openai": "OPENAI_API_KEY", "claude": "ANTHROPIC_API_KEY", "gemini": "GEMINI_API_KEY"}[provider]
    if os.getenv(env):
        return os.environ[env]
    try:
        import keyring
        return keyring.get_password("P-Pointer", provider)
    except ImportError:
        return None


def save_key(provider, key):
    if provider not in {"openai", "claude", "gemini"} or not key.strip():
        raise ValueError("Provider and API key required")
    import keyring
    backend = keyring.get_keyring()
    if os.name != "nt" or "Windows" not in type(backend).__module__:
        raise RuntimeError("Windows Credential Manager backend is required")
    keyring.set_password("P-Pointer", provider, key.strip())
