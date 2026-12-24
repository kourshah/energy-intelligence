"""Download the PDFs and Excel files. Run: python -m energy.download"""

import sys

import requests

from energy.documents import EXCEL_FILES, PDFS, Document

# Every PDF starts with %PDF, and every .xlsx file starts with PK.
# A website error page starts with neither, so this catches bad downloads.
FILE_STARTS = {".pdf": b"%PDF", ".xlsx": b"PK"}


def download(document: Document) -> None:
    response = requests.get(
        document.url,
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=(15, 120),
    )
    response.raise_for_status()
    if not response.content.startswith(FILE_STARTS[document.path.suffix]):
        raise ValueError("the website did not send the real file")

    document.path.parent.mkdir(parents=True, exist_ok=True)
    # Save under a temporary name first, so a stopped download never looks finished.
    unfinished = document.path.with_name(document.path.name + ".part")
    unfinished.write_bytes(response.content)
    unfinished.replace(document.path)


def main() -> int:
    failed = []
    for document in PDFS + EXCEL_FILES:
        if document.path.exists():
            print(f"Already here: {document.file_name}")
            continue
        try:
            download(document)
            print(f"Downloaded:   {document.file_name}")
        except (requests.RequestException, ValueError) as error:
            print(f"FAILED:       {document.file_name} ({error})")
            failed.append(document)

    if failed:
        print("\nOpen these links in your browser and save each file here:")
        for document in failed:
            print(f"  {document.url}\n    -> {document.path}")
        return 1
    print("\nAll files are ready.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
