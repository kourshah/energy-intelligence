"""The chat app. Run: python -m streamlit run app.py"""

import re

import openai
import streamlit as st

from energy.ai_service import SetupError, explain
from energy.ask import AGENT_NAMES, load_supervisor
from energy.chart_agent import TableSource
from energy.daily_limit import get_limit, questions_left, use_question
from energy.documents import PDFS
from energy.report_agent import Reply

# One example for each agent.
EXAMPLES = [
    "Why is electricity demand growing?",
    "Summarize the 2026 outlook",
    "Compare the demand forecast in the 2025 and 2026 outlooks",
    "Draw a chart of electricity demand in the 2024, 2025 and 2026 outlooks",
]
LONGEST_QUESTION = 500  # letters

# Streamlit reads these as formatting. Without this, "$5 to $7" becomes a math formula.
SPECIAL = re.compile(r"([\\`*_{}\[\]()#+\-.!|~$<>:])")


@st.cache_resource(show_spinner="Getting ready. This takes some seconds...")
def get_supervisor():
    """Load the search and the agents once, and keep them for every question."""
    return load_supervisor()


def show_plain(text: str) -> str:
    """Make Streamlit show the text exactly as it is."""
    return SPECIAL.sub(r"\\\1", text)


def add_links(text: str, sources: list) -> str:
    """Make each [1] open its page, and put each line in its own paragraph."""
    links = {f"[{number}]": source.link for number, source in enumerate(sources, start=1)}
    parts = re.split(r"(\[\d+\])", text)
    shown = [
        f"[{show_plain(part)}]({links[part]})" if part in links else show_plain(part)
        for part in parts
    ]
    return "".join(shown).replace("\n", "\n\n")


def show_answer(agent: str, reply: Reply) -> None:
    st.markdown(add_links(reply.text, reply.sources))
    if reply.chart and reply.chart.exists():
        st.image(reply.chart)
    if reply.sources:
        lines = ["**Sources**"]
        for number, source in enumerate(reply.sources, start=1):
            line = f"{number}. [{show_plain(source.title)}, page {source.page}]({source.link})"
            if isinstance(source, TableSource):
                line += f" · [numbers in Excel]({source.excel_link}), sheet {show_plain(source.sheet)}"
            lines.append(line)
        st.markdown(lines[0] + "\n\n" + "\n".join(lines[1:]))
    st.caption(f"Answered by the {AGENT_NAMES[agent]} agent")


def ask_later(question: str | None = None) -> None:
    """Keep the question. The page is drawn again with the buttons off, and then it is asked."""
    st.session_state.waiting = question or st.session_state.typed


def answer(supervisor, question: str) -> dict:
    """Ask the question, and return what to show."""
    if not use_question():
        return {"error": "There are no questions left for today. Come back tomorrow."}
    try:
        agent, reply = supervisor.ask(question)
    except openai.OpenAIError as error:
        return {"error": explain(error, supervisor.service)}
    return {"agent": agent, "reply": reply}


def show_sidebar(supervisor, busy: bool) -> None:
    with st.sidebar:
        st.metric("Questions left today", f"{questions_left()} of {get_limit()}")
        if st.button("Clear the chat", disabled=busy, width="stretch"):
            st.session_state.chat = []
            st.rerun()
        st.caption(
            "Answers come only from the reports below and the IESO Excel files. They can still be "
            "wrong, so open the page to check. This is a portfolio project, "
            "not made by the IESO or the Ontario government."
        )
        st.caption(
            f"Your questions are sent to {supervisor.service.name}. Do not type anything private."
        )
        st.subheader("The reports")
        st.markdown("\n".join(f"- [{show_plain(pdf.title)}]({pdf.url})" for pdf in PDFS))


def main() -> None:
    st.set_page_config(page_title="Energy Intelligence", page_icon="⚡")
    st.title("⚡ Energy Intelligence")
    st.write("Ask about Ontario's electricity. Every answer shows the document and page.")

    try:
        supervisor = get_supervisor()
        left = questions_left()
    except SetupError as error:
        st.error(show_plain(str(error)))
        st.write("Then stop the app with Ctrl+C in the terminal, and start it again.")
        st.stop()

    chat = st.session_state.setdefault("chat", [])
    # Taken out first, so a question is never asked (and counted) twice.
    question = st.session_state.pop("waiting", None)
    busy = question is not None

    show_sidebar(supervisor, busy)
    st.chat_input(
        "Ask a question" if left or busy else "No questions left today",
        key="typed", on_submit=ask_later, max_chars=LONGEST_QUESTION,
        disabled=busy or left == 0,
    )
    if left == 0 and not busy:
        st.info("There are no questions left for today. Come back tomorrow.")

    examples = st.empty()  # always here, so the examples disappear as soon as one is clicked
    if not chat and not busy:
        with examples.container():
            st.caption("Each question is answered on its own, so write the full question. Try one:")
            for example in EXAMPLES:
                st.button(example, on_click=ask_later, args=(example,), disabled=left == 0,
                          width="stretch")

    for turn in chat:
        with st.chat_message("user"):
            st.markdown(show_plain(turn["question"]))
        with st.chat_message("assistant"):
            if "error" in turn:
                st.error(show_plain(turn["error"]))
            else:
                show_answer(turn["agent"], turn["reply"])

    if busy:
        with st.chat_message("user"):
            st.markdown(show_plain(question))
        with st.chat_message("assistant"), st.spinner("Reading the reports..."):
            result = answer(supervisor, question)
        chat.append({"question": question, **result})
        st.rerun()


main()
