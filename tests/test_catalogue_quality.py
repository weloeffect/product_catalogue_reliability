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
