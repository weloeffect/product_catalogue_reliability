import pandas as pd
import pytest

from src.catalogue_quality.config import PipelineConfig
from src.catalogue_quality.duplicates import find_duplicate_candidates
from src.catalogue_quality.normalization import normalize_units_in_name, normalize_vat
from src.catalogue_quality.pipeline import CataloguePipeline
from src.catalogue_quality.validation import SchemaError, ean_status, validate_schema


def valid_frame():
    return pd.DataFrame({
        "id_produit": ["1", "2"],
        "ean": ["3017620422003", "5449000000996"],
        "nom": ["  COCA   PET 150CL ", "Coca PET 1.5 L"],
        "url_image": ["https://example.com/a.jpg", "https://example.com/b.jpg"],
        "taxonomie": ["Boissons > Sodas", "Boissons > Sodas"],
        "tva": ["5.5", "5,5 %"],
    })


def config(tmp_path):
    return PipelineConfig(
        taxonomy_paths=("Boissons", "Boissons > Sodas"),
        database_path=tmp_path / "quality.db",
        fuzzy_duplicate_threshold=80,
    )


def test_normalization_is_deterministic():
    assert normalize_units_in_name("  Jus   150CL ") == "Jus 1.5 L"
    assert normalize_units_in_name("Farine 400GR") == "Farine 400 g"
    assert normalize_vat("20 %") == 20.0


def test_ean_checksum_and_missing():
    assert ean_status("3017620422003") == (True, None)
    assert ean_status("3017620422004")[1] == "INVALID_EAN_CHECKSUM"
    assert ean_status(None)[1] == "MISSING_EAN"


def test_schema_failure_is_critical(tmp_path):
    frame = valid_frame().drop(columns=["ean"])
    with pytest.raises(SchemaError, match="ean"):
        validate_schema(frame, config(tmp_path))


def test_pipeline_outputs_audit_review_and_metrics(tmp_path):
    frame = valid_frame()
    frame.loc[1, "ean"] = "123"
    result = CataloguePipeline(config(tmp_path)).run(frame)
    assert result.metrics["products_processed"] == 2
    assert result.clean_catalogue.loc[0, "nom_normalise"] == "COCA PET 1.5 L"
    assert "INVALID_EAN_LENGTH" in result.clean_catalogue.loc[1, "anomaly_types"]
    assert not result.quality_report.empty
    # Both similar product names are surfaced because the duplicate decision is ambiguous.
    assert len(result.human_review_queue) == 2


def test_duplicate_candidates_are_blocked_and_scored(tmp_path):
    result = CataloguePipeline(config(tmp_path)).run(valid_frame())
    duplicates = result.duplicate_candidates
    assert len(duplicates) == 1
    assert duplicates.iloc[0]["similarity"] >= 80
    assert (result.quality_report["anomaly_type"] == "DUPLICATE_CANDIDATE").sum() == 2


def test_export_creates_all_csv_outputs(tmp_path):
    result = CataloguePipeline(config(tmp_path)).run(valid_frame())
    paths = result.export(tmp_path / "output")
    assert set(paths) == {"clean_catalogue", "quality_report", "human_review_queue", "duplicate_candidates"}
    assert all(path.exists() for path in paths.values())


class FakeEnricher:
    model = "fake-gemini"

    def __init__(self, confidence=0.97, fail=False):
        self.confidence = confidence
        self.fail = fail

    def __call__(self, product):
        if self.fail:
            raise RuntimeError("provider unavailable")
        return {
            "normalized_name": "Coca-Cola Zero PET 1.5 L",
            "brand": "Coca-Cola", "quantity": 1.5, "unit": "L", "packaging": "PET bottle",
            "suggested_taxonomy": "Boissons > Sodas", "confidence": self.confidence,
            "reasoning": "Expanded a common abbreviation.",
        }


def semantic_frame():
    frame = valid_frame().iloc[:1].copy()
    frame.loc[0, "nom"] = "COCA ZRO PET 1.5 L"
    frame.loc[0, "taxonomie"] = "Unknown"
    return frame


def test_high_confidence_gemini_suggestion_is_applied(tmp_path):
    result = CataloguePipeline(config(tmp_path), semantic_enricher=FakeEnricher()).run(semantic_frame())
    row = result.clean_catalogue.iloc[0]
    assert row["quality_status"] == "AUTO_ENRICHED"
    assert row["taxonomie_finale"] == "Boissons > Sodas"
    assert row["brand"] == "Coca-Cola"
    assert row["confidence_score"] == 0.97
    assert result.metrics["llm_calls"] == 1


def test_medium_confidence_gemini_suggestion_requires_review(tmp_path):
    result = CataloguePipeline(config(tmp_path), semantic_enricher=FakeEnricher(0.8)).run(semantic_frame())
    row = result.clean_catalogue.iloc[0]
    assert row["quality_status"] == "HUMAN_REVIEW"
    assert row["taxonomie_finale"] == "Unknown"
    assert row["taxonomie_suggeree"] == "Boissons > Sodas"
    assert row["nom_normalise"] == "COCA ZRO PET 1.5 L"
    assert row["nom_suggere"] == "Coca-Cola Zero PET 1.5 L"


def test_low_confidence_gemini_suggestion_is_rejected(tmp_path):
    result = CataloguePipeline(config(tmp_path), semantic_enricher=FakeEnricher(0.4)).run(semantic_frame())
    assert result.clean_catalogue.iloc[0]["quality_status"] == "REJECTED"


def test_gemini_failure_falls_back_without_stopping_pipeline(tmp_path):
    result = CataloguePipeline(config(tmp_path), semantic_enricher=FakeEnricher(fail=True)).run(semantic_frame())
    assert result.metrics["llm_failures"] == 1
    assert result.clean_catalogue.iloc[0]["quality_status"] == "HUMAN_REVIEW"
    assert "provider unavailable" in result.warnings[0]
