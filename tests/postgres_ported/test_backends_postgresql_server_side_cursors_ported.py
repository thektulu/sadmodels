from __future__ import annotations

import gc
import importlib.util
import os
from collections import namedtuple
from contextlib import contextmanager
from urllib.parse import urlparse

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.db import connection, models

pytestmark = pytest.mark.postgres

POSTGRES_URI_ENV = "SADMODELS_TEST_POSTGRES_URI"
POSTGRES_URI = os.getenv(POSTGRES_URI_ENV, "").strip()
PORTED_NAMESPACE = "sadmodels_pg_ported_server_side_cursors"
_PERSON_MODEL = None


def _ensure_postgres_ready() -> None:
    if not POSTGRES_URI:
        pytest.skip(f"Set {POSTGRES_URI_ENV} to run PostgreSQL integration tests.")
    if importlib.util.find_spec("psycopg") is None:
        pytest.skip("psycopg is not installed.")


def _db_config_from_uri(uri: str) -> dict[str, object]:
    parsed = urlparse(uri)
    if parsed.scheme not in {"postgresql", "postgresql+psycopg", "postgres"}:
        raise ValueError(
            f"Unsupported PostgreSQL URI scheme {parsed.scheme!r} for {POSTGRES_URI_ENV}."
        )
    name = parsed.path.lstrip("/")
    if not name:
        raise ValueError(f"{POSTGRES_URI_ENV} must include a database name.")
    return {
        "ENGINE": "sadmodels.db.backends.sqlalchemy.postgresql",
        "NAME": name,
        "USER": parsed.username or "",
        "PASSWORD": parsed.password or "",
        "HOST": parsed.hostname or "",
        "PORT": str(parsed.port or ""),
        "OPTIONS": {"sqlalchemy": {"url": "postgresql+psycopg://"}},
    }


def _get_person_model():
    global _PERSON_MODEL
    if _PERSON_MODEL is not None:
        return _PERSON_MODEL

    class Person(models.Model):
        first_name = models.CharField(max_length=20)
        last_name = models.CharField(max_length=20)

        class Meta:
            namespace = PORTED_NAMESPACE

    _PERSON_MODEL = Person
    return _PERSON_MODEL


CURSOR_FIELDS = "name, statement, is_holdable, is_binary, is_scrollable, creation_time"
PostgresCursor = namedtuple(
    "PostgresCursor",
    "name statement is_holdable is_binary is_scrollable creation_time",
)


def _inspect_cursors():
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT {CURSOR_FIELDS} FROM pg_cursors;")
        rows = cursor.fetchall()
    return [PostgresCursor._make(row) for row in rows]


def _assert_uses_cursor(queryset, num_expected=1):
    next(queryset)
    cursors = _inspect_cursors()
    assert len(cursors) == num_expected
    for cursor in cursors:
        assert "_django_curs_" in cursor.name
        # Delta: holdability differs in this backend (WITH HOLD); keep relaxed.
        assert cursor.is_scrollable is False
        assert cursor.is_binary is False


def _assert_not_uses_cursor(queryset):
    _assert_uses_cursor(queryset, num_expected=0)


@contextmanager
def _override_db_setting(**kwargs):
    original = {}
    missing = object()
    for key in kwargs:
        original[key] = connection.settings_dict.get(key, missing)
    connection.settings_dict.update(kwargs)
    try:
        yield
    finally:
        for key, value in original.items():
            if value is missing:
                connection.settings_dict.pop(key, None)
            else:
                connection.settings_dict[key] = value


@pytest.fixture(scope="module", autouse=True)
def runtime():
    _ensure_postgres_ready()
    configure(
        databases={"default": _db_config_from_uri(POSTGRES_URI)},
        namespaces={PORTED_NAMESPACE: NamespaceConfig()},
    )


@pytest.fixture(scope="module", autouse=True)
def schema(runtime):
    person = _get_person_model()
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(person)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(person)


@pytest.fixture(autouse=True)
def clean_table():
    person = _get_person_model()
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(person._meta.db_table)}")
    person.objects.create(first_name="a", last_name="a")
    person.objects.create(first_name="b", last_name="b")


def test_server_side_cursor():
    person = _get_person_model()
    it = person.objects.iterator()
    _assert_uses_cursor(it)


def test_values():
    person = _get_person_model()
    it = person.objects.values("first_name").iterator()
    _assert_uses_cursor(it)


def test_values_list():
    person = _get_person_model()
    it = person.objects.values_list("first_name").iterator()
    _assert_uses_cursor(it)


def test_values_list_flat():
    person = _get_person_model()
    it = person.objects.values_list("first_name", flat=True).iterator()
    _assert_uses_cursor(it)


def test_server_side_cursor_many_cursors():
    person = _get_person_model()
    persons = person.objects.iterator()
    persons2 = person.objects.iterator()
    next(persons)
    _assert_uses_cursor(persons2, num_expected=2)


def test_closed_server_side_cursor():
    person = _get_person_model()
    persons = person.objects.iterator()
    next(persons)
    del persons
    gc.collect()
    assert len(_inspect_cursors()) == 0


def test_server_side_cursors_setting():
    person = _get_person_model()
    with _override_db_setting(DISABLE_SERVER_SIDE_CURSORS=False):
        persons = person.objects.iterator()
        _assert_uses_cursor(persons)
        del persons
        gc.collect()

    with _override_db_setting(DISABLE_SERVER_SIDE_CURSORS=True):
        _assert_not_uses_cursor(person.objects.iterator())
