import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from filelock import FileLock

from .domain import Forecast, ModelConfig, Offer, Outcome, Run, RunSummary, Scenario, Template, Turn, next_speaker
from .seed import DEMO, DEMO_ID


SCHEMA = """
CREATE TABLE IF NOT EXISTS templates (
    id TEXT PRIMARY KEY, scenario TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, template_id TEXT NOT NULL REFERENCES templates(id),
    scenario TEXT NOT NULL, model TEXT NOT NULL, created_at TEXT NOT NULL,
    completed_turn INTEGER NOT NULL DEFAULT 0, outcome TEXT,
    active_offer_id TEXT REFERENCES offers(id), agreed_offer_id TEXT REFERENCES offers(id)
);
CREATE TABLE IF NOT EXISTS turns (
    run_id TEXT NOT NULL REFERENCES runs(id), number INTEGER NOT NULL, body TEXT NOT NULL,
    PRIMARY KEY (run_id, number)
);
CREATE TABLE IF NOT EXISTS offers (
    id TEXT PRIMARY KEY, run_id TEXT NOT NULL, turn INTEGER NOT NULL, body TEXT NOT NULL,
    FOREIGN KEY (run_id, turn) REFERENCES turns(run_id, number)
);
CREATE TABLE IF NOT EXISTS forecasts (
    run_id TEXT NOT NULL, turn INTEGER NOT NULL, variant TEXT NOT NULL, body TEXT NOT NULL,
    PRIMARY KEY (run_id, turn, variant),
    FOREIGN KEY (run_id, turn) REFERENCES turns(run_id, number)
);
CREATE TABLE IF NOT EXISTS operations (
    run_id TEXT NOT NULL REFERENCES runs(id), id TEXT NOT NULL,
    kind TEXT NOT NULL, expected_turn INTEGER NOT NULL,
    PRIMARY KEY (run_id, id)
);
CREATE TABLE IF NOT EXISTS experiments (
    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, report TEXT NOT NULL
);
"""


