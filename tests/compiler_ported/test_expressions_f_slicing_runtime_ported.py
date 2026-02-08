from __future__ import annotations

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.db import NotSupportedError, connection, models
from sadmodels.extracted.django.db.models import Exists, F, OuterRef


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_expressions_f_slicing_runtime_ported": NamespaceConfig()},
    )


_configure_runtime()


class Employee(models.Model):
    firstname = models.CharField(max_length=50)
    lastname = models.CharField(max_length=50)
    salary = models.IntegerField(blank=True, null=True)

    class Meta:
        namespace = "sadmodels_expressions_f_slicing_runtime_ported"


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
        namespace = "sadmodels_expressions_f_slicing_runtime_ported"


class Text(models.Model):
    name = models.TextField()

    class Meta:
        namespace = "sadmodels_expressions_f_slicing_runtime_ported"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Employee)
        schema_editor.create_model(Company)
        schema_editor.create_model(Text)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(Text)
        schema_editor.delete_model(Company)
        schema_editor.delete_model(Employee)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(Text._meta.db_table)}")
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


def _slicing_expressions():
    return [
        (F("name")[:], "Example Inc."),
        (F("name")[:7], "Example"),
        (F("name")[:6][:5], "Examp"),
        (F("name")[0], "E"),
        (F("name")[13], ""),
        (F("name")[8:], "Inc."),
        (F("name")[0:15], "Example Inc."),
        (F("name")[2:7], "ample"),
        (F("name")[1:][:3], "xam"),
        (F("name")[2:2], ""),
    ]


def test_slicing_of_f_expressions_charfield(seeded_companies):
    # Port of expressions/tests.py::BasicExpressionsTests.test_slicing_of_f_expressions_charfield
    company = Company.objects.get(name="Example Inc.")
    for expression, expected in _slicing_expressions():
        Company.objects.filter(pk=company.pk).update(name="Example Inc.")
        Company.objects.filter(pk=company.pk).update(name=expression)
        company.refresh_from_db()
        assert company.name == expected


def test_slicing_of_f_expressions_textfield(seeded_companies):
    # Port of expressions/tests.py::BasicExpressionsTests.test_slicing_of_f_expressions_textfield
    text = Text.objects.create(name="Example Inc.")
    for expression, expected in _slicing_expressions():
        Text.objects.filter(pk=text.pk).update(name="Example Inc.")
        Text.objects.filter(pk=text.pk).update(name=expression)
        text.refresh_from_db()
        assert text.name == expected


def test_slicing_of_f_expressions_with_annotate(seeded_companies):
    # Port of expressions/tests.py::BasicExpressionsTests.test_slicing_of_f_expressions_with_annotate
    qs = Company.objects.annotate(
        first_three=F("name")[:3],
        after_three=F("name")[3:],
        random_four=F("name")[2:5],
        first_letter_slice=F("name")[:1],
        first_letter_index=F("name")[0],
    )
    tests = [
        ("first_three", ["Exa", "Foo", "Tes"]),
        ("after_three", ["mple Inc.", "bar Ltd.", "t GmbH"]),
        ("random_four", ["amp", "oba", "st "]),
        ("first_letter_slice", ["E", "F", "T"]),
        ("first_letter_index", ["E", "F", "T"]),
    ]
    for annotation, expected in tests:
        assert set(qs.values_list(annotation, flat=True)) == set(expected)


def test_slicing_of_f_unsupported_field(seeded_companies):
    # Port of expressions/tests.py::BasicExpressionsTests.test_slicing_of_f_unsupported_field
    with pytest.raises(NotSupportedError, match="This field does not support slicing."):
        Company.objects.update(num_chairs=F("num_chairs")[:4])


def test_slicing_of_outerref(seeded_companies):
    # Port of expressions/tests.py::BasicExpressionsTests.test_slicing_of_outerref
    inner = Company.objects.filter(name__startswith=OuterRef("ceo__firstname")[0])
    outer = Company.objects.filter(Exists(inner)).values_list("name", flat=True)
    with pytest.raises(
        UnsupportedTranslation, match="Unknown column 'firstname' on alias"
    ):
        list(outer)
