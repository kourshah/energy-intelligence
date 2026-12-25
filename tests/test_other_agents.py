"""Tests of the Supervisor, Summarize, Compare and Chart agents. Free: the AI is pretend."""

import json
import re

import openpyxl
import pytest

from energy import draw as draw_module
from energy.ai_service import SERVICES
from energy.chart_agent import CONTRACT_NOTE, NO_CHART, ChartAgent
from energy.check_answers import find_mistakes
from energy.compare_agent import (
    REASONS,
    CompareAgent,
    choose_groups,
    find_growth_reasons,
    find_one_sided_drivers,
    find_wrong_years,
)
from energy.documents import EXCEL_FILES, REPORTS
from energy.excel_tables import Table, read_sheet
from energy.questions import MORE_QUESTIONS
from energy.read_pdfs import Piece
from energy.report_agent import NOT_CHECKED, Draft, has_wrong_reasons
from energy.search import Result
from energy.summarize_agent import SummarizeAgent, name_report
from energy.supervisor import Supervisor, choose_by_words


def make_piece(file_name, page, text):
    report = REPORTS[file_name]
    return Piece(f"{file_name}-{page}", file_name, report.title, report.url, page, "", text)


OLD = make_piece("ieso_apo_2025.pdf", 3, "Demand grows 75 per cent.")
NEW = make_piece("ieso_apo_2026.pdf", 3, "Demand grows 65 per cent.")
OLD_PAGE = make_piece("ieso_apo_2025.pdf", 40, "Batteries add 2,500 MW.")
NEW_PAGE = make_piece("ieso_apo_2026.pdf", 28, "Figure 5 | Installed Capacity")
PIECES = [OLD, NEW, OLD_PAGE, NEW_PAGE]


class FakeSearcher:
    def __init__(self):
        self.pieces = {piece.id: piece for piece in PIECES}
        self.reranker = self
        self.asked = []

    def score(self, question, texts):
        return [0] * len(texts)

    def search(self, question, limit, files=None):
        self.asked.append(question)
        return [Result(p, "keyword") for p in PIECES if files is None or p.file_name in files]

    def add_rest_of_section(self, pieces):
        return pieces

    def add_main_forecast(self, question, pieces):
        return pieces


def draft(*statements):
    statements = [{"text": text, "sources": sources} for text, sources in statements]
    return json.dumps({"answered": True, "statements": statements})


def plan(kind, *rows, years=(0, 0), answered=True):
    return json.dumps({
        "answered": answered, "kind": kind, "first_year": years[0], "last_year": years[1],
        "rows": [{"table": table, "row": row} for table, row in rows],
    })


# --- Supervisor ---


@pytest.mark.parametrize("question, agent", [
    ("How much battery storage is planned?", "qa"),
    ("How much will demand grow by 2050 in the 2026 outlook?", "qa"),
    ("Summarize the 2026 outlook", "summarize"),
    ("Compare wind and solar", "compare"),
    ("Draw a graph comparing the outlooks", "chart"),
    ("How did demand change from 2024 to 2026?", None),
    ("What is the difference between capacity and energy?", None),
    ("Summarize and compare the outlooks", None),
])
def test_clear_words_choose_the_agent(question, agent):
    assert choose_by_words(question) == agent


def test_supervisor_uses_the_ai_only_for_unclear_questions(make_client):
    client, requests = make_client('{"agent": "compare"}', draft(("Demand grows.", [1, 3])))
    agent, reply = Supervisor(FakeSearcher(), client, SERVICES["gemini"]).ask(
        "How did demand change?"
    )
    assert agent == "compare"
    assert reply.text.startswith("Demand grows. [1]")
    assert len(requests) == 2

    client, requests = make_client(draft(("Demand grows.", [1])))
    agent, _ = Supervisor(FakeSearcher(), client, SERVICES["gemini"]).ask("Why does demand grow?")
    assert (agent, len(requests)) == ("qa", 1)


# --- Summarize ---


