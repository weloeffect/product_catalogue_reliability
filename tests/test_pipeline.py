import json

import pandas as pd

from src.normalizer.exports import build_final_report, catalogue_to_csv, catalogue_to_json
from src.normalizer.pipeline import normalize_catalogue, revalidate_catalogue


def source_frame():
    return pd.DataFrame(
        {
            "Nom article": ["Burger", " burger! ", "Frites"],
            "Prix TTC": ["12,90 €", "12.90", None],
            "Famille": ["Burgers", "burgers", "Sides"],
        }
    )


def test_normalizes_and_detects_duplicate():
    result = normalize_catalogue(
        source_frame(),
        {"name": "Nom article", "price": "Prix TTC", "currency": None, "category": "Famille"},
    )
    assert result.catalogue.loc[0, "product_id"] == "burger-001"
    assert result.catalogue.loc[0, "price"] == 12.9
    assert result.catalogue.loc[0, "currency"] == "EUR"
    assert bool(result.catalogue.loc[1, "include"]) is False
    assert "Duplicate" in result.catalogue.loc[1, "issues"]
    assert "invalid_required_field" in result.report["issue_type"].tolist()


def test_revalidation_blocks_bad_included_row():
    result = normalize_catalogue(
        source_frame(),
        {"name": "Nom article", "price": "Prix TTC", "currency": None, "category": "Famille"},
    )
    validated = revalidate_catalogue(result.catalogue)
    assert "invalid price" in validated.loc[2, "issues"].lower()
    validated.loc[2, "include"] = False
    blocking = validated["include"] & validated["issues"].ne("")
    assert int(blocking.sum()) == 0


def test_exports_only_included_rows_with_fixed_schema():
    result = normalize_catalogue(
        source_frame().iloc[:2],
        {"name": "Nom article", "price": "Prix TTC", "currency": None, "category": "Famille"},
    )
    payload = json.loads(catalogue_to_json(result.catalogue))
    assert len(payload) == 1
    assert list(payload[0]) == ["product_id", "name", "price", "currency", "category", "size"]
    csv_text = catalogue_to_csv(result.catalogue).decode("utf-8-sig")
    assert csv_text.startswith("product_id,name,price,currency,category,size")


def test_final_report_records_user_corrections_and_exclusions():
    result = normalize_catalogue(
        source_frame().iloc[:1],
        {"name": "Nom article", "price": "Prix TTC", "currency": None, "category": "Famille"},
    )
    reviewed = result.catalogue.copy()
    reviewed.loc[0, "name"] = "Classic Burger"
    reviewed.loc[0, "include"] = False
    report = build_final_report(result.catalogue, reviewed, result.report)
    assert "user_correction" in report["issue_type"].tolist()
    assert "row_excluded" in report["issue_type"].tolist()
