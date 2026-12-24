"""The Chart agent: the AI only chooses the table and rows. Code reads the numbers and draws.

    choose  ->  check  ->  draw
      ^           |
      +-----------+   one more try if the check fails
"""

import re
from dataclasses import dataclass
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from openai import OpenAI
from pydantic import BaseModel, Field

from energy.ai_service import Service, ask_ai
from energy.documents import REPORT_YEARS, REPORTS
from energy.draw import Chart, Series, draw, is_total, show_number
from energy.excel_tables import Table, read_tables
from energy.report_agent import MAX_TRIES, Reply

MOST_SERIES = 8  # more lines or colours than this are hard to read

NO_CHART = "I could not find numbers for this chart in the IESO Excel files."
# Without this, the chart looks as if gas, wind and solar plants will all close.
CONTRACT_NOTE = (
    "Note: most resources are counted only until their contracts end. "
    "A fall to 0 does not mean the plants will close."
)
NO_FILES = "The Excel files are missing. Run this first: python -m energy.download"

INSTRUCTIONS = f"""\
You choose what to draw from the tables of the Ontario electricity outlooks (IESO). You see
the name, unit, columns and rows of each table, but not the numbers. Code reads the numbers.

Rules:
- Copy table names and row names exactly as they are written.
- Use the newest outlook, unless the question names another one.
- To compare outlooks, take the same kind of row from a table of each outlook. In the 2026
  outlook the main forecast is the Reference Scenario. In the older ones it is the Total row.
- If a table has scenarios, use the Reference Scenario. Add the high-demand and low-demand
  scenarios only if the question asks for scenarios or for the range.
- All rows must have the same unit and the same kind of columns. Use at most {MOST_SERIES} rows,
  not counting a Total row.
- Leave out rows that have little to do with the question.
- kind: "line" for change over years, "bar" to compare a few values, "stacked" for the parts of
  a whole over the years, such as fuels or sectors. Stacked rows come from one table.
- first_year and last_year: use 0 for both to show all years.
- If no table has what the question asks for, set answered to false and leave rows empty.
  Never choose a table that is only a little like it."""


class Row(BaseModel):
    table: str = Field(description='For example "2026 Figure 5".')
    row: str


class Plan(BaseModel):
    answered: bool = Field(description="True only if a table has what the question asks for.")
    kind: Literal["line", "bar", "stacked"]
    rows: list[Row]
    first_year: int
    last_year: int


class State(TypedDict, total=False):
    question: str
    plan: Plan | None
    problems: list[str]
    tries: int
    reply: Reply


@dataclass(frozen=True)
class TableSource:
    """The place of a table in the PDF, so the reader can check the chart."""

    title: str
    page: int
    link: str
    excel_link: str
    sheet: str


def list_tables(tables: dict[str, Table]) -> str:
    lines = []
    for table in tables.values():
        units = ", ".join(sorted({unit for unit in table.units.values() if unit}))
        lines.append(
            f"{table.id} | {table.title} | unit: {units or 'none'} | "
            f"{table.kind}s {table.columns[0]} to {table.columns[-1]} | "
            f"rows: {'; '.join(table.rows)}"
        )
    return "\n".join(lines)


def choose_columns(table: Table, plan: Plan) -> list[str]:
    """The columns inside the chosen years. A winter counts as the year it starts in."""
    if table.kind not in ("year", "winter"):
        return table.columns
    first, last = plan.first_year or 0, plan.last_year or 9999
    return [column for column in table.columns if first <= int(column[:4]) <= last]


def find_problems(plan: Plan, tables: dict[str, Table]) -> list[str]:
    """Check that the plan uses real rows that fit together in one chart."""
    if not plan.answered:
        return []
    if not plan.rows:
        return ["There are no rows."]
    problems = []
    for row in plan.rows:
        if row.table not in tables:
            problems.append(f'There is no table "{row.table}".')
        elif row.row not in tables[row.table].rows:
            names = "; ".join(tables[row.table].rows)
            problems.append(f'{row.table} has no row "{row.row}". It has: {names}')
    if problems:
        return problems

    used = [tables[row.table] for row in plan.rows]
    units = {tables[row.table].units[row.row] for row in plan.rows}
    if len(units) > 1:
        problems.append(f"The rows have different units: {', '.join(sorted(units))}.")
    if len({table.kind for table in used}) > 1:
        problems.append("The tables have different kinds of columns.")
    if len({(row.table, row.row) for row in plan.rows}) < len(plan.rows):
        problems.append("A row is there twice.")
    if sum(not is_total(row.row) for row in plan.rows) > MOST_SERIES:
        problems.append(f"There are more than {MOST_SERIES} rows.")
    columns = [choose_columns(table, plan) for table in used]
    if not all(columns):
        years = "; ".join(f"{t.id}: {t.columns[0]} to {t.columns[-1]}" for t in used)
        problems.append(f"These years are not in the table. It has {years}.")
    if plan.kind == "stacked":
        values = [v for r in plan.rows for v in tables[r.table].rows[r.row] if v is not None]
        if len({row.table for row in plan.rows}) > 1:
            problems.append("Stacked rows must come from one table. Use line.")
        elif min(values) < 0:
            problems.append("Stacked rows cannot be below zero. Use line or bar.")
        elif all(is_total(row.row) for row in plan.rows):
            problems.append("A total alone cannot be stacked. Use line.")
    return problems


