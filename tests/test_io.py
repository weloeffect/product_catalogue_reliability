from io import BytesIO

import pandas as pd
import pytest

from src.normalizer.io import CatalogueImportError, load_catalogue


def test_loads_semicolon_csv_and_preserves_values():
    frame = load_catalogue("Nom;Prix\nBurger;12,90 €\n".encode(), "catalogue.csv")
    assert frame.columns.tolist() == ["Nom", "Prix"]
    assert frame.iloc[0]["Prix"] == "12,90 €"


def test_loads_xlsx():
    buffer = BytesIO()
    pd.DataFrame({"Product": ["Soup"], "Price": [5]}).to_excel(buffer, index=False)
    frame = load_catalogue(buffer.getvalue(), "catalogue.xlsx")
    assert frame.iloc[0]["Product"] == "Soup"


def test_rejects_empty_file():
    with pytest.raises(CatalogueImportError, match="empty"):
        load_catalogue(b"", "catalogue.csv")

