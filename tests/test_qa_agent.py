"""These tests use a pretend OpenAI, so they are free and need no key."""

import json

import httpx
import openai
import pytest

from energy.ask import explain
from energy.check_answers import find_mistakes
from energy.qa_agent import NO_ANSWER, NOT_CHECKED, QAAgent, get_numbers
from energy.questions import ask
from energy.read_pdfs import Piece
from energy.search import Result


def make_piece(page, text, number=1):
    return Piece(f"a-p{page}-{number}", "a.pdf", "Outlook 2026", "https://example.com/a.pdf", page, text)


PIECES = [
    make_piece(3, "Demand grows 65 per cent by 2050."),
    make_piece(8, "Batteries add 2,500 MW of capacity."),
    make_piece(3, "Data centres are a main reason for growth.", number=2),
]


class FakeSearcher:
    def search(self, question, limit):
        return [Result(piece, "keyword") for piece in PIECES]


def draft(*statements, answered=True):
    statements = [{"text": text, "sources": sources} for text, sources in statements]
    return json.dumps({"answered": answered, "statements": statements})


@pytest.fixture
def make_agent():
    """Make an agent whose OpenAI gives these replies, one after the other."""

    def make(*replies):
        replies = list(replies)
        requests = []

        def reply(request):
            requests.append(json.loads(request.content))
            content = {"type": "output_text", "text": replies.pop(0), "annotations": []}
            message = {
                "id": "m", "type": "message", "role": "assistant",
                "status": "completed", "content": [content],
            }
            return httpx.Response(200, json={
                "id": "r", "object": "response", "created_at": 0, "status": "completed",
                "model": "test", "output": [message], "parallel_tool_calls": True,
                "tool_choice": "auto", "tools": [],
            })

        client = openai.OpenAI(
            api_key="test", http_client=httpx.Client(transport=httpx.MockTransport(reply))
        )
        return QAAgent(FakeSearcher(), client), requests

    return make


def test_answer_shows_its_pages(make_agent):
    agent, requests = make_agent(
        draft(("Batteries add 2,500 MW.", [2]), ("Demand grows 65 per cent.", [1, 3]))
    )
    answer, sources = agent.ask("What is planned?")
    # Sources 1 and 3 are the same page, so the reader sees one number for them.
    assert answer == "Batteries add 2,500 MW. [1]\nDemand grows 65 per cent. [2]"
    assert [piece.page for piece in sources] == [8, 3]
    assert len(requests) == 1
    assert "[Source 2] Outlook 2026, page 8" in requests[0]["input"]


def test_wrong_number_is_sent_back_once(make_agent):
    agent, requests = make_agent(
        draft(("Demand grows 70 per cent.", [1])), draft(("Demand grows 65 per cent.", [1]))
    )
    answer, _ = agent.ask("How much does demand grow?")
    assert answer == "Demand grows 65 per cent. [1]"
    assert "70 is not in the sources" in requests[1]["input"]


@pytest.mark.parametrize("bad", [
    draft(("Demand grows 70 per cent.", [1])),
    draft(("Batteries add 2,500 MW.", [1])),  # a real number, but the wrong source
    draft(("Demand grows.", [9])),
    draft(("Demand grows.", [])),
    draft(),
    '{"answered": tr',  # cut off in the middle
])
def test_answer_that_stays_wrong_is_not_shown(make_agent, bad):
    agent, requests = make_agent(bad, bad)
    answer, sources = agent.ask("How much does demand grow?")
    assert answer == NOT_CHECKED
    assert [piece.page for piece in sources] == [3, 8]
    assert len(requests) == 2


def test_agent_says_when_there_is_no_answer(make_agent):
    agent, _ = make_agent(draft(answered=False))
    assert agent.ask("What is the capital of France?") == (NO_ANSWER, [])


def test_empty_question_costs_nothing(make_agent):
    agent, requests = make_agent()
    assert agent.ask("  ")[1] == []
    assert requests == []


def test_numbers_are_compared_without_commas():
    assert get_numbers("1,500 MW, or 4.2 per cent, by 2030.") == {"1500", "4.2", "2030"}


def test_answer_check_finds_missing_facts_and_pages():
    question = ask("How many EVs?", {("a.pdf", 3)}, "one million|1 million")
    assert find_mistakes(question, "About 1 million.", {("a.pdf", 3)}) == []
    assert len(find_mistakes(question, "Many.", {("a.pdf", 8)})) == 2


def test_errors_are_explained_in_simple_words():
    def error(kind, status, code):
        response = httpx.Response(status, request=httpx.Request("POST", "https://example.com"))
        return kind("x", response=response, body={"code": code})

    assert "key" in explain(error(openai.AuthenticationError, 401, "invalid_api_key"))
    assert "credit" in explain(error(openai.RateLimitError, 429, "insufficient_quota"))
    assert "Wait" in explain(error(openai.RateLimitError, 429, "rate_limit_exceeded"))
