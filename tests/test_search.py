"""These tests make a small PDF, so they work without the real reports."""

import chromadb
import pytest
from fpdf import FPDF

from energy import documents
from energy.build_index import save_pieces
from energy.download import download
from energy.read_pdfs import OVERLAP, WORDS_PER_PIECE, Piece, read_pdf, split_words
from energy.search import Searcher, get_keywords, join_rankings, look_for_reasons, named_reports, newest_first

PAGES = [
    "Battery storage projects will add 2,500 MW of capacity.",
    "",  # a page with no text, like a page that is only an image
    "More electric cars on the road will raise power use in homes at night.",
    "The Pickering nuclear station will be refurbished.",
]


class KeepOrder:
    """A stand-in for the re-ranking model that changes nothing."""

    def score(self, question, texts):
        return [-place for place in range(len(texts))]


WORDS = "More words make this part long enough to be a piece of its own in the search index. " * 2

# Like the real 2026 outlook: the high-demand number is on the page after its heading.
SCENARIO_PAGES = [
    "2.3 Scenarios 2\n2.3.1 Reference Scenario 2\n2.3.2 High-Demand Scenario 2\n"
    "2.3.3 Low-Demand Scenario 3",
    f"2.3 Scenarios\n2.3.1 Reference Scenario\nDemand grows 65 per cent. {WORDS}\n"
    f"1. Reference Scenario that is only an item in a list\n"
    f"2.3.2 High-Demand Scenario\nMany new factories open. {WORDS}",
    f"Demand grows to 297 TWh. {WORDS}\n2.3.3 Low-Demand Scenario\nDemand is low. {WORDS}",
]


@pytest.fixture
def document(tmp_path, monkeypatch):
    return make_document(tmp_path, monkeypatch, PAGES)


def make_document(tmp_path, monkeypatch, pages):
    monkeypatch.setattr(documents, "DATA_DIR", tmp_path)
    document = documents.Document("test.pdf", "Test Outlook 2026", "https://example.com/t.pdf")
    document.path.parent.mkdir()
    pdf = FPDF()
    pdf.set_font("Helvetica", size=12)
    for text in pages:
        pdf.add_page()
        if text:
            pdf.multi_cell(0, 8, text)
    pdf.output(str(document.path))
    return document


@pytest.fixture
def searcher(document, tmp_path):
    pieces, _ = read_pdf(document)
    client = chromadb.PersistentClient(path=str(tmp_path / "index"))
    save_pieces(client, pieces)
    save_pieces(client, pieces)  # building twice must not make copies
    return Searcher(client, KeepOrder())


def test_pages_keep_their_real_numbers(document):
    pieces, empty_pages = read_pdf(document)
    assert [piece.page for piece in pieces] == [1, 3, 4]
    assert empty_pages == [2]
    assert pieces[1].link == "https://example.com/t.pdf#page=3"


def test_pieces_remember_their_heading_on_the_next_page(tmp_path, monkeypatch):
    pieces, _ = read_pdf(make_document(tmp_path, monkeypatch, SCENARIO_PAGES))
    assert [(piece.page, piece.section) for piece in pieces if piece.page > 1] == [
        (2, "2.3 Scenarios > 2.3.1 Reference Scenario"),
        (2, "2.3 Scenarios > 2.3.2 High-Demand Scenario"),
        (3, "2.3 Scenarios > 2.3.2 High-Demand Scenario"),
        (3, "2.3 Scenarios > 2.3.3 Low-Demand Scenario"),
    ]


def test_main_forecast_comes_before_a_scenario(tmp_path, monkeypatch):
    pieces, _ = read_pdf(make_document(tmp_path, monkeypatch, SCENARIO_PAGES))
    client = chromadb.PersistentClient(path=str(tmp_path / "index"))
    save_pieces(client, pieces)
    searcher = Searcher(client, KeepOrder())
    high = next(piece for piece in pieces if "297" in piece.text)
    reference = next(piece for piece in pieces if "65 per cent" in piece.text)
    assert searcher.add_main_forecast("297 TWh", [high]) == [reference, high]
    assert searcher.add_main_forecast("297 TWh", [high, reference]) == [reference, high]


def test_year_of_an_outlook_chooses_the_reports():
    titles = {"Annual Outlook 2025", "Annual Outlook 2026", "Reliability Outlook, December 2026"}
    assert named_reports("Growth by 2050 in the 2025 outlook?", titles) == {"Annual Outlook 2025"}
    assert len(named_reports("What does the 2026 outlook say?", titles)) == 2
    assert named_reports("How many EVs in 2025?", titles) == titles
    assert named_reports("What does the 2019 outlook say?", titles) == titles


