"""The Summarize agent: a whole report, or one topic."""

import re

from energy.documents import REPORT_YEARS, REPORTS, Document
from energy.read_pdfs import Piece
from energy.report_agent import ReportAgent

# A summary needs more to read than one answer.
PIECES_TO_READ = 14

# The words people use for each report. The order matters: the first match wins.
REPORT_NAMES = [
    ("plan", r"energy plan|energy for generations|integrated plan"),
    ("reliability", r"reliability outlooks?(?: (?:seasonal )?updates?)?"),
    ("demand", r"demand (?:forecast )?(?:modules?|details|reports?)"),
    ("outlook", r"(?:annual )?(?:planning )?outlooks?|apos?"),
]
# Words that do not name a topic. "Summarize the 2026 outlook for me" has no topic.
NOT_A_TOPIC = set(
    "summarize summarise summary summaries sum up short brief quick overview highlights key main "
    "important points point findings ideas report reports document documents pdf whole full "
    "entire everything all latest newest recent new current last please give me us you i want "
    "need write make a an the of in on for from about to and or what does do is are say says "
    "ieso ontario s annual planning can could would december january march april june its it "
    "this that simple words sentences bullet with".split()
)
YEAR = r"\b20\d\d\b"


def name_report(question: str) -> tuple[Document | None, str]:
    """Find the report a question names, and the topic that is left.

    "Summarize nuclear power in the 2026 outlook" gives the 2026 outlook and "nuclear power".
    Without a year, it is the newest report of that name.
    """
    report = None
    rest = question.lower()
    for series, pattern in REPORT_NAMES:
        if re.search(rf"\b(?:{pattern})\b", rest):
            rest = re.sub(rf"\b(?:{pattern})\b", " ", rest)
            years = [int(year) for year in re.findall(YEAR, question)]
            editions = [d for d in REPORTS.values() if d.series == series]
            named = [d for d in editions if d.year in years]
            report = max(named or editions, key=lambda d: d.year)
            break
    if report:
        rest = rest.replace(str(report.year), " ")
    topic = [word for word in re.findall(r"[\w-]+", rest) if word not in NOT_A_TOPIC]
    return report, " ".join(topic)


def missing_year(question: str) -> str | None:
    """Return the year of a report we do not have, as in "the 2019 outlook"."""
    match = re.search(r"\b(20\d\d) (?:\w+ ){0,3}(?:outlook|apo|plan|module)", question.lower())
    return match[1] if match and int(match[1]) not in REPORT_YEARS else None


class SummarizeAgent(ReportAgent):
    instructions = """
Your job: write a summary.
- Write 4 to 7 statements. Start with the main message.
- Cover different points. Do not say the same thing twice.
- Prefer the few numbers that matter most.
- If the sources come from more than one report, start with the newest and say which report
  each statement comes from."""

    def find_pieces(self, question: str) -> tuple[list[Piece], str]:
        if year := missing_year(question):
            years = ", ".join(map(str, REPORT_YEARS))
            return [], f"I do not have a report from {year}. I have reports from {years}."
        report, topic = name_report(question)
        if topic:
            files = {report.file_name} if report else None
            results = self.searcher.search(topic, limit=PIECES_TO_READ, files=files)
            pieces = [result.piece for result in results]
            if pieces:
                pieces = self.searcher.add_rest_of_section(pieces)
            return self.searcher.add_main_forecast(topic, pieces), f"Summarize only: {topic}."
        # No topic: use the pages where the report sums itself up.
        report = report or name_report("outlook")[0]
        return self.read_summary(report), f"Summarize this report: {report.title}."

    def add_ending(self, text: str, used: list[Piece], pieces: list[Piece]) -> str:
        """If it is a whole report, say which pages were read."""
        report = REPORTS[pieces[0].file_name]
        if pieces != self.read_summary(report):
            return text
        first, last = report.summary_pages
        return f"{text}\n(I read pages {first} to {last}, where the report gives its main points.)"
