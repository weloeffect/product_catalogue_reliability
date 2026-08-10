"""Dataset profiling utilities."""

from __future__ import annotations

import pandas as pd

from .validation import image_url_status


def profile_catalogue(frame: pd.DataFrame) -> dict[str, object]:
    def count_missing(column: str) -> int:
        return int(frame[column].isna().sum() + frame[column].astype(str).str.strip().isin(["", "NULL", "N/A", "NA", "-"]).sum()) if column in frame else 0

    return {
        "rows": int(len(frame)),
        "unique_product_ids": int(frame["id_produit"].nunique(dropna=True)) if "id_produit" in frame else 0,
        "unique_eans": int(frame["ean"].nunique(dropna=True)) if "ean" in frame else 0,
        "missing_by_column": {column: count_missing(column) for column in frame.columns},
        "duplicate_product_ids": int(frame["id_produit"].duplicated(keep=False).sum()) if "id_produit" in frame else 0,
        "duplicate_eans": int(frame["ean"].dropna().duplicated(keep=False).sum()) if "ean" in frame else 0,
        "taxonomy_distribution": frame["taxonomie"].fillna("<missing>").value_counts().to_dict() if "taxonomie" in frame else {},
        "vat_distribution": frame["tva"].fillna("<missing>").astype(str).value_counts().to_dict() if "tva" in frame else {},
        "name_length": {
            "min": int(frame["nom"].fillna("").astype(str).str.len().min()),
            "mean": round(float(frame["nom"].fillna("").astype(str).str.len().mean()), 2),
            "max": int(frame["nom"].fillna("").astype(str).str.len().max()),
        } if "nom" in frame and len(frame) else {"min": 0, "mean": 0, "max": 0},
        "malformed_urls": int(sum(not image_url_status(value)[0] for value in frame["url_image"])) if "url_image" in frame else 0,
    }
