"""Shared GenAI Hub client — self-contained inside the package.

Loads credentials from .env (looked up relative to this file, then cwd).
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

# Load .env from the package directory first, then cwd
_PKG_DIR = Path(__file__).resolve().parent
load_dotenv(_PKG_DIR / ".env")
load_dotenv()  # also check cwd


@lru_cache(maxsize=1)
def get_client() -> OpenAI:
    base_url = os.environ["GENAI_BASE_URL"].rstrip("/")
    api_key = os.environ["GENAI_API_KEY"]
    if not base_url.endswith("/v1"):
        base_url = base_url + "/v1"
    return OpenAI(base_url=base_url, api_key=api_key)


def default_model() -> str:
    return os.environ.get("GENAI_DEFAULT_MODEL", "gpt-4.1")


AVAILABLE_MODELS = [
    "gpt-4.1",
    "gpt-4.1-nano",
    "gpt-4o",
    "o3-mini",
    "gpt-5.1-CIO",
    "gpt-5.2-CIO",
    "anthropic.claude-sonnet-4",
    "gemini-2.5-flash-lite",
    "amazon.nova-micro-v1:0",
    "amazon.nova-lite-v1:0",
    "amazon.nova-2-lite-v1:0",
]
