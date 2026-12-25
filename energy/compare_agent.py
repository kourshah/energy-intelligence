"""The Compare agent: how the reports of different years differ, or how two things differ."""

import re

from energy.documents import REPORT_YEARS, REPORTS, Document
from energy.read_pdfs import Piece
from energy.report_agent import Draft, ReportAgent
from energy.summarize_agent import missing_year

# Each year gets the same number of pieces, so no year is left out.
PIECES_PER_YEAR = 6
# The summary of a report often says what changed since the last one, so it gets extra places.
SUMMARY_PIECES_PER_YEAR = 2
PIECES_FOR_THINGS = 12
# The answer often says why demand grows, also when nobody asked. So for these topics the agent
# also reads the pages with the reasons. Else it takes them from a page about something else.
DEMAND = re.compile(r"((electricity|energy|net|annual) )*demand( (forecasts?|growth))*")
REASONS = "Why is electricity demand growing?"
REASON_PIECES_PER_YEAR = 4
# What the outlooks name as the main causes of growth. A sentence with 3 of them is the full list.
MAIN_CAUSES = [
    r"electric[- ]vehicle|\bev\b", r"data cent", r"population", r"electrification",
    r"industr|econom",
]
ONE_SCENARIO = re.compile(r"\b(high|low)[- ](electricity )?demand")

# A report named by its year, such as "2025 outlook" or "2024 APO".
NAMED_YEAR = re.compile(r"\b(20\d\d) (?:\w+ ){0,2}(?:outlook|apo|report)")
# These words say that reports are compared, and not two things such as wind and solar.
OVER_TIME = re.compile(
    r"\b(chang\w*|trends?|over time|outlooks?|apos?|reports?|plans?|years?|previous|since)\b"
)
# Words about comparing do not help the search, so they are taken out.
COMPARE_WORDS = re.compile(
    r"\b(compare[ds]?|comparing|comparison|differen\w+|differ|versus|vs|chang\w*|between|from|"
    r"to|over time|trends?|since|previous|last|years?|"
    r"what|how|did|does|do|is|are|was|were|has|have|the|a|in|of|on|and|with|me|show|tell|ontario|"
    r"ieso|new|newest|latest|two|three|all|main|things?|energy plan|energy for generations|"
    r"(?:annual |planning |reliability )*(?:outlooks?|apos?)|reports?|20(?:24|25|26))\b"
)


def choose_groups(question: str) -> dict[str, list[Document]]:
    """Return the reports to compare, by year. Empty means: compare things, not reports."""
    text = question.lower()
    years = sorted({y for y in REPORT_YEARS if re.search(rf"\b{y}\b", text)})
    if not years and not OVER_TIME.search(text):
        return {}
    series = {"reliability"} if "reliability outlook" in text else {"outlook", "demand"}
    available = sorted({d.year for d in REPORTS.values() if d.series in series})
    plan = bool(re.search(r"energy plan|energy for generations", text))
    if plan:
        years = years or available[-1:]
    elif len(years) >= 2:  # "from 2024 to 2026" also needs 2025
        years = [y for y in available if years[0] <= y <= years[-1]]
    elif len(years) == 1:  # one year is compared with the report before it
        older = [y for y in available if y < years[0]]
        years = older[-1:] + years if older else available[:2]
    elif re.search(r"\b(last|previous|latest two)\b", text):
        years = available[-2:]
    else:
        years = available
    groups = {
        str(year): [d for d in REPORTS.values() if d.series in series and d.year == year]
        for year in years
    }
    if plan:
        groups["plan"] = [d for d in REPORTS.values() if d.series == "plan"]
    return groups


def find_wrong_years(draft: Draft, pieces: list[Piece]) -> list[str]:
    """A statement about "the 2025 outlook" must have a 2025 report as a source, or a newer
    report that writes about the 2025 outlook itself."""
    problems = []
    for statement in draft.statements:
        named = set(NAMED_YEAR.findall(statement.text.lower()))
        sources = [pieces[n - 1] for n in statement.sources]
        cited = {str(REPORTS[p.file_name].year) for p in sources if p.file_name in REPORTS}
        for piece in sources:
            cited |= set(NAMED_YEAR.findall(piece.text.lower()))
        for year in sorted(named - cited):
            if int(year) in REPORT_YEARS:
                problems.append(f'Add a source from {year}, or remove {year}, in: "{statement.text}"')
    return problems


def find_growth_reasons(pieces: list[Piece]) -> dict[str, int]:
    """For each year, the number of the first source that says what makes demand grow.

    It must be about the main forecast, so a sentence about one high or low scenario, or about
    one sector, does not count.
    """
    reasons = {}
    for number, piece in enumerate(pieces, start=1):
        report = REPORTS.get(piece.file_name)
        if not report or report.series == "plan" or str(report.year) in reasons:
            continue
        for sentence in re.split(r"(?<=\.) (?=[A-Z])", piece.text):
            _, driven_by, causes = sentence.lower().partition("driven ")
            count = sum(bool(re.search(cause, causes)) for cause in MAIN_CAUSES)
            if driven_by and count >= 3 and not ONE_SCENARIO.search(sentence.lower()):
                reasons[str(report.year)] = number
                break
    return reasons


