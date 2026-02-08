from __future__ import annotations

import pytest

from sadmodels.extracted.django.db.models import F


def test_slicing_of_f_expressions_with_negative_index():
    # Port of expressions/tests.py::BasicExpressionsTests.test_slicing_of_f_expressions_with_negative_index
    msg = "Negative indexing is not supported."
    indexes = [slice(0, -4), slice(-4, 0), slice(-4), -5]
    for i in indexes:
        with pytest.raises(ValueError, match=msg):
            F("name")[i]


def test_slicing_of_f_expressions_with_slice_stop_less_than_slice_start():
    # Port of expressions/tests.py::BasicExpressionsTests.test_slicing_of_f_expressions_with_slice_stop_less_than_slice_start
    with pytest.raises(ValueError, match="Slice stop must be greater than slice start."):
        F("name")[4:2]


def test_slicing_of_f_expressions_with_invalid_type():
    # Port of expressions/tests.py::BasicExpressionsTests.test_slicing_of_f_expressions_with_invalid_type
    with pytest.raises(
        TypeError, match="Argument to slice must be either int or slice instance."
    ):
        F("name")["error"]


def test_slicing_of_f_expressions_with_step():
    # Port of expressions/tests.py::BasicExpressionsTests.test_slicing_of_f_expressions_with_step
    with pytest.raises(ValueError, match="Step argument is not supported."):
        F("name")[::4]
