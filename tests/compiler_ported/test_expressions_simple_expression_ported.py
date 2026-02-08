from __future__ import annotations

from unittest import mock

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.db import models
from sadmodels.extracted.django.db.models import Expression, Q
from sadmodels.extracted.django.db.models.fields import CharField, IntegerField


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_expressions_simple_expression_ported": NamespaceConfig()},
    )


_configure_runtime()


class IdentityModel(models.Model):
    field = models.IntegerField()
    other_field = models.IntegerField()

    class Meta:
        namespace = "sadmodels_expressions_simple_expression_ported"


def test_equal():
    # Port of expressions/tests.py::SimpleExpressionTests.test_equal
    assert Expression() == Expression()
    assert Expression(IntegerField()) == Expression(output_field=IntegerField())
    assert Expression(IntegerField()) == mock.ANY
    assert Expression(IntegerField()) != Expression(CharField())

    assert Expression(IdentityModel._meta.get_field("field")) != Expression(
        IdentityModel._meta.get_field("other_field")
    )

    class InitCaptureExpression(Expression):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)

    assert InitCaptureExpression(IntegerField()) != InitCaptureExpression(
        output_field=IntegerField()
    )
    assert InitCaptureExpression(IntegerField()) == InitCaptureExpression(IntegerField())
    assert InitCaptureExpression(output_field=IntegerField()) == InitCaptureExpression(
        output_field=IntegerField()
    )


def test_hash():
    # Port of expressions/tests.py::SimpleExpressionTests.test_hash
    assert hash(Expression()) == hash(Expression())
    assert hash(Expression(IntegerField())) == hash(Expression(output_field=IntegerField()))
    assert hash(Expression(IntegerField())) != hash(Expression(CharField()))

    assert hash(Expression(IdentityModel._meta.get_field("field"))) != hash(
        Expression(IdentityModel._meta.get_field("other_field"))
    )


def test_get_expression_for_validation_only_one_source_expression():
    # Port of expressions/tests.py::SimpleExpressionTests.test_get_expression_for_validation_only_one_source_expression
    expression = Expression()
    expression.constraint_validation_compatible = False
    msg = (
        "Expressions with constraint_validation_compatible set to False must have "
        "only one source expression."
    )
    with pytest.raises(ValueError, match=msg):
        expression.get_expression_for_validation()


def test_replace_expressions_falsey():
    # Port of expressions/tests.py::SimpleExpressionTests.test_replace_expressions_falsey
    class AssignableExpression(Expression):
        def __init__(self, *source_expressions):
            super().__init__()
            self.set_source_expressions(list(source_expressions))

        def get_source_expressions(self):
            return self.source_expressions

        def set_source_expressions(self, exprs):
            self.source_expressions = exprs

    expression = AssignableExpression()
    falsey = Q()
    expression.set_source_expressions([falsey])
    replaced = expression.replace_expressions({"replacement": Expression()})
    assert replaced.get_source_expressions() == [falsey]
