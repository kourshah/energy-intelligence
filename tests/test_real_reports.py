"""Ask real questions and check that the right report and page is in the top 5.

These tests need the search index. Without it, they are skipped.
"""

import pytest
from chromadb.errors import NotFoundError

from energy.documents import INDEX_DIR
from energy.search import Searcher

# question, and the (file, page) places that contain the answer
QUESTIONS = [
    ("How much will electricity demand grow by 2050 in the 2026 outlook?", {("ieso_apo_2026.pdf", 3), ("ieso_apo_2026.pdf", 18)}),
    ("How much will electricity demand grow by 2050 in the 2025 outlook?", {("ieso_apo_2025.pdf", 3), ("ieso_apo_2025.pdf", 16)}),
    ("What is the reserve margin requirement in the 2024 outlook?", {("ieso_apo_2024.pdf", 47), ("ieso_apo_2024.pdf", 48)}),
    ("Can my power be cut off in winter if I cannot pay?", {("ontario_energy_plan_2025.pdf", 16)}),
    ("lithium refinery Thunder Bay", {("ieso_apo_2026.pdf", 58)}),
    ("new power line between Wawa and Porcupine", {("ontario_energy_plan_2025.pdf", 73)}),
    ("Which months does the December 2025 Reliability Outlook cover?", {("ieso_reliability_2025_12.pdf", 1), ("ieso_reliability_2025_12.pdf", 2)}),
    ("Where is the first small modular reactor being built?", {("ontario_energy_plan_2025.pdf", 47)}),
    ("Is winter 2027 a good time to plan outages?", {("ieso_reliability_2026_12.pdf", 3)}),
    ("How many EVs will be on the road by 2030?", {("ontario_energy_plan_2025.pdf", 81)}),
    ("Volkswagen battery factory", {("ieso_apo_2024.pdf", 23)}),
    pytest.param(
        "What share of homes are heated with natural gas?",
        {("ontario_energy_plan_2025.pdf", 11)},
        marks=pytest.mark.xfail(reason="known miss: the right page is only about 11th"),
    ),
    ("297 TWh", {("ieso_apo_2026.pdf", 19), ("ieso_demand_2026.pdf", 28)}),
    ("What is the difference between capacity and energy?", {("ontario_energy_plan_2025.pdf", 21)}),
    ("How many electric trucks will there be in 2050 in the 2025 outlook?", {("ieso_apo_2025.pdf", 25)}),
]


@pytest.fixture(scope="module")
def searcher():
    if not INDEX_DIR.exists():
        pytest.skip("no search index: run python -m energy.build_index")
    try:
        return Searcher()
    except NotFoundError:
        pytest.skip("no search index: run python -m energy.build_index")


@pytest.mark.parametrize("question, answer_places", QUESTIONS)
def test_right_page_is_in_top_five(searcher, question, answer_places):
    found = {(r.piece.file_name, r.piece.page) for r in searcher.search(question)}
    assert found & answer_places, found