def name_series(plan: Plan, tables: dict[str, Table]) -> list[str]:
    """Row names, with the outlook or the table in front when more than one table is used."""
    used = {row.table for row in plan.rows}
    if len(used) == 1:
        return [row.row for row in plan.rows]
    names = [f"{tables[row.table].year} outlook: {row.row}" for row in plan.rows]
    one_table_each_year = len({tables[name].year for name in used}) == len(used)
    if one_table_each_year:
        return names
    return [f"{tables[r.table].year} {tables[r.table].title}: {r.row}" for r in plan.rows]


def make_title(used: list[Table]) -> str:
    """Use the titles of the IESO, and name the outlook."""
    years = [str(year) for year in sorted({table.year for table in used})]
    names = list(dict.fromkeys(table.title for table in used))
    if len({table.year for table in used}) > 1:
        names = names[:1]  # the same figure has slightly different titles each year
    name = re.sub(r"^20\d\d ", "", " and ".join(names))
    if len(years) == 1:
        return f"{name} ({years[0]} outlook)"
    return f"{name} ({', '.join(years[:-1])} and {years[-1]} outlooks)"


def find_newer(plan: Plan, tables: dict[str, Table]) -> list[str]:
    """Rows of an older outlook that the newest one has too, with the same unit and columns."""
    newest = max(table.year for table in tables.values())
    if any(tables[row.table].year == newest for row in plan.rows):
        return []
    found = []
    for row in plan.rows:
        old = tables[row.table]
        for table in tables.values():
            same = table.year == newest and table.kind == old.kind and row.row in table.rows
            if same and table.units[row.row] == old.units[row.row]:
                found.append(f'{table.id} has "{row.row}"')
    return found


def explain_year(plan: Plan, tables: dict[str, Table], question: str) -> str:
    """If an older outlook is used, but the question did not ask for a year, say why."""
    newest = max(table.year for table in tables.values())
    used = max(tables[row.table].year for row in plan.rows)
    if used == newest or any(str(year) in question for year in REPORT_YEARS):
        return ""
    if find_newer(plan, tables):
        return f"This is from the {used} outlook, not from the newest one ({newest})."
    names = " or ".join(dict.fromkeys(f'"{row.row}"' for row in plan.rows))
    return f"This is from the {used} outlook, because the {newest} Excel file has no {names} row."


def make_note(used: list[Table]) -> str:
    for table in used:
        if table.kind in ("year", "winter") and "Post-Contract" not in table.title:
            if re.search(r"(Installed|Effective) Capacity|Energy Adequacy", table.title):
                return CONTRACT_NOTE
    return ""


def make_chart(plan: Plan, tables: dict[str, Table], source: str) -> Chart:
    used = [tables[row.table] for row in plan.rows]
    wanted = {column for table in used for column in choose_columns(table, plan)}
    if used[0].kind in ("year", "winter"):
        columns = sorted(wanted)
    else:
        # A total next to its own parts makes the other bars hard to compare.
        columns = [c for table in used for c in table.columns if c in wanted and c != "Total"]
        columns = list(dict.fromkeys(columns))
    series = []
    for name, row, table in zip(name_series(plan, tables), plan.rows, used):
        values = dict(zip(table.columns, table.rows[row.row]))
        series.append(Series(name, [values.get(column) for column in columns]))
    unit = used[0].units[plan.rows[0].row]
    x_name = {"winter": "Winter", "hour": "Hour of the day"}.get(used[0].kind, "")
    kind = "bar" if used[0].kind == "group" else plan.kind
    return Chart(kind, make_title(used), unit, columns, series, source, make_note(used), x_name)


