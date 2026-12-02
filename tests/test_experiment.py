import pytest

from backend.config import Settings
from backend.demo import DEMO_MODEL, DemoClient
from backend.domain import Action, ForecastTree, Move, forecast_actions, validate_forecast
from backend.experiment import Experiment, Observation, metrics, run_experiment
from backend.seed import DEMO_ID
from backend.simulation import Simulation
from backend.storage import Storage


class AnalysisClient(DemoClient):
    def __init__(self):
        self.calls = []
        self.fail_on_history = False

    def invoke(self, config, schema, instruction, payload):
        self.calls.append((config, schema, instruction, payload))
        if self.fail_on_history and schema is ForecastTree and "history" in payload:
            raise RuntimeError("Dostawca niedostępny")
        return super().invoke(config, schema, instruction, payload)


def test_experiment_compares_same_boundary_and_saves_report(tmp_path):
    settings = Settings(database_path=tmp_path / "experiment.sqlite3", llm_model=DEMO_MODEL)
    store = Storage(settings.database_path)
    client = AnalysisClient()
    report = run_experiment(Simulation(store, settings, client), DEMO_ID, 1, 3)
    assert len(report.run_ids) == 1
    assert len(report.observations) == 2
    assert not report.skipped
    assert report.a.top1 == 0.5
    assert report.b.top1 == 1.0
    disk = Storage(settings.database_path)
    assert Experiment.model_validate_json(disk.experiments()[0]) == report

    run = disk.run(report.run_ids[0])
    assert [entry[1] for entry in client.calls] == [Move, ForecastTree, ForecastTree, Move, ForecastTree, ForecastTree, Move]
    for row, index in zip(report.observations, [1, 4], strict=True):
        a_config, a_schema, a_prompt, a_payload = client.calls[index]
        b_config, b_schema, b_prompt, b_payload = client.calls[index + 1]
        assert (a_config, a_schema, a_prompt) == (b_config, b_schema, b_prompt)
        plan_fields = {"next_action_slots", "replies_by_action"}
        a_without_plan = {key: value for key, value in a_payload.items() if key not in plan_fields}
        b_without_state = {
            key: value for key, value in b_payload.items() if key not in plan_fields | {"history", "active_offer"}
        }
        assert a_without_plan == b_without_state
        assert set(a_payload["replies_by_action"]) == set(Action)
        assert a_payload["replies_by_action"] == client.calls[1][3]["replies_by_action"]
        b_tree = next(f.tree for f in run.forecasts if f.turn == row.turn and f.variant == "B")
        assert set(b_payload["replies_by_action"]) == {branch.action for branch in b_tree.branches}
        assert len(b_payload["history"]) == row.turn
        assert row.actual == run.turns[row.turn].action
        assert set(row.a) == set(row.b) == set(Action)
        assert sum(row.a.values()) == pytest.approx(1.0)
        assert sum(row.b.values()) == pytest.approx(1.0)
        assert all(item.created_at <= run.turns[row.turn].created_at for item in run.forecasts if item.turn == row.turn)
    assert client.calls[5][3]["active_offer"]["id"] == run.agreed_offer.id


def test_forecast_plan_follows_changes_to_active_offer():
    plan = forecast_actions("a", {"b"})
    assert set(plan) == {Action.COUNTEROFFER, Action.ACCEPT, Action.ASK, Action.INFORM, Action.END_TALKS}
    assert plan[Action.ASK] == {Action.OFFER, Action.ASK, Action.INFORM, Action.END_TALKS}
    assert plan[Action.COUNTEROFFER] == set(plan)
    assert plan[Action.ACCEPT] == plan[Action.END_TALKS] == set()


def test_experiment_counts_error_and_waits_for_both_predictions(tmp_path):
    settings = Settings(database_path=tmp_path / "experiment.sqlite3", llm_model=DEMO_MODEL)
    store = Storage(settings.database_path)
    client = AnalysisClient()
    client.fail_on_history = True
    report = run_experiment(Simulation(store, settings, client), DEMO_ID, 2, 4)
    assert len(report.skipped) == 2
    assert [(row.turn, row.operation) for row in report.skipped] == [(1, "B"), (1, "B")]
    assert not report.observations
    for run_id in report.run_ids:
        run = store.run(run_id)
        assert run.completed_turn == 1
        assert run.outcome is None
        assert [forecast.variant for forecast in run.forecasts] == ["A"]


def test_metrics_known_difference_and_fixed_ties():
    a = dict.fromkeys(Action, 0.0)
    b = a.copy()
    a.update(offer=0.25, counteroffer=0.25, ask=0.25, inform=0.25)
    b.update(offer=0.4, counteroffer=0.6)
    row = Observation(run_id="przebieg", turn=1, actual=Action.COUNTEROFFER, a=a, b=b)
    a_metrics = metrics([row], "A")
    b_metrics = metrics([row], "B")
    assert a_metrics.top1 == 0.0  # offer wins the tie
    assert b_metrics.top1 == 1.0
    assert b_metrics.actual_probability - a_metrics.actual_probability == pytest.approx(0.35)


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), True, -0.01, 1.01, 0.7])
def test_forecast_rejects_invalid_probabilities(invalid):
    tree = DemoClient().invoke(None, ForecastTree, "", {"next_speaker": "a", "active_offer": None})
    tree["branches"][0]["probability"] = invalid
    with pytest.raises(ValueError):
        validate_forecast(ForecastTree.model_validate(tree), "a", {None}, 2)


def test_forecast_checks_conditional_legality_and_terminal_leaves():
    tree = DemoClient().invoke(None, ForecastTree, "", {"next_speaker": "a", "active_offer": None})
    offer = next(branch for branch in tree["branches"] if branch["action"] == Action.OFFER)
    terminal = next(branch for branch in tree["branches"] if branch["action"] == Action.END_TALKS)
    terminal["children"] = offer["children"].copy()
    with pytest.raises(ValueError, match="potomków"):
        validate_forecast(ForecastTree.model_validate(tree), "a", {None}, 2)
    terminal["children"] = []
    offer["children"][0]["action"] = Action.OFFER
    with pytest.raises(ValueError, match="pozycja"):
        validate_forecast(ForecastTree.model_validate(tree), "a", {None}, 2)
