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
        namespaces={"sadmodels_queries_exceptions_ported": NamespaceConfig()},
    )


_configure_runtime()


class ExtraInfo(models.Model):
    info = models.CharField(max_length=100)

    class Meta:
        namespace = "sadmodels_queries_exceptions_ported"


class Author(models.Model):
    name = models.CharField(max_length=10)
    extra = models.ForeignKey(ExtraInfo, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_exceptions_ported"


class Note(models.Model):
    note = models.CharField(max_length=100)

    class Meta:
        namespace = "sadmodels_queries_exceptions_ported"


class Item(models.Model):
    name = models.CharField(max_length=10)
    created = models.DateField()
    creator = models.ForeignKey(Author, models.CASCADE)
    note = models.ForeignKey(Note, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_exceptions_ported"


class Article(models.Model):
    title = models.CharField(max_length=100)

    class Meta:
        namespace = "sadmodels_queries_exceptions_ported"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(ExtraInfo)
        schema_editor.create_model(Author)
        schema_editor.create_model(Note)
        schema_editor.create_model(Item)
        schema_editor.create_model(Article)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(Article)
        schema_editor.delete_model(Item)
        schema_editor.delete_model(Note)
        schema_editor.delete_model(Author)
        schema_editor.delete_model(ExtraInfo)


def test_invalid_order_by():
    with pytest.raises(FieldError, match=r"Cannot resolve keyword '\*' into field"):
        Item.objects.order_by("*")


def test_invalid_order_by_raw_column_alias():
    with pytest.raises(
        FieldError,
        match=r"Cannot resolve keyword 'queries_author\.name' into field",
    ):
        Item.objects.values("creator__name").order_by("queries_author.name")


def test_invalid_queryset_model():
    with pytest.raises(
        ValueError,
        match='Cannot use QuerySet for "Article": Use a QuerySet for "ExtraInfo".',
    ):
        list(Author.objects.filter(extra=Article.objects.all()))
