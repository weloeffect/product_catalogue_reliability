from src.normalizer.columns import suggest_column_mapping


def test_suggests_french_column_aliases():
    suggestions = suggest_column_mapping(["Nom article", "Prix TTC", "Famille", "Notes"])
    assert suggestions["name"].source_column == "Nom article"
    assert suggestions["price"].source_column == "Prix TTC"
    assert suggestions["category"].source_column == "Famille"
    assert suggestions["currency"].source_column is None

