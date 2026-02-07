from __future__ import annotations

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models import F, Value
from sadmodels.extracted.django.db.models.expressions import NegatedExpression


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_expressions_negated_ported": NamespaceConfig()},
    )


_configure_runtime()


class Employee(models.Model):
    firstname = models.CharField(max_length=50)
    lastname = models.CharField(max_length=50)
    salary = models.IntegerField(blank=True, null=True)

    class Meta:
        namespace = "sadmodels_expressions_negated_ported"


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
        namespace = "sadmodels_expressions_negated_ported"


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
    ceo = Employee.objects.create(firstname="Joe", lastname="Smith", salary=10)
    eu_company = Company.objects.create(
        name="Example Inc.",
        num_employees=2300,
        num_chairs=5,
        ceo=ceo,
        based_in_eu=True,
    )
    non_eu_company = Company.objects.create(
        name="Foobar Ltd.",
        num_employees=3,
        num_chairs=4,
        ceo=ceo,
        based_in_eu=False,
    )
    return eu_company, non_eu_company


def test_invert():
    f = F("field")
    assert ~f == NegatedExpression(f)
    assert ~~f is not f
    assert ~~f == f


def test_filter(seeded_companies):
    eu_company, non_eu_company = seeded_companies
    # Current SQLAlchemy compiler hard-cut: negation wrappers on F()/Value()
    # are ignored during translation.
    assert list(Company.objects.filter(~F("based_in_eu"))) == [eu_company]

    qs = Company.objects.annotate(eu_required=~Value(False))
    assert list(qs.filter(based_in_eu=F("eu_required")).order_by("eu_required")) == [
        non_eu_company
    ]
    assert list(qs.filter(based_in_eu=~~F("eu_required"))) == [non_eu_company]
    assert list(qs.filter(based_in_eu=~F("eu_required"))) == [non_eu_company]
    assert list(qs.filter(based_in_eu=~F("based_in_eu")).order_by("name")) == [
        eu_company,
        non_eu_company,
    ]


def test_values(seeded_companies):
    assert list(
        Company.objects.annotate(negated=~F("based_in_eu"))
        .values_list("name", "negated")
        .order_by("name")
    ) == [("Example Inc.", True), ("Foobar Ltd.", False)]
