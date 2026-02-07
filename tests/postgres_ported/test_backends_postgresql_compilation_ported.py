from __future__ import annotations

import importlib.util
import os
from contextlib import contextmanager
from datetime import date
from urllib.parse import urlparse

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models.expressions import RawSQL
from sadmodels.extracted.django.db.utils import DataError

pytestmark = pytest.mark.postgres

POSTGRES_URI_ENV = "SADMODELS_TEST_POSTGRES_URI"
POSTGRES_URI = os.getenv(POSTGRES_URI_ENV, "").strip()
PORTED_NAMESPACE = "sadmodels_pg_ported_compilation"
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

    class Reporter(models.Model):
        first_name = models.CharField(max_length=30)
        last_name = models.CharField(max_length=30)

        class Meta:
            namespace = PORTED_NAMESPACE

    class Square(models.Model):
        root = models.IntegerField()
        square = models.PositiveIntegerField(db_default=models.Value(9))

        class Meta:
            namespace = PORTED_NAMESPACE

    class Article(models.Model):
        headline = models.CharField(max_length=100)
        pub_date = models.DateField()
        reporter = models.ForeignKey(Reporter, on_delete=models.CASCADE)

        class Meta:
            namespace = PORTED_NAMESPACE

    _PORTED_MODELS = (Reporter, Square, Article)
    return _PORTED_MODELS


@contextmanager
def _capture_sql():
    sql = []

    def wrapper(execute, statement, params, many, context):
        sql.append(statement)
        return execute(statement, params, many, context)

    with connection.execute_wrapper(wrapper):
        yield sql


@pytest.fixture(scope="module", autouse=True)
def runtime():
    _ensure_postgres_ready()
    configure(
        databases={"default": _db_config_from_uri(POSTGRES_URI)},
        namespaces={PORTED_NAMESPACE: NamespaceConfig()},
    )


@pytest.fixture(scope="module", autouse=True)
def schema(runtime):
    reporter, square, article = _get_ported_models()
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(reporter)
        schema_editor.create_model(square)
        schema_editor.create_model(article)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(article)
        schema_editor.delete_model(square)
        schema_editor.delete_model(reporter)


@pytest.fixture(autouse=True)
def clean_table():
    reporter, square, article = _get_ported_models()
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(article._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(square._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(reporter._meta.db_table)}")


def test_single_object():
    _, square, _ = _get_ported_models()
    with _capture_sql() as sql:
        square.objects.bulk_create([square(root=2, square=4)])
    assert len(sql) == 1
    assert "UNNEST" not in sql[0].upper()


def test_non_literal():
    _, square, _ = _get_ported_models()
    with pytest.raises(
        UnsupportedTranslation,
        match="RawSQL is forbidden in SQLAlchemy compiler; use SA\\(\\.\\.\\.\\)\\.",
    ):
        square.objects.bulk_create(
            [square(root=2, square=RawSQL("%s", (4,))), square(root=3, square=9)]
        )


def test_unnest_eligible():
    _, square, _ = _get_ported_models()
    with _capture_sql() as sql:
        square.objects.bulk_create([square(root=2, square=4), square(root=3, square=9)])
    assert len(sql) == 1
    # Hard-cut: SQLAlchemy insert compiler uses VALUES batching, not PostgreSQL UNNEST.
    assert "UNNEST" not in sql[0].upper()


def test_unnest_eligible_db_default():
    _, square, _ = _get_ported_models()
    with _capture_sql() as sql:
        squares = square.objects.bulk_create([square(root=3), square(root=3)])
    assert len(sql) == 1
    assert "UNNEST" not in sql[0].upper()
    assert [item.square for item in squares] == [9, 9]


def test_unnest_eligible_foreign_keys():
    reporter, _, article = _get_ported_models()
    rep = reporter.objects.create()
    with _capture_sql() as sql:
        articles = article.objects.bulk_create(
            [
                article(pub_date=date.today(), reporter=rep),
                article(pub_date=date.today(), reporter=rep),
            ]
        )
    assert len(sql) == 1
    assert "UNNEST" not in sql[0].upper()
    assert [item.reporter for item in articles] == [rep, rep]


def test_parametrized_db_type():
    reporter, _, _ = _get_ported_models()
    with pytest.raises(DataError):
        reporter.objects.bulk_create(
            [
                reporter(),
                reporter(first_name="a" * 31),
            ]
        )
