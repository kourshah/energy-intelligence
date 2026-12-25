"""Ask all test questions and check the answers. Run: python -m energy.check_answers

Only the newer agents (Summarize, Compare, Chart): python -m energy.check_answers new

This uses your AI key, so it is not part of the normal tests.
"""

import re
import sys
import time

import openai

from energy.ai_service import explain
from energy.ask import start_supervisor
from energy.chart_agent import NO_CHART as NO_CHART_TEXT
from energy.documents import REPORTS
from energy.questions import MORE_QUESTIONS, NO_ANSWER, NO_CHART, QUESTIONS, Question
from energy.report_agent import NO_ANSWER as NO_ANSWER_TEXT
from energy.report_agent import has_wrong_reasons


def has_fact(answer: str, fact: str) -> bool:
    return any(choice in answer.lower() for choice in fact.split("|"))


def get_file(source) -> str:
    """The PDF a source is in. The link has it for every kind of source."""
    url = source.link.split("#")[0]
    return next((name for name, report in REPORTS.items() if report.url == url), "")


def find_mistakes(question: Question, answer: str, places: set[tuple[str, int]]) -> list[str]:
    mistakes = [f"missing: {fact}" for fact in question.facts if not has_fact(answer, fact)]
    if not has_fact(answer.split("\n")[0], question.first):
        mistakes.append(f"not in the first line: {question.first}")
    for start, fact in question.lines:
        # A high or low scenario alone does not show what the main forecast says.
        lines = [
            line
            for line in answer.split("\n")
            if line.startswith(start) and not re.search("(high|low)[- ]demand", line.lower())
        ]
        if not any(has_fact(line, fact) for line in lines):
            mistakes.append(f'the "{start}" line does not say: {fact}')
    for line in answer.split("\n"):
        if has_wrong_reasons(line):
            mistakes.append(f"gives reasons for a lower forecast as reasons for growth: {line}")
    if not places & question.places:
        mistakes.append("the right page is not a source")
    return mistakes


def main() -> int:
    sys.stdout.reconfigure(errors="replace")
    supervisor = start_supervisor()
    if supervisor is None:
        return 1

    service = supervisor.service
    # Add "new" to ask only the questions for the newer agents.
    questions = MORE_QUESTIONS if "new" in sys.argv[1:] else QUESTIONS + MORE_QUESTIONS
    no_answers = [(NO_CHART, NO_CHART_TEXT)]
    if "new" not in sys.argv[1:]:
        no_answers += [(text, NO_ANSWER_TEXT) for text in NO_ANSWER]
    total = len(questions) + len(no_answers)
    print(f"Asking {service.name} ({service.model}) {total} questions.")
    if service.seconds_between_questions:
        print("This takes a few minutes, to stay inside the free limit.")

    good = 0
    try:
        for question in questions:
            agent, reply = supervisor.ask(question.question)
            places = {(get_file(source), source.page) for source in reply.sources}
            mistakes = find_mistakes(question, reply.text, places)
            if agent != question.agent:
                mistakes.append(f"the {agent} agent answered, not the {question.agent} agent")
            good += not mistakes
            print(f"\n{'CHECK' if mistakes else 'GOOD'}: {question.question}\n{reply.text}")
            for mistake in mistakes:
                print(f"  -> {mistake}")
            time.sleep(service.seconds_between_questions)
        for text, right_answer in no_answers:
            _, reply = supervisor.ask(text)
            right = reply.text == right_answer
            good += right
            print(f"\n{'GOOD' if right else 'CHECK'}: {text} (not in the reports)\n{reply.text}")
            time.sleep(service.seconds_between_questions)
    except openai.OpenAIError as error:
        print(explain(error, service))
        return 1

    print(f"\n{good} of {total} answers are good.")
    print("Read the ones marked CHECK yourself: a right answer can use other words.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
