import logging
from typing import Any, NotRequired, TypedDict, cast
from uuid import uuid4

from filelock import Timeout
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from .config import PROMPT_VERSION, Settings
from .domain import (
    PROPOSALS, Action, Forecast, ForecastTree, Move, Offer, Operation, Outcome, Run, Scenario, Side, Turn, Variant,
    allowed_actions, forecast_actions, validate_forecast,
)
from .llm import (
    ANALYST_PROMPT, ANALYST_PROMPT_VERSION, PARTICIPANT_PROMPT, InvalidForecastScores, LangChainClient,
    MissingModelKey, ModelClient, analyst_input, participant_input,
)
from .storage import Storage, now


logger = logging.getLogger(__name__)


class RejectedOperation(Exception):
    def __init__(self, code: str, message: str, status: int = 409):
        super().__init__(message)
        self.code = code
        self.status = status


class TurnState(TypedDict):
    run: Run
    operation_id: str
    speaker: NotRequired[Side]
    attempt: NotRequired[int]
    raw: NotRequired[Any]
    issue: NotRequired[str | None]
    move: NotRequired[Move]
    turn: NotRequired[Turn]
    active: NotRequired[Offer | None]
    agreed: NotRequired[Offer | None]
    outcome: NotRequired[Outcome | None]


class ForecastState(TypedDict):
    run: Run
    variant: Variant
    operation_id: str


