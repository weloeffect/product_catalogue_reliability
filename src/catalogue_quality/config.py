"""Configuration for catalogue validation and decisions."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class PipelineConfig:
    required_columns: tuple[str, ...] = (
        "id_produit", "ean", "nom", "url_image", "taxonomie", "tva"
    )
    allowed_vat_rates: tuple[float, ...] = (0.0, 2.1, 5.5, 10.0, 20.0)
    taxonomy_separator: str = ">"
    maximum_taxonomy_levels: int = 4
    fuzzy_duplicate_threshold: float = 90.0
    human_review_threshold: float = 0.70
    auto_approve_threshold: float = 0.95
    null_tokens: tuple[str, ...] = ("", "null", "n/a", "na", "-")
    taxonomy_paths: tuple[str, ...] = field(default_factory=tuple)
    database_path: Path = Path("data/catalogue_quality.db")

    @classmethod
    def with_taxonomy_file(cls, path: str | Path, **kwargs: object) -> "PipelineConfig":
        source = Path(path)
        paths = tuple(
            line.strip() for line in source.read_text(encoding="utf-8-sig").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        )
        return cls(taxonomy_paths=paths, **kwargs)
