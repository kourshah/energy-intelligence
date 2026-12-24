# Energy Intelligence

A chatbot that answers questions from public Ontario energy reports, and shows the document and page for every answer.

**Working now:** search by keyword and by meaning.
**Coming next:** agents that answer, summarize, compare and make charts, then a web app.

## How search works

1. **Read:** each PDF is read page by page and cut into small pieces. Every piece remembers its document and page.
2. **Search by keyword:** finds exact words and numbers, such as "Pickering" or "2,500 MW" (BM25).
3. **Search by meaning:** finds the same idea in different words, such as "EV charging" and "electric cars" (ChromaDB). It runs on your computer, so it is free and needs no API key.
4. **Join:** pieces that rank high in both searches come first (Reciprocal Rank Fusion).

## Set up on Windows

You need [Python 3.13](https://www.python.org/downloads/) and [Git](https://git-scm.com/download/win).

Open VS Code, open a terminal (**Terminal > New Terminal**), and run these lines one at a time:

```powershell
git clone https://github.com/kourshah/energy-intelligence.git
cd energy-intelligence
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m energy.download
.venv\Scripts\python -m energy.build_index
```

The last two lines download the reports and build the search index. You only need to do this once.

## Search

```powershell
.venv\Scripts\python -m energy.search "How much battery storage is planned?"
```

Each result shows the document, the page, and a link that opens the PDF on that page.

## Run the tests

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

## Limits

- In a check with 15 real questions, the right page was in the top 5 results for 14. The questions are in [`tests/test_real_reports.py`](tests/test_real_reports.py).
- Search always returns its closest matches, even when the reports do not contain the answer.
- Search reads text only. Numbers that appear only inside a picture of a chart are not found.
- The reports belong to their publishers and are not stored in this repository. The links are in [`energy/documents.py`](energy/documents.py).
