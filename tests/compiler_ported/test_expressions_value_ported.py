from __future__ import annotations

import datetime
import uuid
from decimal import Decimal

import pytest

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
from sadmodels.extracted.django.db.models.expressions import OutputFieldIsNoneError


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


class UUIDModel(models.Model):
    uuid = models.UUIDField(null=True)

    class Meta:
        namespace = "sadmodels_expressions_value_ported"


class EmployeeModel(models.Model):
    name = models.CharField(max_length=40, default="")

    class Meta:
        namespace = "sadmodels_expressions_value_ported"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(TimeModel)
        schema_editor.create_model(UUIDModel)
        schema_editor.create_model(EmployeeModel)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(EmployeeModel)
        schema_editor.delete_model(UUIDModel)
        schema_editor.delete_model(TimeModel)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(TimeModel._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(UUIDModel._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(EmployeeModel._meta.db_table)}")


def test_update_timefield_using_value():
    obj = TimeModel.objects.create()
    TimeModel.objects.update(time=Value(datetime.time(1), output_field=TimeField()))
    obj.refresh_from_db()
    assert obj.time == datetime.time(1)


def test_update_uuidfield_using_value():
    target = uuid.UUID("12345678-9012-3456-7890-123456789012")
    obj = UUIDModel.objects.create()
    UUIDModel.objects.update(uuid=Value(target, output_field=UUIDField()))
    obj.refresh_from_db()
    assert obj.uuid == target


def test_deconstruct():
    value = Value("name")
    path, args, kwargs = value.deconstruct()
    assert path == "sadmodels.extracted.django.db.models.Value"
    assert args == ("name",)
    assert kwargs == {}


def test_deconstruct_output_field():
    value = Value("name", output_field=CharField())
    path, args, kwargs = value.deconstruct()
    assert path == "sadmodels.extracted.django.db.models.Value"
    assert args == ("name",)
    assert isinstance(kwargs["output_field"], CharField)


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


def test_output_field_decimalfield():
    TimeModel.objects.create()
    time_obj = TimeModel.objects.annotate(one=Value(1, output_field=DecimalField())).first()
    assert time_obj.one == 1


def test_output_field_is_none_error():
    with pytest.raises(OutputFieldIsNoneError):
        EmployeeModel.objects.annotate(custom_expression=Value(None)).first()


def test_output_field_or_none_property_not_cached():
    expression = Value(None, output_field=None)
    assert expression._output_field_or_none is None
    expression.output_field = BooleanField()
    assert isinstance(expression._output_field_or_none, BooleanField)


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
