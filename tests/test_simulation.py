from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.config import Settings
from backend.demo import DEMO_MODEL, DemoClient
from backend.domain import Action, ForecastTree, Move
from backend.seed import DEMO, DEMO_ID


class RecordingClient(DemoClient):
    def __init__(self):
        self.calls = []
        self.failure = None

    def invoke(self, config, schema, instruction, payload):
        self.calls.append((config, schema, instruction, deepcopy(payload)))
        if self.failure:
            result = self.failure(schema, payload)
            if result is not None:
                return result
        return super().invoke(config, schema, instruction, payload)


@pytest.fixture
def settings(tmp_path):
    return Settings(database_path=tmp_path / "test.sqlite3", llm_model=DEMO_MODEL)


def new_run(api, template_id=DEMO_ID, scenario=None):
    result = api.post("/api/runs", json={"template_id": template_id, "scenario": scenario})
    assert result.status_code == 201, result.text
    return result.json()


def operation(turn):
    return {"expected_turn": turn, "operation_id": str(uuid4())}


def post(api, run, kind="move", body=None, expected=200):
    result = api.post(f"/api/runs/{run['id']}/{kind}", json=body or operation(run["completed_turn"]))
    assert result.status_code == expected, result.text
    return result.json()


def test_manual_move_forecast_move_with_private_inputs_and_restart(settings):
    model = RecordingClient()
    custom = DEMO.model_dump(mode="json")
    custom.update(name="Czas GPU", description="Dwa zespoły dzielą klaster.", conditions="Klaster jest wolny w piątki.",
                  starting_side="b", turn_limit=3)
    custom["a"] = dict(name="Zespół A", role="Badania", private_goals="CEL_A", private_information="DANE_A")
    custom["b"] = dict(name="Zespół B", role="Wdrożenie", private_goals="CEL_B", private_information="DANE_B")
    with TestClient(create_app(settings, model)) as api:
        assert api.get("/api/scenarios").json()[0]["id"] == DEMO_ID
        copied = api.post("/api/scenarios", json=custom)
        assert copied.status_code == 201, copied.text
        template_id = copied.json()["id"]
        run = new_run(api, template_id)
        assert run["next_side"] == "b"
        request = operation(0)
        first = post(api, run, body=request)
        forecast = post(api, first, "forecast")
        prediction = forecast["forecasts"][0]
        assert forecast["completed_turn"] == prediction["turn"] == 1
        assert prediction["horizon"] == 2
        assert forecast["next_side"] == "a"
        assert post(api, first, "forecast")["forecasts"][0] == prediction
        assert post(api, run, body=request)["turns"] == first["turns"]
        assert post(api, run, expected=409)["code"] == "stale_turn"
        assert post(api, first, "forecast", request, expected=409)["code"] == "operation_conflict"

        assert api.put(f"/api/scenarios/{template_id}", json={**custom, "name": "Nowa nazwa"}).status_code == 200
        assert new_run(api, template_id)["name"] == "Nowa nazwa"
        assert new_run(api, template_id, {**custom, "name": "Zmiana tylko w przebiegu"})["name"] == "Zmiana tylko w przebiegu"
        assert new_run(api, template_id)["name"] == "Nowa nazwa"

    with TestClient(create_app(settings, model)) as api:
        restored = api.get(f"/api/runs/{run['id']}").json()
        assert restored["scenario"] == custom
        assert restored["forecasts"] == [prediction]
        next_move = post(api, restored)
        completed = post(api, next_move)
        assert next_move["turns"][1]["side"] == "a"
        assert completed["turns"][2]["side"] == "b"
        assert prediction["created_at"] <= next_move["turns"][1]["created_at"]
        assert completed["outcome"] == "agreement"
        assert completed["agreed_offer"] == next_move["active_offer"]
        assert completed["active_offer"] is None

    b, analyst, a, _ = [entry[3] for entry in model.calls]
    assert b["your_side"] == "b" and a["your_side"] == "a"
    assert (b["your_private_goals"], b["your_private_information"]) == ("CEL_B", "DANE_B")
    assert (a["your_private_goals"], a["your_private_information"]) == ("CEL_A", "DANE_A")
    assert "CEL_A" not in repr(b) and "DANE_A" not in repr(b)
    assert "CEL_B" not in repr(a) and "DANE_B" not in repr(a)
    assert not any(token in repr(analyst) for token in ("CEL_", "DANE_"))
    assert analyst["history"] == a["history"]
    assert "forecast" not in a and "branches" not in a


