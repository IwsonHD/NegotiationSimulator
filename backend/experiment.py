import argparse
from collections.abc import Callable
from statistics import mean
from typing import Literal
from uuid import uuid4

from pydantic import Field

from .config import Settings
from .domain import Action, Forecast, ModelConfig, Operation, Record, Scenario, Variant
from .seed import DEMO_ID
from .simulation import RejectedOperation, Simulation
from .storage import MissingRecord, Storage, now


class Observation(Record):
    run_id: str
    turn: int
    actual: Action
    a: dict[Action, float]
    b: dict[Action, float]


class Skipped(Record):
    run_id: str
    turn: int
    operation: Literal["move", "A", "B"]
    code: str
    message: str


class Metrics(Record):
    top1: float | None = None
    actual_probability: float | None = None


class Experiment(Record):
    id: str
    created_at: str
    template_id: str
    scenario_name: str
    requested_runs: int
    turn_limit: int
    model: ModelConfig
    run_ids: list[str] = Field(default_factory=list)
    observations: list[Observation] = Field(default_factory=list)
    skipped: list[Skipped] = Field(default_factory=list)
    a: Metrics = Field(default_factory=Metrics)
    b: Metrics = Field(default_factory=Metrics)
    difference: Metrics = Field(default_factory=Metrics)
    finished: bool = False
    completed_runs: int | None = None
    error: str | None = None


def distribution(forecast: Forecast) -> dict[Action, float]:
    predicted = {branch.action: branch.probability for branch in forecast.tree.branches}
    return {action: predicted.get(action, 0.0) for action in Action}


def metrics(rows: list[Observation], variant: Variant) -> Metrics:
    if not rows:
        return Metrics()
    distributions = [(row.actual, row.a if variant == "A" else row.b) for row in rows]
    return Metrics(
        top1=mean(max(Action, key=probs.__getitem__) == actual for actual, probs in distributions),
        actual_probability=mean(probs[actual] for actual, probs in distributions),
    )


def prepare_experiment(
    simulation: Simulation,
    template_id: str,
    count: int,
    turn_limit: int | None,
    *,
    identifier: str | None = None,
) -> tuple[Scenario, Experiment]:
    scenario = simulation.storage.template(template_id).scenario
    if turn_limit is not None:
        scenario = scenario.model_copy(update={"turn_limit": turn_limit})
    report = Experiment(
        id=identifier or str(uuid4()), created_at=now(), template_id=template_id, scenario_name=scenario.name,
        requested_runs=count, turn_limit=scenario.turn_limit, model=simulation.settings.generation(),
        completed_runs=0,
    )
    return scenario, report


def execute_experiment(
    simulation: Simulation, scenario: Scenario, report: Experiment, on_run: Callable[[int, str], None] | None = None,
) -> Experiment:
    storage = simulation.storage
    with storage.lock(f"experiment-{report.id}"):
        try:
            return _run_series(simulation, scenario, report, on_run)
        except Exception:
            report.error = "Eksperyment przerwano z powodu błędu backendu."
            storage.save_experiment(report.id, report.created_at, report.model_dump_json())
            raise


def run_experiment(
    simulation: Simulation,
    template_id: str,
    count: int,
    turn_limit: int | None,
    on_run: Callable[[int, str], None] | None = None,
) -> Experiment:
    scenario, report = prepare_experiment(simulation, template_id, count, turn_limit)
    return execute_experiment(simulation, scenario, report, on_run)


def _run_series(
    simulation: Simulation, scenario: Scenario, report: Experiment, on_run: Callable[[int, str], None] | None,
) -> Experiment:
    storage = simulation.storage

    def save():
        report.a = metrics(report.observations, "A")
        report.b = metrics(report.observations, "B")
        if report.observations:
            report.difference = Metrics(
                top1=report.b.top1 - report.a.top1,
                actual_probability=report.b.actual_probability - report.a.actual_probability,
            )
        storage.save_experiment(report.id, report.created_at, report.model_dump_json())

    save()
    for index in range(report.requested_runs):
        # Keep a complete A/B pair and its next movement at one exclusive boundary.
        run_id = str(uuid4())
        with storage.lock(run_id):
            run = storage.create_run(report.template_id, scenario, report.model, identifier=run_id)
            report.run_ids.append(run.id)
            save()
            if on_run:
                on_run(index + 1, run.id)
            while run.outcome is None:
                boundary = run.completed_turn
                stage = "move"
                try:
                    if boundary > 0:
                        for stage in ("A", "B"):
                            request = Operation(expected_turn=boundary, operation_id=uuid4())
                            run = simulation._operate_locked(run.id, request, stage)
                    stage = "move"
                    request = Operation(expected_turn=boundary, operation_id=uuid4())
                    run = simulation._operate_locked(run.id, request)
                except RejectedOperation as error:
                    report.skipped.append(Skipped(
                        run_id=run.id, turn=boundary, operation=stage, code=error.code, message=str(error)
                    ))
                    break

                if boundary > 0:
                    forecasts = {item.variant: item for item in run.forecasts if item.turn == boundary}
                    report.observations.append(Observation(
                        run_id=run.id, turn=boundary, actual=run.turns[-1].action,
                        a=distribution(forecasts["A"]), b=distribution(forecasts["B"]),
                    ))
                    save()
            report.completed_runs = index + 1
            save()
    report.finished = True
    save()
    return report


def _percent(value: float | None, signed: bool = False) -> str:
    if value is None:
        return "—"
    return f"{value * 100:+.2f} p.p." if signed else f"{value:.2%}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Porównaj prognozy A/B symulowanych negocjacji.")
    parser.add_argument("--scenario", default=DEMO_ID, help="Identyfikator szablonu scenariusza")
    parser.add_argument("--runs", type=int, default=3, help="Liczba przebiegów")
    parser.add_argument("--turn-limit", type=int, help="Limit tur zamiast wartości z szablonu (1–60)")
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs musi być większe od zera")
    if args.turn_limit is not None and not 1 <= args.turn_limit <= 60:
        parser.error("--turn-limit musi należeć do zakresu 1–60")

    settings = Settings()
    storage = Storage(settings.database_path)
    simulation = Simulation(storage, settings)
    try:
        report = run_experiment(
            simulation, args.scenario, args.runs, args.turn_limit,
            on_run=lambda index, identifier: print(f"Przebieg {index}/{args.runs}  #/historia/{identifier}", flush=True),
        )
    except MissingRecord as error:
        parser.error(str(error))

    print(f"Raport {report.id} · model {report.model.model}")
    print(f"Przebiegi {len(report.run_ids)} · kompletne pary {len(report.observations)} · pominięte po błędzie {len(report.skipped)}")
    print(f"{'Wskaźnik':<39} {'A':>12} {'B':>12} {'B − A':>13}")
    for name, field in (("Trafienia najprawdopodobniejszej akcji", "top1"), ("Śr. P(faktycznej akcji)", "actual_probability")):
        print(f"{name:<39} {_percent(getattr(report.a, field)):>12} "
              f"{_percent(getattr(report.b, field)):>12} {_percent(getattr(report.difference, field), True):>13}")
    print("Remisy: " + " → ".join(action.value for action in Action))
    for row in report.skipped:
        print(f"Pominięto {row.run_id}, punkt po turze {row.turn}, operacja {row.operation}: {row.message}")
    print(f"Wyniki zapisano w {storage.path} i udostępniono w zakładce Eksperymenty.")
    return int(bool(report.skipped))


if __name__ == "__main__":
    raise SystemExit(main())
