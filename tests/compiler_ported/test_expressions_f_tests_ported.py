from __future__ import annotations

import datetime
from copy import deepcopy
from unittest import mock

import pytest

from sadmodels.extracted.django.db.models import F, Value
from sadmodels.extracted.django.db.models.functions import ExtractDay, TruncDate


def test_deepcopy():
    # Port of expressions/tests.py::FTests.test_deepcopy
    f = F("foo")
    g = deepcopy(f)
    assert f.name == g.name


def test_deconstruct():
    # Port of expressions/tests.py::FTests.test_deconstruct
    f = F("name")
    path, args, kwargs = f.deconstruct()
    assert path == "sadmodels.extracted.django.db.models.F"
    assert args == ("name",)
    assert kwargs == {}


def test_equal():
    # Port of expressions/tests.py::FTests.test_equal
    f = F("name")
    same_f = F("name")
    other_f = F("username")
    assert f == same_f
    assert f != other_f


def test_hash():
    # Port of expressions/tests.py::FTests.test_hash
    d = {F("name"): "Bob"}
    assert F("name") in d
    assert d[F("name")] == "Bob"


def test_not_equal_value():
    # Port of expressions/tests.py::FTests.test_not_equal_Value
    f = F("name")
    value = Value("name")
    assert f != value
    assert value != f


def test_contains():
    # Port of expressions/tests.py::FTests.test_contains
    with pytest.raises(TypeError, match="argument of type 'F' is not iterable"):
        "" in F("name")


def test_replace_expressions_transform():
    # Port of expressions/tests.py::FTests.test_replace_expressions_transform
    replacements = {F("timestamp"): Value(None)}
    transform_ref = F("timestamp__date")
    assert transform_ref.replace_expressions(replacements) is transform_ref
    invalid_transform_ref = F("timestamp__invalid")
    assert invalid_transform_ref.replace_expressions(replacements) is invalid_transform_ref

    replacements = {F("timestamp"): Value(datetime.datetime(2025, 3, 1, 14, 10))}
    assert F("timestamp__date").replace_expressions(replacements) == TruncDate(
        Value(datetime.datetime(2025, 3, 1, 14, 10))
    )
    assert F("timestamp__date__day").replace_expressions(replacements) == ExtractDay(
        TruncDate(Value(datetime.datetime(2025, 3, 1, 14, 10)))
    )

    invalid_nested_transform_ref = F("timestamp__date__invalid")
    assert (
        invalid_nested_transform_ref.replace_expressions(replacements)
        is invalid_nested_transform_ref
    )

    # transform-less field references should not trigger extra replacements lookups
    mock_replacements = mock.Mock()
    mock_replacements.get.return_value = None
    field_ref = F("name")
    assert field_ref.replace_expressions(mock_replacements) is field_ref
    mock_replacements.get.assert_called_once_with(field_ref)