def describe(chart: Chart) -> list[str]:
    """Say the main numbers of the chart in words. This is code, so they are always right."""
    lines = []
    by_group = not re.match(r"20\d\d(-\d\d)?$|\d+$", chart.columns[0])
    unit = f" {chart.unit}" if chart.unit not in ("", "%") else chart.unit
    for series in chart.series:
        points = [(c, v) for c, v in zip(chart.columns, series.values) if v is not None]
        if not points:
            lines.append(f"{series.name}: no numbers for these years.")
            continue
        if by_group:
            parts = [f"{column} {show_number(value)}{unit}" for column, value in points]
            lines.append(f"{series.name}: {', '.join(parts)}.")
            continue
        when = "in hour " if chart.x_name.startswith("Hour") else "in "
        text = f"{series.name}: {show_number(points[0][1])}{unit} {when}{points[0][0]}"
        if len(points) > 1:
            text += f", {show_number(points[-1][1])}{unit} {when}{points[-1][0]}"
        lines.append(f"{text}.")
    return lines


class ChartAgent:
    def __init__(self, searcher, client: OpenAI, service: Service, tables=None):
        self.searcher = searcher
        self.client = client
        self.service = service
        self.tables = tables

        graph = StateGraph(State)
        graph.add_node("choose", self.choose)
        graph.add_node("check", self.check)
        graph.add_node("draw", self.draw)
        graph.add_edge(START, "choose")
        graph.add_edge("choose", "check")
        graph.add_conditional_edges("check", self.after_check, ["choose", "draw"])
        graph.add_edge("draw", END)
        self.graph = graph.compile()

    def choose(self, state: State) -> State:
        prompt = f"Question: {state['question']}\n\nTables:\n{list_tables(self.tables)}"
        if state.get("problems"):
            prompt += "\n\nYour last choice had these problems. Fix them:\n- "
            prompt += "\n- ".join(state["problems"])
        plan = ask_ai(self.client, self.service, INSTRUCTIONS, prompt, Plan)
        return {"plan": plan, "tries": state.get("tries", 0) + 1}

    def check(self, state: State) -> State:
        if state["plan"] is None:
            return {"problems": ["The answer was not complete."]}
        plan = state["plan"]
        problems = find_problems(plan, self.tables)
        # Worth one more try: the newest outlook may have the same row.
        if plan.answered and not problems and state["tries"] < MAX_TRIES:
            if not any(str(year) in state["question"] for year in REPORT_YEARS):
                newer = find_newer(plan, self.tables)
                if newer:
                    problems = [f"Use the newest outlook if it fits: {'; '.join(newer[:6])}."]
        return {"problems": problems}

    def after_check(self, state: State) -> str:
        if state["problems"] and state["tries"] < MAX_TRIES:
            return "choose"
        return "draw"

    def find_source(self, table: Table) -> TableSource:
        """Find the PDF page that shows this table as a chart."""
        report = next(
            d for d in REPORTS.values() if d.series == "outlook" and d.year == table.year
        )
        # The last page with the caption, because the list of figures has it too.
        caption = re.compile(rf"\b{table.name} ?\|")
        page = max(
            (
                piece.page
                for piece in self.searcher.pieces.values()
                if piece.file_name == report.file_name and caption.search(piece.text)
            ),
            default=1,
        )
        return TableSource(
            f"{report.title}, {table.name}", page, f"{report.url}#page={page}",
            table.document.url, table.name,
        )

    def draw(self, state: State) -> State:
        plan = state["plan"]
        if state["problems"] or not plan.answered:
            return {"reply": Reply(NO_CHART)}
        used = {row.table: self.tables[row.table] for row in plan.rows}
        sources = [self.find_source(table) for table in used.values()]
        chart = make_chart(
            plan, self.tables, "Source: " + "; ".join(f"{s.title}, page {s.page}" for s in sources)
        )
        marks = {name: f"[{number}]" for number, name in enumerate(used, start=1)}
        lines = [f"Chart: {chart.title}"]
        lines += [f"{line} {marks[row.table]}" for line, row in zip(describe(chart), plan.rows)]
        if reason := explain_year(plan, self.tables, state["question"]):
            lines.append(reason)
        if chart.note:
            lines.append(chart.note)
        return {"reply": Reply("\n".join(lines), sources, draw(chart))}

    def ask(self, question: str) -> Reply:
        """Return the chart, its main numbers, and the pages it comes from."""
        if not question.strip():
            return Reply("Please type a question.")
        if self.tables is None:
            try:
                self.tables = read_tables()
            except FileNotFoundError:
                return Reply(NO_FILES)
        return self.graph.invoke({"question": question.strip()})["reply"]
