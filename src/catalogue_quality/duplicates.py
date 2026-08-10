"""Blocked duplicate candidate generation."""

from __future__ import annotations

from collections import defaultdict
from difflib import SequenceMatcher

import pandas as pd

from .normalization import comparison_key, extract_quantity


def find_duplicate_candidates(frame: pd.DataFrame, threshold: float = 90.0) -> pd.DataFrame:
    columns = ["row_a", "row_b", "product_id_a", "product_id_b", "match_type", "similarity", "reason"]
    candidates: list[dict[str, object]] = []
    valid_eans: dict[str, int] = {}
    compared: set[tuple[int, int]] = set()

    for index, row in frame.iterrows():
        ean = str(row.get("ean", "") or "").strip()
        if row.get("ean_valid") and ean:
            if ean in valid_eans:
                other = valid_eans[ean]
                pair = (min(other, index), max(other, index))
                compared.add(pair)
                candidates.append(_candidate(frame, pair, "EAN_EXACT", 100.0, "Same valid EAN"))
            else:
                valid_eans[ean] = index

    blocks: defaultdict[tuple[str, str], list[int]] = defaultdict(list)
    for index, row in frame.iterrows():
        name_key = comparison_key(row.get("nom_normalise"))
        taxonomy = comparison_key(row.get("taxonomie_finale"))
        quantity, unit = extract_quantity(row.get("nom_normalise"))
        token = name_key.split()[0] if name_key else ""
        blocks[(taxonomy, f"{quantity or ''}{unit or ''}" if quantity else token)].append(index)

    for indexes in blocks.values():
        for offset, left in enumerate(indexes):
            for right in indexes[offset + 1:]:
                pair = (min(left, right), max(left, right))
                if pair in compared:
                    continue
                left_name = comparison_key(frame.at[left, "nom_normalise"])
                right_name = comparison_key(frame.at[right, "nom_normalise"])
                similarity = round(SequenceMatcher(None, left_name, right_name).ratio() * 100, 2)
                if similarity >= threshold:
                    candidates.append(_candidate(frame, pair, "FUZZY_NAME", similarity, "Blocked name similarity"))
    return pd.DataFrame(candidates, columns=columns)


def _candidate(frame: pd.DataFrame, pair: tuple[int, int], match_type: str,
               similarity: float, reason: str) -> dict[str, object]:
    left, right = pair
    return {
        "row_a": int(left), "row_b": int(right),
        "product_id_a": frame.at[left, "id_produit"],
        "product_id_b": frame.at[right, "id_produit"],
        "match_type": match_type, "similarity": similarity, "reason": reason,
    }