@pytest.mark.parametrize("question, file_name, topic", [
    ("Summarize the 2025 outlook", "ieso_apo_2025.pdf", ""),
    ("Give me a short summary of the latest outlook, please", "ieso_apo_2026.pdf", ""),
    ("Summarize nuclear power in the 2025 outlook", "ieso_apo_2025.pdf", "nuclear power"),
    ("Summarize the December 2025 Reliability Outlook", "ieso_reliability_2025_12.pdf", ""),
    ("Summarize Ontario's energy plan", "ontario_energy_plan_2025.pdf", ""),
    ("Summarize what the reports say about data centres", None, "data centres"),
])
def test_summary_finds_the_report_and_topic(question, file_name, topic):
    report, found_topic = name_report(question)
    assert (report.file_name if report else None, found_topic) == (file_name, topic)


def test_summary_of_a_report_reads_its_own_summary(make_client):
    client, requests = make_client(draft(("Demand grows 65 per cent.", [1])))
    reply = SummarizeAgent(FakeSearcher(), client, SERVICES["gemini"]).ask("Summarize the outlook")
    assert reply.sources == [NEW]
    assert "pages 3 to 5" in reply.text
    assert "75 per cent" not in requests[0]["messages"][1]["content"]


def test_a_number_from_an_older_outlook_does_not_get_a_scenario(make_client):
    wrong = draft(("In the reference scenario, demand grows 75 per cent.", [1]))
    client, requests = make_client(wrong, wrong)
    reply = CompareAgent(FakeSearcher(), client, SERVICES["gemini"]).ask("Compare demand")
    assert reply.text == NOT_CHECKED
    assert "do not name a reference scenario" in requests[1]["messages"][1]["content"]


def test_missing_report_costs_nothing(make_client):
    client, requests = make_client()
    for agent in (SummarizeAgent, CompareAgent):
        reply = agent(FakeSearcher(), client, SERVICES["gemini"]).ask("Compare the 2019 outlook")
        assert "do not have a report from 2019" in reply.text
    assert requests == []


# --- Compare ---


@pytest.mark.parametrize("question, years", [
    ("How did demand change from 2024 to 2026?", ["2024", "2025", "2026"]),
    ("Compare the 2025 and 2026 outlooks", ["2025", "2026"]),
    ("What changed in the 2026 outlook?", ["2025", "2026"]),
    ("What changed since the last outlook?", ["2025", "2026"]),
    ("How did the outlooks change?", ["2024", "2025", "2026"]),
    ("Compare the 2026 outlook with the energy plan", ["2026", "plan"]),
    ("Compare wind and solar", []),
])
def test_compare_chooses_the_reports(question, years):
    assert list(choose_groups(question)) == years


def test_compare_reads_every_year_and_searches_without_compare_words(make_client):
    client, requests = make_client(draft(
        ("2025 outlook: demand grows 75 per cent.", [1]),
        ("2026 outlook: demand grows 65 per cent.", [3]),
    ))
    searcher = FakeSearcher()
    reply = CompareAgent(searcher, client, SERVICES["gemini"]).ask(
        "How did demand growth change from 2025 to 2026?"
    )
    assert searcher.asked == ["demand growth", REASONS] * 2
    assert reply.sources == [OLD, NEW]


def test_compare_needs_a_source_from_the_year_it_names(make_client):
    wrong = draft(("2026 outlook: demand grows.", [1]))  # source 1 is from 2025
    client, requests = make_client(wrong, wrong)
    reply = CompareAgent(FakeSearcher(), client, SERVICES["gemini"]).ask(
        "Compare demand in the 2025 and 2026 outlooks"
    )
    assert reply.text == NOT_CHECKED
    assert "Add a source from 2026" in requests[1]["messages"][1]["content"]


def test_a_newer_report_can_be_the_source_for_an_older_one():
    piece = make_piece("ieso_apo_2026.pdf", 3, "This is higher than the 60 per cent in the 2024 APO.")
    text = "2026 outlook: growth is higher than the 60 per cent in the 2024 outlook."
    assert find_wrong_years(Draft.model_validate_json(draft((text, [1]))), [piece]) == []


def test_compare_asks_once_more_for_a_year_it_left_out(make_client):
    only_new = draft(("2026 outlook: demand grows 65 per cent.", [3]))
    client, requests = make_client(only_new, only_new)
    reply = CompareAgent(FakeSearcher(), client, SERVICES["gemini"]).ask(
        "Compare demand in the 2025 and 2026 outlooks"
    )
    assert "The 2025 sources are not used" in requests[1]["messages"][1]["content"]
    assert reply.text.endswith("(I also read 2025 pages, but did not use them.)")


