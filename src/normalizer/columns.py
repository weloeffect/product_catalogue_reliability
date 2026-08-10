"""Column recognition for heterogeneous catalogue files."""

from __future__ import annotations

from difflib import SequenceMatcher

from .models import ColumnSuggestion
from .text import comparison_key

STANDARD_FIELDS = ("name", "price", "currency", "category", "size")

ALIASES: dict[str, tuple[str, ...]] = {
    "name": (
        "name", "product name", "product", "item name", "item", "article",
        "nom", "nom article", "nom produit", "produit", "designation", "libelle",
    ),
    "price": (
        "price", "unit price", "sale price", "gross price", "prix", "prix ttc",
        "prix ht", "tarif", "montant",
    ),
    "currency": ("currency", "currency code", "devise", "monnaie"),
    "category": (
        "category", "product category", "family", "type", "categorie", "famille",
        "groupe", "rayon",
    ),
    "size": (
        "size", "product size", "volume", "capacity", "format", "taille",
        "contenance", "volume produit",
    ),
}


def _score(source_column: object, aliases: tuple[str, ...]) -> float:
    source = comparison_key(source_column)
    if not source:
        return 0.0
    alias_keys = [comparison_key(alias) for alias in aliases]
    if source in alias_keys:
        return 1.0
    return max(SequenceMatcher(None, source, alias).ratio() for alias in alias_keys)


def suggest_column_mapping(columns: list[object]) -> dict[str, ColumnSuggestion]:
    """Suggest one source column per standard field without reusing columns."""
    candidates = []
    for field in STANDARD_FIELDS:
        for column in columns:
            candidates.append((_score(column, ALIASES[field]), field, str(column)))

    suggestions: dict[str, ColumnSuggestion] = {
        field: ColumnSuggestion(None, 0.0) for field in STANDARD_FIELDS
    }
    used: set[str] = set()
    for score, field, column in sorted(candidates, reverse=True):
        if suggestions[field].source_column is not None or column in used or score < 0.55:
            continue
        suggestions[field] = ColumnSuggestion(column, round(score, 3))
        used.add(column)
    return suggestions
