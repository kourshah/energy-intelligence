"""Choose the AI service that writes the answers. The choice is one line in the .env file."""

import os
from dataclasses import dataclass, field

import openai
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

from energy.documents import DATA_DIR

KEY_FILE = DATA_DIR.parent / ".env"
# A limit on the answer (and the model's thinking), so one question cannot cost much.
MAX_OUTPUT_TOKENS = 3000


@dataclass(frozen=True)
class Service:
    name: str
    model: str
    key_name: str  # the name of the line in .env that holds the key
    url: str
    seconds_between_questions: int = 0  # used when many questions are asked in a row
    options: dict = field(default_factory=dict)


# Google accepts the same requests as OpenAI, so both services use the same code.
SERVICES = {
    # Free. In December 2026 this model allowed about 10 questions a minute and 500 a day.
    "gemini": Service(
        name="Google Gemini",
        model="gemini-3.5-flash-lite",
        key_name="GEMINI_API_KEY",
        url="https://generativelanguage.googleapis.com/v1beta/openai/",
        seconds_between_questions=8,
    ),
    # Paid, but cheap.
    "openai": Service(
        name="OpenAI",
        model="gpt-6-luna",
        key_name="OPENAI_API_KEY",
        url="https://api.openai.com/v1",
        options={"store": False},  # do not keep the questions
    ),
}


class SetupError(Exception):
    """Something is missing in the .env file."""


def choose_service() -> Service:
    load_dotenv(KEY_FILE)
    choice = os.environ.get("AI_SERVICE", "").strip().lower()
    if choice not in SERVICES:
        raise SetupError("Write AI_SERVICE=gemini or AI_SERVICE=openai in the .env file.")
    return SERVICES[choice]


def make_client(service: Service) -> openai.OpenAI:
    key = os.environ.get(service.key_name, "").strip()
    if not key:
        raise SetupError(
            f"There is no {service.name} key yet. Put it after {service.key_name}= "
            "in the .env file. The README shows how."
        )
    # If the service is busy, the client waits a little and tries again.
    return openai.OpenAI(api_key=key, base_url=service.url, max_retries=4)


def ask_ai[T: BaseModel](
    client: openai.OpenAI, service: Service, instructions: str, prompt: str, shape: type[T]
) -> T | None:
    """Ask the AI for an answer in this shape. Return None if the answer was cut off."""
    try:
        response = client.chat.completions.parse(
            model=service.model,
            messages=[
                {"role": "system", "content": instructions},
                {"role": "user", "content": prompt},
            ],
            response_format=shape,
            reasoning_effort="low",
            max_completion_tokens=MAX_OUTPUT_TOKENS,
            **service.options,
        )
    except (openai.LengthFinishReasonError, ValidationError):
        return None
    return response.choices[0].message.parsed


def explain(error: openai.OpenAIError, service: Service) -> str:
    """Say in simple words what went wrong."""
    details = error.response.text if isinstance(error, openai.APIStatusError) else str(error)
    # For a wrong key, OpenAI sends error 401 and Google sends error 400.
    if isinstance(error, openai.AuthenticationError) or "valid API key" in details:
        return f"{service.name} did not accept the key. Check {service.key_name} in the .env file."
    if isinstance(error, openai.RateLimitError):
        if error.code == "insufficient_quota":
            return f"There is no {service.name} credit left, or your spending limit is reached."
        return (
            f"You reached a {service.name} limit. Wait a minute and try again. "
            "If it still fails, the limit for today is used up, so try again tomorrow."
        )
    if isinstance(error, openai.APIConnectionError):
        return f"Could not reach {service.name}. Check your internet connection."
    return f"{service.name} had a problem: {details}"
