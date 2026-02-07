from __future__ import annotations

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.core.exceptions import FieldError
from sadmodels.extracted.django.db import connection, models


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_queries_query_construction_ported": NamespaceConfig()},
    )


_configure_runtime()


class NamedCategory(models.Model):
    name = models.CharField(max_length=10)

    class Meta:
        namespace = "sadmodels_queries_query_construction_ported"


class Tag(models.Model):
    name = models.CharField(max_length=10)
    parent = models.ForeignKey(
        "self",
        models.SET_NULL,
        blank=True,
        null=True,
        related_name="children",
    )
    category = models.ForeignKey(NamedCategory, models.SET_NULL, null=True, default=None)

    class Meta:
        namespace = "sadmodels_queries_query_construction_ported"
        ordering = ["name"]


class Author(models.Model):
    name = models.CharField(max_length=10)

    class Meta:
        namespace = "sadmodels_queries_query_construction_ported"


class Note(models.Model):
    note = models.CharField(max_length=100)
    misc = models.CharField(max_length=25)
    tag = models.ForeignKey(Tag, models.SET_NULL, blank=True, null=True)
    negate = models.BooleanField(default=True)

    class Meta:
        namespace = "sadmodels_queries_query_construction_ported"
        ordering = ["note"]


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(NamedCategory)
        schema_editor.create_model(Tag)
        schema_editor.create_model(Author)
        schema_editor.create_model(Note)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(Note)
        schema_editor.delete_model(Author)
        schema_editor.delete_model(Tag)
        schema_editor.delete_model(NamedCategory)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(Note._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Author._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Tag._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(NamedCategory._meta.db_table)}")


def test_heterogeneous_qs_combination():
    msg = "Cannot combine queries on two different base models."
    with pytest.raises(TypeError, match=msg):
        Author.objects.all() & Tag.objects.all()
    with pytest.raises(TypeError, match=msg):
        Author.objects.all() | Tag.objects.all()


def test_ticket10181():
    assert list(Tag.objects.filter(id__in=Tag.objects.filter(id__in=[]))) == []


def test_error_raised_on_filter_with_dictionary():
    with pytest.raises(FieldError, match="Cannot parse keyword query as dict"):
        Note.objects.filter({"note": "n1", "misc": "foo"})
