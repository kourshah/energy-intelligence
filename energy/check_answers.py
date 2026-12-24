"""Ask the agent all test questions and check the answers. Run: python -m energy.check_answers

This uses your AI key, so it is not part of the normal tests.
"""

import sys
import time

import openai

from energy.ai_service import explain
from energy.ask import start_agent
from energy.qa_agent import NO_ANSWER as NO_ANSWER_TEXT
from energy.questions import NO_ANSWER, QUESTIONS, Question


def has_fact(answer: str, fact: str) -> bool:
    return any(choice in answer.lower() for choice in fact.split("|"))


def find_mistakes(question: Question, answer: str, places: set[tuple[str, int]]) -> list[str]:
    mistakes = [f"missing: {fact}" for fact in question.facts if not has_fact(answer, fact)]
    if not has_fact(answer.split("\n")[0], question.first):
        mistakes.append(f"not in the first line: {question.first}")
    if not places & question.places:
        mistakes.append("the right page is not a source")
    return mistakes


def main() -> int:
    sys.stdout.reconfigure(errors="replace")
    agent = start_agent()
    if agent is None:
        return 1

    service = agent.service
    total = len(QUESTIONS) + len(NO_ANSWER)
    print(f"Asking {service.name} ({service.model}) {total} questions.")
    if service.seconds_between_questions:
        print("This takes a few minutes, to stay inside the free limit.")

    good = 0
    try:
        for question in QUESTIONS:
            answer, sources = agent.ask(question.question)
            places = {(piece.file_name, piece.page) for piece in sources}
            mistakes = find_mistakes(question, answer, places)
            good += not mistakes
            print(f"\n{'CHECK' if mistakes else 'GOOD'}: {question.question}\n{answer}")
            for mistake in mistakes:
                print(f"  -> {mistake}")
            time.sleep(service.seconds_between_questions)
        for text in NO_ANSWER:
            answer, _ = agent.ask(text)
            right = answer == NO_ANSWER_TEXT
            good += right
            print(f"\n{'GOOD' if right else 'CHECK'}: {text} (not in the reports)\n{answer}")
            time.sleep(service.seconds_between_questions)
    except openai.OpenAIError as error:
        print(explain(error, service))
        return 1

    print(f"\n{good} of {total} answers are good.")
    print("Read the ones marked CHECK yourself: a right answer can use other words.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
