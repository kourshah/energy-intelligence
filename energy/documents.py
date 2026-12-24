"""The list of documents, and where they are saved on your computer."""

from dataclasses import dataclass
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
INDEX_DIR = DATA_DIR / "index"

IESO = "https://www.ieso.ca/-/media/Files/IESO/Document-Library/planning-forecasts"


@dataclass(frozen=True)
class Document:
    file_name: str
    title: str
    url: str
    # Reports in the same series replace each other: the newest year is the current one.
    series: str = ""
    year: int = 0
    # The first and last PDF page of the report's own summary.
    summary_pages: tuple[int, int] = (0, 0)

    @property
    def path(self) -> Path:
        folder = "pdf" if self.file_name.endswith(".pdf") else "excel"
        return DATA_DIR / folder / self.file_name


PDFS = [
    Document(
        "ieso_apo_2026.pdf",
        "IESO Annual Planning Outlook 2026",
        f"{IESO}/apo/2026/2026-Annual-Planning-Outlook.pdf",
        "outlook", 2026, (3, 5),
    ),
    Document(
        "ieso_apo_2025.pdf",
        "IESO Annual Planning Outlook 2025",
        f"{IESO}/apo/2025/2025-Annual-Planning-Outlook.pdf",
        "outlook", 2025, (3, 5),
    ),
    Document(
        "ieso_apo_2024.pdf",
        "IESO Annual Planning Outlook 2024",
        f"{IESO}/apo/Mar2024/2024-Annual-Planning-Outlook.pdf",
        "outlook", 2024, (3, 5),
    ),
    Document(
        "ieso_demand_2026.pdf",
        "IESO Demand Forecast Module 2026",
        f"{IESO}/apo/2026/2026-APO-Demand-Forecast-Module.pdf",
        "demand", 2026, (4, 6),
    ),
    Document(
        "ieso_demand_2025.pdf",
        "IESO Demand Forecast Module 2025",
        f"{IESO}/apo/2025/Demand-Forecast-Module.pdf",
        "demand", 2025, (3, 6),
    ),
    Document(
        "ieso_reliability_2025_12.pdf",
        "IESO Reliability Outlook, December 2025",
        f"{IESO}/reliability-outlook/ReliabilityOutlook2025Dec.pdf",
        "reliability", 2025, (1, 7),
    ),
    Document(
        "ieso_reliability_2026_12.pdf",
        "IESO Reliability Outlook Update, December 2026",
        f"{IESO}/reliability-outlook/ReliabilityOutlookSeasonalUpdate2026Dec.pdf",
        "reliability", 2026, (1, 6),
    ),
    Document(
        "ontario_energy_plan_2025.pdf",
        "Ontario Energy Plan 2025: Energy for Generations",
        "https://www.ontario.ca/files/2025-07/mem-energy-for-generations-en-2025-07-18.pdf",
        "plan", 2025, (6, 7),
    ),
]

EXCEL_FILES = [
    Document(
        "ieso_apo_2026_data.xlsx",
        "IESO Annual Planning Outlook 2026 data tables",
        f"{IESO}/apo/2026/2026-Annual-Planning-Outlook-Data-Tables.xlsx",
        "data", 2026,
    ),
    Document(
        "ieso_apo_2025_data.xlsx",
        "IESO Annual Planning Outlook 2025 data tables",
        f"{IESO}/apo/2025/2025-Annual-Planning-Outlook-Data-Tables.xlsx",
        "data", 2025,
    ),
    Document(
        "ieso_apo_2024_data.xlsx",
        "IESO Annual Planning Outlook 2024 data tables",
        f"{IESO}/apo/Mar2024/2024-Annual-Planning-Outlook-Data-Tables.xlsx",
        "data", 2024,
    ),
]

REPORTS = {document.file_name: document for document in PDFS}
# The years of the reports, such as 2024, 2025 and 2026.
REPORT_YEARS = sorted({document.year for document in PDFS})
