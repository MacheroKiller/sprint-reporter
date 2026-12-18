"""
Client for generating sprint report paragraphs using a language model.

This module prepares User Story descriptions, removes acceptance
criteria, truncates excessively long content, and sends the cleaned
stories to a language model to generate formal progress report
paragraphs in Spanish.

Two providers are supported, selected with ``IA_PROVIDER``:

- ``ollama`` (default): a model running locally through Ollama.
- ``gemini``: Google's Gemini API (usable with a free-tier API key).
"""

import json
import os
import re
import time
from itertools import groupby

import requests


# Headings that indicate the beginning of the acceptance criteria
# section. Everything after one of these markers is discarded before
# sending the description to the language model.
ACCEPTANCE_CRITERIA_MARKERS = [
    r"criterios? de aceptaci[oó]n / escenarios?",
    r"acceptance criteria",
]

_marker_pattern = re.compile(
    "(" + "|".join(ACCEPTANCE_CRITERIA_MARKERS) + ")",
    re.IGNORECASE,
)

# Maximum number of characters from the description that will be sent
# to the language model.
MAX_DESCRIPTION_CHARS = 2500

# Supported providers and the model used for each one when ``IA_MODEL``
# is not defined in the environment.
DEFAULT_MODELS = {
    "ollama": "qwen3:8b",
    "gemini": "gemini-3.1-flash-lite",
}

DEFAULT_PROVIDER = "ollama"

# Gemini REST endpoint; ``{model}`` is replaced with the model name.
GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "{model}:generateContent"
)

# Context window requested from Ollama for each story.
CONTEXT_WINDOW = 8192

# Seconds to wait for the model to answer a single story. Local models
# can be slow on modest hardware, so this is deliberately generous.
DEFAULT_TIMEOUT = 300

# How many times a rate-limited request (HTTP 429) is retried, and the
# wait used when the server does not send a ``Retry-After`` header. The
# Gemini free tier allows only a few requests per minute, and the report
# makes one request per story.
MAX_RETRIES = 3
DEFAULT_RETRY_WAIT = 30

# Instructions sent as the system message for every story. Edit this to
# change the report's language, tone or opening sentence.
SYSTEM_PROMPT = (
    "Analiza la siguiente user story y genera un único párrafo formal en "
    "español para un reporte de avance. Debe empezar exactamente con: "
    "'Durante el periodo reportado, se realizó la historia <ref>: "
    "<título>, donde...' Usa el campo ref como número y subject como "
    "título (elimina prefijos como 'EQ4:' cuando no aporten valor). "
    "Sintetiza la funcionalidad implementada basándote SOLO en la "
    "descripción proporcionada. No inventes información que no esté "
    "explícitamente en el texto. IMPORTANTE: tu única salida permitida "
    "es un párrafo de texto plano. Está prohibido usar encabezados (#), "
    "listas, numeraciones o cualquier estructura distinta a prosa "
    "corrida, sin importar cómo esté organizada la información de "
    "entrada. Devuelve solo el párrafo final, sin Markdown ni "
    "explicaciones."
)


def clean_description(description: str | None) -> str:
    """
    Remove acceptance criteria and truncate long descriptions.

    The function searches for the first occurrence of any configured
    acceptance criteria marker. If found, everything after that marker
    is discarded. The resulting description is then trimmed and limited
    to ``MAX_DESCRIPTION_CHARS`` characters, attempting to preserve the
    last complete sentence.

    Args:
        description (str | None):
            Original User Story description. Taiga may return ``None``
            for stories without a description.

    Returns:
        str:
            Cleaned description suitable for sending to the AI service.
    """

    description = description or ""

    match = _marker_pattern.search(description)

    trimmed = description[: match.start()] if match else description
    trimmed = trimmed.strip()

    if len(trimmed) > MAX_DESCRIPTION_CHARS:
        trimmed = trimmed[:MAX_DESCRIPTION_CHARS].rsplit(".", 1)[0] + "."

    return trimmed


