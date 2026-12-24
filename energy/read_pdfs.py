"""Read PDFs page by page and cut the text into small pieces."""

from dataclasses import dataclass

import pypdfium2

from energy.documents import Document

# The meaning-search model reads about 180 words at a time, so pieces stay below that.
WORDS_PER_PIECE = 150
OVERLAP = 30

# The PDF reader uses this character for a hyphen at the end of a line.
LINE_END_HYPHEN = "\ufffe"


@dataclass(frozen=True)
class Piece:
    id: str
    file_name: str
    title: str
    url: str
    page: int  # the page number the PDF viewer shows, starting at 1
    text: str

    @property
    def search_text(self) -> str:
        """The title is included, so "2026 outlook" finds the 2026 report."""
        return f"{self.title}\n{self.text}"

    @property
    def link(self) -> str:
        """A link that opens the PDF on the right page."""
        return f"{self.url}#page={self.page}"


def split_words(text: str) -> list[str]:
    """Cut text into pieces that overlap a little, so no sentence is lost at a cut."""
    words = text.split()
    pieces = []
    start = 0
    while start < len(words):
        pieces.append(" ".join(words[start : start + WORDS_PER_PIECE]))
        if start + WORDS_PER_PIECE >= len(words):
            break
        start += WORDS_PER_PIECE - OVERLAP
    return pieces


def read_pdf(document: Document) -> tuple[list[Piece], list[int]]:
    """Return the pieces, and the numbers of pages that have no readable text."""
    pieces = []
    empty_pages = []
    with pypdfium2.PdfDocument(document.path) as pdf:
        page_texts = [page.get_textpage().get_text_range() for page in pdf]
    # Each page is cut on its own, so every piece has exactly one page number.
    for page_number, page_text in enumerate(page_texts, start=1):
        texts = split_words(page_text.replace(LINE_END_HYPHEN, "-"))
        if not texts:
            empty_pages.append(page_number)
        for number, text in enumerate(texts, start=1):
            pieces.append(
                Piece(
                    id=f"{document.file_name}-p{page_number}-{number}",
                    file_name=document.file_name,
                    title=document.title,
                    url=document.url,
                    page=page_number,
                    text=text,
                )
            )
    return pieces, empty_pages
