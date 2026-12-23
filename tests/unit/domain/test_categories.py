from finanllm.domain import Category, classifiable_categories, parse_category


def test_parse_category_matches_ignoring_case_and_whitespace() -> None:
    assert parse_category(" saúde ") is Category.SAUDE


def test_parse_category_unknown_maps_to_uncategorized() -> None:
    assert parse_category("Lazer") is Category.UNCATEGORIZED


def test_parse_category_blank_or_none_is_none() -> None:
    assert parse_category("") is None
    assert parse_category("   ") is None
    assert parse_category(None) is None


def test_classifiable_categories_excludes_uncategorized() -> None:
    cats = classifiable_categories()
    assert Category.UNCATEGORIZED not in cats
    assert len(cats) == len(Category) - 1
