from __future__ import annotations

import datetime
import uuid
from decimal import Decimal

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models import (
    BinaryField,
    BooleanField,
    CharField,
    DateField,
    DateTimeField,
    DecimalField,
    DurationField,
    FloatField,
    IntegerField,
    TimeField,
    UUIDField,
    Value,
)


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_expressions_value_ported": NamespaceConfig()},
    )


_configure_runtime()


class TimeModel(models.Model):
    time = models.TimeField(null=True)

    class Meta:
        namespace = "sadmodels_expressions_value_ported"


def test_value_repr():
    tests = [
        (None, "Value(None)"),
        ("str", "Value('str')"),
        (True, "Value(True)"),
        (42, "Value(42)"),
        (
            datetime.datetime(2019, 5, 15),
            "Value(datetime.datetime(2019, 5, 15, 0, 0))",
        ),
        (Decimal("3.14"), "Value(Decimal('3.14'))"),
    ]
    for value, expected in tests:
        assert repr(Value(value)) == expected


def test_value_equal_and_hash():
    value = Value("name")
    assert value == Value("name")
    assert value != Value("username")
    d = {Value("name"): "Bob"}
    assert Value("name") in d
    assert d[Value("name")] == "Bob"


def test_value_equal_output_field():
    value = Value("name", output_field=CharField())
    same_value = Value("name", output_field=CharField())
    other_value = Value("name", output_field=TimeField())
    no_output_field = Value("name")
    assert value == same_value
    assert value != other_value
    assert value != no_output_field


def test_compile_unresolved():
    compiler = TimeModel.objects.all().query.get_compiler(connection=connection)
    value = Value("foo")
    assert value.as_sql(compiler, connection) == ("%s", ["foo"])
    value = Value("foo", output_field=CharField())
    assert value.as_sql(compiler, connection) == ("%s", ["foo"])


def test_value_resolve_output_field():
    value_types = [
        ("str", CharField),
        (True, BooleanField),
        (42, IntegerField),
        (3.14, FloatField),
        (datetime.date(2019, 5, 15), DateField),
        (datetime.datetime(2019, 5, 15), DateTimeField),
        (datetime.time(3, 16), TimeField),
        (datetime.timedelta(1), DurationField),
        (Decimal("3.14"), DecimalField),
        (b"", BinaryField),
        (uuid.uuid4(), UUIDField),
    ]
    for value, output_field_type in value_types:
        expr = Value(value)
        assert isinstance(expr.output_field, output_field_type)
