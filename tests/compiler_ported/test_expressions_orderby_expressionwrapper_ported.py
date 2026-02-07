from __future__ import annotations

import pytest

from sadmodels.extracted.django.db.models import F, ExpressionWrapper, Value
from sadmodels.extracted.django.db.models.expressions import OrderBy
from sadmodels.extracted.django.db.models.fields import IntegerField
from sadmodels.extracted.django.db.models.functions import Lower


def test_empty_group_by():
    # Port of expressions/tests.py::ExpressionWrapperTests.test_empty_group_by
    expr = ExpressionWrapper(Value(3), output_field=IntegerField())
    assert expr.get_group_by_cols() == []


def test_non_empty_group_by():
    # Port of expressions/tests.py::ExpressionWrapperTests.test_non_empty_group_by
    value = Value("f")
    value.output_field = None
    expr = ExpressionWrapper(Lower(value), output_field=IntegerField())
    group_by_cols = expr.get_group_by_cols()
    assert group_by_cols == [expr.expression]
    assert group_by_cols[0].output_field == expr.output_field


def test_orderby_equal():
    # Port of expressions/tests.py::OrderByTests.test_equal
    assert OrderBy(F("field"), nulls_last=True) == OrderBy(F("field"), nulls_last=True)
    assert OrderBy(F("field"), nulls_last=True) != OrderBy(F("field"))


def test_orderby_hash():
    # Port of expressions/tests.py::OrderByTests.test_hash
    assert hash(OrderBy(F("field"), nulls_last=True)) == hash(
        OrderBy(F("field"), nulls_last=True)
    )
    assert hash(OrderBy(F("field"), nulls_last=True)) != hash(OrderBy(F("field")))


def test_orderby_nulls_false():
    # Port of expressions/tests.py::OrderByTests.test_nulls_false
    msg = "nulls_first and nulls_last values must be True or None."
    with pytest.raises(ValueError, match=msg):
        OrderBy(F("field"), nulls_first=False)
    with pytest.raises(ValueError, match=msg):
        OrderBy(F("field"), nulls_last=False)
    with pytest.raises(ValueError, match=msg):
        F("field").asc(nulls_first=False)
    with pytest.raises(ValueError, match=msg):
        F("field").desc(nulls_last=False)
