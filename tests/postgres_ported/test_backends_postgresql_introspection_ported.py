from __future__ import annotations

import importlib.util
import os
from urllib.parse import urlparse

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.db import connection, models

pytestmark = pytest.mark.postgres

POSTGRES_URI_ENV = "SADMODELS_TEST_POSTGRES_URI"
POSTGRES_URI = os.getenv(POSTGRES_URI_ENV, "").strip()
PORTED_NAMESPACE = "sadmodels_pg_ported_introspection"
_PORTED_MODELS = None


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


def _get_ported_models():
    global _PORTED_MODELS
    if _PORTED_MODELS is not None:
        return _PORTED_MODELS

    class Person(models.Model):
        first_name = models.CharField(max_length=20)
        last_name = models.CharField(max_length=20)

        class Meta:
            namespace = PORTED_NAMESPACE

    _PORTED_MODELS = (Person,)
    return _PORTED_MODELS


@pytest.fixture(scope="module", autouse=True)
def runtime():
    _ensure_postgres_ready()
    configure(
        databases={"default": _db_config_from_uri(POSTGRES_URI)},
        namespaces={PORTED_NAMESPACE: NamespaceConfig()},
    )


@pytest.fixture(scope="module", autouse=True)
def schema(runtime):
    (person,) = _get_ported_models()
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(person)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(person)


@pytest.fixture(autouse=True)
def clean_table():
    (person,) = _get_ported_models()
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(person._meta.db_table)}")


def test_get_sequences():
    (person,) = _get_ported_models()
    table = person._meta.db_table
    original_seq_name = f"{table}_id_seq"
    with connection.cursor() as cursor:
        seqs = connection.introspection.get_sequences(cursor, table)
        assert seqs == [{"table": table, "column": "id", "name": original_seq_name}]
        cursor.execute(
            f'ALTER SEQUENCE {connection.ops.quote_name(original_seq_name)} RENAME TO pers_seq'
        )
        seqs = connection.introspection.get_sequences(cursor, table)
        assert seqs == [{"table": table, "column": "id", "name": "pers_seq"}]
        cursor.execute('ALTER SEQUENCE "pers_seq" RENAME TO ' + connection.ops.quote_name(original_seq_name))


def test_get_sequences_old_serial():
    with connection.cursor() as cursor:
        cursor.execute('DROP TABLE IF EXISTS "testing"')
        cursor.execute("CREATE TABLE testing (serial_field SERIAL);")
        seqs = connection.introspection.get_sequences(cursor, "testing")
        assert seqs == [
            {
                "table": "testing",
                "column": "serial_field",
                "name": "testing_serial_field_seq",
            }
        ]
        cursor.execute("DROP TABLE testing")
