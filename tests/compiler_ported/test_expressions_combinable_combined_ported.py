from __future__ import annotations

import re
from decimal import Decimal

import pytest

from sadmodels.extracted.django.core.exceptions import FieldError
from sadmodels.extracted.django.db.models import (
    AutoField,
    DateField,
    DateTimeField,
    DecimalField,
    DurationField,
    Expression,
    FloatField,
    IntegerField,
    PositiveIntegerField,
    TimeField,
    Value,
)
from sadmodels.extracted.django.db.models.expressions import Combinable, CombinedExpression


BITWISE_MSG = "Use .bitand(), .bitor(), and .bitxor() for bitwise logical operations."


def test_combinable_negation():
    # Port of expressions/tests.py::CombinableTests.test_negation
    c = Combinable()
    assert -c == c * -1


def test_combinable_and():
    # Port of expressions/tests.py::CombinableTests.test_and
    with pytest.raises(NotImplementedError, match=re.escape(BITWISE_MSG)):
        Combinable() & Combinable()


def test_combinable_or():
    # Port of expressions/tests.py::CombinableTests.test_or
    with pytest.raises(NotImplementedError, match=re.escape(BITWISE_MSG)):
        Combinable() | Combinable()


def test_combinable_xor():
    # Port of expressions/tests.py::CombinableTests.test_xor
    with pytest.raises(NotImplementedError, match=re.escape(BITWISE_MSG)):
        Combinable() ^ Combinable()


def test_combinable_reversed_and():
    with pytest.raises(NotImplementedError, match=re.escape(BITWISE_MSG)):
        object() & Combinable()


def test_combinable_reversed_or():
    with pytest.raises(NotImplementedError, match=re.escape(BITWISE_MSG)):
        object() | Combinable()


def test_combinable_reversed_xor():
    with pytest.raises(NotImplementedError, match=re.escape(BITWISE_MSG)):
        object() ^ Combinable()


def test_combined_expression_output_field_positive_integer():
    # Port of expressions/tests.py::CombinedExpressionTests.test_resolve_output_field_positive_integer
    connectors = [
        Combinable.ADD,
        Combinable.MUL,
        Combinable.DIV,
        Combinable.MOD,
        Combinable.POW,
    ]
    for connector in connectors:
        expr = CombinedExpression(
            Expression(PositiveIntegerField()),
            connector,
            Expression(PositiveIntegerField()),
        )
        assert isinstance(expr.output_field, PositiveIntegerField)


def test_combined_expression_output_field_number():
    # Port of expressions/tests.py::CombinedExpressionTests.test_resolve_output_field_number
    tests = [
        (IntegerField, AutoField, IntegerField),
        (AutoField, IntegerField, IntegerField),
        (IntegerField, DecimalField, DecimalField),
        (DecimalField, IntegerField, DecimalField),
        (IntegerField, FloatField, FloatField),
        (FloatField, IntegerField, FloatField),
    ]
    connectors = [
        Combinable.ADD,
        Combinable.SUB,
        Combinable.MUL,
        Combinable.DIV,
        Combinable.MOD,
    ]
    for lhs, rhs, combined in tests:
        for connector in connectors:
            expr = CombinedExpression(
                Expression(lhs()),
                connector,
                Expression(rhs()),
            )
            assert isinstance(expr.output_field, combined)


def test_combined_expression_output_field_with_null():
    # Port of expressions/tests.py::CombinedExpressionTests.test_resolve_output_field_with_null
    def null():
        return Value(None)

    tests = [
        (AutoField, Combinable.ADD, null),
        (DecimalField, Combinable.ADD, null),
        (FloatField, Combinable.ADD, null),
        (IntegerField, Combinable.ADD, null),
        (IntegerField, Combinable.SUB, null),
        (null, Combinable.ADD, IntegerField),
        (DateField, Combinable.ADD, null),
        (DateTimeField, Combinable.ADD, null),
        (DurationField, Combinable.ADD, null),
        (TimeField, Combinable.ADD, null),
        (TimeField, Combinable.SUB, null),
        (null, Combinable.ADD, DateTimeField),
        (DateField, Combinable.SUB, null),
    ]
    for lhs, connector, rhs in tests:
        msg = f"Cannot infer type of {connector!r} expression involving these types: "
        expr = CombinedExpression(
            Expression(lhs()),
            connector,
            Expression(rhs()),
        )
        with pytest.raises(FieldError, match=re.escape(msg)):
            expr.output_field


def test_combined_expression_output_field_numbers_with_null():
    # Port of expressions/tests.py::CombinedExpressionTests.test_resolve_output_field_numbers_with_null
    test_values = [
        (3.14159, None, FloatField),
        (None, 3.14159, FloatField),
        (None, 42, IntegerField),
        (42, None, IntegerField),
        (None, Decimal("3.14"), DecimalField),
        (Decimal("3.14"), None, DecimalField),
    ]
    connectors = [
        Combinable.ADD,
        Combinable.SUB,
        Combinable.MUL,
        Combinable.DIV,
        Combinable.MOD,
        Combinable.POW,
    ]
    for lhs, rhs, expected_output_field in test_values:
        for connector in connectors:
            expr = CombinedExpression(Value(lhs), connector, Value(rhs))
            assert isinstance(expr.output_field, expected_output_field)


def test_combined_expression_output_field_dates():
    # Port of expressions/tests.py::CombinedExpressionTests.test_resolve_output_field_dates
    tests = [
        (DateField, Combinable.ADD, DateField, FieldError),
        (DateTimeField, Combinable.ADD, DateTimeField, FieldError),
        (TimeField, Combinable.ADD, TimeField, FieldError),
        (DurationField, Combinable.ADD, DurationField, DurationField),
        (DateField, Combinable.ADD, DurationField, DateTimeField),
        (DateTimeField, Combinable.ADD, DurationField, DateTimeField),
        (TimeField, Combinable.ADD, DurationField, TimeField),
        (DurationField, Combinable.ADD, DateField, DateTimeField),
        (DurationField, Combinable.ADD, DateTimeField, DateTimeField),
        (DurationField, Combinable.ADD, TimeField, TimeField),
        (DateField, Combinable.SUB, DateField, DurationField),
        (DateTimeField, Combinable.SUB, DateTimeField, DurationField),
        (TimeField, Combinable.SUB, TimeField, DurationField),
        (DurationField, Combinable.SUB, DurationField, DurationField),
        (DateField, Combinable.SUB, DurationField, DateTimeField),
        (DateTimeField, Combinable.SUB, DurationField, DateTimeField),
        (TimeField, Combinable.SUB, DurationField, TimeField),
        (DurationField, Combinable.SUB, DateField, FieldError),
        (DurationField, Combinable.SUB, DateTimeField, FieldError),
        (DurationField, Combinable.SUB, DateTimeField, FieldError),
    ]
    for lhs, connector, rhs, combined in tests:
        msg = f"Cannot infer type of {connector!r} expression involving these types: "
        expr = CombinedExpression(
            Expression(lhs()),
            connector,
            Expression(rhs()),
        )
        if issubclass(combined, Exception):
            with pytest.raises(combined, match=re.escape(msg)):
                expr.output_field
        else:
            assert isinstance(expr.output_field, combined)
