"""Tests of the chat app and the daily limit. Free: the agents are pretend."""

import json
from pathlib import Path

import httpx
import openai
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from energy import ask, daily_limit
from energy.ai_service import SERVICES, SetupError
from energy.documents import REPORTS
from energy.read_pdfs import Piece
from energy.report_agent import Reply

APP = Path(__file__).resolve().parent.parent / "app.py"
REPORT = REPORTS["ieso_apo_2026.pdf"]
PIECE = Piece("a", REPORT.file_name, REPORT.title, REPORT.url, 3, "", "text")


class FakeSupervisor:
    service = SERVICES["gemini"]

    def __init__(self):
        self.asked = []
        self.error = None

    def ask(self, question):
        self.asked.append(question)
        if self.error:
            raise self.error
        return "qa", Reply("It costs $5 to $7. [1]\nSecond line. [1]", [PIECE])


@pytest.fixture(autouse=True)
def fresh(monkeypatch, tmp_path):
    monkeypatch.setattr(daily_limit, "COUNT_FILE", tmp_path / "count.json")
    monkeypatch.setenv("DAILY_QUESTIONS", "2")
    st.cache_resource.clear()


@pytest.fixture
def supervisor(monkeypatch):
    fake = FakeSupervisor()
    monkeypatch.setattr(ask, "load_supervisor", lambda: fake)
    return fake


def open_app():
    app = AppTest.from_file(str(APP), default_timeout=30).run()
    assert not app.exception
    return app


def all_text(app):
    return "\n".join(part.value for part in app.markdown)


def test_answer_shows_document_page_and_link(supervisor):
    app = open_app()
    app.chat_input[0].set_value("How much?").run()
    text = all_text(app)
    assert f"[\\[1\\]]({REPORT.url}#page=3)" in text
    assert f"[{REPORT.title}, page 3]({REPORT.url}#page=3)" in text
    assert "\\$5 to \\$7" in text  # not a math formula
    assert app.metric[0].value == "1 of 2"


def test_example_is_asked_once(supervisor):
    app = open_app()
    app.button[1].click().run()
    app.run()
    assert len(supervisor.asked) == 1


def test_limit_stops_the_questions(supervisor):
    app = open_app()
    for _ in range(2):
        app.chat_input[0].set_value("How much?").run()
    assert app.chat_input[0].disabled
    assert "no questions left" in app.info[0].value
    # A second tab that was already open cannot ask either.
    assert daily_limit.use_question() is False


def test_full_limit_in_another_tab(supervisor):
    app = open_app()
    daily_limit.use_question()
    daily_limit.use_question()
    app.chat_input[0].set_value("How much?").run()
    assert supervisor.asked == []
    assert "no questions left" in app.error[0].value


def test_ai_problem_is_explained_and_the_chat_goes_on(supervisor):
    supervisor.error = openai.APIConnectionError(request=httpx.Request("POST", "https://x.test"))
    app = open_app()
    app.chat_input[0].set_value("How much?").run()
    assert "Could not reach Google Gemini" in app.error[0].value
    assert not app.chat_input[0].disabled


def test_missing_setup_is_explained(monkeypatch):
    def fail():
        raise SetupError("There is no key yet.")

    monkeypatch.setattr(ask, "load_supervisor", fail)
    app = open_app()
    assert "There is no key yet" in app.error[0].value.replace("\\", "")
    assert not app.chat_input


def test_new_day_starts_again():
    daily_limit.COUNT_FILE.write_text(json.dumps({"day": "2020-01-01", "asked": 2}))
    assert daily_limit.questions_left() == 2


def test_limit_must_be_a_number(monkeypatch):
    monkeypatch.setenv("DAILY_QUESTIONS", "many")
    with pytest.raises(SetupError):
        daily_limit.get_limit()