@pytest.mark.parametrize(
    ("limit", "withdraw", "outcome"),
    [(3, False, "agreement"), (1, True, "no_agreement"), (1, False, "limit")],
)
def test_automatic_cycle_and_terminal_precedence(settings, limit, withdraw, outcome):
    model = RecordingClient()
    if withdraw:
        model.failure = lambda schema, payload: {
            "action": "end_talks", "utterance": "Kończę rozmowę.", "accepted_offer_id": None, "terms": [],
        } if schema is Move else None
    with TestClient(create_app(settings, model)) as api:
        run = new_run(api, scenario={**DEMO.model_dump(mode="json"), "turn_limit": limit})
        while run["outcome"] is None:
            if run["completed_turn"]:
                run = post(api, run, "forecast")
            run = post(api, run)
        assert run["outcome"] == outcome
        assert [item["turn"] for item in run["forecasts"]] == list(range(1, run["completed_turn"]))
        assert post(api, run, expected=409)["code"] == "finished"
        if run["forecasts"]:
            last_forecast = run["forecasts"][-1]
            assert last_forecast["horizon"] == 1
            assert all(not branch["children"] for branch in last_forecast["tree"]["branches"])


def test_two_workers_cannot_append_same_turn(settings):
    entered, finish = Event(), Event()
    model = RecordingClient()

    def wait_for_release(schema, payload):
        entered.set()
        assert finish.wait(5)

    model.failure = wait_for_release
    with TestClient(create_app(settings, model)) as first_api, TestClient(create_app(settings, model)) as second_api:
        run = new_run(first_api)
        body = operation(0)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(post, first_api, run, "move", body)
            try:
                assert entered.wait(5)
                assert post(second_api, run, body=body, expected=409)["code"] == "busy"
                assert post(second_api, run, expected=409)["code"] == "busy"
            finally:
                finish.set()
            done = future.result(timeout=5)
        assert done["completed_turn"] == 1
        assert post(second_api, run, body=body)["turns"] == done["turns"]
        assert len(model.calls) == 1


def test_forecast_failure_after_saved_move_is_retriable(settings):
    model = RecordingClient()

    def fail_forecast(schema, payload):
        if schema is ForecastTree:
            raise RuntimeError("Dostawca niedostępny")

    model.failure = fail_forecast
    with TestClient(create_app(settings, model)) as api:
        first = post(api, new_run(api))
        body = operation(1)
        assert post(api, first, "forecast", body, 502)["code"] == "forecast_failed"
        persisted = api.get(f"/api/runs/{first['id']}").json()
        assert persisted == first
        assert len(model.calls) == 1 + settings.llm_attempts
        model.failure = None
        saved = post(api, persisted, "forecast", body)
        assert saved["completed_turn"] == 1
        assert saved["forecasts"][0]["turn"] == 1
        assert saved["turns"] == first["turns"]
        assert post(api, saved)["completed_turn"] == 2


def test_forecast_retry_identifies_incomplete_child_distribution(settings):
    model = RecordingClient()

    def omit_action_once(schema, payload):
        if schema is ForecastTree and len(model.calls) == 2:
            answer = DemoClient().invoke(settings.generation(), schema, "", payload)
            offer = next(branch for branch in answer["branches"] if branch["action"] == Action.OFFER)
            offer["children"].pop()
            return answer

    model.failure = omit_action_once
    with TestClient(create_app(settings, model)) as api:
        first = post(api, new_run(api))
        forecast = post(api, first, "forecast")
        assert forecast["turns"] == first["turns"]
        assert len(forecast["forecasts"]) == 1
        assert len(model.calls) == 3
        assert "Odpowiedzi po akcji offer" in model.calls[-1][2]


def test_offer_lifecycle_validates_active_id_and_preserves_offer_on_questions(settings):
    model = RecordingClient()
    actions = [Action.OFFER, Action.ASK, Action.INFORM, Action.COUNTEROFFER, Action.ACCEPT]

    def moves(schema, payload):
        action = actions[len(payload["history"])]
        return {
            "action": action,
            "utterance": "Proponuję 3 h dostępu do klastra." if action in ("offer", "counteroffer") else "Treść testu.",
            "terms": [{"name": "Dostęp do klastra", "value": "3", "unit": "h"}] if action in ("offer", "counteroffer") else [],
            "accepted_offer_id": payload["active_offer"]["id"] if action == "accept" else None,
        }

    model.failure = moves
    with TestClient(create_app(settings, model)) as api:
        first = post(api, new_run(api))
        second = post(api, first)
        third = post(api, second)
        assert first["active_offer"] == second["active_offer"] == third["active_offer"]
        fourth = post(api, third)
        assert fourth["active_offer"]["id"] != third["active_offer"]["id"]
        wrong = third["active_offer"]["id"]
        model.failure = lambda schema, payload: {**moves(schema, payload), "accepted_offer_id": wrong}
        assert post(api, fourth, expected=502)["code"] == "move_failed"
        assert api.get(f"/api/runs/{first['id']}").json() == fourth
        assert all(call[3]["active_offer"]["id"] != wrong for call in model.calls[-settings.llm_attempts:])
        model.failure = moves
        assert post(api, fourth)["agreed_offer"] == fourth["active_offer"]