class Simulation:
    def __init__(self, storage: Storage, settings: Settings, client: ModelClient | None = None):
        self.storage = storage
        self.settings = settings
        self.client = client if client is not None else LangChainClient(settings)

        flow = StateGraph(TurnState)
        flow.add_node("select_speaker", self._select_speaker)
        flow.add_node("participant", self._participant)
        flow.add_node("validate", self._validate_move)
        flow.add_node("resolve", self._resolve_move)
        flow.add_node("persist", self._persist_move)
        flow.add_edge(START, "select_speaker")
        flow.add_edge("select_speaker", "participant")
        flow.add_edge("participant", "validate")
        flow.add_conditional_edges("validate", self._after_validation, {"retry": "participant", "valid": "resolve"})
        flow.add_edge("resolve", "persist")
        flow.add_edge("persist", END)
        self.turn_graph = flow.compile()

        analysis = StateGraph(ForecastState)
        analysis.add_node("forecast", self._forecast)
        analysis.add_edge(START, "forecast")
        analysis.add_edge("forecast", END)
        self.forecast_graph = analysis.compile()

    def create_run(self, template_id: str, edited: Scenario | None = None) -> Run:
        template = self.storage.template(template_id)
        return self.storage.create_run(template_id, edited or template.scenario, self.settings.generation())

    def operate(self, run_id: str, request: Operation, variant: Variant | None = None) -> Run:
        # Check the identifier before constructing a filesystem path for the lock.
        self.storage.run(run_id)
        try:
            with self.storage.lock(run_id):
                return self._operate_locked(run_id, request, variant)
        except Timeout:
            raise RejectedOperation("busy", "Trwa operacja dla tego przebiegu. Spróbuj ponownie po jej ukończeniu.") from None

    def _operate_locked(self, run_id: str, request: Operation, variant: Variant | None = None) -> Run:
        run = self.storage.run(run_id)
        operation_id = str(request.operation_id)
        kind = f"forecast:{variant}" if variant else "move"
        previous = self.storage.operation(run_id, operation_id)
        if previous is not None:
            if previous != (kind, request.expected_turn):
                raise RejectedOperation("operation_conflict", "Ten identyfikator przypisano innej operacji.")
            return run

        if variant and any(f.turn == request.expected_turn and f.variant == variant for f in run.forecasts):
            self.storage.record_operation(run_id, operation_id, kind, request.expected_turn)
            return run
        if request.expected_turn != run.completed_turn:
            raise RejectedOperation("stale_turn", "Numer tury się zmienił. Odczytaj aktualny przebieg.")
        if run.outcome is not None:
            raise RejectedOperation("finished", "Ten przebieg został zakończony.")
        if run.model.prompt_version != PROMPT_VERSION:
            raise RejectedOperation("prompt_version", "Do wznowienia użyj wersji aplikacji zgodnej z zapisanymi promptami.")

        if variant:
            if run.completed_turn == 0:
                raise RejectedOperation("no_turn", "Prognoza będzie dostępna po pierwszym ruchu.")
            self.forecast_graph.invoke({"run": run, "operation_id": operation_id, "variant": variant})
        else:
            self.turn_graph.invoke({"run": run, "operation_id": operation_id})
        return self.storage.run(run_id)

    @staticmethod
    def _select_speaker(state: TurnState) -> dict:
        return {"speaker": state["run"].next_side, "attempt": 0}

    @staticmethod
    def _instruction(prompt: str, issue: str | None) -> str:
        if issue:
            return f"{prompt}\nPonów odpowiedź i uwzględnij wynik walidacji: {issue}"
        return prompt

    @staticmethod
    def _validation_issue(error: ValueError) -> str:
        if isinstance(error, ValidationError):
            return "; ".join(
                f"{'.'.join(map(str, item['loc'])) or 'odpowiedź'}: {item['msg']}"
                for item in error.errors()[:4]
            )
        return str(error)

    def _invoke(self, run: Run, schema, prompt: str, payload: dict, issue: str | None):
        try:
            return self.client.invoke(run.model, schema, self._instruction(prompt, issue), payload), None
        except MissingModelKey:
            raise RejectedOperation("missing_key", "Ustaw GOOGLE_API_KEY lub GEMINI_API_KEY w konfiguracji backendu.", 503) from None
        except InvalidForecastScores as error:
            logger.warning("Odrzucono prognozę: %s", error)
            return None, str(error)
        except Exception as error:
            logger.warning("Błąd odpowiedzi klienta LLM (%s).", type(error).__name__)
            return None, "Dostawca nie zwrócił poprawnej odpowiedzi."

    def _participant(self, state: TurnState) -> dict:
        run = state["run"]
        raw, issue = self._invoke(
            run, Move, PARTICIPANT_PROMPT, participant_input(run, state["speaker"]), state.get("issue")
        )
        return {"raw": raw, "issue": issue, "attempt": state["attempt"] + 1}

    def _validate_move(self, state: TurnState) -> dict:
        if state["issue"]:
            return {}
        run = state["run"]
        active = run.active_offer
        try:
            move = Move.model_validate(state["raw"])
            if move.action not in allowed_actions(state["speaker"], active.side if active else None):
                raise ValueError("Wybrana akcja nie jest dostępna przy obecnej ofercie.")
            if move.action == Action.ACCEPT and (active is None or move.accepted_offer_id != active.id):
                raise ValueError("Akceptacja musi wskazywać ID aktywnej oferty drugiej strony.")
        except ValueError as error:
            return {"issue": self._validation_issue(error)}
        return {"move": move}

    @staticmethod
    def _after_validation(state: TurnState) -> str:
        if not state["issue"]:
            return "valid"
        if state["attempt"] >= state["run"].model.attempts:
            raise RejectedOperation("move_failed", "Nie udało się wygenerować poprawnego ruchu. Ponów następną turę.", 502)
        return "retry"

    @staticmethod
    def _resolve_move(state: TurnState) -> dict:
        run, move, speaker = state["run"], state["move"], state["speaker"]
        number = run.completed_turn + 1
        offer = Offer(id=str(uuid4()), side=speaker, turn=number, terms=move.terms) if move.action in PROPOSALS else None
        active = offer or run.active_offer
        outcome = None
        agreed = None
        if move.action == Action.ACCEPT:
            outcome, agreed = Outcome.AGREEMENT, active
        elif move.action == Action.END_TALKS:
            outcome = Outcome.NO_AGREEMENT
        elif number >= run.turn_limit:
            outcome = Outcome.LIMIT
        turn = Turn(
            number=number, side=speaker, action=move.action, utterance=move.utterance, offer=offer,
            accepted_offer_id=move.accepted_offer_id, created_at=now(),
        )
        return {"turn": turn, "active": None if outcome else active, "agreed": agreed, "outcome": outcome}

    def _persist_move(self, state: TurnState) -> dict:
        self.storage.save_move(
            state["run"], state["turn"], state["active"], state["agreed"], state["outcome"], state["operation_id"]
        )
        return {}

    def _forecast(self, state: ForecastState) -> dict:
        run, variant = state["run"], state["variant"]
        speaker = cast(Side, run.next_side)
        horizon = min(2, run.turn_limit - run.completed_turn)
        owners = {"a", "b", None} if variant == "A" else {run.active_offer.side if run.active_offer else None}
        payload = analyst_input(run, speaker, variant, forecast_actions(speaker, owners))
        issue = None
        failure = "Dostawca modelu nie zwrócił prognozy."
        for _ in range(run.model.attempts):
            raw, issue = self._invoke(run, ForecastTree, ANALYST_PROMPT, payload, issue)
            if issue:
                failure = issue
                continue
            try:
                tree = validate_forecast(ForecastTree.model_validate(raw), speaker, owners, horizon)
            except ValidationError as error:
                issue = self._validation_issue(error)
                failure = "Odpowiedź modelu ma błędny format."
                fields = [entry["type"] for entry in error.errors(include_input=False, include_context=False)[:4]]
                logger.warning("Odrzucono prognozę po turze %s (%s): %s", run.completed_turn, variant, fields)
                continue
            except ValueError as error:
                issue = self._validation_issue(error)
                failure = issue
                logger.warning("Odrzucono prognozę po turze %s (%s): %s", run.completed_turn, variant, issue)
                continue
            forecast = Forecast(
                turn=run.completed_turn, next_side=speaker, variant=variant, horizon=horizon, tree=tree,
                created_at=now(), prompt_version=ANALYST_PROMPT_VERSION,
            )
            self.storage.save_forecast(run.id, forecast, state["operation_id"])
            return {}
        raise RejectedOperation("forecast_failed", f"{failure} Ponów prognozę.", 502)
