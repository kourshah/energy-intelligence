"""Read the tables behind the charts of the IESO outlooks from the Excel files."""

import json
import re
from dataclasses import asdict, dataclass

import openpyxl

from energy.documents import DATA_DIR, EXCEL_FILES, Document

UNIT = re.compile(r"\b(TWh|GWh|MW/-0\.1 Hz|GW|MW)\b|%|\bPercentages?\b")
# The 2026 file does not write the unit of these tables. The report shows GW on their charts.
MISSING_UNITS = {(2026, f"Figure {number}"): "GW" for number in (5, 6, 7, 11, 12, 13)}
MISSING_UNITS[2026, "Figure 10"] = "MW"
# The nuclear schedules have dates and no numbers.
NOT_NUMBERS = "Refurbishment and Retirement Schedule|Nuclear Refurbishment Schedule"

# Opening the Excel files is slow, so the tables are saved here after the first time.
SAVED_TABLES = DATA_DIR / "excel" / "tables.json"
# Change this number when the code below changes, so old saved tables are not used.
VERSION = 1


@dataclass(frozen=True)
class Table:
    name: str  # such as "Figure 5", the same as in the report
    title: str
    document: Document
    # What the columns are: "year", "winter" (such as 2026 - 2027), "hour" or "group"
    kind: str
    columns: list[str]
    rows: dict[str, list[float | None]]
    units: dict[str, str]  # the unit of each row

    @property
    def year(self) -> int:
        return self.document.year

    @property
    def id(self) -> str:
        return f"{self.year} {self.name}"


def get_unit(text: str) -> str | None:
    match = UNIT.search(text)
    if not match:
        return None
    return match[1] or "%"


def get_text(cell) -> str:
    if isinstance(cell, float) and cell.is_integer():
        cell = int(cell)  # a year can be saved as 2028.0
    return "" if cell is None else " ".join(str(cell).split())


def get_number(value) -> float | None:
    """Return the number in a cell. The IESO writes zero as "-"."""
    if isinstance(value, (int, float)):
        return float(value)
    text = get_text(value).replace(",", "")
    if text == "-":
        return 0.0
    try:
        return float(text)
    except ValueError:
        return None


def get_columns(cells: list[str]) -> tuple[str, list[str]]:
    """Return what kind of columns these are, and clean names for them."""
    if all(re.fullmatch(r"20\d\d", cell) for cell in cells):
        return "year", cells
    if all(re.fullmatch(r"20\d\d ?- ?(20)?\d\d", cell) for cell in cells):
        # "2026 - 2027" and "2026-27" both become "2026-27".
        return "winter", [f"{cell[:4]}-{cell[-2:]}" for cell in cells]
    if cells == [str(hour) for hour in range(1, 25)]:
        return "hour", cells
    return "group", cells


def remove_false_zeros(row: str, values: list[float | None]) -> list[float | None]:
    """The older 2022 outlook ends before 2050. The file writes 0 for the years after it."""
    if "2022 APO" not in row:
        return values
    while values and not values[-1]:
        values = values[:-1]
    return values


def read_sheet(sheet, document: Document) -> Table | None:
    """Read one sheet. Return None if it has no table of numbers."""
    lines = [list(row) for row in sheet.iter_rows()]
    title = next(
        (get_text(c.value) for line in lines for c in line[:1]
         if get_text(c.value).startswith(sheet.title)), "",
    )
    title = re.sub(rf"^{sheet.title} ?[|:] ?", "", title)
    if not title or re.search(NOT_NUMBERS, title):
        return None

    # The header is the first line below the title with something in the second column.
    top = next(
        i for i, line in enumerate(lines) if i > 2 and len(line) > 1 and get_text(line[1].value)
    )
    above = " ".join(get_text(line[0].value) for line in lines[3:top])
    width = max(i for i, c in enumerate(lines[top]) if get_text(c.value)) + 1
    header = [get_text(c.value) for c in lines[top][1:width]]
    body = lines[top + 1 :]
    if get_text(body[0][1].value) == "Summer":  # a second header line: summer and winter
        header = [f"{y} {get_text(c.value)}" for y, c in zip(header, body[0][1:width])]
        body = body[1:]
    kind, columns = get_columns(header)

    unit = (
        get_unit(get_text(lines[top][0].value))
        or get_unit(above)
        or get_unit(title)
        or MISSING_UNITS.get((document.year, sheet.title), "")
    )
    skip = 1
    if columns[0].startswith("Reference (") and kind == "group":
        # The first column is an older year to compare with, and the rest are normal years.
        skip = 2
        kind, columns = get_columns(header[1:])
    rows, units = {}, {}
    for line in body:
        name = get_text(line[0].value)
        cells = line[skip:width]
        values = [get_number(c.value) for c in cells]
        if not name or name == "Back to main menu" or all(v is None for v in values):
            continue
        percent = any("%" in c.number_format for c in cells)
        if percent:  # Excel saves 15% as 0.15
            values = [None if v is None else v * 100 for v in values]
        if name.startswith("Number of"):
            units[name] = "units"
        else:
            units[name] = "%" if percent else get_unit(name) or unit
        rows[name] = remove_false_zeros(name, values)
        rows[name] += [None] * (len(columns) - len(rows[name]))

    if kind == "group" and columns[0][-6:] != "Summer":
        # Here every fuel is a line in the sheet, so turn the table around.
        fuels = list(rows)
        turned = {c: [rows[fuel][i] for fuel in fuels] for i, c in enumerate(columns)}
        units = {c: get_unit(c) or unit for c in columns}
        for name, values in turned.items():
            total = values[fuels.index("Total")] if "Total" in fuels else None
            if units[name] == "%" and total and total < 2:  # shares written as 0.26
                turned[name] = [None if v is None else v * 100 for v in values]
        rows, columns = turned, fuels
    title = re.sub(r",? ?(?:in )?\(?(?:TWh|GWh|MW/-0\.1 Hz|GW|MW)\)?", "", title).strip()
    return Table(sheet.title, title, document, kind, columns, rows, units)


def read_excel_files() -> dict[str, Table]:
    tables = {}
    for document in EXCEL_FILES:
        book = openpyxl.load_workbook(document.path, data_only=True)
        for sheet in book.worksheets:
            if sheet.title != "Menu" and (table := read_sheet(sheet, document)):
                tables[table.id] = table
        book.close()
    return tables


def read_tables() -> dict[str, Table]:
    """Return all tables, the newest outlook first."""
    # The saved tables are only good for these exact files.
    key = [VERSION] + [[d.file_name, d.path.stat().st_mtime] for d in EXCEL_FILES]
    documents = {d.file_name: d for d in EXCEL_FILES}
    if SAVED_TABLES.exists():
        saved = json.loads(SAVED_TABLES.read_text(encoding="utf-8"))
        if saved["key"] == key:
            tables = [
                Table(**{**table, "document": documents[table["document"]]})
                for table in saved["tables"]
            ]
            return {table.id: table for table in tables}
    tables = read_excel_files()
    rows = [asdict(table) | {"document": table.document.file_name} for table in tables.values()]
    SAVED_TABLES.write_text(json.dumps({"key": key, "tables": rows}), encoding="utf-8")
    return tables
