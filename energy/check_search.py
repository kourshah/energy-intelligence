"""Compare search before and after re-ranking.

All test questions:  python -m energy.check_search
One question:        python -m energy.check_search "Why is electricity demand growing?"
"""

import sys

from chromadb.errors import NotFoundError

from energy.qa_agent import PIECES_TO_READ
from energy.questions import QUESTIONS, Question
from energy.search import Result, Searcher

LOOK_AT = 20


def right_place(results: list[Result], question: Question) -> int | None:
    """Return the place (1 is best) of the first result from a right page."""
    for place, result in enumerate(results, start=1):
        if (result.piece.file_name, result.piece.page) in question.places:
            return place
    return None


def show_one(searcher: Searcher, question: str) -> None:
    for title, rerank in [("BEFORE re-ranking", False), ("AFTER re-ranking", True)]:
        print(f"\n{title}")
        for number, result in enumerate(searcher.search(question, rerank=rerank), start=1):
            piece = result.piece
            print(f"\n{number}. {piece.title}, page {piece.page}")
            print(f"   {piece.text[:200]}...")


def show_all(searcher: Searcher) -> None:
    print("Place of the right page (1 is best, - is not in the first 20)\n")
    print("Before  After  Question")
    places = {False: [], True: []}
    for question in QUESTIONS:
        for rerank in (False, True):
            results = searcher.search(question.question, limit=LOOK_AT, rerank=rerank)
            places[rerank].append(right_place(results, question))
        before, after = places[False][-1], places[True][-1]
        print(f"{before or '-':>6}  {after or '-':>5}  {question.question}")

    print()
    for name, rerank in [("Before", False), ("After", True)]:
        found = [place for place in places[rerank] if place]
        print(f"{name}, right page found (of {len(QUESTIONS)} questions):")
        for limit in (1, 5, PIECES_TO_READ):
            print(f"  in the top {limit}: {sum(place <= limit for place in found)}")


def main() -> int:
    sys.stdout.reconfigure(errors="replace")
    try:
        searcher = Searcher()
    except NotFoundError:
        print("The search index is missing or old. Run this first: python -m energy.build_index")
        return 1
    question = " ".join(sys.argv[1:]).strip()
    if question:
        show_one(searcher, question)
    else:
        show_all(searcher)
    return 0


if __name__ == "__main__":
    sys.exit(main())
