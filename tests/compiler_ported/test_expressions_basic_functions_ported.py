from __future__ import annotations

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models import Case, F, Value, When
from sadmodels.extracted.django.db.models.functions import Cast, Coalesce, Concat, Lower, Upper


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_expressions_basic_functions_ported": NamespaceConfig()},
    )


_configure_runtime()


class Employee(models.Model):
    firstname = models.CharField(max_length=50)
    lastname = models.CharField(max_length=50)
    salary = models.IntegerField(blank=True, null=True)

    class Meta:
        namespace = "sadmodels_expressions_basic_functions_ported"


class Company(models.Model):
    name = models.CharField(max_length=100)
    num_employees = models.PositiveIntegerField()
    num_chairs = models.PositiveIntegerField()
    ceo = models.ForeignKey(Employee, models.CASCADE, related_name="company_ceo_set")
    based_in_eu = models.BooleanField(default=False)

    class Meta:
        namespace = "sadmodels_expressions_basic_functions_ported"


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
def max_ceo():
    return Employee.objects.create(firstname="Max", lastname="Mustermann", salary=30)


def test_new_object_save():
    # Port of expressions/tests.py::BasicExpressionsTests.test_new_object_save
    max_ceo = Employee.objects.create(firstname="Max", lastname="Mustermann", salary=30)
    test_co = Company(
        name=Lower(Value("UPPER")),
        num_employees=32,
        num_chairs=1,
        ceo=max_ceo,
    )
    test_co.save()
    test_co.refresh_from_db()
    assert test_co.name == "upper"


def test_new_object_create(max_ceo):
    # Port of expressions/tests.py::BasicExpressionsTests.test_new_object_create
    test_co = Company.objects.create(
        name=Lower(Value("UPPER")),
        num_employees=32,
        num_chairs=1,
        ceo=max_ceo,
    )
    test_co.refresh_from_db()
    assert test_co.name == "upper"


def test_new_object_create_upper(max_ceo):
    test_co = Company.objects.create(
        name=Upper(Value("lower")),
        num_employees=32,
        num_chairs=1,
        ceo=max_ceo,
    )
    test_co.refresh_from_db()
    assert test_co.name == "LOWER"


def test_object_update_unsaved_objects_lower_f():
    # Port of expressions/tests.py::BasicExpressionsTests.test_object_update_unsaved_objects
    acme = Company(
        name="The Acme Widget Co.",
        num_employees=12,
        num_chairs=5,
        ceo=Employee.objects.create(firstname="Max", lastname="Mustermann", salary=30),
    )
    acme.name = Lower(F("name"))
    with pytest.raises(
        ValueError, match="F\\(\\) expressions can only be used to update, not to insert"
    ):
        acme.save()


def test_annotate_coalesce():
    Employee.objects.create(firstname="Alice", lastname="NoSalary", salary=None)
    Employee.objects.create(firstname="Bob", lastname="HasSalary", salary=30)
    rows = list(
        Employee.objects.annotate(salary_or_zero=Coalesce("salary", Value(0)))
        .order_by("firstname")
        .values_list("firstname", "salary_or_zero")
    )
    assert rows == [("Alice", 0), ("Bob", 30)]


def test_annotate_cast():
    Employee.objects.create(firstname="Cast", lastname="Target", salary=42)
    salary_text = Employee.objects.annotate(
        salary_text=Cast("salary", output_field=models.CharField(max_length=10))
    ).get(firstname="Cast")
    assert str(salary_text.salary_text) == "42"


def test_slicing_of_f_expression_with_annotated_expression():
    # Port of expressions/tests.py::BasicExpressionsTests.test_slicing_of_f_expression_with_annotated_expression
    max_ceo = Employee.objects.create(firstname="Max", lastname="Mustermann", salary=30)
    Company.objects.create(
        name="Example Inc.",
        num_employees=2300,
        num_chairs=5,
        ceo=max_ceo,
        based_in_eu=False,
    )
    Company.objects.create(
        name="Foobar Ltd.",
        num_employees=3,
        num_chairs=4,
        ceo=max_ceo,
        based_in_eu=True,
    )
    Company.objects.create(
        name="Test GmbH",
        num_employees=32,
        num_chairs=1,
        ceo=max_ceo,
        based_in_eu=False,
    )

    qs = Company.objects.annotate(
        new_name=Case(
            When(based_in_eu=True, then=Concat(Value("EU:"), F("name"))),
            default=F("name"),
        ),
        first_two=F("new_name")[:3],
    )
    with pytest.raises(UnsupportedTranslation, match="Unsupported Func 'ConcatPair'"):
        set(qs.values_list("first_two", flat=True))
