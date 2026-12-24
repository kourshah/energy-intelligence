# Energy Intelligence

A chatbot that answers questions from public Ontario energy reports, and shows the document and page for every answer.

**Working now:** search with re-ranking, and a Q&A agent.
**Coming next:** agents that summarize, compare and make charts, then a web app.

## How search works

1. **Read:** each PDF is read page by page and cut into small pieces. Every piece remembers its document, page and heading.
2. **Search by keyword:** finds exact words and numbers, such as "Pickering" or "2,500 MW" (BM25).
3. **Search by meaning:** finds the same idea in different words, such as "EV charging" and "electric cars" (ChromaDB). It runs on your computer, so it is free and needs no API key.
4. **Join:** pieces that rank high in both searches come first (Reciprocal Rank Fusion).
5. **Re-rank:** a small free model reads the question and each piece together, and improves the order. It also runs on your computer.

## How the Q&A agent works

The agent is a LangGraph graph with a loop:

```
search  ->  write  ->  check  ->  answer with document and page
              ^          |
              +----------+   one more try if the check fails
```

- **Search** finds the best 8 pieces. If one is about a high or low scenario, the main forecast of that report is added before it.
- **Write** asks an AI model (Google Gemini or OpenAI) to answer using only those pieces.
- **Check** is normal code, not AI. Every statement must name a real source, and every number must be in that source or in the question, and numbers from one scenario must say so. If the second try also fails, the agent shows the pages and no answer.
- If the reports do not have the answer, the agent is told to say so.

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

The last two lines download the reports and build the search index. You only need to do this once, unless the program asks you to build the index again.

## Add your AI key

Only the Q&A agent needs a key. Search is free. You can start with Google Gemini, which has a free tier, and move to OpenAI later.

1. Open [Google AI Studio](https://aistudio.google.com/apikey), sign in, and create an API key. Do not set up billing, so it stays free.
2. In the VS Code terminal, run `Copy-Item .env.example .env`
3. Open the new `.env` file in VS Code, paste the key right after `GEMINI_API_KEY=`, and save.

Git ignores the `.env` file, so the key stays on your computer. Never share it.

On the free tier, Google can use your questions to improve its products, and people may read them. Do not type anything private.

**To move to OpenAI later** (paid):

1. Add a small amount of credit on the [billing page](https://platform.openai.com/settings/organization/billing/overview).
2. Set a small monthly limit on the [limits page](https://platform.openai.com/settings/organization/limits), and turn on **Enforce a hard limit**.
3. Create a key on the [API keys page](https://platform.openai.com/api-keys).
4. In `.env`, paste it after `OPENAI_API_KEY=` and change the first setting to `AI_SERVICE=openai`

## Ask a question

```powershell
.venv\Scripts\python -m energy.ask "How much will electricity demand grow by 2050?"
```

## Search

```powershell
.venv\Scripts\python -m energy.search "How much battery storage is planned?"
```

Each result shows the document, the page, and a link that opens the PDF on that page.

To see the results before and after re-ranking:

```powershell
.venv\Scripts\python -m energy.check_search "Why is electricity demand growing?"
```

The first search also downloads the re-ranking model (23 MB).

## Run the tests

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

These are free. To check the agent's real answers, run the line below. It asks 19 questions, so it needs your key. With Gemini it is free and takes a few minutes.

```powershell
.venv\Scripts\python -m energy.check_answers
```

## Does re-ranking help?

Measured with 15 real questions (`python -m energy.check_search`):

| The right page is | Before | After |
|---|---|---|
| first | 7 | **9** |
| in the top 5 | 14 | **15** |
| in the top 8, which the agent reads | 14 | **15** |

It is not better for every question. For "How much will electricity demand grow by 2050 in the 2026 outlook?", the right page fell from place 2 to 5. The settings were chosen using these same 15 questions, so new questions may do a little worse.

## Limits

- The check compares numbers, not meaning. An answer can still be wrong in its words, so open the page to be sure.
- Search always returns its closest matches, even when the reports do not contain the answer.
- Search reads text only. Numbers that appear only inside a picture of a chart are not found.
- The reports belong to their publishers and are not stored in this repository. The links are in [`energy/documents.py`](energy/documents.py).
