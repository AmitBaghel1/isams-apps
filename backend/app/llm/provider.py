"""The provider-independent interface, and Gemini behind it."""

from typing import Protocol

from app.settings import settings

GEMINI_MODEL = "gemini-3.5-flash"  # newest stable Flash; confirmed against models.list


class LLMUnavailable(Exception):
    """No API key, or the provider didn't answer (HTTP 503)."""


class LLMProvider(Protocol):
    def json(self, instructions: str, prompt: str, schema: dict) -> str:
        """A reply that follows `schema`, as JSON text."""
        ...

    def text(self, instructions: str, prompt: str) -> str: ...


class Gemini:
    def __init__(self, api_key: str):
        from google import genai

        self.client = genai.Client(api_key=api_key)

    def _generate(self, instructions: str, prompt: str, **config) -> str:
        from google.genai import errors, types

        try:
            reply = self.client.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(system_instruction=instructions, **config),
            )
        except errors.APIError as e:
            raise LLMUnavailable(f"Gemini didn't answer: {e.message or e.code}") from e
        return reply.text or ""

    def json(self, instructions: str, prompt: str, schema: dict) -> str:
        return self._generate(
            instructions,
            prompt,
            response_mime_type="application/json",
            response_json_schema=schema,
        )

    def text(self, instructions: str, prompt: str) -> str:
        return self._generate(instructions, prompt)


def available() -> bool:
    return bool(settings.gemini_api_key)


def get_provider() -> LLMProvider:
    """FastAPI dependency. Tests override it with a fake, so CI never calls Gemini."""
    if not available():
        raise LLMUnavailable("The LLM isn't set up: GEMINI_API_KEY is missing")
    return Gemini(settings.gemini_api_key)
