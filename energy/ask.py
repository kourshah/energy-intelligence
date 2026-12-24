"""Ask the Q&A agent. Run: python -m energy.ask "your question" """

import os
import sys

import openai
from chromadb.errors import NotFoundError
from dotenv import load_dotenv

from energy.documents import DATA_DIR
from energy.qa_agent import QAAgent
from energy.search import Searcher

KEY_FILE = DATA_DIR.parent / ".env"


def start_agent() -> QAAgent | None:
    """Return the agent, or print what is missing."""
    load_dotenv(KEY_FILE)
    if not os.environ.get("OPENAI_API_KEY", "").strip():
        print("There is no OpenAI key yet. Put it in the .env file. The README shows how.")
        return None
    try:
        return QAAgent(Searcher())
    except NotFoundError:
        print("There is no search index yet. Run this first: python -m energy.build_index")
        return None


def explain(error: openai.OpenAIError) -> str:
    """Say in simple words what went wrong."""
    if isinstance(error, openai.AuthenticationError):
        return "OpenAI did not accept the key. Check the key in the .env file."
    if isinstance(error, openai.RateLimitError):
        if error.code == "insufficient_quota":
            return "There is no OpenAI credit left, or your spending limit is reached."
        return "Too many questions at once. Wait a minute and try again."
    if isinstance(error, openai.APIConnectionError):
        return "Could not reach OpenAI. Check your internet connection."
    return f"OpenAI had a problem: {error}"


def main() -> int:
    sys.stdout.reconfigure(errors="replace")
    question = " ".join(sys.argv[1:])
    if not question.strip():
        print('Type a question, like this: python -m energy.ask "Why is demand growing?"')
        return 1
    agent = start_agent()
    if agent is None:
        return 1
    try:
        answer, sources = agent.ask(question)
    except openai.OpenAIError as error:
        print(explain(error))
        return 1

    print(f"\n{answer}")
    if sources:
        print("\nSources:")
    for number, piece in enumerate(sources, start=1):
        print(f"[{number}] {piece.title}, page {piece.page}")
        print(f"    {piece.link}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
