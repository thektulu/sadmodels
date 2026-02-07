from __future__ import annotations

import datetime as dt

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models import Q


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_queries_ordering_joins_ported": NamespaceConfig()},
    )


_configure_runtime()


class Note(models.Model):
    note = models.CharField(max_length=100)
    misc = models.CharField(max_length=25)
    negate = models.BooleanField(default=True)

    class Meta:
        namespace = "sadmodels_queries_ordering_joins_ported"
        ordering = ["note"]


class ExtraInfo(models.Model):
    info = models.CharField(max_length=100)
    note = models.ForeignKey(Note, models.CASCADE, null=True)
    value = models.IntegerField(null=True)

    class Meta:
        namespace = "sadmodels_queries_ordering_joins_ported"
        ordering = ["info"]


class Author(models.Model):
    name = models.CharField(max_length=10)
    num = models.IntegerField(unique=True)
    extra = models.ForeignKey(ExtraInfo, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_ordering_joins_ported"
        ordering = ["name"]


class Item(models.Model):
    name = models.CharField(max_length=10)
    created = models.DateField()
    modified = models.DateField(blank=True, null=True)
    creator = models.ForeignKey(Author, models.CASCADE)
    note = models.ForeignKey(Note, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_ordering_joins_ported"
        ordering = ["-note", "name"]


class Cover(models.Model):
    title = models.CharField(max_length=50)
    item = models.ForeignKey(Item, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_ordering_joins_ported"
        ordering = ["item"]


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Note)
        schema_editor.create_model(ExtraInfo)
        schema_editor.create_model(Author)
        schema_editor.create_model(Item)
        schema_editor.create_model(Cover)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(Cover)
        schema_editor.delete_model(Item)
        schema_editor.delete_model(Author)
        schema_editor.delete_model(ExtraInfo)
        schema_editor.delete_model(Note)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(Cover._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Item._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Author._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(ExtraInfo._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Note._meta.db_table)}")


def _seed():
    n1 = Note.objects.create(note="n1", misc="foo", id=1)
    n2 = Note.objects.create(note="n2", misc="bar", id=2)
    n3 = Note.objects.create(note="n3", misc="foo", id=3, negate=False)

    e2 = ExtraInfo.objects.create(info="e2", note=n2, value=41)
    e1 = ExtraInfo.objects.create(info="e1", note=n1, value=42)

    a1 = Author.objects.create(name="a1", num=1001, extra=e1)
    a2 = Author.objects.create(name="a2", num=2002, extra=e1)
    a3 = Author.objects.create(name="a3", num=3003, extra=e2)
    a4 = Author.objects.create(name="a4", num=4004, extra=e2)

    time1 = dt.date(2007, 12, 19)
    time2 = dt.date(2007, 12, 19)
    time3 = dt.date(2007, 12, 20)
    time4 = dt.date(2007, 12, 20)

    i1 = Item.objects.create(name="one", created=time1, modified=time1, creator=a1, note=n3)
    i2 = Item.objects.create(name="two", created=time2, creator=a2, note=n2)
    i3 = Item.objects.create(name="three", created=time3, creator=a2, note=n3)
    i4 = Item.objects.create(name="four", created=time4, creator=a4, note=n3)

    c1 = Cover.objects.create(title="first", item=i4)
    c2 = Cover.objects.create(title="second", item=i2)

    return {
        "a1": a1,
        "a2": a2,
        "a3": a3,
        "a4": a4,
        "i1": i1,
        "i2": i2,
        "i3": i3,
        "i4": i4,
        "c1": c1,
        "c2": c2,
    }


def test_tickets_2076_7256():
    data = _seed()
    i1, i2, i3, i4 = data["i1"], data["i2"], data["i3"], data["i4"]
    with pytest.raises(
        UnsupportedTranslation, match="Joined/transformed order_by is not supported"
    ):
        list(Item.objects.order_by("note__note", "name"))
    with pytest.raises(UnsupportedTranslation, match="Unknown order_by column 'extra'"):
        list(Author.objects.order_by("extra", "-name"))
    assert list(Cover.objects.all()) == [data["c1"], data["c2"]]
    with pytest.raises(UnsupportedTranslation, match="Unknown order_by column 'creator'"):
        list(Item.objects.order_by("creator", "name"))

    qs = Item.objects.order_by("name")
    assert list(qs) == [i4, i1, i3, i2]
    assert len(qs.query.alias_map) == 1


def test_ticket3037():
    data = _seed()
    i4 = data["i4"]

    assert list(
        Item.objects.filter(
            Q(creator__name="a3", name="two") | Q(creator__name="a4", name="four")
        )
    ) == [i4]
