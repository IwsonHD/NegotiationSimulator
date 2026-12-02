from .domain import Action, Move, PROPOSALS, TERMINAL_ACTIONS, allowed_actions, other


DEMO_MODEL = "demo:deterministic"


class DemoClient:
    """Deterministic fixture for exercising the application without a provider."""

    def invoke(self, config, schema, instruction, payload):
        if schema is Move:
            action = Action.ASK if not payload["history"] else self._preferred(payload["allowed_actions"])[0]
            return self._move(action, payload)

        speaker = payload["next_speaker"]
        active = payload.get("active_offer")
        owners = {"a", "b", None} if "active_offer" not in payload else {active["side"] if active else None}
        branches = self._distribution(speaker, owners)
        for branch in branches:
            action = branch["action"]
            branch["children"] = []
            if branch["probability"] and action not in TERMINAL_ACTIONS:
                children = self._distribution(other(speaker), {speaker} if action in PROPOSALS else owners)
                branch["children"] = children
        return {"branches": branches}

    @staticmethod
    def _preferred(allowed):
        order = (Action.OFFER, Action.ACCEPT, Action.COUNTEROFFER, Action.ASK, Action.INFORM, Action.END_TALKS)
        return [action for action in order if action in allowed]

    def _distribution(self, speaker, owners):
        allowed = set().union(*(allowed_actions(speaker, owner) for owner in owners))
        first, second, *_ = self._preferred(allowed)
        descriptions = {
            Action.OFFER: "Strona przedstawi warunki porozumienia.",
            Action.COUNTEROFFER: "Strona przedstawi własne warunki.",
            Action.ACCEPT: "Strona zgodzi się na aktywną ofertę.",
            Action.ASK: "Strona poprosi o doprecyzowanie.",
            Action.INFORM: "Strona dopowie, co jest dla niej istotne.",
            Action.END_TALKS: "Strona zamknie rozmowę bez ugody.",
        }
        return [
            {
                "speaker": speaker,
                "action": action,
                "description": descriptions[action],
                "rationale": "Przykładowy rozkład wygenerowany przez lokalnego klienta testowego.",
                "probability": 0.65 if action == first else 0.35 if action == second else 0,
            }
            for action in Action if action in allowed
        ]

    @staticmethod
    def _move(action, payload):
        terms = []
        if action in PROPOSALS:
            terms = [{"name": "Zakres ugody", "value": "Przedmiot opisany w scenariuszu", "unit": None}]
        utterances = {
            Action.ASK: "Jakie warunki porozumienia byłyby dla Państwa do przyjęcia?",
            Action.OFFER: "Proponuję porozumienie obejmujące sprawę opisaną w warunkach początkowych.",
            Action.ACCEPT: "Akceptuję przedstawioną propozycję.",
        }
        return {
            "action": action,
            "utterance": utterances[action],
            "terms": terms,
            "accepted_offer_id": payload["active_offer"]["id"] if action == Action.ACCEPT else None,
        }
