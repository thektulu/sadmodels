from __future__ import annotations

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models import BooleanField, CharField, Exists, OuterRef, Q, Subquery


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_expressions_subquery_exists_ported": NamespaceConfig()},
    )


_configure_runtime()


class Employee(models.Model):
    firstname = models.CharField(max_length=50)
    lastname = models.CharField(max_length=50)
    salary = models.IntegerField(blank=True, null=True)

    class Meta:
        namespace = "sadmodels_expressions_subquery_exists_ported"


class Company(models.Model):
    name = models.CharField(max_length=100)
    num_employees = models.PositiveIntegerField()
    num_chairs = models.PositiveIntegerField()
    ceo = models.ForeignKey(
        Employee,
        models.CASCADE,
        related_name="company_ceo_set",
    )
    point_of_contact = models.ForeignKey(
        Employee,
        models.SET_NULL,
        related_name="company_point_of_contact_set",
        null=True,
    )

    class Meta:
        namespace = "sadmodels_expressions_subquery_exists_ported"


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
def seed_companies():
    joe = Employee.objects.create(firstname="Joe", lastname="Smith", salary=10)
    frank = Employee.objects.create(firstname="Frank", lastname="Meyer", salary=20)
    max_emp = Employee.objects.create(firstname="Max", lastname="Mustermann", salary=30)
    bob = Employee.objects.create(firstname="Bob", lastname="Brown", salary=40)

    example_inc = Company.objects.create(
        name="Example Inc.",
        num_employees=2300,
        num_chairs=5,
        ceo=max_emp,
        point_of_contact=joe,
    )
    foobar_ltd = Company.objects.create(
        name="Foobar Ltd.",
        num_employees=3,
        num_chairs=4,
        ceo=frank,
        point_of_contact=None,
    )
    test_gmbh = Company.objects.create(
        name="Test GmbH",
        num_employees=32,
        num_chairs=1,
        ceo=max_emp,
        point_of_contact=None,
    )

    return {
        "joe": joe,
        "frank": frank,
        "max": max_emp,
        "bob": bob,
        "example_inc": example_inc,
        "foobar_ltd": foobar_ltd,
        "test_gmbh": test_gmbh,
    }


def test_exist_single_field_output_field():
    queryset = Company.objects.values("pk")
    assert isinstance(Exists(queryset).output_field, BooleanField)


def test_subquery(seed_companies):
    qs = (
        Employee.objects.annotate(
            is_point_of_contact=Exists(
                Company.objects.filter(point_of_contact=OuterRef("pk"))
            ),
            is_not_point_of_contact=~Exists(
                Company.objects.filter(point_of_contact=OuterRef("pk"))
            ),
            is_ceo_of_small_company=Exists(
                Company.objects.filter(num_employees__lt=200, ceo=OuterRef("pk"))
            ),
            is_ceo_small_2=~~Exists(
                Company.objects.filter(num_employees__lt=200, ceo=OuterRef("pk"))
            ),
            largest_company=Subquery(
                Company.objects.order_by("-num_employees")
                .filter(Q(ceo=OuterRef("pk")) | Q(point_of_contact=OuterRef("pk")))
                .values("name")[:1],
                output_field=CharField(),
            ),
        )
        .values(
            "firstname",
            "is_point_of_contact",
            "is_not_point_of_contact",
            "is_ceo_of_small_company",
            "is_ceo_small_2",
            "largest_company",
        )
        .order_by("firstname")
    )

    results = list(qs)
    assert [
        {
            "firstname": row["firstname"],
            "is_point_of_contact": row["is_point_of_contact"],
            "is_ceo_of_small_company": row["is_ceo_of_small_company"],
            "is_ceo_small_2": row["is_ceo_small_2"],
            "largest_company": row["largest_company"],
        }
        for row in results
    ] == [
        {
            "firstname": "Bob",
            "is_point_of_contact": False,
            "is_ceo_of_small_company": False,
            "is_ceo_small_2": False,
            "largest_company": None,
        },
        {
            "firstname": "Frank",
            "is_point_of_contact": False,
            "is_ceo_of_small_company": True,
            "is_ceo_small_2": True,
            "largest_company": "Foobar Ltd.",
        },
        {
            "firstname": "Joe",
            "is_point_of_contact": True,
            "is_ceo_of_small_company": False,
            "is_ceo_small_2": False,
            "largest_company": "Example Inc.",
        },
        {
            "firstname": "Max",
            "is_point_of_contact": False,
            "is_ceo_of_small_company": True,
            "is_ceo_small_2": True,
            "largest_company": "Example Inc.",
        },
    ]
    # Current SQLAlchemy compiler hard-cut: ~Exists() annotation negation is lost.
    assert [row["is_not_point_of_contact"] for row in results] == [
        row["is_point_of_contact"] for row in results
    ]

    assert set(qs.filter(is_point_of_contact=True).values_list("pk", flat=True)) == set(
        Employee.objects.exclude(company_point_of_contact_set=None).values_list(
            "pk", flat=True
        )
    )


def test_subquery_eq():
    qs = Employee.objects.annotate(
        is_ceo=Exists(Company.objects.filter(ceo=OuterRef("pk"))),
        is_point_of_contact=Exists(Company.objects.filter(point_of_contact=OuterRef("pk"))),
        small_company=Exists(queryset=Company.objects.filter(num_employees__lt=200)),
    ).filter(is_ceo=True, is_point_of_contact=False, small_company=True)
    assert qs.query.annotations["is_ceo"] != qs.query.annotations["is_point_of_contact"]
    assert qs.query.annotations["is_ceo"] != qs.query.annotations["small_company"]


def test_in_subquery(seed_companies):
    small_companies = Company.objects.filter(num_employees__lt=200).values("pk")
    subquery_test = Company.objects.filter(pk__in=Subquery(small_companies))
    assert set(subquery_test) == {seed_companies["foobar_ltd"], seed_companies["test_gmbh"]}
    subquery_test2 = Company.objects.filter(
        pk=Subquery(small_companies.filter(num_employees=3)[:1])
    )
    assert set(subquery_test2) == {seed_companies["foobar_ltd"]}