def test_check_finds_the_wrong_reasons_for_growth():
    """This answer gave the reasons for a lower forecast as reasons for growth."""
    question = next(q for q in MORE_QUESTIONS if q.lines)
    wrong = (
        "2024 outlook: Demand growth is driven primarily by economic and population growth.\n"
        "2026 outlook: The growth is due to economic impacts and a lower electric vehicle forecast."
    )
    mistakes = find_mistakes(question, wrong, question.places)
    assert mistakes[:2] == [
        'the "2025" line does not say: data cent',
        'the "2026" line does not say: data cent',
    ]
    assert "reasons for a lower forecast" in mistakes[2]


# From a real answer to "Compare the demand forecast in the 2025 and 2026 outlooks".
WRONG_REASONS = (
    "2026 outlook: Reference scenario demand reflects 65 per cent growth by 2050, driven by "
    "economic impacts, a lower electric vehicle forecast, and the success of enhanced energy "
    "efficiency measures."
)


@pytest.mark.parametrize("text, wrong", [
    (WRONG_REASONS, True),
    ("Demand growth in 2026 is due to a lower EV forecast.", True),
    ("Demand grows 65 per cent. This is driven by a lower electric vehicle forecast.", True),
    ("2026 outlook: The main drivers are economic impacts and energy efficiency.", True),
    ("The savings grow, driven by new energy efficiency programs.", False),
    ("Demand grows 65 per cent, lower than the 75 per cent in the 2025 outlook, due to economic "
     "impacts and a lower electric vehicle forecast.", False),
    ("The moderation in demand growth is attributable to geopolitical uncertainties.", False),
    ("Demand grows 75 per cent, driven by data centres and electric vehicle production.", False),
    ("Demand growth is driven by data centres, partly offset by energy efficiency.", False),
    ("Low-demand scenario: demand grows 38 per cent, reflecting lower electric vehicle adoption.",
     False),
])
def test_reasons_for_a_lower_forecast_are_not_reasons_for_growth(text, wrong):
    assert has_wrong_reasons(text) == wrong


def test_wrong_reasons_are_sent_back(make_client):
    old = ("2025 outlook: demand grows 75 per cent.", [1])
    client, requests = make_client(
        draft(old, (WRONG_REASONS.replace("by 2050, ", ""), [3])),
        draft(old, ("2026 outlook: demand grows 65 per cent.", [3])),
    )
    reply = CompareAgent(FakeSearcher(), client, SERVICES["gemini"]).ask(
        "Compare the demand forecast in the 2025 and 2026 outlooks"
    )
    assert "reasons for a lower forecast" in requests[1]["messages"][1]["content"]
    assert "driven by" not in reply.text


def test_check_finds_wrong_reasons_in_a_plain_comparison():
    question = next(q for q in MORE_QUESTIONS if q.question.startswith("Compare the demand"))
    good = (
        "2025 outlook: demand grows 75 per cent, driven by data centres.\n"
        "2026 outlook: demand grows 65 per cent, driven by data centres."
    )
    assert find_mistakes(question, good, question.places) == []
    no_reasons = good.replace("65 per cent, driven by data centres", "65 per cent")
    assert find_mistakes(question, no_reasons, question.places) == [
        'the "2026" line does not say: data cent'
    ]
    mistakes = find_mistakes(question, f"{good}\n{WRONG_REASONS}", question.places)
    assert len(mistakes) == 1 and "reasons for a lower forecast" in mistakes[0]


def test_check_accepts_a_line_that_names_the_reference_scenario():
    question = next(q for q in MORE_QUESTIONS if q.lines)
    start = "2024 outlook: population growth.\n2025 outlook: data centres.\n"
    assert find_mistakes(
        question, start + "2026 reference scenario: data centres.", question.places
    ) == []
    assert find_mistakes(
        question, start + "2026 high-demand scenario: data centres.", question.places
    ) == ['the "2026" line does not say: data cent']


