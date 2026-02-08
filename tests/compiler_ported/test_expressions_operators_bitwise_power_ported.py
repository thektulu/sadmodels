from __future__ import annotations

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models import F


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_expressions_operators_bitwise_ported": NamespaceConfig()},
    )


_configure_runtime()


class Number(models.Model):
    integer = models.BigIntegerField(db_column="the_integer")
    float = models.FloatField(null=True, db_column="the_float")

    class Meta:
        namespace = "sadmodels_expressions_operators_bitwise_ported"


class Employee(models.Model):
    firstname = models.CharField(max_length=50)
    lastname = models.CharField(max_length=50)
    salary = models.IntegerField(blank=True, null=True)

    class Meta:
        namespace = "sadmodels_expressions_operators_bitwise_ported"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Number)
        schema_editor.create_model(Employee)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(Employee)
        schema_editor.delete_model(Number)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(Employee._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Number._meta.db_table)}")


@pytest.fixture
def pair():
    n = Number.objects.create(integer=42, float=15.5)
    n1 = Number.objects.create(integer=-42, float=-15.5)
    return n, n1


def test_lefthand_modulo_null():
    Employee.objects.create(firstname="John", lastname="Doe", salary=None)
    qs = Employee.objects.annotate(modsalary=F("salary") % 20)
    assert qs.get().salary is None


def test_lefthand_bitwise_and(pair):
    n, n1 = pair
    Number.objects.filter(pk=n.pk).update(integer=F("integer").bitand(56))
    Number.objects.filter(pk=n1.pk).update(integer=F("integer").bitand(-56))
    assert Number.objects.get(pk=n.pk).integer == 40
    assert Number.objects.get(pk=n1.pk).integer == -64


def test_lefthand_bitwise_left_shift_operator(pair):
    n, n1 = pair
    Number.objects.update(integer=F("integer").bitleftshift(2))
    assert Number.objects.get(pk=n.pk).integer == 168
    assert Number.objects.get(pk=n1.pk).integer == -168


def test_lefthand_bitwise_right_shift_operator(pair):
    n, n1 = pair
    Number.objects.update(integer=F("integer").bitrightshift(2))
    assert Number.objects.get(pk=n.pk).integer == 10
    assert Number.objects.get(pk=n1.pk).integer == -11


def test_lefthand_bitwise_or(pair):
    n, n1 = pair
    Number.objects.update(integer=F("integer").bitor(48))
    assert Number.objects.get(pk=n.pk).integer == 58
    assert Number.objects.get(pk=n1.pk).integer == -10


def test_lefthand_power(pair):
    n, _ = pair
    with pytest.raises(
        UnsupportedTranslation, match="CombinedExpression connector '\\^' is not supported"
    ):
        Number.objects.filter(pk=n.pk).update(
            integer=F("integer") ** 2, float=F("float") ** 1.5
        )


def test_righthand_power(pair):
    n, _ = pair
    with pytest.raises(
        UnsupportedTranslation, match="CombinedExpression connector '\\^' is not supported"
    ):
        Number.objects.filter(pk=n.pk).update(
            integer=2 ** F("integer"), float=1.5 ** F("float")
        )


def test_lefthand_bitwise_xor(pair):
    n, n1 = pair
    Number.objects.update(integer=F("integer").bitxor(48))
    assert Number.objects.get(pk=n.pk).integer == 26
    assert Number.objects.get(pk=n1.pk).integer == -26


def test_lefthand_bitwise_xor_null():
    employee = Employee.objects.create(firstname="John", lastname="Doe")
    Employee.objects.update(salary=F("salary").bitxor(48))
    employee.refresh_from_db()
    assert employee.salary is None


def test_lefthand_bitwise_xor_right_null():
    employee = Employee.objects.create(firstname="John", lastname="Doe", salary=48)
    Employee.objects.update(salary=F("salary").bitxor(None))
    employee.refresh_from_db()
    assert employee.salary is None
