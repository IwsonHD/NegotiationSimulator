import logging
from contextlib import asynccontextmanager
from threading import Lock
from typing import Literal
from uuid import UUID

from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.responses import JSONResponse
from filelock import Timeout
from pydantic import Field

from .config import Settings
from .domain import Operation, Record, Run, RunSummary, Scenario, ShortText, Template
from .experiment import Experiment, execute_experiment, prepare_experiment
from .llm import ModelClient
from .simulation import RejectedOperation, Simulation
from .storage import MissingRecord, Storage


logger = logging.getLogger(__name__)


class NewRun(Record):
    template_id: str
    scenario: Scenario | None = None


class NewExperiment(Record):
    template_id: ShortText
    runs: int = Field(ge=1, strict=True)
    turn_limit: int = Field(ge=1, le=60, strict=True)
    operation_id: UUID


class ExperimentReport(Experiment):
    status: Literal["running", "finished", "failed", "interrupted"]


def create_app(settings: Settings | None = None, client: ModelClient | None = None) -> FastAPI:
    settings = settings if settings is not None else Settings()
    scheduled: set[str] = set()
    scheduled_lock = Lock()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        storage = Storage(settings.database_path)
        app.state.simulation = Simulation(storage, settings, client)
        yield

    app = FastAPI(title="Laboratorium negocjacji", lifespan=lifespan)

    def simulation() -> Simulation:
        return app.state.simulation

    def experiment_report(report: Experiment) -> ExperimentReport:
        running = False
        if not report.finished and not report.error:
            with scheduled_lock:
                running = report.id in scheduled
            if not running:
                storage = simulation().storage
                try:
                    with storage.lock(f"experiment-{report.id}"):
                        # The worker may have finished after the list snapshot was read.
                        report = Experiment.model_validate_json(storage.experiment(report.id))
                except Timeout:
                    running = True
        if report.finished:
            status = "finished"
        elif report.error:
            status = "failed"
        else:
            status = "running" if running else "interrupted"
        return ExperimentReport(**report.model_dump(), status=status)

    def work_experiment(scenario: Scenario, report: Experiment):
        try:
            execute_experiment(simulation(), scenario, report)
        except Exception as error:
            logger.error("Błąd zadania eksperymentu (%s).", type(error).__name__)
        finally:
            with scheduled_lock:
                scheduled.discard(report.id)

    @app.exception_handler(MissingRecord)
    async def missing(request: Request, error: MissingRecord):
        return JSONResponse(status_code=404, content={"code": "not_found", "message": str(error)})

    @app.exception_handler(RejectedOperation)
    async def rejected(request: Request, error: RejectedOperation):
        return JSONResponse(status_code=error.status, content={"code": error.code, "message": str(error)})

    @app.get("/api/health", include_in_schema=False)
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/scenarios")
    def list_scenarios() -> list[Template]:
        return simulation().storage.templates()

    @app.post("/api/scenarios", status_code=201)
    def create_scenario(body: Scenario) -> Template:
        return simulation().storage.save_template(body)

    @app.put("/api/scenarios/{identifier}")
    def update_scenario(identifier: str, body: Scenario) -> Template:
        return simulation().storage.save_template(body, identifier)

    @app.get("/api/runs")
    def list_runs() -> list[RunSummary]:
        return simulation().storage.runs()

    @app.post("/api/runs", status_code=201)
    def create_run(body: NewRun) -> Run:
        return simulation().create_run(body.template_id, body.scenario)

    @app.get("/api/runs/{identifier}")
    def get_run(identifier: UUID) -> Run:
        return simulation().storage.run(str(identifier))

    @app.post("/api/runs/{identifier}/move")
    def move(identifier: UUID, body: Operation) -> Run:
        return simulation().operate(str(identifier), body)

    @app.post("/api/runs/{identifier}/forecast")
    def forecast(identifier: UUID, body: Operation) -> Run:
        return simulation().operate(str(identifier), body, "B")

    @app.get("/api/experiments")
    def experiments() -> list[ExperimentReport]:
        return [
            experiment_report(Experiment.model_validate_json(report)) for report in simulation().storage.experiments()
        ]

    @app.post("/api/experiments", status_code=202)
    def start_experiment(body: NewExperiment, background: BackgroundTasks) -> ExperimentReport:
        engine = simulation()
        identifier = str(body.operation_id)
        scenario, report = prepare_experiment(
            engine, body.template_id, body.runs, body.turn_limit, identifier=identifier,
        )
        with scheduled_lock:
            created = engine.storage.insert_experiment(report.id, report.created_at, report.model_dump_json())
            if created:
                scheduled.add(report.id)
                background.add_task(work_experiment, scenario, report)
        if not created:
            report = Experiment.model_validate_json(engine.storage.experiment(identifier))
            if (report.template_id, report.requested_runs, report.turn_limit) != (
                body.template_id, body.runs, body.turn_limit,
            ):
                raise RejectedOperation("operation_conflict", "Ten identyfikator przypisano innej serii.")
        return experiment_report(report)

    return app


app = create_app()
