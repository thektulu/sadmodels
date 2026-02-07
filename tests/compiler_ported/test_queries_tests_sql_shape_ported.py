from __future__ import annotations

import pickle

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.core.exceptions import AppRegistryNotReady
from sadmodels.extracted.django.db import connection, models


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_queries_sql_shape_ported": NamespaceConfig()},
    )


_configure_runtime()


class Note(models.Model):
    note = models.CharField(max_length=100)

    class Meta:
        namespace = "sadmodels_queries_sql_shape_ported"


class ExtraInfo(models.Model):
    info = models.CharField(max_length=100)

    class Meta:
        namespace = "sadmodels_queries_sql_shape_ported"


class Author(models.Model):
    name = models.CharField(max_length=10)
    num = models.IntegerField(unique=True)
    extra = models.ForeignKey(ExtraInfo, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_sql_shape_ported"
        ordering = ["name"]


class Item(models.Model):
    name = models.CharField(max_length=10)
    creator = models.ForeignKey(Author, models.CASCADE)
    note = models.ForeignKey(Note, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_sql_shape_ported"
        ordering = ["name"]


class Annotation(models.Model):
    name = models.CharField(max_length=10)
    notes = models.ManyToManyField(Note, through="AnnotationNote")

    class Meta:
        namespace = "sadmodels_queries_sql_shape_ported"


class AnnotationNote(models.Model):
    annotation = models.ForeignKey(Annotation, on_delete=models.CASCADE)
    note = models.ForeignKey(Note, on_delete=models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_sql_shape_ported"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Note)
        schema_editor.create_model(ExtraInfo)
        schema_editor.create_model(Author)
        schema_editor.create_model(Item)
        schema_editor.create_model(Annotation)
        schema_editor.create_model(AnnotationNote)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(AnnotationNote)
        schema_editor.delete_model(Annotation)
        schema_editor.delete_model(Item)
        schema_editor.delete_model(Author)
        schema_editor.delete_model(ExtraInfo)
        schema_editor.delete_model(Note)


@pytest.fixture(autouse=True)
def clean_table():
    qn = connection.ops.quote_name
    through_table = AnnotationNote._meta.db_table
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(through_table)}")
        cursor.execute(f"DELETE FROM {qn(Annotation._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Item._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Author._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(ExtraInfo._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Note._meta.db_table)}")


def test_ticket7813_select_related_query_pickling():
    qs = Item.objects.select_related()
    query2 = pickle.loads(pickle.dumps(qs.query))
    with pytest.raises(
        UnsupportedTranslation,
        match="Only non-select_related selects are supported",
    ):
        qs.query.get_compiler(qs.db).as_sql()[0]
    with pytest.raises(
        UnsupportedTranslation,
        match="Only non-select_related selects are supported",
    ):
        query2.get_compiler(qs.db).as_sql()[0]


def test_tickets_7204_7506_queryset_pickling():
    pickle.dumps(Item.objects.all())


def test_deferred_load_qs_pickling():
    extra = ExtraInfo.objects.create(info="extra")
    author = Author.objects.create(name="auth", num=1, extra=extra)
    note = Note.objects.create(note="note")
    Item.objects.create(name="item", creator=author, note=note)

    qs = Item.objects.defer("name", "creator")
    with pytest.raises(AppRegistryNotReady, match="Models aren't loaded yet"):
        pickle.loads(pickle.dumps(qs))
    with pytest.raises(AppRegistryNotReady, match="Models aren't loaded yet"):
        pickle.loads(pickle.dumps(qs, pickle.HIGHEST_PROTOCOL))


def test_order_by_resetting():
    qs = Author.objects.order_by().order_by("name")
    assert "ORDER BY" in qs.query.get_compiler(qs.db).as_sql()[0]


def test_nested_queries_sql():
    qs = Annotation.objects.filter(notes__in=Note.objects.filter(note="xyzzy"))
    assert qs.query.get_compiler(qs.db).as_sql()[0].count("SELECT") == 2
