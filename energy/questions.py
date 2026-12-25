"""The test questions, with the pages and facts a good answer needs."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Question:
    question: str
    # The (file, page) places that contain the answer.
    places: frozenset[tuple[str, int]]
    # The answer must contain every one of these. "a|b" means a or b.
    facts: tuple[str, ...]
    # The first line of the answer must contain this, so the main point comes first.
    first: str = ""
    # (start, fact): the line that starts with this must contain the fact.
    lines: tuple[tuple[str, str], ...] = ()
    # The agent that should answer.
    agent: str = "qa"


def ask(
    question: str,
    places: set[tuple[str, int]],
    *facts: str,
    first: str = "",
    lines: tuple[tuple[str, str], ...] = (),
    agent: str = "qa",
) -> Question:
    return Question(question, frozenset(places), facts, first, lines, agent)


QUESTIONS = [
    ask("How much will electricity demand grow by 2050 in the 2026 outlook?", {("ieso_apo_2026.pdf", 3), ("ieso_apo_2026.pdf", 18)}, "65", first="65"),
    ask("How much will electricity demand grow by 2050 in the 2025 outlook?", {("ieso_apo_2025.pdf", 3), ("ieso_apo_2025.pdf", 16)}, "75"),
    ask("What is the reserve margin requirement in the 2024 outlook?", {("ieso_apo_2024.pdf", 47), ("ieso_apo_2024.pdf", 48)}, "15", "12", "13", "16", "11", "high nuclear"),
    ask("Can my power be cut off in winter if I cannot pay?", {("ontario_energy_plan_2025.pdf", 16)}, "november 15|nov. 15", "april 30"),
    ask("lithium refinery Thunder Bay", {("ieso_apo_2026.pdf", 58)}, "thunder bay"),
    ask("new power line between Wawa and Porcupine", {("ontario_energy_plan_2025.pdf", 73)}, "230"),
    ask("Which months does the December 2025 Reliability Outlook cover?", {("ieso_reliability_2025_12.pdf", 1), ("ieso_reliability_2025_12.pdf", 2)}, "january 2026", "june 2027"),
    ask("Where is the first small modular reactor being built?", {("ontario_energy_plan_2025.pdf", 47)}, "darlington"),
    ask("Is winter 2027 a good time to plan outages?", {("ieso_reliability_2026_12.pdf", 3)}, "challenging"),
    ask("How many EVs will be on the road by 2030?", {("ontario_energy_plan_2025.pdf", 81)}, "one million|1 million"),
    ask("Volkswagen battery factory", {("ieso_apo_2024.pdf", 23)}, "st. thomas"),
    ask("What share of homes are heated with natural gas?", {("ontario_energy_plan_2025.pdf", 11)}, "75"),
    ask("297 TWh", {("ieso_apo_2026.pdf", 19), ("ieso_demand_2026.pdf", 28)}, "2050", "high-demand scenario|high demand scenario|high electricity demand scenario"),
    ask("What is the difference between capacity and energy?", {("ontario_energy_plan_2025.pdf", 21)}, "maximum", "over a period|over time"),
    ask("How many electric trucks will there be in 2050 in the 2025 outlook?", {("ieso_apo_2025.pdf", 25)}, "90,000"),
]

# The reports do not answer these, so the agent must say so.
NO_ANSWER = [
    "What is the capital of France?",
    "Who won the Stanley Cup in 2024?",
    "What will electricity demand be in Ontario in 2080?",
    "Which energy company's shares should I buy?",
]

# Questions for the other agents, and one that must use the newest report.
MORE_QUESTIONS = [
    ask("Why is electricity demand growing?", {("ieso_apo_2026.pdf", 17), ("ieso_demand_2026.pdf", 30)}, "data cent", "electri"),
    ask("Summarize the 2026 outlook", {("ieso_apo_2026.pdf", 3)}, "65", agent="summarize"),
    ask("Summarize what the reports say about data centres", {("ieso_demand_2026.pdf", 8), ("ieso_demand_2026.pdf", 9)}, "22.6", agent="summarize"),
    ask("How did the reasons for demand growth change from 2024 to 2026?", {("ieso_apo_2026.pdf", 17), ("ieso_demand_2026.pdf", 30)}, lines=(("2024", "population|industr"), ("2025", "data cent"), ("2026", "data cent")), agent="compare"),
    ask("Compare the demand forecast in the 2025 and 2026 outlooks", {("ieso_apo_2026.pdf", 3)}, lines=(("2025", "75"), ("2025", "data cent"), ("2026", "65"), ("2026", "data cent")), agent="compare"),
    ask("Draw a chart of electricity demand in the 2024, 2025 and 2026 outlooks", {("ieso_apo_2024.pdf", 19), ("ieso_apo_2025.pdf", 18), ("ieso_apo_2026.pdf", 17)}, "245.4", "262.5", "250.6", agent="chart"),
    ask("Chart the installed capacity by fuel type", {("ieso_apo_2026.pdf", 28)}, "nuclear: 9.27", "15.5", agent="chart"),
    ask("Show me how much electricity homes will use each year", {("ieso_apo_2025.pdf", 18)}, "63.27", "because the 2026 excel file", agent="chart"),
]

# The Excel files do not have this, so the Chart agent must say so.
NO_CHART = "Draw a chart of the price of electricity"
