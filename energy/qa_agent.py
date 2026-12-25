"""The Q&A agent: answers one question from the best pages."""

from energy.documents import REPORT_YEARS, REPORTS
from energy.read_pdfs import Piece
from energy.report_agent import ReportAgent

# How many of the best pieces the agent reads for each question.
PIECES_TO_READ = 8
# If the question names no year, the best pieces of the newest IESO reports are always read too.
# Without this, good pages of older reports can push them out.
NEWEST_PIECES = 5


class QAAgent(ReportAgent):
    instructions = """
Your job: answer the question.
- Write 1 to 4 short statements.
- If the question names one report, use only that report.
- If the question asks why, give the main reasons, and not only one sector or scenario.
- If the question names no report or year, use the newest report that answers it, and say
  which report that is. Add an older report only if it has something the newest does not.
- If reports from different years disagree, give each number with its report.
- If the question is only a few words, tell the reader what the sources say about them."""

    def find_pieces(self, question: str) -> tuple[list[Piece], str]:
        results = self.searcher.search(question, limit=PIECES_TO_READ)
        pieces = [result.piece for result in results]
        if not any(str(year) in question for year in REPORT_YEARS):
            newest = {
                name for name, report in REPORTS.items()
                if report.year == REPORT_YEARS[-1] and report.series != "plan"
            }
            more = self.searcher.search(question, limit=NEWEST_PIECES, files=newest)
            pieces += [result.piece for result in more if result.piece not in pieces]
        return self.searcher.add_main_forecast(question, pieces), ""
