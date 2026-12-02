import json

import pytest
from google.genai import models, types

from backend.config import DEFAULT_MODEL, Settings
from backend.demo import DemoClient
from backend.domain import ForecastTree, Move, validate_forecast
from backend.llm import InvalidForecastScores, LangChainClient, _assemble_forecast


FORECAST_PAYLOAD = {
    "next_speaker": "b",
    "reply_speaker": "a",
    "next_action_slots": {"offer": 1, "ask": 2, "inform": 3, "end_talks": 4},
    "replies_by_action": {
        "offer": {"counteroffer": 5, "accept": 6, "ask": 7, "inform": 8, "end_talks": 9},
        "ask": {"offer": 10, "ask": 11, "inform": 12, "end_talks": 13},
        "inform": {"offer": 14, "ask": 15, "inform": 16, "end_talks": 17},
        "end_talks": {},
    },
}


def assessment(slot, probability=1.0):
    return {"slot": slot, "probability": probability, "description": "Opis", "rationale": "Uzasadnienie"}


def test_gemini_adapter_passes_both_native_json_schemas_without_network(monkeypatch):
    seen_requests = []
    model_config = Settings(llm_model=DEFAULT_MODEL, llm_temperature=0.4, google_api_key="klucz-testowy")
    client = LangChainClient(model_config)
    test_client = DemoClient()

    def generate(_self, *, model, contents, config):
        seen_requests.append(config)
        assert model.removeprefix("models/") == DEFAULT_MODEL.split(":", 1)[1]
        assert config.response_mime_type == "application/json"
        assert config.http_options.retry_options.attempts == 1
        assert config.temperature is None
        payload = json.loads(contents[0].parts[0].text)
        if "utterance" in config.response_json_schema["properties"]:
            value = test_client.invoke(model_config.generation(), Move, "", payload)
        else:
            assert list(config.response_json_schema["properties"]) == ["scores"]
            value = {"scores": [assessment(payload["next_action_slots"]["offer"]),
                                assessment(payload["replies_by_action"]["offer"]["accept"])]}
        return types.GenerateContentResponse(candidates=[
            types.Candidate(content=types.Content(role="model", parts=[types.Part(text=json.dumps(value))])),
        ])

    monkeypatch.setattr(models.Models, "generate_content", generate)
    assert model_config.generation().temperature is None
    result = client.invoke(model_config.generation(), Move, "Ruch", {
        "history": [], "allowed_actions": ["ask"],
    })
    assert Move.model_validate(result).action == "ask"
    result = client.invoke(model_config.generation(), ForecastTree, "Prognoza", FORECAST_PAYLOAD)
    forecast = validate_forecast(ForecastTree.model_validate(result), "b", {None}, 2)
    assert [branch.action for branch in forecast.branches] == ["offer", "ask", "inform", "end_talks"]
    assert [branch.probability for branch in forecast.branches] == [1, 0, 0, 0]
    assert next(reply for reply in forecast.branches[0].children if reply.action == "accept").probability == 1
    assert len(seen_requests) == 2


@pytest.mark.parametrize("slots", [[999], [1, 1]])
def test_assembler_rejects_slots_outside_plan_or_used_twice(slots):
    with pytest.raises(InvalidForecastScores, match="numerów opcji"):
        _assemble_forecast({"scores": [assessment(slot) for slot in slots]}, FORECAST_PAYLOAD)


def test_assembler_does_not_inflate_incomplete_probability():
    raw = _assemble_forecast({"scores": [assessment(1, 0.6), assessment(6)]}, FORECAST_PAYLOAD)
    with pytest.raises(ValueError, match="sumować się do 1"):
        validate_forecast(ForecastTree.model_validate(raw), "b", {None}, 2)