def test_drivers_of_a_high_scenario_alone_are_sent_back():
    def find(*texts):
        statements = draft(*[(text, [1]) for text in texts])
        return find_one_sided_drivers(Draft.model_validate_json(statements), [])

    high = "2026 drivers: The high-demand scenario is driven by data centres."
    main = "2026 outlook: Demand growth is driven by electric vehicles."
    assert "main drivers of the 2026 report" in find(high)[0]
    assert find(main, high) == []
    assert find("2026 outlook: The high-demand scenario grows 92 per cent.") == []


REASON = " Growth is driven by data centres, electrification and population growth."


def test_growth_reasons_are_wanted_for_every_report(make_client):
    """A real answer gave them for the 2025 forecast and the 2026 high scenario only."""
    searcher = FakeSearcher()
    old = make_piece("ieso_apo_2025.pdf", 16, "Demand grows 75 per cent." + REASON)
    new = make_piece("ieso_apo_2026.pdf", 17, "Demand grows in 2026." + REASON)
    searcher.search = lambda question, limit, files=None: [
        Result(p, "keyword") for p in (old, new) if p.file_name in files
    ]
    first = ("2025 outlook: demand grows 75 per cent, driven by data centres.", [2])
    last = ("2026 outlook: demand grows, driven by data centres.", [4])
    client, requests = make_client(
        draft(first, ("2026 outlook: demand grows 65 per cent.", [3])), draft(first, last)
    )
    reply = CompareAgent(searcher, client, SERVICES["gemini"]).ask(
        "Compare the demand forecast in the 2025 and 2026 outlooks"
    )
    prompts = [request["messages"][1]["content"] for request in requests]
    sources = [int(n) for n in re.findall(r"source (\d+) for", prompts[0])]
    assert sources == [2, 4]
    assert "no drivers for the main forecast of the 2026 report. Source 4" in prompts[1]
    assert reply.sources == [old, new]


def test_reasons_of_one_scenario_are_not_the_main_reasons():
    text = "The high-demand scenario is driven by data centres, population and electrification."
    assert find_growth_reasons([make_piece("ieso_apo_2026.pdf", 3, text)]) == {}


# --- Chart ---


def make_table(name, title, rows, unit="GW", kind="year", columns=("2027", "2028", "2029")):
    return Table(name, title, EXCEL_FILES[0], kind, list(columns), rows, dict.fromkeys(rows, unit))


TABLES = {
    table.id: table
    for table in [
        make_table("Figure 5", "Installed Capacity", {
            "Nuclear": [9.268, 8.4, 9.3], "Wind": [5.5, 5.5, 0.0], "Total": [14.768, 13.9, 9.3],
        }),
        make_table("Figure 1", "Net Annual Energy Demand", {
            "Reference Scenario": [152.46, 156.3, 161.7],
        }, unit="TWh"),
        make_table("Figure 19", "Surplus/Deficit", {"Reference Scenario": [-1146.0, 67.0, -390.0]}),
    ]
}


@pytest.fixture
def make_chart_agent(make_client, monkeypatch, tmp_path):
    monkeypatch.setattr(draw_module, "CHART_DIR", tmp_path / "charts")

    def make(*replies):
        client, requests = make_client(*replies)
        return ChartAgent(FakeSearcher(), client, SERVICES["gemini"], TABLES), requests

    return make


def test_chart_numbers_come_from_the_table(make_chart_agent):
    agent, requests = make_chart_agent(plan(
        "stacked", ("2026 Figure 5", "Nuclear"), ("2026 Figure 5", "Total"), years=(2027, 2028)
    ))
    reply = agent.ask("Chart the capacity")
    assert reply.text.split("\n") == [
        "Chart: Installed Capacity (2026 outlook)",
        "Nuclear: 9.27 GW in 2027, 8.4 GW in 2028. [1]",
        "Total: 14.77 GW in 2027, 13.9 GW in 2028. [1]",
        CONTRACT_NOTE,
    ]
    assert reply.chart.read_bytes().startswith(b"\x89PNG")
    assert reply.sources[0].page == 28
    assert "9.268" not in requests[0]["messages"][1]["content"]  # the AI never sees the numbers


