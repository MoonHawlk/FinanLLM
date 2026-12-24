import datetime
from decimal import Decimal

import pytest

from finanllm.domain import Category
from finanllm.presentation.policies import (
    CATEGORY_SLOTS,
    EXPENSE_ROLE,
    INCOME_ROLE,
    MISSING,
    OTHER_LABEL,
    OTHER_ROLE,
    SIGN_ROLES,
    amount_role,
    brl,
    fmt_count,
    fmt_date,
    fmt_month,
    pct,
    pct_plain,
    series_role_for,
)

SPEC_ORDER = [
    Category.ALIMENTACAO,
    Category.COMPRAS,
    Category.TRANSFERENCIAS,
    Category.MERCADO,
    Category.SAUDE,
    Category.TELEFONE,
    Category.MORADIA,
]


def test_brl_formats_brazilian_currency() -> None:
    assert brl(Decimal("1234.56")) == "R$ 1.234,56"
    assert brl(Decimal("-1234.56")) == "-R$ 1.234,56"
    assert brl(0.5) == "R$ 0,50"
    assert brl(Decimal("1234567.891")) == "R$ 1.234.567,89"


def test_pct_handles_none() -> None:
    assert pct(None) == MISSING == "—"
    assert pct(12.34) == "+12,3%"
    assert pct(-5.0) == "-5,0%"


def test_date_month_and_count_formats() -> None:
    assert fmt_date(datetime.date(2024, 3, 5)) == "05/03/2024"
    assert fmt_month("2024-03") == "03/24"
    assert fmt_count(1234567) == "1.234.567"
    assert fmt_count(7) == "7"


def test_income_and_expense_roles_are_slots_one_and_two() -> None:
    assert INCOME_ROLE == "series.1"
    assert EXPENSE_ROLE == "series.2"
    assert OTHER_ROLE == "other"


def test_seven_categories_take_the_spec_slots_in_order() -> None:
    assert list(CATEGORY_SLOTS) == SPEC_ORDER
    for slot, category in enumerate(SPEC_ORDER, start=1):
        assert series_role_for(category) == f"series.{slot}"


def test_series_role_accepts_category_values_as_strings() -> None:
    assert series_role_for("Moradia") == "series.7"
    assert series_role_for(Category.MORADIA.value) == series_role_for(Category.MORADIA)


@pytest.mark.parametrize(
    "folded", [Category.EDUCACAO, Category.UNCATEGORIZED, OTHER_LABEL, "anything else"]
)
def test_folded_categories_use_the_other_role(folded: Category | str) -> None:
    assert series_role_for(folded) == OTHER_ROLE


def test_series_role_is_stable_regardless_of_what_else_is_shown() -> None:
    # The mapping is a pure function of the category, so filters can never repaint it.
    first = [series_role_for(c) for c in Category]
    second = [series_role_for(c) for c in reversed(list(Category))][::-1]
    assert first == second


def test_amount_role_by_sign() -> None:
    assert amount_role(Decimal("10")) == "good"
    assert amount_role(Decimal("-10")) == "critical"
    assert amount_role(Decimal("0")) == "ink_primary"


def test_sign_roles_are_data_used_by_amount_role() -> None:
    assert SIGN_ROLES == {1: "good", -1: "critical", 0: "ink_primary"}
    for sign, role in SIGN_ROLES.items():
        assert amount_role(Decimal(sign * 7)) == role


def test_pct_never_shows_negative_zero() -> None:
    assert pct(-0.04) == "+0,0%"
    assert pct(0.04) == "+0,0%"
    assert pct_plain(-0.04) == "0,0%"
    assert pct(-0.06) == "-0,1%"
