"""End-to-end product catalogue reliability pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Callable

import pandas as pd

from .config import PipelineConfig
from .database import CatalogueDatabase
from .duplicates import find_duplicate_candidates
from .normalization import normalize_text, normalize_units_in_name
from .profiling import profile_catalogue
from .semantic import looks_semantically_ambiguous
from .validation import (
    SchemaError, ean_status, image_url_status, taxonomy_status, validate_schema, vat_status,
)


@dataclass
class PipelineResult:
    clean_catalogue: pd.DataFrame
    quality_report: pd.DataFrame
    duplicate_candidates: pd.DataFrame
    human_review_queue: pd.DataFrame
    profile: dict[str, object]
    metrics: dict[str, object]
    warnings: list[str]

    def export(self, output_directory: str | Path) -> dict[str, Path]:
        directory = Path(output_directory)
        directory.mkdir(parents=True, exist_ok=True)
        paths = {
            "clean_catalogue": directory / "clean_catalogue.csv",
            "quality_report": directory / "quality_report.csv",
            "human_review_queue": directory / "human_review_queue.csv",
            "duplicate_candidates": directory / "duplicate_candidates.csv",
        }
        self.clean_catalogue.to_csv(paths["clean_catalogue"], index=False, encoding="utf-8-sig")
        self.quality_report.to_csv(paths["quality_report"], index=False, encoding="utf-8-sig")
        self.human_review_queue.to_csv(paths["human_review_queue"], index=False, encoding="utf-8-sig")
        self.duplicate_candidates.to_csv(paths["duplicate_candidates"], index=False, encoding="utf-8-sig")
        return paths


class CataloguePipeline:
    def __init__(self, config: PipelineConfig | None = None,
                 semantic_enricher: Callable[[dict[str, object]], dict[str, object] | None] | None = None,
                 use_database: bool = True):
        self.config = config or PipelineConfig()
        self.semantic_enricher = semantic_enricher
        self.database = CatalogueDatabase(self.config.database_path) if use_database else None

    def run(self, source: pd.DataFrame) -> PipelineResult:
        started = perf_counter()
        warnings = validate_schema(source, self.config)
        profile_started = perf_counter()
        profile = profile_catalogue(source)
        timings = {"profiling_seconds": perf_counter() - profile_started}
        frame = source.copy().reset_index(drop=True)
        reports: list[dict[str, object]] = []

        normalization_started = perf_counter()
        frame["nom_original"] = frame["nom"]
        frame["taxonomie_originale"] = frame["taxonomie"]
        frame["nom_normalise"] = frame["nom"].map(normalize_units_in_name)
        frame["taxonomie_finale"] = frame["taxonomie"].map(normalize_text)
        frame["taxonomie_suggeree"] = None
        frame["nom_suggere"] = None
        frame["brand"] = None
        frame["quantity"] = None
        frame["unit"] = None
        frame["packaging"] = None
        frame["llm_reasoning"] = None
        timings["normalization_seconds"] = perf_counter() - normalization_started

        validation_started = perf_counter()
        id_counts = frame["id_produit"].astype(str).value_counts()
        ean_counts = frame["ean"].astype(str).value_counts()
        row_anomalies: list[list[str]] = []
        correction_methods: list[list[str]] = []
        reference_matches = 0
        llm_calls = 0
        llm_failures = 0

        for index, row in frame.iterrows():
            anomalies: list[str] = []
            methods: list[str] = []
            product_id = row["id_produit"]
            if pd.isna(product_id) or not str(product_id).strip():
                anomalies.append("MISSING_PRODUCT_ID")
            elif id_counts[str(product_id)] > 1:
                anomalies.append("DUPLICATE_PRODUCT_ID")

            ean_valid, ean_anomaly = ean_status(row["ean"])
            frame.at[index, "ean_valid"] = ean_valid
            if ean_anomaly:
                anomalies.append(ean_anomaly)
            if not pd.isna(row["ean"]) and ean_counts[str(row["ean"])] > 1:
                anomalies.append("DUPLICATE_EAN")

            image_valid, image_anomaly = image_url_status(row["url_image"])
            frame.at[index, "image_valid"] = image_valid
            if image_anomaly:
                anomalies.append(image_anomaly)

            taxonomy_valid, taxonomy_anomaly = taxonomy_status(row["taxonomie_finale"], self.config)
            frame.at[index, "taxonomy_valid"] = taxonomy_valid
            if taxonomy_anomaly:
                anomalies.append(taxonomy_anomaly)

            vat_valid, normalized_vat, vat_anomaly = vat_status(row["tva"], self.config)
            frame.at[index, "vat_valid"] = vat_valid
            frame.at[index, "tva_normalisee"] = normalized_vat
            if vat_anomaly:
                anomalies.append(vat_anomaly)

            if normalize_text(row["nom"]) is None:
                anomalies.append("MISSING_PRODUCT_NAME")
            if str(row["nom"]) != str(frame.at[index, "nom_normalise"]):
                methods.append("NORMALIZATION_RULE")
                _report(reports, row, "nom", row["nom"], frame.at[index, "nom_normalise"],
                        "NAME_NORMALIZED", "NORMALIZATION_RULE", 1.0, "AUTO_APPROVED")
            if str(row["tva"]) != str(normalized_vat) and normalized_vat is not None:
                methods.append("NORMALIZATION_RULE")
                _report(reports, row, "tva", row["tva"], normalized_vat,
                        "VAT_NORMALIZED", "NORMALIZATION_RULE", 1.0, "AUTO_APPROVED")

            mapping = self.database.find_mapping(row["ean"] if ean_valid else None, frame.at[index, "nom_normalise"]) if self.database else None
            if mapping:
                reference_matches += 1
                methods.append("REFERENCE_MATCH")
                frame.at[index, "nom_normalise"] = mapping["normalized_name"]
                if mapping.get("taxonomy"):
                    frame.at[index, "taxonomie_finale"] = mapping["taxonomy"]

            semantic_candidate = (
                "UNKNOWN_TAXONOMY" in anomalies
                or "INVALID_TAXONOMY_PATH" in anomalies
                or (mapping is None and looks_semantically_ambiguous(frame.at[index, "nom_normalise"]))
            )
            confidence = 1.0 if not anomalies else 0.0
            if semantic_candidate and self.semantic_enricher:
                llm_calls += 1
                try:
                    llm_input = row.to_dict()
                    llm_input["nom"] = frame.at[index, "nom_normalise"]
                    llm_input["taxonomie"] = frame.at[index, "taxonomie_finale"]
                    suggestion = self.semantic_enricher(llm_input)
                except Exception as error:
                    llm_failures += 1
                    warnings.append(f"Product {product_id}: {error}")
                    suggestion = None
                if suggestion:
                    suggested_confidence = float(suggestion.get("confidence", 0))
                    accepted_change = False
                    suggested_name = normalize_text(suggestion.get("normalized_name"))
                    if suggested_name and suggested_name != frame.at[index, "nom_normalise"]:
                        original_name = frame.at[index, "nom_normalise"]
                        frame.at[index, "nom_suggere"] = suggested_name
                        if suggested_confidence >= self.config.auto_approve_threshold:
                            frame.at[index, "nom_normalise"] = suggested_name
                        _report(reports, row, "nom", original_name, suggested_name,
                                "SEMANTIC_NAME_ENRICHMENT", "LLM", suggested_confidence, "SUGGESTED")
                        accepted_change = True
                    allowed_taxonomy = suggestion.get("suggested_taxonomy")
                    if allowed_taxonomy and taxonomy_status(allowed_taxonomy, self.config)[0]:
                        frame.at[index, "taxonomie_suggeree"] = allowed_taxonomy
                        if suggested_confidence >= self.config.auto_approve_threshold:
                            frame.at[index, "taxonomie_finale"] = allowed_taxonomy
                            anomalies = [item for item in anomalies if item not in {"UNKNOWN_TAXONOMY", "INVALID_TAXONOMY_PATH"}]
                        _report(reports, row, "taxonomie", row["taxonomie"], allowed_taxonomy,
                                "SEMANTIC_TAXONOMY_ENRICHMENT", "LLM", suggested_confidence, "SUGGESTED")
                        accepted_change = True
                    for field in ("brand", "quantity", "unit", "packaging"):
                        frame.at[index, field] = suggestion.get(field)
                    frame.at[index, "llm_reasoning"] = suggestion.get("reasoning")
                    if accepted_change:
                        confidence = suggested_confidence
                        methods.append("LLM")

            row_anomalies.append(sorted(set(anomalies)))
            correction_methods.append(sorted(set(methods)))
            frame.at[index, "confidence_score"] = confidence

        timings["validation_seconds"] = perf_counter() - validation_started
        frame["anomaly_types"] = [";".join(items) for items in row_anomalies]
        frame["correction_method"] = [";".join(items) for items in correction_methods]

        duplicate_started = perf_counter()
        duplicates = find_duplicate_candidates(frame, self.config.fuzzy_duplicate_threshold)
        duplicate_rows = set(duplicates["row_a"].tolist() + duplicates["row_b"].tolist()) if not duplicates.empty else set()
        for index in duplicate_rows:
            existing = set(filter(None, str(frame.at[index, "anomaly_types"]).split(";")))
            existing.add("DUPLICATE_CANDIDATE")
            frame.at[index, "anomaly_types"] = ";".join(sorted(existing))
            row_anomalies[index] = sorted(set(row_anomalies[index]) | {"DUPLICATE_CANDIDATE"})
        timings["duplicate_analysis_seconds"] = perf_counter() - duplicate_started

        statuses, review_required = [], []
        for _, row in frame.iterrows():
            anomalies = set(filter(None, str(row["anomaly_types"]).split(";")))
            confidence = float(row["confidence_score"])
            unresolved_semantic = bool(anomalies & {"UNKNOWN_TAXONOMY", "INVALID_TAXONOMY_PATH"})
            if "LLM" in row["correction_method"] and confidence < self.config.human_review_threshold:
                status, review = "REJECTED", False
            elif "LLM" in row["correction_method"] and unresolved_semantic:
                status, review = "HUMAN_REVIEW", True
            elif "LLM" in row["correction_method"] and confidence >= self.config.auto_approve_threshold:
                status, review = "AUTO_ENRICHED", False
            elif "LLM" in row["correction_method"] and confidence >= self.config.human_review_threshold:
                status, review = "HUMAN_REVIEW", True
            elif "LLM" in row["correction_method"]:
                status, review = "REJECTED", False
            elif not anomalies:
                status, review = ("AUTO_CORRECTED", False) if row["correction_method"] else ("VALID", False)
            else:
                status, review = "HUMAN_REVIEW", True
            statuses.append(status)
            review_required.append(review)
        frame["quality_status"] = statuses
        frame["review_required"] = review_required

        for index, anomalies in enumerate(row_anomalies):
            for anomaly in anomalies:
                _report(reports, frame.iloc[index], _field_for(anomaly),
                        frame.iloc[index].get(_field_for(anomaly), ""), "", anomaly, "VALIDATION_RULE",
                        1.0, "NEEDS_REVIEW")

        clean_columns = [
            "id_produit", "ean", "nom_original", "nom_normalise", "url_image",
            "taxonomie_originale", "taxonomie_finale", "tva_normalisee", "quality_status",
            "anomaly_types", "correction_method", "confidence_score", "review_required",
            "nom_suggere", "taxonomie_suggeree", "brand", "quantity", "unit", "packaging", "llm_reasoning",
        ]
        report_columns = [
            "id_produit", "anomaly_type", "field", "original_value", "corrected_value",
            "correction_method", "confidence", "validation_status",
        ]
        report = pd.DataFrame(reports, columns=report_columns)
        review_queue = frame.loc[frame["review_required"], clean_columns].copy()
        metrics = {
            "products_processed": len(frame),
            "valid_products": int(frame["quality_status"].isin(["VALID", "AUTO_CORRECTED", "AUTO_ENRICHED"]).sum()),
            "products_with_anomalies": int(frame["anomaly_types"].ne("").sum()),
            "auto_corrected": int(frame["quality_status"].isin(["AUTO_CORRECTED", "AUTO_ENRICHED"]).sum()),
            "reference_matches": reference_matches,
            "duplicate_candidates": len(duplicates),
            "llm_calls": llm_calls,
            "llm_failures": llm_failures,
            "human_reviews": int(frame["review_required"].sum()),
            **{key: round(value, 4) for key, value in timings.items()},
            "total_seconds": round(perf_counter() - started, 4),
        }
        usage = getattr(self.semantic_enricher, "usage", None)
        if usage is not None:
            metrics.update({
                "llm_input_tokens": int(getattr(usage, "input_tokens", 0)),
                "llm_output_tokens": int(getattr(usage, "output_tokens", 0)),
                "llm_total_tokens": int(getattr(usage, "total_tokens", 0)),
                "llm_model": str(getattr(self.semantic_enricher, "model", "unknown")),
            })
        return PipelineResult(frame[clean_columns], report, duplicates, review_queue, profile, metrics, warnings)


def process_catalogue(source: pd.DataFrame, config: PipelineConfig | None = None) -> PipelineResult:
    return CataloguePipeline(config=config).run(source)


def _report(target: list[dict[str, object]], row: pd.Series, field: str, original: object,
            corrected: object, anomaly: str, method: str, confidence: float, status: str) -> None:
    target.append({
        "id_produit": row.get("id_produit"), "anomaly_type": anomaly, "field": field,
        "original_value": "" if pd.isna(original) else original,
        "corrected_value": "" if corrected is None else corrected,
        "correction_method": method, "confidence": confidence, "validation_status": status,
    })


def _field_for(anomaly: str) -> str:
    if "EAN" in anomaly: return "ean"
    if "TAXONOMY" in anomaly: return "taxonomie"
    if "VAT" in anomaly: return "tva"
    if "IMAGE" in anomaly: return "url_image"
    if "PRODUCT_ID" in anomaly: return "id_produit"
    if "PRODUCT_NAME" in anomaly: return "nom"
    if "DUPLICATE" in anomaly: return "row"
    return "row"
