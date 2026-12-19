"""Groq chat-completion adapter for the RAG engine's LLMProvider protocol."""

from __future__ import annotations

from typing import Optional

from groq import Groq

DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"


class GroqProviderError(RuntimeError):
    """Raised when Groq returns no usable assistant message."""


class GroqLLMProvider:
    """Generate assistant responses through Groq's chat-completions API."""

    def __init__(self, api_key: str, model: str = DEFAULT_GROQ_MODEL) -> None:
        if not api_key.strip():
            raise ValueError("GROQ_API_KEY must not be empty")
        if not model.strip():
            raise ValueError("GROQ_MODEL must not be empty")

        self._client = Groq(api_key=api_key.strip())
        self.model = model.strip()

    def generate(self, prompt: str, *, system_prompt: Optional[str] = None) -> str:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        response = self._client.chat.completions.create(
            model=self.model,
            messages=messages,
        )
        try:
            content = response.choices[0].message.content
        except (AttributeError, IndexError, TypeError) as exc:
            raise GroqProviderError(
                "Groq returned a response without an assistant message"
            ) from exc

        if not isinstance(content, str) or not content.strip():
            raise GroqProviderError("Groq returned an empty assistant message")
        return content