def find_one_sided_drivers(draft: Draft, pieces: list[Piece]) -> list[str]:
    """If the answer says why demand grows, it must do so for the main forecast of every report."""
    main, other = set(), {}
    for statement in draft.statements:
        text = statement.text.lower()
        year = re.match(r"20\d\d", text)
        if not year or not re.search(r"\bdriv(en|ers?)\b", text):
            continue
        if ONE_SCENARIO.search(text):
            other.setdefault(year[0], statement.text)
        else:
            main.add(year[0])
    if not main and not other:
        return []
    gaps = [
        f"The answer has no drivers for the main forecast of the {year} report. Source {number} "
        f'has them. Add them to the main {year} statement, with "driven by" and source {number}.'
        for year, number in find_growth_reasons(pieces).items()
        if year not in main
    ]
    return gaps or [
        f'This has the drivers of a high or low scenario only. Give the main drivers of the {year} '
        f'report first, or remove it: "{text}"'
        for year, text in other.items()
        if year not in main
    ]


def unused_years(used: list[Piece], pieces: list[Piece]) -> list[int]:
    """The years of the outlooks that were read but are not in the answer."""
    def years(some: list[Piece]) -> set[int]:
        reports = [REPORTS[piece.file_name] for piece in some if piece.file_name in REPORTS]
        return {report.year for report in reports if report.series != "plan"}

    return sorted(years(pieces) - years(used))


class CompareAgent(ReportAgent):
    instructions = """
Your job: compare.
- If you compare reports from different years, write 1 or 2 statements for each report, oldest
  first, and begin each one with the report's year, such as "2024 outlook:".
- If you compare two things, write 1 or 2 statements for each thing, from the newest report.
- If the question asks for reasons or drivers, name the drivers each report gives. Do not leave
  out a big one, such as data centres or electric vehicles, that only one report stresses.
- If you say what makes demand grow in one report, say it for the main forecast of every report.
- Never set the drivers of a high-demand or low-demand scenario beside the main forecast of
  another report. Use the drivers of the reference scenario, or of all scenarios together.
- Then write 1 to 3 statements on what is different and what stayed the same. Begin the first
  one with "What changed:" or "Difference:", and give it sources from both sides.
- Do not calculate the size of a difference. Give both numbers instead.
- Compare the same scenario on both sides. If only one report has scenarios, compare its
  reference scenario with the other report's forecast.
- Do not give a reason for a change unless a source gives it.
- Only say that a report leaves something out as "the pages I read do not mention it"."""

    def find_pieces(self, question: str) -> tuple[list[Piece], str]:
        if year := missing_year(question):
            years = ", ".join(map(str, REPORT_YEARS))
            return [], f"I do not have a report from {year}. I have reports from {years}."
        topic = " ".join(COMPARE_WORDS.sub(" ", question.lower()).split()).strip(" ?.")
        groups = choose_groups(question)
        if not groups:
            results = self.searcher.search(topic, limit=PIECES_FOR_THINGS)
            pieces = [result.piece for result in results]
            return self.searcher.add_main_forecast(topic, pieces), "Compare the two things."

        pieces = []
        for documents in groups.values():
            summary = self.read_summary(documents[0])
            if not topic:  # "What changed since the last outlook?"
                pieces += summary
                continue
            files = {document.file_name for document in documents}
            results = self.searcher.search(topic, limit=PIECES_PER_YEAR, files=files)
            found = self.searcher.add_main_forecast(topic, [result.piece for result in results])
            scores = self.searcher.reranker.score(topic, [piece.search_text for piece in summary])
            best = sorted(zip(scores, summary), key=lambda pair: pair[0], reverse=True)
            extra = [piece for _, piece in best[:SUMMARY_PIECES_PER_YEAR] if piece not in found]
            pieces += extra + found
            if DEMAND.fullmatch(topic):
                reasons = self.searcher.search(REASONS, limit=REASON_PIECES_PER_YEAR, files=files)
                pieces += [r.piece for r in reasons if r.piece not in pieces]
        titles = "; ".join(d.title for documents in groups.values() for d in documents)
        note = f"Compare these reports: {titles}."
        reasons = find_growth_reasons(pieces)
        about_reasons = "demand" in topic and re.search(r"reason|why|driv|cause", topic)
        if reasons and (DEMAND.fullmatch(topic) or about_reasons):
            places = ", ".join(f"source {number} for {year}" for year, number in reasons.items())
            note += (
                f"\nWhat makes demand grow is in: {places}. Give it in the statement about the "
                'main forecast of each report, with the words "driven by".'
            )
        return pieces, note

    def find_more_problems(self, draft: Draft, pieces: list[Piece]) -> list[str]:
        return find_wrong_years(draft, pieces)

    def find_gaps(self, draft: Draft, pieces: list[Piece]) -> list[str]:
        """Every year that is compared should be in the answer."""
        used = [pieces[n - 1] for statement in draft.statements for n in statement.sources]
        gaps = [
            f"The {year} sources are not used. Add what they say, if they say something about this."
            for year in unused_years(used, pieces)
        ]
        return gaps + find_one_sided_drivers(draft, pieces)

    def add_ending(self, text: str, used: list[Piece], pieces: list[Piece]) -> str:
        unused = unused_years(used, pieces)
        if not unused or "outlook:" not in text:
            return text
        return f"{text}\n(I also read {' and '.join(map(str, unused))} pages, but did not use them.)"
