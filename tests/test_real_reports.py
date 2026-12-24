"""Ask real questions and check that the agent gets the right report and page.

These tests need the search index. Without it, they are skipped.
"""

import pytest
from chromadb.errors import NotFoundError

from energy.documents import INDEX_DIR
from energy.qa_agent import PIECES_TO_READ
from energy.questions import QUESTIONS
from energy.search import Searcher


@pytest.fixture(scope="module")
def searcher():
    if not INDEX_DIR.exists():
        pytest.skip("no search index: run python -m energy.build_index")
    try:
        return Searcher()
    except NotFoundError:
        pytest.skip("no search index: run python -m energy.build_index")


@pytest.mark.parametrize("question", QUESTIONS, ids=lambda q: q.question)
def test_agent_gets_the_right_page(searcher, question):
    results = searcher.search(question.question, limit=PIECES_TO_READ)
    found = {(r.piece.file_name, r.piece.page) for r in results}
    assert found & question.places, found


@pytest.mark.parametrize("question", QUESTIONS, ids=lambda q: q.question)
def test_facts_are_on_the_right_pages(searcher, question):
    """The facts we expect in an answer must really be in the reports."""
    text = " ".join(
        piece.text.lower()
        for piece in searcher.pieces.values()
        if (piece.file_name, piece.page) in question.places
    )
    for fact in question.facts:
        assert any(choice in text for choice in fact.split("|")), fact
