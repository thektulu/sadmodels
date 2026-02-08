from __future__ import annotations

from datetime import date

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models import Count


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_queries_comparison_ordered_ported": NamespaceConfig()},
    )


_configure_runtime()


class Tag(models.Model):
    name = models.CharField(max_length=10)

    class Meta:
        namespace = "sadmodels_queries_comparison_ordered_ported"
        ordering = ["name"]


class Note(models.Model):
    note = models.CharField(max_length=100)
    misc = models.CharField(max_length=25)
    tag = models.ForeignKey(Tag, models.SET_NULL, blank=True, null=True)
    negate = models.BooleanField(default=True)

    class Meta:
        namespace = "sadmodels_queries_comparison_ordered_ported"
        ordering = ["note"]


class Annotation(models.Model):
    name = models.CharField(max_length=10, default="")
    tag = models.ForeignKey(Tag, models.CASCADE)
    notes = models.ManyToManyField(Note, through="AnnotationNote")

    class Meta:
        namespace = "sadmodels_queries_comparison_ordered_ported"


class AnnotationNote(models.Model):
    annotation = models.ForeignKey(Annotation, on_delete=models.CASCADE)
    note = models.ForeignKey(Note, on_delete=models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_comparison_ordered_ported"


class ExtraInfo(models.Model):
    info = models.CharField(max_length=100)
    note = models.ForeignKey(Note, models.CASCADE, null=True)

    class Meta:
        namespace = "sadmodels_queries_comparison_ordered_ported"


class Author(models.Model):
    name = models.CharField(max_length=10)
    num = models.IntegerField(unique=True)
    extra = models.ForeignKey(ExtraInfo, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_comparison_ordered_ported"
        ordering = ["name"]


class Item(models.Model):
    name = models.CharField(max_length=10)
    created = models.DateField()
    creator = models.ForeignKey(Author, models.CASCADE)
    note = models.ForeignKey(Note, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_comparison_ordered_ported"
        ordering = ["-note", "name"]


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Tag)
        schema_editor.create_model(Note)
        schema_editor.create_model(Annotation)
        schema_editor.create_model(AnnotationNote)
        schema_editor.create_model(ExtraInfo)
        schema_editor.create_model(Author)
        schema_editor.create_model(Item)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(Item)
        schema_editor.delete_model(Author)
        schema_editor.delete_model(ExtraInfo)
        schema_editor.delete_model(AnnotationNote)
        schema_editor.delete_model(Annotation)
        schema_editor.delete_model(Note)
        schema_editor.delete_model(Tag)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(Item._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Author._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(ExtraInfo._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(AnnotationNote._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Annotation._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Note._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Tag._meta.db_table)}")


def test_ticket10432_empty_iterator_in_lookup():
    # Port of queries/tests.py::GeneratorExpressionTests.test_ticket10432
    assert list(Note.objects.filter(pk__in=iter(()))) == []


def test_ticket8597_case_insensitive_comparisons():
    # Port of queries/tests.py::ComparisonTests.test_ticket8597
    n1 = Note.objects.create(note="n1", misc="foo", id=1)
    e1 = ExtraInfo.objects.create(info="e1", note=n1)
    a2 = Author.objects.create(name="a2", num=2002, extra=e1)
    item_ab = Item.objects.create(name="a_b", created=date.today(), creator=a2, note=n1)
    item_xy = Item.objects.create(name="x%y", created=date.today(), creator=a2, note=n1)
    assert list(Item.objects.filter(name__iexact="A_b")) == [item_ab]
    assert list(Item.objects.filter(name__iexact="x%Y")) == [item_xy]
    assert list(Item.objects.filter(name__istartswith="A_b")) == [item_ab]
    assert list(Item.objects.filter(name__iendswith="A_b")) == [item_ab]


def test_no_default_or_explicit_ordering():
    # Port of queries/tests.py::QuerysetOrderedTests.test_no_default_or_explicit_ordering
    assert Annotation.objects.all().ordered is False


def test_cleared_default_ordering():
    # Port of queries/tests.py::QuerysetOrderedTests.test_cleared_default_ordering
    assert Tag.objects.all().ordered is True
    assert Tag.objects.order_by().ordered is False


def test_explicit_ordering():
    # Port of queries/tests.py::QuerysetOrderedTests.test_explicit_ordering
    assert Annotation.objects.order_by("id").ordered is True


def test_empty_queryset_ordered():
    # Port of queries/tests.py::QuerysetOrderedTests.test_empty_queryset
    assert Annotation.objects.none().ordered is True


def test_order_by_extra():
    # Port of queries/tests.py::QuerysetOrderedTests.test_order_by_extra
    assert Annotation.objects.extra(order_by=["id"]).ordered is True


def test_annotated_ordering():
    # Port of queries/tests.py::QuerysetOrderedTests.test_annotated_ordering
    qs = Annotation.objects.annotate(num_notes=Count("notes"))
    assert qs.ordered is False
    assert qs.order_by("num_notes").ordered is True


def test_annotated_default_ordering():
    # Port of queries/tests.py::QuerysetOrderedTests.test_annotated_default_ordering
    qs = Tag.objects.annotate(num_notes=Count("pk"))
    assert qs.ordered is False
    assert qs.order_by("name").ordered is True


def test_annotated_values_default_ordering():
    # Port of queries/tests.py::QuerysetOrderedTests.test_annotated_values_default_ordering
    qs = Tag.objects.values("name").annotate(num_notes=Count("pk"))
    assert qs.ordered is False
    assert qs.order_by("name").ordered is True
