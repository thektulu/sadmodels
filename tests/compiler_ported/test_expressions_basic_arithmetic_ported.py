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
        namespaces={"sadmodels_expressions_basic_arithmetic_ported": NamespaceConfig()},
    )


_configure_runtime()


class Employee(models.Model):
    firstname = models.CharField(max_length=50)
    lastname = models.CharField(max_length=50)
    salary = models.IntegerField(blank=True, null=True)

    class Meta:
        namespace = "sadmodels_expressions_basic_arithmetic_ported"


class Company(models.Model):
    name = models.CharField(max_length=100)
    num_employees = models.PositiveIntegerField()
    num_chairs = models.PositiveIntegerField()
    ceo = models.ForeignKey(
        Employee,
        models.CASCADE,
        related_name="company_ceo_set",
    )
    based_in_eu = models.BooleanField(default=False)

    class Meta:
        namespace = "sadmodels_expressions_basic_arithmetic_ported"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Employee)
        schema_editor.create_model(Company)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(Company)
        schema_editor.delete_model(Employee)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(Company._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Employee._meta.db_table)}")


@pytest.fixture
def seeded_companies():
    example_ceo = Employee.objects.create(firstname="Joe", lastname="Smith", salary=10)
    foobar_ceo = Employee.objects.create(firstname="Frank", lastname="Meyer", salary=20)
    gmbh_ceo = Employee.objects.create(firstname="Max", lastname="Mustermann", salary=30)
    Company.objects.create(
        name="Example Inc.",
        num_employees=2300,
        num_chairs=5,
        ceo=example_ceo,
    )
    Company.objects.create(
        name="Foobar Ltd.",
        num_employees=3,
        num_chairs=4,
        ceo=foobar_ceo,
        based_in_eu=True,
    )
    Company.objects.create(
        name="Test GmbH",
        num_employees=32,
        num_chairs=1,
        ceo=gmbh_ceo,
    )


def _company_query():
    return Company.objects.values("name", "num_employees", "num_chairs").order_by(
        "name", "num_employees", "num_chairs"
    )


def test_filter_inter_attribute(seeded_companies):
    assert list(_company_query().filter(num_employees__gt=F("num_chairs"))) == [
        {"num_chairs": 5, "name": "Example Inc.", "num_employees": 2300},
        {"num_chairs": 1, "name": "Test GmbH", "num_employees": 32},
    ]


def test_update(seeded_companies):
    _company_query().update(num_chairs=F("num_employees"))
    assert list(_company_query()) == [
        {"num_chairs": 2300, "name": "Example Inc.", "num_employees": 2300},
        {"num_chairs": 3, "name": "Foobar Ltd.", "num_employees": 3},
        {"num_chairs": 32, "name": "Test GmbH", "num_employees": 32},
    ]


def test_arithmetic(seeded_companies):
    _company_query().update(num_chairs=F("num_employees") + 2)
    assert list(_company_query()) == [
        {"num_chairs": 2302, "name": "Example Inc.", "num_employees": 2300},
        {"num_chairs": 5, "name": "Foobar Ltd.", "num_employees": 3},
        {"num_chairs": 34, "name": "Test GmbH", "num_employees": 32},
    ]


def test_order_of_operations(seeded_companies):
    _company_query().update(num_chairs=F("num_employees") + 2 * F("num_employees"))
    assert list(_company_query()) == [
        {"num_chairs": 6900, "name": "Example Inc.", "num_employees": 2300},
        {"num_chairs": 9, "name": "Foobar Ltd.", "num_employees": 3},
        {"num_chairs": 96, "name": "Test GmbH", "num_employees": 32},
    ]


def test_parenthesis_priority(seeded_companies):
    _company_query().update(num_chairs=(F("num_employees") + 2) * F("num_employees"))
    assert list(_company_query()) == [
        {"num_chairs": 5294600, "name": "Example Inc.", "num_employees": 2300},
        {"num_chairs": 15, "name": "Foobar Ltd.", "num_employees": 3},
        {"num_chairs": 1088, "name": "Test GmbH", "num_employees": 32},
    ]
