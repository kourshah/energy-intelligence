"""These tests use a pretend AI service, so they are free and need no key."""

import json

import httpx
import openai
import pytest

from energy import ai_service
from energy.ai_service import SERVICES, SetupError, choose_service, explain, make_client
from energy.check_answers import find_mistakes
from energy.qa_agent import NO_ANSWER, NOT_CHECKED, Draft, QAAgent, find_problems, get_numbers
from energy.questions import ask
from energy.read_pdfs import Piece
from energy.search import Result


def make_piece(page, text, number=1, section=""):
    return Piece(
        f"a-p{page}-{number}", "a.pdf", "Outlook 2026", "https://example.com/a.pdf",
        page, section, text,
    )


PIECES = [
    make_piece(3, "Demand grows 65 per cent by 2050."),
    make_piece(8, "Batteries add 2,500 MW of capacity."),
    make_piece(3, "Data centres are a main reason for growth.", number=2),
]


class FakeSearcher:
    def search(self, question, limit):
        return [Result(piece, "keyword") for piece in PIECES]

    def add_main_forecast(self, question, pieces):
        return pieces


def draft(*statements, answered=True):
    statements = [{"text": text, "sources": sources} for text, sources in statements]
    return json.dumps({"answered": answered, "statements": statements})


@pytest.fixture
def make_agent():
    """Make an agent whose AI gives these replies, one after the other."""

    def make(*replies):
        replies = list(replies)
        requests = []

        def reply(request):
            requests.append(json.loads(request.content))
            message = {"role": "assistant", "content": replies.pop(0)}
            return httpx.Response(200, json={
                "id": "r", "object": "chat.completion", "created": 0, "model": "test",
                "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
            })

        client = openai.OpenAI(
            api_key="test", http_client=httpx.Client(transport=httpx.MockTransport(reply))
        )
        return QAAgent(FakeSearcher(), client, SERVICES["gemini"]), requests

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
    assert "[Source 2] Outlook 2026, page 8" in requests[0]["messages"][1]["content"]


def test_wrong_number_is_sent_back_once(make_agent):
    agent, requests = make_agent(
        draft(("Demand grows 70 per cent.", [1])), draft(("Demand grows 65 per cent.", [1]))
    )
    answer, _ = agent.ask("How much does demand grow?")
    assert answer == "Demand grows 65 per cent. [1]"
    assert "70 is not in the sources" in requests[1]["messages"][1]["content"]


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


def test_scenario_must_be_named_next_to_its_numbers():
    pieces = [make_piece(19, "Demand grows to 297 TWh.", section="2.3.2 High-Demand Scenario")]

    def problems(text):
        return find_problems(Draft.model_validate_json(draft((text, [1]))), "?", pieces)

    assert "High-Demand Scenario" in problems("Demand grows to 297 TWh.")[0]
    assert problems("In the high-demand scenario, demand grows to 297 TWh.") == []
    assert problems("Demand grows.") == []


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


def test_answer_check_wants_the_main_forecast_first():
    question = ask("How much growth?", {("a.pdf", 3)}, "65", first="65")
    places = {("a.pdf", 3)}
    assert find_mistakes(question, "65 per cent.\nHigh scenario: 92 per cent.", places) == []
    assert find_mistakes(question, "92 per cent.\nReference scenario: 65 per cent.", places)


def test_errors_are_explained_in_simple_words():
    def explain_error(kind, status, body, service):
        response = httpx.Response(
            status, json=body, request=httpx.Request("POST", "https://example.com")
        )
        details = body.get("error") if isinstance(body, dict) else body
        return explain(kind("x", response=response, body=details), SERVICES[service])

    limit = openai.RateLimitError
    assert "OPENAI_API_KEY" in explain_error(openai.AuthenticationError, 401, {}, "openai")
    assert "credit" in explain_error(limit, 429, {"error": {"code": "insufficient_quota"}}, "openai")
    # Google puts its errors in a list.
    wrong_key = [{"error": {"message": "Please pass a valid API key"}}]
    assert "GEMINI_API_KEY" in explain_error(openai.BadRequestError, 400, wrong_key, "gemini")
    assert "tomorrow" in explain_error(limit, 429, [{"error": {"code": 429}}], "gemini")


@pytest.fixture
def no_key_file(monkeypatch, tmp_path):
    """Hide the real .env file and keys, so the tests never use them."""
    monkeypatch.setattr(ai_service, "KEY_FILE", tmp_path / ".env")
    for name in ("AI_SERVICE", "GEMINI_API_KEY", "OPENAI_API_KEY"):
        # Setting first makes pytest put the old value back at the end.
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    return tmp_path / ".env"


@pytest.mark.parametrize("choice, address", [
    ("gemini", "googleapis.com"),
    ("openai", "api.openai.com"),
])
def test_one_line_in_env_changes_the_service(no_key_file, choice, address):
    no_key_file.write_text(f"AI_SERVICE={choice}\nGEMINI_API_KEY=g\nOPENAI_API_KEY=o\n")
    service = choose_service()
    client = make_client(service)
    assert address in str(client.base_url)
    assert client.api_key == choice[0]


def test_missing_settings_are_explained(no_key_file):
    with pytest.raises(SetupError, match="AI_SERVICE"):
        choose_service()
    no_key_file.write_text("AI_SERVICE=gemini\nGEMINI_API_KEY=\n")
    with pytest.raises(SetupError, match="GEMINI_API_KEY"):
        make_client(choose_service())
