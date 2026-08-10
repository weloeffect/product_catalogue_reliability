import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from src.catalogue_quality.semantic import GeminiSemanticEnricher, SemanticSuggestion, _gemini_response_schema


def test_suggestion_schema_rejects_extra_fields_and_invalid_confidence():
    with pytest.raises(ValidationError):
        SemanticSuggestion.model_validate({
            "normalized_name": "Test", "brand": None, "quantity": None, "unit": None,
            "packaging": None, "suggested_taxonomy": None, "confidence": 1.5,
            "reasoning": "test", "ean": "invented",
        })


def test_api_schema_removes_unsupported_additional_properties():
    schema = _gemini_response_schema()
    assert "additionalProperties" not in json.dumps(schema)


class FakeModels:
    def __init__(self, response):
        self.response = response
        self.request = None

    def generate_content(self, **kwargs):
        self.request = kwargs
        return self.response


class FakeClient:
    def __init__(self, response):
        self.models = FakeModels(response)
        self.closed = False

    def close(self):
        self.closed = True


def test_gemini_adapter_validates_and_tracks_usage(monkeypatch):
    payload = {
        "normalized_name": "Coca-Cola Zero 1.5 L", "brand": "Coca-Cola", "quantity": 1.5,
        "unit": "L", "packaging": "PET bottle", "suggested_taxonomy": "Drinks > Cola",
        "confidence": 0.97, "reasoning": "Name contains a common abbreviation.",
    }
    response = SimpleNamespace(
        text=json.dumps(payload),
        usage_metadata=SimpleNamespace(prompt_token_count=20, candidates_token_count=10, total_token_count=30),
    )
    client = FakeClient(response)
    enricher = GeminiSemanticEnricher(("Drinks", "Drinks > Cola"), api_key="test-key")
    monkeypatch.setattr(enricher, "_create_client", lambda: client)
    result = enricher({"nom": "COCA ZRO", "taxonomie": "Drinks", "ean": "123", "tva": "5.5"})
    assert result["suggested_taxonomy"] == "Drinks > Cola"
    assert enricher.usage.total_tokens == 30
    assert client.closed is True
    config = client.models.request["config"]
    assert config.response_json_schema is not None
    assert config.response_schema is None
