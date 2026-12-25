# Energy Intelligence

A chatbot that answers questions from public Ontario energy reports, and shows the document and page for every answer.

It has a chat app, search with re-ranking, and five agents: Supervisor, Q&A, Summarize, Compare and Chart.

```
              your question
                    |
                    v
               Supervisor
        picks the right agent
                    |
     +---------+----+------+---------+
     v         v           v         v
    Q&A    Summarize    Compare    Chart
     |         |           |         |
     +---------+-----------+         v
               |                IESO Excel files
               v
     search in the 8 reports
```

| Agent | Try this |
|---|---|
| Q&A | `Why is electricity demand growing?` |
| Summarize | `Summarize the 2026 outlook` |
| Compare | `How did the reasons for demand growth change from 2024 to 2026?` |
| Chart | `Draw a chart of electricity demand in the 2024, 2025 and 2026 outlooks` |

## How search works

1. **Read:** each PDF is read page by page and cut into small pieces. Every piece remembers its document, page and heading.
2. **Search by keyword:** finds exact words and numbers, such as "Pickering" or "2,500 MW" (BM25).
3. **Search by meaning:** finds the same idea in different words, such as "EV charging" and "electric cars" (ChromaDB). It runs on your computer, so it is free and needs no API key.
4. **Join:** pieces that rank high in both searches come first (Reciprocal Rank Fusion).
5. **Re-rank:** a small free model reads the question and each piece together, and improves the order. It also runs on your computer.

Two rules then change the order. If the question names no year, good pieces from the newest IESO report come before older ones. If it names no scenario, good pieces about the main forecast come before the high and low scenarios.

The reports do not write "why". They write "driven by". So "Why is demand growing?" is searched as "demand growth driven by".

## How the Supervisor works

Clear words, such as "summarize", "compare" or "chart", are enough to pick the agent. Only unclear questions ask the AI to pick. So most questions need one AI call, and unclear ones need two. A failed check adds one more.

## How the Q&A, Summarize and Compare agents work

They share one LangGraph graph with a loop. Each has its own instructions and its own way to find pages.

```
find    ->  write  ->  check  ->  answer with document and page
              ^          |
              +----------+   one more try if the check fails
```

- **Find** is different for each agent:
  - Q&A reads the best 8 pieces. If the question names no year, it also reads the best 5 pieces of the 2026 reports.
  - Summarize reads the pages where a report gives its main points, or the best 14 pieces about one topic.
  - Compare reads the same number of best pieces from each year, so no year is left out.
- If a piece is about a high or low scenario, the main forecast of that report is added before it.
- **Write** asks an AI model (Google Gemini or OpenAI) to answer using only those pieces.
- **Check** is normal code, not AI. Every statement must name a real source, and every number must be in that source or in the question, and numbers from one scenario must say so. A statement cannot name a scenario that its source does not name. If the second try also fails, the agent shows the pages and no answer.
- Compare has one more check: a statement about the 2026 outlook must have a 2026 source.
- If the reports do not have the answer, the agent is told to say so.

## How the Chart agent works

```
choose  ->  check  ->  draw
  ^           |
  +-----------+   one more try if the check fails
```

- **Choose:** the AI sees only the names of the tables and rows in the IESO Excel files, and picks some. It never sees or writes the numbers.
- **Check** is normal code: the rows must be real, and have the same unit.
- **Draw** is also normal code. It reads the numbers from Excel, saves a picture in `data/charts`, and shows the PDF page with the same figure.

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

The agents need a key. Search is free without one. You can start with Google Gemini, which has a free tier, and move to OpenAI later.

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

## Open the app

```powershell
.venv\Scripts\python -m streamlit run app.py
```

The app opens in your browser. If it does not, open http://localhost:8501. To stop it, click in the terminal and press **Ctrl+C**.

- Click an example, or type your own question. Each question is answered on its own, so write the full question.
- Click a source, or a number such as [1], to open the PDF on that page.
- The app answers 50 questions a day, to keep the cost low. To change this, add a line such as `DAILY_QUESTIONS=20` to `.env` and start the app again. Questions asked in the terminal are not counted.
- Only your own computer can open the app.

## Ask a question in the terminal

```powershell
.venv\Scripts\python -m energy.ask "How much will electricity demand grow by 2050?"
```

A chart is saved as a picture. The program prints where it is, so you can open it in VS Code. The first chart takes some seconds longer, because the Excel files are slow to open.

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

These are free. To check the agents' real answers, run the line below. It asks 28 questions, so it needs your key. With Gemini it is free and takes a few minutes.

```powershell
.venv\Scripts\python -m energy.check_answers
```

To ask only the 9 newer questions, mostly for Summarize, Compare and Chart, add `new` at the end.

## Does re-ranking help?

Measured with 15 real questions (`python -m energy.check_search`):

| The right page is | Before | After |
|---|---|---|
| first | 8 | 8 |
| in the top 5 | 14 | **15** |
| in the top 8, which the agent reads | 14 | **15** |

It is not better for every question. For "How much will electricity demand grow by 2050 in the 2025 outlook?", the right page fell from place 1 to 3. The settings were chosen using these same 15 questions, so new questions may do a little worse.

## Limits

- The check compares numbers, not meaning. An answer can still be wrong in its words, so open the page to be sure.
- Search always returns its closest matches, even when the reports do not contain the answer.
- The Chart agent can only draw tables that are in the three IESO Excel files. It does not draw the nuclear refurbishment dates.
- In the capacity charts, most resources are counted only until their contracts end. A fall to 0 does not mean the plants will close, and the chart says so.
- Search reads text only. Numbers that appear only inside a picture of a chart are not found.
- The reports belong to their publishers and are not stored in this repository. The links are in [`energy/documents.py`](energy/documents.py).