def test_split_keeps_every_word_and_overlaps():
    words = [str(n) for n in range(WORDS_PER_PIECE * 2)]
    pieces = [piece.split() for piece in split_words(words)]
    assert pieces[0][-OVERLAP:] == pieces[1][:OVERLAP]
    assert set(sum(pieces, [])) == set(words)
    assert all(len(piece) <= WORDS_PER_PIECE for piece in pieces)
    assert split_words([]) == []


def test_keywords_are_simple():
    assert get_keywords("What are the Batteries' 2,500 MW?") == ["battery", "2500", "mw"]


def test_joined_ranking_prefers_pieces_in_both_lists():
    assert join_rankings([["a", "b"], ["b", "c"]])[0] == "b"


def test_first_place_beats_average_places_in_both_lists():
    keyword = ["best"] + [f"k{n}" for n in range(20)] + ["average"]
    meaning = [f"m{n}" for n in range(20)] + ["average"]
    ranking = join_rankings([keyword, meaning])
    assert ranking.index("best") < ranking.index("average")


def test_keyword_search_finds_exact_words(searcher):
    assert len(searcher.ids) == 3
    ids = searcher.by_keyword("2500 MW")
    assert [searcher.pieces[i].page for i in ids] == [1]
    assert searcher.by_keyword("unicorn") == []


def test_meaning_search_finds_different_words(searcher):
    question = "EV charging demand"
    assert searcher.by_keyword(question) == []  # none of these words are in the PDF
    assert searcher.search(question)[0].piece.page == 3


def test_result_says_how_it_was_found(searcher):
    result = searcher.search("Pickering nuclear")[0]
    assert result.piece.page == 4
    assert result.found_by == "keyword + meaning"
    assert searcher.search("  ") == []


def test_reranking_puts_the_best_score_first(searcher):
    class LikesCars:
        def score(self, question, texts):
            return ["electric cars" in text for text in texts]

    question = "Pickering nuclear"
    searcher.reranker = LikesCars()
    assert searcher.search(question)[0].piece.page == 3
    assert searcher.search(question, rerank=False)[0].piece.page == 4


def test_web_page_is_not_saved_as_a_pdf(document, monkeypatch):
    class ErrorPage:
        content = b"<html>Sorry</html>"

        def raise_for_status(self):
            pass

    monkeypatch.setattr("energy.download.requests.get", lambda *args, **kwargs: ErrorPage())
    before = document.path.read_bytes()
    with pytest.raises(ValueError):
        download(document)
    assert document.path.read_bytes() == before


def test_newest_report_comes_first_if_it_is_almost_as_good():
    def piece(name):
        return Piece(name, f"{name}.pdf", "", "", 1, "", "")

    old, plan, new = piece("ieso_apo_2024"), piece("ontario_energy_plan_2025"), piece("ieso_apo_2026")
    ranking = [old, plan, new]
    good = {old.id: 5, plan.id: 4, new.id: 3}
    # The plan has no newer edition, so it keeps its place.
    assert newest_first(ranking, good) == [new, plan, old]
    assert newest_first(ranking, good | {new.id: -5}) == ranking


def test_search_can_look_in_chosen_files_only(searcher):
    assert searcher.search("Pickering", files={"other.pdf"}) == []
    assert searcher.search("Pickering", files={"test.pdf"})[0].piece.page == 4


def test_main_forecast_comes_before_a_scenario_that_is_almost_as_good():
    def piece(name, section):
        return Piece(name, "ieso_apo_2026.pdf", "", "", 1, section, "")

    high, main = piece("a", "2.3.2 High-Demand Scenario"), piece("b", "2.3 Demand Forecast")
    assert newest_first([high, main], {"a": 5, "b": 4}) == [main, high]
    assert newest_first([high, main], {"a": 5, "b": 4}, by_scenario=False) == [high, main]
    assert newest_first([high, main], {"a": 5, "b": 1}) == [high, main]


def test_why_is_searched_as_driven_by():
    assert look_for_reasons("Why is demand growing?") == "demand growth driven by"
    assert look_for_reasons("the reasons for demand growth") == "demand growth driven by"
    assert look_for_reasons("How much storage?") == "How much storage?"
