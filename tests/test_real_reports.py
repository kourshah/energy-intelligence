"""Ask real questions and check that the agent gets the right report and page.

These tests need the search index. Without it, they are skipped.
"""

import re

import pytest
from chromadb.errors import NotFoundError

from energy.chart_agent import ChartAgent
from energy.compare_agent import CompareAgent, find_growth_reasons
from energy.documents import EXCEL_FILES, INDEX_DIR, REPORTS
from energy.excel_tables import read_tables
from energy.qa_agent import PIECES_TO_READ, QAAgent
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


@pytest.fixture(scope="module")
def tables():
    if not all(document.path.exists() for document in EXCEL_FILES):
        pytest.skip("no Excel files: run python -m energy.download")
    return read_tables()


def test_summary_pages_are_right(searcher):
    for report in REPORTS.values():
        first, last = report.summary_pages
        text = " ".join(
            piece.text for piece in searcher.pieces.values()
            if piece.file_name == report.file_name and first <= piece.page <= last
        )
        assert re.search("Executive Summary|Demand Forecast Summary|Reliability Outlook", text)
        assert "Table of Contents" not in text


def test_general_question_uses_the_newest_report(searcher):
    question = "Why is electricity demand growing?"
    pieces, _ = QAAgent(searcher, None, None).find_pieces(question)
    years = [REPORTS[p.file_name].year for p in pieces if "ieso" in p.file_name]
    assert years[0] == 2026
    assert years.count(2026) >= 5


def test_every_excel_table_is_complete(tables):
    assert len(tables) == 86
    for table in tables.values():
        assert table.rows, table.id
        for name, values in table.rows.items():
            assert len(values) == len(table.columns), table.id
            assert any(v is not None for v in values), (table.id, name)
            # This one is a share between 0 and 1, and has no unit.
            assert table.units[name] or table.id == "2025 Figure 23", (table.id, name)


def test_excel_numbers_match_the_pdf(tables):
    """The reports also write these numbers in their text."""
    def last(table, row):
        return round(tables[table].rows[row][-1])

    assert last("2024 Figure 2", "Total") == 245
    assert last("2026 Figure 1", "High-Demand Scenario") == 297
    nuclear = tables["2026 Figure 8"]
    shares = nuclear.rows["2026 Installed Capacity Percentages (%)"]
    assert round(shares[nuclear.columns.index("Nuclear")]) == 22


def test_every_excel_table_is_found_in_the_pdf(searcher, tables):
    """The page we show for a table must have its caption, and not be a contents page."""
    agent = ChartAgent(searcher, None, None, tables)
    for table in tables.values():
        source = agent.find_source(table)
        assert source.page > 12, table.id


def test_agents_read_the_main_reasons_for_growth(searcher):
    """Page 17 of the 2026 outlook names the reasons for all scenarios."""
    page = ("ieso_apo_2026.pdf", 17)
    for agent, question in [
        (QAAgent, "Why is electricity demand growing?"),
        (CompareAgent, "How did the reasons for demand growth change from 2024 to 2026?"),
        (CompareAgent, "Compare the demand forecast in the 2025 and 2026 outlooks"),
    ]:
        pieces, _ = agent(searcher, None, None).find_pieces(question)
        assert page in [(piece.file_name, piece.page) for piece in pieces]


def test_compare_knows_where_the_main_reasons_are(searcher):
    question = "How did the demand forecast change from 2024 to 2026?"
    pieces, note = CompareAgent(searcher, None, None).find_pieces(question)
    reasons = find_growth_reasons(pieces)
    assert list(reasons) == ["2024", "2025", "2026"]
    best = pieces[reasons["2026"] - 1]
    assert (best.file_name, best.page) == ("ieso_apo_2026.pdf", 17)
    assert f"source {reasons['2026']} for 2026" in note
