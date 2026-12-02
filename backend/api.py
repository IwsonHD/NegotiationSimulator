from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .config import Settings
from .domain import Operation, Record, Run, RunSummary, Scenario, Template
from .experiment import Experiment
from .llm import ModelClient
from .simulation import RejectedOperation, Simulation
from .storage import MissingRecord, Storage


class NewRun(Record):
    template_id: str
    scenario: Scenario | None = None


def create_app(settings: Settings | None = None, client: ModelClient | None = None) -> FastAPI:
    settings = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        storage = Storage(settings.database_path)
        app.state.simulation = Simulation(storage, settings, client)
        yield

    app = FastAPI(title="Laboratorium negocjacji", lifespan=lifespan)

    def simulation() -> Simulation:
        return app.state.simulation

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
    def experiments() -> list[Experiment]:
        return [Experiment.model_validate_json(report) for report in simulation().storage.experiments()]

    return app


app = create_app()
