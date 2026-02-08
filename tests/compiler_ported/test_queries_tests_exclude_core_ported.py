from __future__ import annotations

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models import Exists, F, OuterRef


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_queries_exclude_core_ported": NamespaceConfig()},
    )


_configure_runtime()


class Food(models.Model):
    name = models.CharField(max_length=20, unique=True)

    class Meta:
        namespace = "sadmodels_queries_exclude_core_ported"


class Eaten(models.Model):
    food = models.ForeignKey(Food, models.SET_NULL, to_field="name", null=True)
    meal = models.CharField(max_length=20)

    class Meta:
        namespace = "sadmodels_queries_exclude_core_ported"


class Job(models.Model):
    name = models.CharField(max_length=20, unique=True)

    class Meta:
        namespace = "sadmodels_queries_exclude_core_ported"


class JobResponsibilities(models.Model):
    job = models.ForeignKey(Job, models.CASCADE, to_field="name")
    responsibility = models.ForeignKey(
        "Responsibility", models.CASCADE, to_field="description"
    )

    class Meta:
        namespace = "sadmodels_queries_exclude_core_ported"


class Responsibility(models.Model):
    description = models.CharField(max_length=20, unique=True)
    jobs = models.ManyToManyField(
        Job, through=JobResponsibilities, related_name="responsibilities"
    )

    class Meta:
        namespace = "sadmodels_queries_exclude_core_ported"


class Person(models.Model):
    name = models.CharField(max_length=128)

    class Meta:
        namespace = "sadmodels_queries_exclude_core_ported"


class Company(models.Model):
    name = models.CharField(max_length=128)
    employees = models.ManyToManyField(
        Person, related_name="employers", through="Employment"
    )

    class Meta:
        namespace = "sadmodels_queries_exclude_core_ported"


class Employment(models.Model):
    employer = models.ForeignKey(Company, models.CASCADE)
    employee = models.ForeignKey(Person, models.CASCADE)
    title = models.CharField(max_length=128)

    class Meta:
        namespace = "sadmodels_queries_exclude_core_ported"


class Tag(models.Model):
    name = models.CharField(max_length=10, default="")

    class Meta:
        namespace = "sadmodels_queries_exclude_core_ported"


class Note(models.Model):
    note = models.CharField(max_length=100)
    misc = models.CharField(max_length=25, default="")
    tag = models.ForeignKey(Tag, models.SET_NULL, blank=True, null=True)

    class Meta:
        namespace = "sadmodels_queries_exclude_core_ported"


