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

    @property
    def path(self) -> Path:
        folder = "pdf" if self.file_name.endswith(".pdf") else "excel"
        return DATA_DIR / folder / self.file_name


PDFS = [
    Document(
        "ieso_apo_2026.pdf",
        "IESO Annual Planning Outlook 2026",
        f"{IESO}/apo/2026/2026-Annual-Planning-Outlook.pdf",
    ),
    Document(
        "ieso_apo_2025.pdf",
        "IESO Annual Planning Outlook 2025",
        f"{IESO}/apo/2025/2025-Annual-Planning-Outlook.pdf",
    ),
    Document(
        "ieso_apo_2024.pdf",
        "IESO Annual Planning Outlook 2024",
        f"{IESO}/apo/Mar2024/2024-Annual-Planning-Outlook.pdf",
    ),
    Document(
        "ieso_demand_2026.pdf",
        "IESO Demand Forecast Module 2026",
        f"{IESO}/apo/2026/2026-APO-Demand-Forecast-Module.pdf",
    ),
    Document(
        "ieso_demand_2025.pdf",
        "IESO Demand Forecast Module 2025",
        f"{IESO}/apo/2025/Demand-Forecast-Module.pdf",
    ),
    Document(
        "ieso_reliability_2025_12.pdf",
        "IESO Reliability Outlook, December 2025",
        f"{IESO}/reliability-outlook/ReliabilityOutlook2025Dec.pdf",
    ),
    Document(
        "ieso_reliability_2026_12.pdf",
        "IESO Reliability Outlook Update, December 2026",
        f"{IESO}/reliability-outlook/ReliabilityOutlookSeasonalUpdate2026Dec.pdf",
    ),
    Document(
        "ontario_energy_plan_2025.pdf",
        "Ontario Energy Plan 2025: Energy for Generations",
        "https://www.ontario.ca/files/2025-07/mem-energy-for-generations-en-2025-07-18.pdf",
    ),
]

EXCEL_FILES = [
    Document(
        "ieso_apo_2026_data.xlsx",
        "IESO Annual Planning Outlook 2026 data tables",
        f"{IESO}/apo/2026/2026-Annual-Planning-Outlook-Data-Tables.xlsx",
    ),
    Document(
        "ieso_apo_2025_data.xlsx",
        "IESO Annual Planning Outlook 2025 data tables",
        f"{IESO}/apo/2025/2025-Annual-Planning-Outlook-Data-Tables.xlsx",
    ),
    Document(
        "ieso_apo_2024_data.xlsx",
        "IESO Annual Planning Outlook 2024 data tables",
        f"{IESO}/apo/Mar2024/2024-Annual-Planning-Outlook-Data-Tables.xlsx",
    ),
]
