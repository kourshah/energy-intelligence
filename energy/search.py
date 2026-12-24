"""Search by keyword and by meaning. Run: python -m energy.search "your question" """

import re
import sys
from collections import defaultdict
from dataclasses import dataclass

from chromadb.errors import NotFoundError
from rank_bm25 import BM25Okapi

from energy.build_index import COLLECTION, open_database
from energy.documents import REPORT_YEARS, REPORTS
from energy.read_pdfs import Piece
from energy.rerank import Reranker

# How many results each search gives before the two lists are joined.
CANDIDATES = 30
# A lower value makes first place matter more. The usual value is 60, but then a page that
# is first by keyword can lose to pages that are only average in both searches.
RANK_CONSTANT = 5
# The re-ranking model counts double, but the first search still has a say. Alone, the model
# put the 2026 high-demand scenario far above the main 2026 forecast.
RERANK_WEIGHT = 2
# If a question names no year, a newer report goes before an older one. But only if the
# re-ranking model finds it almost as good: at most this many points below the best piece.
NEWEST_MARGIN = 3

COMMON_WORDS = set(
    "a an and are as at be by can did do does for from has have how in is it its many much "
    "of on or that the their there this to was were what when where which who why will with".split()
)

# Sections about one scenario, such as "2.3.2 High-Demand Scenario".
OTHER_SCENARIO = re.compile(r"\b(High|Low)-Demand Scenario\b")
MAIN_SCENARIO = re.compile(r"\bReference Scenario\b")


@dataclass(frozen=True)
class Result:
    piece: Piece
    found_by: str  # "keyword", "meaning" or "keyword + meaning"


def get_keywords(text: str) -> list[str]:
    """Make words simple: "Batteries, 2026" becomes ["battery", "2026"]."""
    keywords = []
    # Numbers such as 1,500 and 4.2 stay in one part.
    for word in re.findall(r"\d+(?:[.,]\d+)*|[^\W\d_]+", text.lower()):
        if word in COMMON_WORDS:
            continue
        if len(word) > 4 and word.endswith("ies"):
            word = word[:-3] + "y"
        elif len(word) > 2 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        keywords.append(word.replace(",", ""))
    return keywords


def join_rankings(rankings: list[list[str]], weights: list[int] | None = None) -> list[str]:
    """Join ranked lists (Reciprocal Rank Fusion). High places in both lists win."""
    scores = defaultdict(float)
    for ranking, weight in zip(rankings, weights or [1] * len(rankings)):
        for place, piece_id in enumerate(ranking, start=1):
            scores[piece_id] += weight / (RANK_CONSTANT + place)
    return sorted(scores, key=scores.get, reverse=True)


def named_reports(question: str, titles: set[str]) -> set[str]:
    """If the question names a report by its year ("the 2026 outlook"), return only the reports
    of that year. If not, return all reports.
    """
    if not re.search(r"\b(outlooks?|apos?)\b", question.lower()):
        return titles
    years = set(re.findall(r"\b20\d\d\b", question))
    return {title for title in titles if years & set(title.replace(",", "").split())} or titles


def newest_first(ranking: list[Piece], scores: dict[str, float]) -> list[Piece]:
    """Put good pieces of a newer report before those of the older reports it replaces.

    The outlooks and their demand reports are one family. The Ontario plan has only one
    edition, so its pieces keep their places.
    """
    ranking = list(ranking)
    for family in ({"outlook", "demand"}, {"reliability"}):
        places = [
            i
            for i, piece in enumerate(ranking)
            if piece.file_name in REPORTS and REPORTS[piece.file_name].series in family
        ]
        if not places:
            continue
        members = [ranking[i] for i in places]
        lowest = max(scores[piece.id] for piece in members) - NEWEST_MARGIN
        # Sorting keeps the old order for pieces of the same year.
        members.sort(
            key=lambda p: -REPORTS[p.file_name].year if scores[p.id] >= lowest else 0
        )
        for i, piece in zip(places, members):
            ranking[i] = piece
    return ranking


