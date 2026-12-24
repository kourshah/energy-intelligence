"""Ask the agent all test questions and check the answers. Run: python -m energy.check_answers

This uses the OpenAI key and costs a little money, so it is not part of the normal tests.
"""

import sys

import openai

from energy.ask import explain, start_agent
from energy.qa_agent import NO_ANSWER as NO_ANSWER_TEXT
from energy.questions import NO_ANSWER, QUESTIONS, Question


def has_fact(answer: str, fact: str) -> bool:
    return any(choice in answer.lower() for choice in fact.split("|"))


def find_mistakes(question: Question, answer: str, places: set[tuple[str, int]]) -> list[str]:
    mistakes = [f"missing: {fact}" for fact in question.facts if not has_fact(answer, fact)]
    if not places & question.places:
        mistakes.append("the right page is not a source")
    return mistakes


def main() -> int:
    sys.stdout.reconfigure(errors="replace")
    agent = start_agent()
    if agent is None:
        return 1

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
        for text in NO_ANSWER:
            answer, _ = agent.ask(text)
            right = answer == NO_ANSWER_TEXT
            good += right
            print(f"\n{'GOOD' if right else 'CHECK'}: {text} (not in the reports)\n{answer}")
    except openai.OpenAIError as error:
        print(explain(error))
        return 1

    print(f"\n{good} of {len(QUESTIONS) + len(NO_ANSWER)} answers are good.")
    print("Read the ones marked CHECK yourself: a right answer can use other words.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
