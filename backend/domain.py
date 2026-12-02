from enum import StrEnum
from math import fsum, isclose
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


Side = Literal["a", "b"]
Variant = Literal["A", "B"]
ShortText = Annotated[str, Field(min_length=1, max_length=120)]
LongText = Annotated[str, Field(min_length=1, max_length=4000)]
Probability = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False, strict=True)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Action(StrEnum):
    OFFER = "offer"
    COUNTEROFFER = "counteroffer"
    ACCEPT = "accept"
    ASK = "ask"
    INFORM = "inform"
    END_TALKS = "end_talks"


# The enum order also breaks ties in the experiment.
CATALOG = {
    Action.OFFER: "Złóż ofertę, gdy nie ma aktywnej oferty drugiej strony.",
    Action.COUNTEROFFER: "Zastąp aktywną ofertę drugiej strony własną propozycją.",
    Action.ACCEPT: "Zaakceptuj aktywną ofertę drugiej strony i zakończ rozmowę.",
    Action.ASK: "Zadaj pytanie. Aktywna oferta pozostaje bez zmian.",
    Action.INFORM: "Przekaż informację. Aktywna oferta pozostaje bez zmian.",
    Action.END_TALKS: "Zakończ rozmowę bez ugody.",
}
TERMINAL_ACTIONS = {Action.ACCEPT, Action.END_TALKS}
PROPOSALS = {Action.OFFER, Action.COUNTEROFFER}


class Outcome(StrEnum):
    AGREEMENT = "agreement"
    NO_AGREEMENT = "no_agreement"
    LIMIT = "limit"


class Profile(Record):
    name: ShortText
    role: ShortText
    private_goals: LongText
    private_information: LongText


class Scenario(Record):
    name: ShortText
    description: LongText
    conditions: LongText
    a: Profile
    b: Profile
    starting_side: Side = "a"
    turn_limit: int = Field(default=8, ge=1, le=60)


class Template(Record):
    id: str
    scenario: Scenario
    updated_at: str


class Term(Record):
    name: ShortText
    value: ShortText
    unit: ShortText | None


class Move(Record):
    action: Action
    utterance: Annotated[str, Field(min_length=1, max_length=1200)]
    terms: list[Term] = Field(max_length=12)
    accepted_offer_id: ShortText | None

    @model_validator(mode="after")
    def check_fields(self):
        if bool(self.terms) != (self.action in PROPOSALS):
            raise ValueError("Warunki podaj wyłącznie przy ofercie lub kontrofercie.")
        if (self.accepted_offer_id is not None) != (self.action == Action.ACCEPT):
            raise ValueError("ID oferty podaj wyłącznie przy akceptacji.")
        if len({term.name.casefold() for term in self.terms}) != len(self.terms):
            raise ValueError("Nazwy warunków muszą być unikalne.")
        return self


class Offer(Record):
    id: str
    side: Side
    turn: int
    terms: list[Term]


class Turn(Record):
    number: int
    side: Side
    action: Action
    utterance: str
    offer: Offer | None
    accepted_offer_id: str | None
    created_at: str


class Assessment(Record):
    description: Annotated[str, Field(min_length=1, max_length=180)]
    probability: Probability
    rationale: Annotated[str, Field(min_length=1, max_length=240)]


class Prediction(Assessment):
    speaker: Side
    action: Action


class Branch(Prediction):
    children: list[Prediction] = Field(max_length=len(Action))


class ForecastTree(Record):
    branches: list[Branch] = Field(min_length=1, max_length=len(Action))


class Forecast(Record):
    turn: int
    next_side: Side
    variant: Variant
    horizon: Literal[1, 2]
    tree: ForecastTree
    created_at: str
    prompt_version: str | None = None


class ModelConfig(Record):
    model: str
    temperature: float | None
    max_tokens: int
    timeout: float
    attempts: int
    prompt_version: str


class RunSummary(Record):
    id: str
    template_id: str
    name: str
    created_at: str
    completed_turn: int
    turn_limit: int
    outcome: Outcome | None
    model: ModelConfig


class Run(RunSummary):
    scenario: Scenario
    next_side: Side | None
    active_offer: Offer | None
    agreed_offer: Offer | None
    turns: list[Turn]
    forecasts: list[Forecast]


class Operation(Record):
    expected_turn: int = Field(ge=0, le=60)
    operation_id: UUID


def other(side: Side) -> Side:
    return "b" if side == "a" else "a"


def next_speaker(scenario: Scenario, completed_turn: int) -> Side:
    return other(scenario.starting_side) if completed_turn % 2 else scenario.starting_side


def allowed_actions(speaker: Side, owner: Side | None) -> set[Action]:
    if owner is None or owner == speaker:
        return {Action.OFFER, Action.ASK, Action.INFORM, Action.END_TALKS}
    return {Action.COUNTEROFFER, Action.ACCEPT, Action.ASK, Action.INFORM, Action.END_TALKS}


def forecast_actions(speaker: Side, owners: set[Side | None]) -> dict[Action, set[Action]]:
    root = set().union(*(allowed_actions(speaker, owner) for owner in owners))
    replies = {}
    for action in Action:
        if action in root:
            next_owners = {speaker} if action in PROPOSALS else owners
            replies[action] = set() if action in TERMINAL_ACTIONS else set().union(
                *(allowed_actions(other(speaker), owner) for owner in next_owners)
            )
    return replies


def validate_distribution(nodes: list[Prediction], speaker: Side, allowed: set[Action], level: str):
    categories = {node.action for node in nodes}
    if categories != allowed or len(categories) != len(nodes):
        expected = ", ".join(sorted(allowed))
        raise ValueError(f"{level}. Wymagana jedna pozycja dla każdej z akcji: {expected}.")
    if any(node.speaker != speaker for node in nodes):
        raise ValueError(f"{level}. Mówca musi mieć identyfikator {speaker}.")
    if not isclose(fsum(node.probability for node in nodes), 1.0, abs_tol=0.0001):
        raise ValueError(f"{level}. Prawdopodobieństwa w rozkładzie muszą sumować się do 1.")


def validate_forecast(
    tree: ForecastTree, speaker: Side, owners: set[Side | None], horizon: int
) -> ForecastTree:
    replies = forecast_actions(speaker, owners)
    validate_distribution(tree.branches, speaker, set(replies), "Pierwszy poziom prognozy")
    for branch in tree.branches:
        if branch.action in TERMINAL_ACTIONS and branch.children:
            raise ValueError(f"Akcja {branch.action} kończy rozmowę. Nie może mieć potomków.")
        if horizon == 1:
            branch.children = []
        if horizon == 1 or branch.action in TERMINAL_ACTIONS:
            continue
        if not branch.children and branch.probability == 0:
            continue
        validate_distribution(
            branch.children, other(speaker), replies[branch.action], f"Odpowiedzi po akcji {branch.action}"
        )
    return tree
