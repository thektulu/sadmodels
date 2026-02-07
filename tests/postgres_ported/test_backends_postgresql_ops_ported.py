from __future__ import annotations

import importlib.util
import os
from urllib.parse import urlparse

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models.expressions import Col
from sadmodels.extracted.django.db.models.functions import Cast

pytestmark = pytest.mark.postgres

POSTGRES_URI_ENV = "SADMODELS_TEST_POSTGRES_URI"
POSTGRES_URI = os.getenv(POSTGRES_URI_ENV, "").strip()
PORTED_NAMESPACE = "sadmodels_pg_ported_backend_ops"
_PORTED_MODELS = None


class _NoStyle:
    @staticmethod
    def SQL_KEYWORD(value: str) -> str:
        return value

    @staticmethod
    def SQL_FIELD(value: str) -> str:
        return value

    @staticmethod
    def SQL_TABLE(value: str) -> str:
        return value


def _no_style() -> _NoStyle:
    return _NoStyle()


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

    class PortedPerson(models.Model):
        first_name = models.CharField(max_length=20)
        last_name = models.CharField(max_length=20)

        class Meta:
            namespace = PORTED_NAMESPACE

    class PortedTag(models.Model):
        name = models.CharField(max_length=30)

        class Meta:
            namespace = PORTED_NAMESPACE

    class PortedAuthor(models.Model):
        name = models.CharField(max_length=255, unique=True)

        class Meta:
            namespace = PORTED_NAMESPACE

    class PortedBook(models.Model):
        author = models.ForeignKey(
            PortedAuthor,
            on_delete=models.CASCADE,
            to_field="name",
        )

        class Meta:
            namespace = PORTED_NAMESPACE

    _PORTED_MODELS = (PortedPerson, PortedTag, PortedAuthor, PortedBook)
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
    person, tag, author, book = _get_ported_models()
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(person)
        schema_editor.create_model(tag)
        schema_editor.create_model(author)
        schema_editor.create_model(book)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(book)
        schema_editor.delete_model(author)
        schema_editor.delete_model(tag)
        schema_editor.delete_model(person)


def test_sql_flush():
    person, tag, _, _ = _get_ported_models()
    assert connection.ops.sql_flush(
        _no_style(),
        [person._meta.db_table, tag._meta.db_table],
    ) == [f'TRUNCATE "{person._meta.db_table}", "{tag._meta.db_table}";']


def test_sql_flush_allow_cascade():
    person, tag, _, _ = _get_ported_models()
    assert connection.ops.sql_flush(
        _no_style(),
        [person._meta.db_table, tag._meta.db_table],
        allow_cascade=True,
    ) == [f'TRUNCATE "{person._meta.db_table}", "{tag._meta.db_table}" CASCADE;']


def test_sql_flush_sequences():
    person, tag, _, _ = _get_ported_models()
    assert connection.ops.sql_flush(
        _no_style(),
        [person._meta.db_table, tag._meta.db_table],
        reset_sequences=True,
    ) == [
        f'TRUNCATE "{person._meta.db_table}", "{tag._meta.db_table}" RESTART IDENTITY;'
    ]


def test_sql_flush_sequences_allow_cascade():
    person, tag, _, _ = _get_ported_models()
    assert connection.ops.sql_flush(
        _no_style(),
        [person._meta.db_table, tag._meta.db_table],
        reset_sequences=True,
        allow_cascade=True,
    ) == [
        f'TRUNCATE "{person._meta.db_table}", "{tag._meta.db_table}" RESTART IDENTITY CASCADE;'
    ]


def test_prepare_join_on_clause_same_type():
    _, _, author, _ = _get_ported_models()
    author_table = author._meta.db_table
    author_id_field = author._meta.get_field("id")
    lhs_expr, rhs_expr = connection.ops.prepare_join_on_clause(
        author_table,
        author_id_field,
        author_table,
        author_id_field,
    )
    assert lhs_expr == Col(author_table, author_id_field)
    assert rhs_expr == Col(author_table, author_id_field)


def test_prepare_join_on_clause_different_types():
    _, _, author, book = _get_ported_models()
    author_table = author._meta.db_table
    author_id_field = author._meta.get_field("id")
    book_table = book._meta.db_table
    book_fk_field = book._meta.get_field("author")
    lhs_expr, rhs_expr = connection.ops.prepare_join_on_clause(
        author_table,
        author_id_field,
        book_table,
        book_fk_field,
    )
    assert lhs_expr == Col(author_table, author_id_field)
    assert rhs_expr == Cast(Col(book_table, book_fk_field), author_id_field)


def test_max_query_params_respects_server_side_params():
    if connection.features.uses_server_side_binding:
        limit = 2**16 - 1
    else:
        limit = None
    assert connection.features.max_query_params == limit
