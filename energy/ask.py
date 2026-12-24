"""Ask the Q&A agent. Run: python -m energy.ask "your question" """

import sys

import openai
from chromadb.errors import NotFoundError

from energy.ai_service import SetupError, choose_service, explain, make_client
from energy.qa_agent import QAAgent
from energy.search import Searcher


def start_agent() -> QAAgent | None:
    """Return the agent, or print what is missing."""
    try:
        service = choose_service()
        return QAAgent(Searcher(), make_client(service), service)
    except SetupError as error:
        print(error)
        return None
    except NotFoundError:
        print("The search index is missing or old. Run this first: python -m energy.build_index")
        return None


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
        print(explain(error, agent.service))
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
