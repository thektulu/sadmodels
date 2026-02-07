from __future__ import annotations

import pytest

from sadmodels import NamespaceConfig, configure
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
        namespaces={"sadmodels_expressions_operators_ported": NamespaceConfig()},
    )


_configure_runtime()


class Number(models.Model):
    integer = models.BigIntegerField(db_column="the_integer")
    float = models.FloatField(null=True, db_column="the_float")

    class Meta:
        namespace = "sadmodels_expressions_operators_ported"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Number)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(Number)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(Number._meta.db_table)}")


@pytest.fixture
def pair():
    n = Number.objects.create(integer=42, float=15.5)
    n1 = Number.objects.create(integer=-42, float=-15.5)
    return n, n1


def test_lefthand_addition(pair):
    n, _ = pair
    Number.objects.filter(pk=n.pk).update(integer=F("integer") + 15, float=F("float") + 42.7)
    got = Number.objects.get(pk=n.pk)
    assert got.integer == 57
    assert got.float == pytest.approx(58.2, rel=0, abs=1e-9)


def test_lefthand_subtraction(pair):
    n, _ = pair
    Number.objects.filter(pk=n.pk).update(integer=F("integer") - 15, float=F("float") - 42.7)
    got = Number.objects.get(pk=n.pk)
    assert got.integer == 27
    assert got.float == pytest.approx(-27.2, rel=0, abs=1e-9)


def test_lefthand_multiplication(pair):
    n, _ = pair
    Number.objects.filter(pk=n.pk).update(integer=F("integer") * 15, float=F("float") * 42.7)
    got = Number.objects.get(pk=n.pk)
    assert got.integer == 630
    assert got.float == pytest.approx(661.85, rel=0, abs=1e-9)


def test_lefthand_division(pair):
    n, _ = pair
    Number.objects.filter(pk=n.pk).update(integer=F("integer") / 2, float=F("float") / 42.7)
    got = Number.objects.get(pk=n.pk)
    assert got.integer == 21
    assert got.float == pytest.approx(0.363, rel=0, abs=1e-3)


def test_lefthand_modulo(pair):
    n, _ = pair
    Number.objects.filter(pk=n.pk).update(integer=F("integer") % 20)
    assert Number.objects.get(pk=n.pk).integer == 2


def test_right_hand_addition(pair):
    n, _ = pair
    Number.objects.filter(pk=n.pk).update(integer=15 + F("integer"), float=42.7 + F("float"))
    got = Number.objects.get(pk=n.pk)
    assert got.integer == 57
    assert got.float == pytest.approx(58.2, rel=0, abs=1e-9)


def test_right_hand_subtraction(pair):
    n, _ = pair
    Number.objects.filter(pk=n.pk).update(integer=15 - F("integer"), float=42.7 - F("float"))
    got = Number.objects.get(pk=n.pk)
    assert got.integer == -27
    assert got.float == pytest.approx(27.2, rel=0, abs=1e-9)


def test_right_hand_multiplication(pair):
    n, _ = pair
    Number.objects.filter(pk=n.pk).update(integer=15 * F("integer"), float=42.7 * F("float"))
    got = Number.objects.get(pk=n.pk)
    assert got.integer == 630
    assert got.float == pytest.approx(661.85, rel=0, abs=1e-9)


def test_right_hand_division(pair):
    n, _ = pair
    Number.objects.filter(pk=n.pk).update(integer=640 / F("integer"), float=42.7 / F("float"))
    got = Number.objects.get(pk=n.pk)
    assert got.integer == pytest.approx(15.238095238095237, rel=0, abs=1e-12)
    assert got.float == pytest.approx(2.755, rel=0, abs=1e-3)


def test_right_hand_modulo(pair):
    n, _ = pair
    Number.objects.filter(pk=n.pk).update(integer=69 % F("integer"))
    assert Number.objects.get(pk=n.pk).integer == 27
