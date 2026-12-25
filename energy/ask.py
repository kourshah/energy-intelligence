"""Ask a question. The Supervisor chooses the agent. Run: python -m energy.ask "your question" """

import sys

import openai
from chromadb.errors import NotFoundError

from energy.ai_service import SetupError, choose_service, explain, make_client
from energy.chart_agent import TableSource
from energy.search import Searcher
from energy.supervisor import Supervisor

AGENT_NAMES = {"qa": "Q&A", "summarize": "Summarize", "compare": "Compare", "chart": "Chart"}


def load_supervisor() -> Supervisor:
    """Return the Supervisor. If something is missing, raise a SetupError that says what to do."""
    service = choose_service()
    client = make_client(service)
    try:
        return Supervisor(Searcher(), client, service)
    except NotFoundError:
        raise SetupError(
            "The search index is missing or old. Run this first: python -m energy.build_index"
        ) from None


def start_supervisor() -> Supervisor | None:
    """Return the Supervisor, or print what is missing."""
    try:
        return load_supervisor()
    except SetupError as error:
        print(error)
        return None


def main() -> int:
    sys.stdout.reconfigure(errors="replace")
    question = " ".join(sys.argv[1:])
    if not question.strip():
        print('Type a question, like this: python -m energy.ask "Why is demand growing?"')
        return 1
    supervisor = start_supervisor()
    if supervisor is None:
        return 1
    try:
        agent, reply = supervisor.ask(question)
    except openai.OpenAIError as error:
        print(explain(error, supervisor.service))
        return 1

    print(f"\n({AGENT_NAMES[agent]} agent)\n{reply.text}")
    if reply.chart:
        print(f"\nThe chart is saved here:\n{reply.chart}")
    if reply.sources:
        print("\nSources:")
    for number, source in enumerate(reply.sources, start=1):
        print(f"[{number}] {source.title}, page {source.page}")
        print(f"    {source.link}")
        if isinstance(source, TableSource):
            print(f'    Numbers: sheet "{source.sheet}" in {source.excel_link}')
    return 0


if __name__ == "__main__":
    sys.exit(main())
