"""Read all PDFs and save them in ChromaDB. Run: python -m energy.build_index"""

import sys
from pathlib import Path

import chromadb
from chromadb.config import Settings
from chromadb.errors import NotFoundError

from energy.documents import INDEX_DIR, PDFS
from energy.read_pdfs import Piece, read_pdf

# When the saved pieces change, the name gets a new number. Then an old index is not used by
# mistake, and the program asks for a new one.
COLLECTION = "energy_documents_2"
OLD_COLLECTION = "energy_documents"
UNFINISHED = "energy_documents_unfinished"
BATCH = 100


def open_database(folder: Path = INDEX_DIR):
    return chromadb.PersistentClient(
        path=str(folder), settings=Settings(anonymized_telemetry=False)
    )


def delete_if_exists(client, name: str) -> None:
    try:
        client.delete_collection(name)
    except NotFoundError:
        pass


def save_pieces(client, pieces: list[Piece]) -> None:
    """Replace the old index. The old one stays until the new one is complete."""
    delete_if_exists(client, UNFINISHED)
    # ChromaDB's built-in model turns text into meaning on this computer, for free.
    collection = client.create_collection(
        UNFINISHED, configuration={"hnsw": {"space": "cosine"}}
    )
    for start in range(0, len(pieces), BATCH):
        batch = pieces[start : start + BATCH]
        collection.add(
            ids=[piece.id for piece in batch],
            documents=[piece.search_text for piece in batch],
            metadatas=[
                {
                    "file_name": piece.file_name,
                    "title": piece.title,
                    "url": piece.url,
                    "page": piece.page,
                    "section": piece.section,
                    "text": piece.text,
                }
                for piece in batch
            ],
        )
        print(f"  saved {start + len(batch)} of {len(pieces)} pieces")
    delete_if_exists(client, OLD_COLLECTION)
    delete_if_exists(client, COLLECTION)
    collection.modify(name=COLLECTION)


def main() -> int:
    missing = [document for document in PDFS if not document.path.exists()]
    if missing:
        print("These PDFs are missing:")
        for document in missing:
            print(f"  {document.file_name}")
        print("Run this first: python -m energy.download")
        return 1

    pieces = []
    for document in PDFS:
        new_pieces, empty_pages = read_pdf(document)
        pieces.extend(new_pieces)
        print(f"Read {document.file_name}: {len(new_pieces)} pieces")
        if empty_pages:
            print(f"  No readable text on pages: {', '.join(map(str, empty_pages))}")

    print("Saving the search index. The first run also downloads an 80 MB model.")
    save_pieces(open_database(), pieces)
    print("The search index is ready.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