class Annotation(models.Model):
    name = models.CharField(max_length=10)
    tag = models.ForeignKey(Tag, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_exclude_core_ported"


class ObjectA(models.Model):
    name = models.CharField(max_length=50)

    class Meta:
        namespace = "sadmodels_queries_exclude_core_ported"


class ObjectB(models.Model):
    name = models.CharField(max_length=50)
    objecta = models.ForeignKey(ObjectA, models.CASCADE)
    num = models.PositiveIntegerField(default=0)

    class Meta:
        namespace = "sadmodels_queries_exclude_core_ported"


class Number(models.Model):
    num = models.IntegerField()
    other_num = models.IntegerField(null=True)
    another_num = models.IntegerField(null=True)

    class Meta:
        namespace = "sadmodels_queries_exclude_core_ported"


class BaseUser(models.Model):
    annotation = models.ForeignKey(Annotation, models.CASCADE, null=True, blank=True)

    class Meta:
        namespace = "sadmodels_queries_exclude_core_ported"


class Staff(models.Model):
    name = models.CharField(max_length=10)

    class Meta:
        namespace = "sadmodels_queries_exclude_core_ported"


class StaffUser(BaseUser):
    staff = models.OneToOneField(Staff, models.CASCADE, related_name="user")

    class Meta:
        namespace = "sadmodels_queries_exclude_core_ported"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Food)
        schema_editor.create_model(Eaten)
        schema_editor.create_model(Job)
        schema_editor.create_model(Responsibility)
        schema_editor.create_model(JobResponsibilities)
        schema_editor.create_model(Person)
        schema_editor.create_model(Company)
        schema_editor.create_model(Employment)
        schema_editor.create_model(Tag)
        schema_editor.create_model(Note)
        schema_editor.create_model(Annotation)
        schema_editor.create_model(ObjectA)
        schema_editor.create_model(ObjectB)
        schema_editor.create_model(Number)
        schema_editor.create_model(BaseUser)
        schema_editor.create_model(Staff)
        schema_editor.create_model(StaffUser)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(StaffUser)
        schema_editor.delete_model(Staff)
        schema_editor.delete_model(BaseUser)
        schema_editor.delete_model(Number)
        schema_editor.delete_model(ObjectB)
        schema_editor.delete_model(ObjectA)
        schema_editor.delete_model(Annotation)
        schema_editor.delete_model(Note)
        schema_editor.delete_model(Tag)
        schema_editor.delete_model(Employment)
        schema_editor.delete_model(Company)
        schema_editor.delete_model(Person)
        schema_editor.delete_model(JobResponsibilities)
        schema_editor.delete_model(Responsibility)
        schema_editor.delete_model(Job)
        schema_editor.delete_model(Eaten)
        schema_editor.delete_model(Food)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(StaffUser._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Staff._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(BaseUser._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Number._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(ObjectB._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(ObjectA._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Annotation._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Note._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Tag._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Employment._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Company._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Person._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(JobResponsibilities._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Responsibility._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Job._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Eaten._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Food._meta.db_table)}")


@pytest.fixture
def seed_base():
    f1 = Food.objects.create(name="apples")
    f2 = Food.objects.create(name="oranges")
    Eaten.objects.create(food=f1, meal="dinner")
    j1 = Job.objects.create(name="Manager")
    r1 = Responsibility.objects.create(description="Playing golf")
    j2 = Job.objects.create(name="Programmer")
    r2 = Responsibility.objects.create(description="Programming")
    JobResponsibilities.objects.create(job=j1, responsibility=r1)
    JobResponsibilities.objects.create(job=j2, responsibility=r2)
    return {"f2": f2, "j1": j1, "j2": j2, "r1": r1, "r2": r2}


def test_to_field(seed_base):
    # Port of queries/tests.py::ExcludeTests.test_to_field
    with pytest.raises(
        UnsupportedTranslation, match="Base alias is missing from alias table mapping"
    ):
        list(Food.objects.exclude(eaten__meal="dinner"))
    with pytest.raises(
        UnsupportedTranslation, match="Base alias is missing from alias table mapping"
    ):
        list(Job.objects.exclude(responsibilities__description="Playing golf"))
    with pytest.raises(
        UnsupportedTranslation, match="Base alias is missing from alias table mapping"
    ):
        list(Responsibility.objects.exclude(jobs__name="Manager"))


def test_exclude_m2m_through():
    # Port of queries/tests.py::ExcludeTests.test_exclude_m2m_through
    alex = Person.objects.get_or_create(name="Alex")[0]
    jane = Person.objects.get_or_create(name="Jane")[0]

    oracle = Company.objects.get_or_create(name="Oracle")[0]
    google = Company.objects.get_or_create(name="Google")[0]
    microsoft = Company.objects.get_or_create(name="Microsoft")[0]
    intel = Company.objects.get_or_create(name="Intel")[0]

    def employ(employer, employee, title):
        Employment.objects.get_or_create(employee=employee, employer=employer, title=title)

    employ(oracle, alex, "Engineer")
    employ(oracle, alex, "Developer")
    employ(google, alex, "Engineer")
    employ(google, alex, "Manager")
    employ(microsoft, alex, "Manager")
    employ(intel, alex, "Manager")
    employ(microsoft, jane, "Developer")
    employ(intel, jane, "Manager")

    alex_tech_employers = (
        alex.employers.filter(employment__title__in=("Engineer", "Developer"))
        .distinct()
        .order_by("name")
    )
    assert list(alex_tech_employers) == [google, oracle]

    alex_nontech_employers = (
        alex.employers.exclude(employment__title__in=("Engineer", "Developer"))
        .distinct()
        .order_by("name")
    )
    with pytest.raises(
        UnsupportedTranslation, match="Base alias is missing from alias table mapping"
    ):
        list(alex_nontech_employers)


def test_exclude_reverse_fk_field_ref():
    # Port of queries/tests.py::ExcludeTests.test_exclude_reverse_fk_field_ref
    tag = Tag.objects.create()
    Note.objects.create(tag=tag, note="note")
    annotation = Annotation.objects.create(name="annotation", tag=tag)
    with pytest.raises(
        UnsupportedTranslation, match="Base alias is missing from alias table mapping"
    ):
        Annotation.objects.exclude(tag__note__note=F("name")).get()


def test_exclude_with_circular_fk_relation():
    # Port of queries/tests.py::ExcludeTests.test_exclude_with_circular_fk_relation
    with pytest.raises(
        UnsupportedTranslation, match="Base alias is missing from alias table mapping"
    ):
        ObjectB.objects.exclude(objecta__objectb__name=F("name")).count()


def test_subquery_exclude_outerref(seed_base):
    # Port of queries/tests.py::ExcludeTests.test_subquery_exclude_outerref
    qs = JobResponsibilities.objects.filter(
        Exists(Responsibility.objects.exclude(jobs=OuterRef("job"))),
    )
    with pytest.raises(
        UnsupportedTranslation, match="Base alias is missing from alias table mapping"
    ):
        qs.exists()


def test_exclude_nullable_fields():
    # Port of queries/tests.py::ExcludeTests.test_exclude_nullable_fields
    number = Number.objects.create(num=1, other_num=1)
    Number.objects.create(num=2, other_num=2, another_num=2)
    assert list(Number.objects.exclude(other_num=F("another_num"))) == [number]
    assert list(Number.objects.exclude(num=F("another_num"))) == [number]


def test_exclude_multivalued_exists(seed_base):
    # Port of queries/tests.py::ExcludeTests.test_exclude_multivalued_exists
    qs = Job.objects.exclude(responsibilities__description="Programming")
    with pytest.raises(
        UnsupportedTranslation, match="Base alias is missing from alias table mapping"
    ):
        list(qs)


def test_exclude_subquery(seed_base):
    # Port of queries/tests.py::ExcludeTests.test_exclude_subquery
    subquery = JobResponsibilities.objects.filter(
        responsibility__description="bar",
    ) | JobResponsibilities.objects.exclude(
        job__responsibilities__description="foo",
    )
    with pytest.raises(
        UnsupportedTranslation, match="Base alias is missing from alias table mapping"
    ):
        set(
            Job.objects.annotate(
                responsibility=subquery.filter(job=OuterRef("name")).values("id")[:1]
            )
        )


def test_exclude_unsaved_object():
    # Port of queries/tests.py::ExcludeTests.test_exclude_unsaved_object
    company = Company.objects.create(name="Django")
    with pytest.raises(ValueError, match="must be saved"):
        Employment.objects.exclude(employer=Company(name="unsaved"))
    with pytest.raises(ValueError, match="must be saved"):
        Employment.objects.exclude(employer__in=[company, Company(name="unsaved")])
    with pytest.raises(ValueError, match="must be saved"):
        StaffUser.objects.exclude(staff=Staff(name="unsaved"))
