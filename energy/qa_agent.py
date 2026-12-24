"""The Q&A agent: answers one question from the best pages."""

from energy.read_pdfs import Piece
from energy.report_agent import ReportAgent

# How many of the best pieces the agent reads for each question.
PIECES_TO_READ = 8


class QAAgent(ReportAgent):
    instructions = """
Your job: answer the question.
- Write 1 to 4 short statements.
- If the question names one report, use only that report.
- If the question names no report or year, use the newest report that answers it, and say
  which report that is. Add an older report only if it has something the newest does not.
- If reports from different years disagree, give each number with its report.
- If the question is only a few words, tell the reader what the sources say about them."""

    def find_pieces(self, question: str) -> tuple[list[Piece], str]:
        results = self.searcher.search(question, limit=PIECES_TO_READ)
        pieces = [result.piece for result in results]
        return self.searcher.add_main_forecast(question, pieces), ""