class IaConnection:
    """
    Client for interacting with the AI report generation service.

    The service receives cleaned User Stories and returns a formal
    paragraph describing the implemented functionality for inclusion in
    sprint progress reports.
    """

    def __init__(
        self,
        provider=None,
        url=None,
        model=None,
        api_key=None,
        timeout=DEFAULT_TIMEOUT,
    ):
        """
        Initialize the AI client.

        Every argument falls back to an environment variable when it is
        omitted.

        Args:
            provider (str, optional):
                ``ollama`` or ``gemini``. Defaults to ``IA_PROVIDER``,
                or ``ollama`` if it is not set.

            url (str, optional):
                Endpoint to call. For Ollama it defaults to ``IA_URL``
                and is required (e.g. ``http://localhost:11434/api/chat``);
                for Gemini the official endpoint is used if omitted.

            model (str, optional):
                Model name. Defaults to ``IA_MODEL``, or to the
                provider's entry in ``DEFAULT_MODELS``.

            api_key (str, optional):
                Gemini API key. Defaults to ``GEMINI_API_KEY``. Not used
                by Ollama.

            timeout (int, optional):
                Seconds to wait for each model response.

        Raises:
            ValueError:
                If the provider is unknown or its required settings are
                missing.
        """

        self.provider = (
            provider or os.getenv("IA_PROVIDER") or DEFAULT_PROVIDER
        ).strip().lower()

        if self.provider not in DEFAULT_MODELS:
            raise ValueError(
                f"Unknown IA_PROVIDER '{self.provider}'. "
                f"Use one of: {', '.join(DEFAULT_MODELS)}."
            )

        self.model = model or os.getenv("IA_MODEL") or DEFAULT_MODELS[self.provider]
        self.timeout = timeout

        if self.provider == "ollama":
            self.url = url or os.getenv("IA_URL")
            self.api_key = None

            if not self.url:
                raise ValueError(
                    "IA_URL is not configured. Define it in the .env file "
                    "or provide the url argument."
                )
        else:
            # IA_URL is ignored here on purpose: it usually points to
            # Ollama, and switching providers should only need
            # IA_PROVIDER and GEMINI_API_KEY.
            self.url = url or GEMINI_URL.format(model=self.model)
            self.api_key = api_key or os.getenv("GEMINI_API_KEY")

            if not self.api_key:
                raise ValueError(
                    "GEMINI_API_KEY is not configured. Create a key in "
                    "Google AI Studio and define it in the .env file."
                )

    def _post(self, **kwargs):
        """
        Send a POST request, retrying when the provider rate-limits it.

        Args:
            **kwargs:
                Keyword arguments forwarded to ``requests.post``.

        Returns:
            dict:
                Parsed JSON response.

        Raises:
            requests.RequestException:
                If the request fails, or is still rate-limited after
                ``MAX_RETRIES`` retries.
        """

        for attempt in range(MAX_RETRIES + 1):
            response = requests.post(self.url, timeout=self.timeout, **kwargs)

            if response.status_code != 429 or attempt == MAX_RETRIES:
                break

            retry_after = response.headers.get("Retry-After", "")
            wait = int(retry_after) if retry_after.isdigit() else DEFAULT_RETRY_WAIT

            print(f"Rate limit reached, retrying in {wait}s...")
            time.sleep(wait)

        response.raise_for_status()

        return response.json()

    def _ask_ollama(self, user_content):
        """
        Ask the Ollama chat endpoint for a paragraph.

        Args:
            user_content (str): Story serialized as JSON.

        Returns:
            str: Text generated by the model.
        """

        data = self._post(
            json={
                "model": self.model,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_content},
                ],
                "options": {"num_ctx": CONTEXT_WINDOW},
                "stream": False,
            },
        )

        return data["message"]["content"]

    def _ask_gemini(self, user_content):
        """
        Ask the Gemini ``generateContent`` endpoint for a paragraph.

        Args:
            user_content (str): Story serialized as JSON.

        Returns:
            str: Text generated by the model.
        """

        data = self._post(
            headers={"x-goog-api-key": self.api_key},
            json={
                "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                "contents": [
                    {"role": "user", "parts": [{"text": user_content}]},
                ],
            },
        )

        candidates = data.get("candidates") or []

        # Gemini returns no candidates when the prompt itself is blocked.
        if not candidates:
            reason = data.get("promptFeedback", {}).get("blockReason", "unknown")
            raise KeyError(f"Gemini returned no answer (block reason: {reason})")

        parts = candidates[0].get("content", {}).get("parts", [])

        return "".join(part.get("text", "") for part in parts)

    def summarize_story(self, story):
        """
        Generate a single report paragraph for one User Story.

        Only ``ref``, ``subject`` and the cleaned ``description`` are
        sent to the model.

        Args:
            story (dict):
                User Story containing at least ``ref``, ``subject`` and
                ``description``.

        Returns:
            str:
                Paragraph generated by the model.

        Raises:
            requests.RequestException:
                If the request to the AI service fails.

            KeyError:
                If the AI response does not contain the expected fields.
        """

        user_content = json.dumps(
            {
                "ref": story["ref"],
                "subject": story["subject"],
                "description": clean_description(story.get("description")),
            },
            ensure_ascii=False,
            indent=2,
        )

        if self.provider == "gemini":
            text = self._ask_gemini(user_content)
        else:
            text = self._ask_ollama(user_content)

        return text.strip()

    def generate_report(self, stories):
        """
        Generate a report with one paragraph per User Story.

        Each story is summarized independently, which keeps the prompt
        small and lets small models produce consistent output. When the
        stories carry a ``sprint`` key, the paragraphs are grouped under
        a ``Sprint <n>`` heading, in the order the stories are given.

        Args:
            stories (list[dict]):
                Collection of User Stories (see ``summarize_story``).

        Returns:
            str:
                Report text, with sections and paragraphs separated by
                blank lines.

        Raises:
            requests.RequestException:
                If a request to the AI service fails.

            KeyError:
                If the AI response does not contain the expected fields.
        """

        sections = []

        for sprint, group in groupby(stories, key=lambda s: s.get("sprint")):
            paragraphs = [self.summarize_story(story) for story in group]

            if sprint is not None:
                paragraphs.insert(0, f"Sprint {sprint}")

            sections.append("\n\n".join(paragraphs))

        return "\n\n".join(sections)
