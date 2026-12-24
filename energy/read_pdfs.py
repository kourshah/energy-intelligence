"""Read PDFs page by page and cut the text into small pieces."""

import re
from dataclasses import dataclass

import pypdfium2

from energy.documents import Document

# The meaning-search model reads about 180 words at a time, so pieces stay below that.
WORDS_PER_PIECE = 150
OVERLAP = 30
# Shorter parts, such as a page header, are joined to the text after them.
SHORTEST_PART = 20

# The PDF reader uses this character for a hyphen at the end of a line.
LINE_END_HYPHEN = "\ufffe"

# A numbered heading, such as "2.3.2 High-Demand Scenario" or "2. Demand Forecast".
HEADING = re.compile(r"(\d{1,2}(?:\.\d{1,2})*)\.? +([A-Z].*)")


@dataclass(frozen=True)
class Piece:
    id: str
    file_name: str
    title: str
    url: str
    page: int  # the page number the PDF viewer shows, starting at 1
    section: str  # the headings above the piece, or "" if the report has no numbered ones
    text: str

    @property
    def search_text(self) -> str:
        """The title is included, so "2026 outlook" finds the 2026 report."""
        return "\n".join(part for part in (self.title, self.section, self.text) if part)

    @property
    def link(self) -> str:
        """A link that opens the PDF on the right page."""
        return f"{self.url}#page={self.page}"


def split_words(words: list[str]) -> list[str]:
    """Cut text into pieces that overlap a little, so no sentence is lost at a cut."""
    pieces = []
    start = 0
    while start < len(words):
        pieces.append(" ".join(words[start : start + WORDS_PER_PIECE]))
        if start + WORDS_PER_PIECE >= len(words):
            break
        start += WORDS_PER_PIECE - OVERLAP
    return pieces


def find_headings(page_texts: list[str]) -> set[str]:
    """Return the headings listed in the table of contents, without their page numbers.

    Only these count as headings. Numbered lists and footnotes look the same otherwise.
    """
    lines = (line.strip() for text in page_texts for line in text.splitlines())
    return {
        match[1].strip(" .")
        for line in lines
        if HEADING.fullmatch(line) and (match := re.fullmatch(r"(.+?)[ .]+\d{1,3}", line))
    }


def add_heading(open_headings: dict[int, str], line: str) -> dict[int, str]:
    """Add a heading and close the ones at the same level or deeper.

    "2.3.3 Low-Demand Scenario" closes "2.3.2 High-Demand Scenario" and keeps "2.3".
    """
    level = HEADING.fullmatch(line)[1].count(".")
    return {n: text for n, text in open_headings.items() if n < level} | {level: line}


def split_sections(
    page_text: str, headings: set[str], open_headings: dict[int, str]
) -> tuple[list[tuple[str, list[str]]], dict[int, str]]:
    """Cut a page at its headings, so a piece never mixes two sections.

    Return (section, words) parts, and the headings that are still open at the end.
    """
    parts = []
    words = []
    for line in page_text.splitlines():
        if line.strip() in headings:
            if len(words) >= SHORTEST_PART:
                parts.append((" > ".join(open_headings.values()), words))
                words = []
            open_headings = add_heading(open_headings, line.strip())
        words += line.split()
    if words:
        parts.append((" > ".join(open_headings.values()), words))
    return parts, open_headings


def read_pdf(document: Document) -> tuple[list[Piece], list[int]]:
    """Return the pieces, and the numbers of pages that have no readable text."""
    pieces = []
    empty_pages = []
    with pypdfium2.PdfDocument(document.path) as pdf:
        page_texts = [page.get_textpage().get_text_range() for page in pdf]
    page_texts = [text.replace(LINE_END_HYPHEN, "-") for text in page_texts]
    headings = find_headings(page_texts)
    # A section can continue on the next page, so this is kept from page to page.
    open_headings = {}
    # Each page is cut on its own, so every piece has exactly one page number.
    for page_number, page_text in enumerate(page_texts, start=1):
        parts, open_headings = split_sections(page_text, headings, open_headings)
        if not parts:
            empty_pages.append(page_number)
        texts = [(section, text) for section, words in parts for text in split_words(words)]
        for number, (section, text) in enumerate(texts, start=1):
            pieces.append(
                Piece(
                    id=f"{document.file_name}-p{page_number}-{number}",
                    file_name=document.file_name,
                    title=document.title,
                    url=document.url,
                    page=page_number,
                    section=section,
                    text=text,
                )
            )
    return pieces, empty_pages
