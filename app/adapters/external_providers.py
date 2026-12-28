"""External HTTPS Provider Adapters (OpenAI, Gemini, Stripe).
Status: SOURCE_PRESENT / NOT_RUN (requires live API keys in production environment).
Policy: Fail-Closed — never returns simulated success when credentials are missing.
"""
import os
from typing import Dict


class AdapterNotConfiguredError(RuntimeError):
    pass


def check_provider_config(provider: str) -> Dict[str, str]:
    env_map = {
        "openai": "OPENAI_API_KEY",
        "gemini": "GEMINI_API_KEY",
        "stripe": "STRIPE_SECRET_KEY",
    }
    key_name = env_map.get(provider.lower())
    if not key_name:
        raise ValueError(f"UNSUPPORTED_PROVIDER:{provider}")
    val = os.getenv(key_name, "").strip()
    if not val:
        raise AdapterNotConfiguredError(f"MISSING_ENV:{key_name} (Fail-Closed)")
    return {"provider": provider.lower(), "status": "CONFIGURED_NOT_RUN"}