class Searcher:
    def __init__(self, client=None, reranker=None):
        self.reranker = reranker or Reranker()
        self.collection = (client or open_database()).get_collection(COLLECTION)
        saved = self.collection.get(include=["metadatas"])
        self.pieces = {
            piece_id: Piece(id=piece_id, **metadata)
            for piece_id, metadata in zip(saved["ids"], saved["metadatas"])
        }
        self.ids = list(self.pieces)
        self.words = [get_keywords(p.search_text) for p in self.pieces.values()]
        self.bm25 = BM25Okapi(self.words)
        self.titles = {piece.title for piece in self.pieces.values()}

    def choose_titles(self, question: str, files: set[str] | None) -> set[str]:
        """The reports to search: these files, or the ones the question names."""
        if files is None:
            return named_reports(question, self.titles)
        return {piece.title for piece in self.pieces.values() if piece.file_name in files}

    def by_keyword(self, question: str, files: set[str] | None = None) -> list[str]:
        keywords = get_keywords(question)
        scores = self.bm25.get_scores(keywords)
        titles = self.choose_titles(question, files)
        # Keep only pieces that really contain one of the words.
        matches = [
            i
            for i, words in enumerate(self.words)
            if not set(keywords).isdisjoint(words) and self.pieces[self.ids[i]].title in titles
        ]
        matches.sort(key=lambda i: scores[i], reverse=True)
        return [self.ids[i] for i in matches[:CANDIDATES]]

    def by_meaning(self, question: str, files: set[str] | None = None) -> list[str]:
        titles = self.choose_titles(question, files)
        if not titles:
            return []
        found = self.collection.query(
            query_texts=[question],
            n_results=min(CANDIDATES, len(self.ids)),
            where={"title": {"$in": sorted(titles)}},
            include=[],
        )
        return found["ids"][0]

    def rerank(self, question: str, piece_ids: list[str]) -> list[str]:
        """Read every piece again with the re-ranking model, and improve the order."""
        texts = [self.pieces[piece_id].search_text for piece_id in piece_ids]
        scores = dict(zip(piece_ids, self.reranker.score(question, texts)))
        model_order = sorted(piece_ids, key=scores.get, reverse=True)
        ranking = join_rankings([piece_ids, model_order], [1, RERANK_WEIGHT])
        if any(str(year) in question for year in REPORT_YEARS):
            return ranking
        pieces = newest_first([self.pieces[piece_id] for piece_id in ranking], scores)
        return [piece.id for piece in pieces]

    def search(
        self,
        question: str,
        limit: int = 5,
        rerank: bool = True,
        files: set[str] | None = None,
    ) -> list[Result]:
        """Find the best pieces. With files, look only in those reports."""
        if not question.strip():
            return []
        keyword_ids = self.by_keyword(question, files)
        meaning_ids = self.by_meaning(question, files)
        ranking = join_rankings([keyword_ids, meaning_ids])
        if rerank:
            ranking = self.rerank(question, ranking)
        results = []
        for piece_id in ranking[:limit]:
            found_by = []
            if piece_id in keyword_ids:
                found_by.append("keyword")
            if piece_id in meaning_ids:
                found_by.append("meaning")
            results.append(Result(self.pieces[piece_id], " + ".join(found_by)))
        return results

    def add_main_forecast(self, question: str, pieces: list[Piece]) -> list[Piece]:
        """Put the main forecast before a high or low scenario of the same report.

        A scenario alone is misleading, because it looks like the only forecast.
        """
        complete = []
        for piece in pieces:
            if OTHER_SCENARIO.search(piece.section) and not any(
                p.file_name == piece.file_name and MAIN_SCENARIO.search(p.section)
                for p in complete
            ):
                main = [
                    p
                    for p in self.pieces.values()
                    if p.file_name == piece.file_name and MAIN_SCENARIO.search(p.section)
                ]
                if main:
                    scores = self.reranker.score(question, [p.search_text for p in main])
                    complete.append(max(zip(scores, main), key=lambda pair: pair[0])[1])
            if piece not in complete:
                complete.append(piece)
        return complete


def main() -> int:
    # Some Windows terminals cannot print every character in the reports.
    sys.stdout.reconfigure(errors="replace")
    question = " ".join(sys.argv[1:])
    if not question.strip():
        print('Type a question, like this: python -m energy.search "battery storage"')
        return 1
    try:
        searcher = Searcher()
    except NotFoundError:
        print("The search index is missing or old. Run this first: python -m energy.build_index")
        return 1

    for number, result in enumerate(searcher.search(question), start=1):
        piece = result.piece
        print(f"\n{number}. {piece.title}, page {piece.page} (found by {result.found_by})")
        print(f"   {piece.link}")
        print(f"   {piece.text[:300]}...")
    return 0


if __name__ == "__main__":
    sys.exit(main())