class MissingRecord(Exception):
    pass


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Storage:
    def __init__(self, path: Path):
        self.path = path.resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock_dir = self.path.with_name(self.path.name + ".locks")
        self.lock_dir.mkdir(exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(SCHEMA)
            db.execute(
                "INSERT OR IGNORE INTO templates VALUES (?, ?, ?)",
                (DEMO_ID, DEMO.model_dump_json(), now()),
            )

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                yield db
        finally:
            db.close()

    def lock(self, run_id: str) -> FileLock:
        return FileLock(self.lock_dir / f"{run_id}.lock", timeout=0)

    def templates(self) -> list[Template]:
        with self.connect() as db:
            rows = db.execute("SELECT * FROM templates ORDER BY updated_at DESC, id").fetchall()
        return [self._template(row) for row in rows]

    def template(self, identifier: str) -> Template:
        with self.connect() as db:
            row = db.execute("SELECT * FROM templates WHERE id = ?", (identifier,)).fetchone()
        if row is None:
            raise MissingRecord("Nie znaleziono szablonu scenariusza.")
        return self._template(row)

    @staticmethod
    def _template(row: sqlite3.Row) -> Template:
        return Template(
            id=row["id"], scenario=Scenario.model_validate_json(row["scenario"]), updated_at=row["updated_at"]
        )

    def save_template(self, scenario: Scenario, identifier: str | None = None) -> Template:
        updated = now()
        with self.connect() as db:
            if identifier is None:
                identifier = str(uuid4())
                db.execute("INSERT INTO templates VALUES (?, ?, ?)", (identifier, scenario.model_dump_json(), updated))
            else:
                result = db.execute(
                    "UPDATE templates SET scenario = ?, updated_at = ? WHERE id = ?",
                    (scenario.model_dump_json(), updated, identifier),
                )
                if result.rowcount == 0:
                    raise MissingRecord("Nie znaleziono szablonu scenariusza.")
        return Template(id=identifier, scenario=scenario, updated_at=updated)

    def create_run(self, template_id: str, scenario: Scenario, model: ModelConfig, identifier: str | None = None) -> Run:
        identifier = identifier or str(uuid4())
        with self.connect() as db:
            db.execute(
                "INSERT INTO runs (id, template_id, scenario, model, created_at) VALUES (?, ?, ?, ?, ?)",
                (identifier, template_id, scenario.model_dump_json(), model.model_dump_json(), now()),
            )
        return self.run(identifier)

    @staticmethod
    def _summary(row: sqlite3.Row, scenario: Scenario) -> RunSummary:
        return RunSummary(
            id=row["id"], template_id=row["template_id"], name=scenario.name,
            created_at=row["created_at"], completed_turn=row["completed_turn"], turn_limit=scenario.turn_limit,
            outcome=row["outcome"], model=ModelConfig.model_validate_json(row["model"]),
        )

    def runs(self) -> list[RunSummary]:
        with self.connect() as db:
            rows = db.execute("SELECT * FROM runs ORDER BY created_at DESC").fetchall()
        return [self._summary(row, Scenario.model_validate_json(row["scenario"])) for row in rows]

    def run(self, identifier: str) -> Run:
        with self.connect() as db:
            db.execute("BEGIN")
            row = db.execute("SELECT * FROM runs WHERE id = ?", (identifier,)).fetchone()
            if row is None:
                raise MissingRecord("Nie znaleziono przebiegu.")
            scenario = Scenario.model_validate_json(row["scenario"])
            summary = self._summary(row, scenario)
            turns = [
                Turn.model_validate_json(item["body"])
                for item in db.execute("SELECT body FROM turns WHERE run_id = ? ORDER BY number", (identifier,))
            ]
            forecasts = [
                Forecast.model_validate_json(item["body"])
                for item in db.execute(
                    "SELECT body FROM forecasts WHERE run_id = ? ORDER BY turn, variant", (identifier,)
                )
            ]
            return Run(
                **summary.model_dump(),
                scenario=scenario,
                next_side=next_speaker(scenario, summary.completed_turn) if summary.outcome is None else None,
                active_offer=self._offer(db, row["active_offer_id"]),
                agreed_offer=self._offer(db, row["agreed_offer_id"]),
                turns=turns,
                forecasts=forecasts,
            )

    @staticmethod
    def _offer(db: sqlite3.Connection, identifier: str | None) -> Offer | None:
        if identifier is None:
            return None
        row = db.execute("SELECT body FROM offers WHERE id = ?", (identifier,)).fetchone()
        return Offer.model_validate_json(row["body"])

    def operation(self, run_id: str, operation_id: str) -> tuple[str, int] | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT kind, expected_turn FROM operations WHERE run_id = ? AND id = ?", (run_id, operation_id)
            ).fetchone()
        return tuple(row) if row is not None else None

    def save_move(
        self, run: Run, turn: Turn, active: Offer | None, agreed: Offer | None,
        outcome: Outcome | None, operation_id: str,
    ):
        with self.connect() as db:
            db.execute("INSERT INTO turns VALUES (?, ?, ?)", (run.id, turn.number, turn.model_dump_json()))
            if turn.offer:
                db.execute(
                    "INSERT INTO offers VALUES (?, ?, ?, ?)",
                    (turn.offer.id, run.id, turn.number, turn.offer.model_dump_json()),
                )
            db.execute(
                "UPDATE runs SET completed_turn = ?, outcome = ?, active_offer_id = ?, agreed_offer_id = ? WHERE id = ?",
                (turn.number, outcome, active.id if active else None, agreed.id if agreed else None, run.id),
            )
            self._record_operation(db, run.id, operation_id, "move", run.completed_turn)

    def save_forecast(self, run_id: str, forecast: Forecast, operation_id: str):
        with self.connect() as db:
            db.execute(
                "INSERT INTO forecasts VALUES (?, ?, ?, ?)",
                (run_id, forecast.turn, forecast.variant, forecast.model_dump_json()),
            )
            self._record_operation(db, run_id, operation_id, f"forecast:{forecast.variant}", forecast.turn)

    def record_operation(self, run_id: str, operation_id: str, kind: str, expected_turn: int):
        with self.connect() as db:
            self._record_operation(db, run_id, operation_id, kind, expected_turn)

    @staticmethod
    def _record_operation(db: sqlite3.Connection, run_id: str, operation_id: str, kind: str, expected_turn: int):
        db.execute("INSERT INTO operations VALUES (?, ?, ?, ?)", (run_id, operation_id, kind, expected_turn))

    def save_experiment(self, identifier: str, created_at: str, report: str):
        with self.connect() as db:
            db.execute(
                "INSERT INTO experiments VALUES (?, ?, ?) ON CONFLICT(id) DO UPDATE SET report = excluded.report",
                (identifier, created_at, report),
            )

    def insert_experiment(self, identifier: str, created_at: str, report: str) -> bool:
        with self.connect() as db:
            result = db.execute(
                "INSERT INTO experiments VALUES (?, ?, ?) ON CONFLICT(id) DO NOTHING",
                (identifier, created_at, report),
            )
            return result.rowcount == 1

    def experiment(self, identifier: str) -> str:
        with self.connect() as db:
            row = db.execute("SELECT report FROM experiments WHERE id = ?", (identifier,)).fetchone()
        if row is None:
            raise MissingRecord("Nie znaleziono raportu eksperymentu.")
        return row["report"]

    def experiments(self) -> list[str]:
        with self.connect() as db:
            return [row["report"] for row in db.execute("SELECT report FROM experiments ORDER BY created_at DESC")]
