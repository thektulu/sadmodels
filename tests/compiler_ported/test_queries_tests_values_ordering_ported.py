from __future__ import annotations

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.db import connection, models


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_queries_values_ordering_ported": NamespaceConfig()},
    )


_configure_runtime()


class Note(models.Model):
    note = models.CharField(max_length=100)
    misc = models.CharField(max_length=25)

    class Meta:
        namespace = "sadmodels_queries_values_ordering_ported"
        ordering = ["note"]


class ExtraInfo(models.Model):
    info = models.CharField(max_length=100)
    note = models.ForeignKey(Note, models.CASCADE, null=True)

    class Meta:
        namespace = "sadmodels_queries_values_ordering_ported"
        ordering = ["info"]


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Note)
        schema_editor.create_model(ExtraInfo)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(ExtraInfo)
        schema_editor.delete_model(Note)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(ExtraInfo._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Note._meta.db_table)}")


def test_tickets_5321_7070():
    Note.objects.create(note="n1", misc="foo", id=1)
    Note.objects.create(note="n2", misc="bar", id=2)
    Note.objects.create(note="n3", misc="foo", id=3)

    with pytest.raises(
        UnsupportedTranslation, match="Select has extra/qualify not supported"
    ):
        list(Note.objects.values("misc").distinct().order_by("note", "-misc"))


def test_ticket4358():
    n1 = Note.objects.create(note="n1", misc="foo", id=1)
    n2 = Note.objects.create(note="n2", misc="bar", id=2)
    ExtraInfo.objects.create(info="e1", note=n1)
    ExtraInfo.objects.create(info="e2", note=n2)

    assert "note_id" in ExtraInfo.objects.values()[0]
    assert list(ExtraInfo.objects.values("note_id")) == [{"note_id": 1}, {"note_id": 2}]
    assert list(ExtraInfo.objects.values("note")) == [{"note": 1}, {"note": 2}]