@pytest.mark.parametrize("bad, problem", [
    (plan("line", ("2026 Figure 99", "Nuclear")), "no table"),
    (plan("line", ("2026 Figure 5", "Coal")), "no row"),
    (plan("line", ("2026 Figure 5", "Wind"), ("2026 Figure 1", "Reference Scenario")), "units"),
    (plan("line", ("2026 Figure 5", "Wind"), years=(2080, 2090)), "2027 to 2029"),
    (plan("stacked", ("2026 Figure 19", "Reference Scenario")), "below zero"),
    (plan("line"), "no rows"),
])
def test_wrong_chart_is_sent_back_once(make_chart_agent, bad, problem):
    agent, requests = make_chart_agent(bad, bad)
    reply = agent.ask("Chart something")
    assert (reply.text, reply.chart) == (NO_CHART, None)
    assert problem in requests[1]["messages"][1]["content"]


def test_chart_from_an_older_outlook_says_why(make_client, monkeypatch, tmp_path):
    monkeypatch.setattr(draw_module, "CHART_DIR", tmp_path)
    rows = {"Homes": [50.0, 51.0, 52.0], "Nuclear": [8.0, 9.0, 9.0]}
    old = Table("Figure 2", "Demand", EXCEL_FILES[1], "year", ["2027", "2028", "2029"], rows,
                {"Homes": "TWh", "Nuclear": "GW"})
    tables = TABLES | {old.id: old}

    def ask(question, *replies):
        client, requests = make_client(*replies)
        agent = ChartAgent(FakeSearcher(), client, SERVICES["gemini"], tables)
        return agent.ask(question).text, len(requests)

    homes = plan("line", ("2025 Figure 2", "Homes"))
    text, calls = ask("Chart the power use of homes", homes)
    assert 'because the 2026 Excel file has no "Homes" row' in text
    assert calls == 1
    assert "because" not in ask("Chart homes in the 2025 outlook", homes)[0]

    # The newest outlook has this row, so the agent gets one more try.
    nuclear = plan("line", ("2025 Figure 2", "Nuclear"))
    text, calls = ask("Chart nuclear", nuclear, plan("line", ("2026 Figure 5", "Nuclear")))
    assert "2026 outlook" in text
    assert calls == 2


def test_chart_agent_says_when_there_is_no_table(make_chart_agent):
    agent, requests = make_chart_agent(plan("line", answered=False))
    assert agent.ask("Chart the price").text == NO_CHART
    assert len(requests) == 1


def test_missing_excel_files_are_explained(make_client, monkeypatch, tmp_path):
    monkeypatch.setattr("energy.documents.DATA_DIR", tmp_path)
    client, _ = make_client()
    reply = ChartAgent(FakeSearcher(), client, SERVICES["gemini"]).ask("Chart demand")
    assert "energy.download" in reply.text


def make_sheet(name, *lines):
    sheet = openpyxl.Workbook().active
    sheet.title = name
    for line in lines:
        sheet.append(line)
    return sheet


def test_excel_table_is_read():
    sheet = make_sheet(
        "Figure 24", ["Back to main menu"], [], ["Figure 24: Unserved Energy (TWh)"], [],
        ["Fuel", 2027, 2028.0, "2029"], ["Nuclear", "1,500\xa0", " -   ", None],
        ["Reserve (%)", 0.15, 0.12, 0.13], [], ["Back to main menu"],
    )
    for cell in sheet[7][1:]:
        cell.number_format = "0%"
    table = read_sheet(sheet, EXCEL_FILES[0])
    assert (table.title, table.kind) == ("Unserved Energy", "year")
    assert table.columns == ["2027", "2028", "2029"]
    assert table.rows["Nuclear"] == [1500, 0, None]
    assert table.rows["Reserve (%)"] == [15, 12, 13]
    assert table.units == {"Nuclear": "TWh", "Reserve (%)": "%"}


def test_excel_table_with_fuels_is_turned_around():
    sheet = make_sheet(
        "Figure 8", [], [], ["Figure 8 | Capacity"], [],
        ["Fuel", "Capacity (GW)", "Percentages"], ["Nuclear", 8, 0.8], ["Wind", 2, 0.2],
        ["Total", 10, 1],
    )
    table = read_sheet(sheet, EXCEL_FILES[0])
    assert table.columns == ["Nuclear", "Wind", "Total"]
    assert table.rows == {"Capacity (GW)": [8, 2, 10], "Percentages": [80, 20, 100]}
