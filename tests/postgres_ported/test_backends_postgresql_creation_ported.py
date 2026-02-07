from __future__ import annotations

import importlib.util
import os
from contextlib import contextmanager
from io import StringIO
from unittest import mock
from urllib.parse import urlparse

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.core.exceptions import ImproperlyConfigured
from sadmodels.extracted.django.db import DatabaseError, connection
from sadmodels.extracted.django.db.backends.base.creation import BaseDatabaseCreation
from sadmodels.extracted.django.db.backends.postgresql.creation import DatabaseCreation
from sadmodels.extracted.django.db.backends.postgresql.psycopg_any import errors

pytestmark = pytest.mark.postgres

POSTGRES_URI_ENV = "SADMODELS_TEST_POSTGRES_URI"
POSTGRES_URI = os.getenv(POSTGRES_URI_ENV, "").strip()
PORTED_NAMESPACE = "sadmodels_pg_ported_creation"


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


@contextmanager
def _changed_test_settings(**kwargs):
    settings = connection.settings_dict["TEST"]
    saved_values = {}
    for name in kwargs:
        if name in settings:
            saved_values[name] = settings[name]
    for name, value in kwargs.items():
        settings[name] = value
    try:
        yield
    finally:
        for name in kwargs:
            if name in saved_values:
                settings[name] = saved_values[name]
            else:
                del settings[name]


def _check_sql_table_creation_suffix(settings: dict[str, object], expected: str) -> None:
    with _changed_test_settings(**settings):
        creation = DatabaseCreation(connection)
        suffix = creation.sql_table_creation_suffix()
        assert suffix == expected


def _execute_raise_database_already_exists(self, cursor, parameters, keepdb=False):
    error = errors.DuplicateDatabase(f"database {parameters['dbname']} already exists")
    raise DatabaseError() from error


def _execute_raise_permission_denied(self, cursor, parameters, keepdb=False):
    error = errors.InsufficientPrivilege("permission denied to create database")
    raise DatabaseError() from error


@contextmanager
def _patch_test_db_creation(execute_create_test_db):
    with mock.patch.object(
        BaseDatabaseCreation, "_execute_create_test_db", execute_create_test_db
    ):
        yield


@pytest.fixture(scope="module", autouse=True)
def runtime():
    _ensure_postgres_ready()
    configure(
        databases={"default": _db_config_from_uri(POSTGRES_URI)},
        namespaces={PORTED_NAMESPACE: NamespaceConfig()},
    )


def test_sql_table_creation_suffix_with_none_settings(runtime):
    _check_sql_table_creation_suffix({"CHARSET": None, "TEMPLATE": None}, "")


def test_sql_table_creation_suffix_with_encoding(runtime):
    _check_sql_table_creation_suffix({"CHARSET": "UTF8"}, "WITH ENCODING 'UTF8'")


def test_sql_table_creation_suffix_with_template(runtime):
    _check_sql_table_creation_suffix(
        {"TEMPLATE": "template0"}, 'WITH TEMPLATE "template0"'
    )


def test_sql_table_creation_suffix_with_encoding_and_template(runtime):
    _check_sql_table_creation_suffix(
        {"CHARSET": "UTF8", "TEMPLATE": "template0"},
        'WITH ENCODING \'UTF8\' TEMPLATE "template0"',
    )


def test_sql_table_creation_raises_with_collation(runtime):
    msg = "PostgreSQL does not support collation setting at database creation time."
    with pytest.raises(ImproperlyConfigured, match=msg):
        _check_sql_table_creation_suffix({"COLLATION": "test"}, "")


@mock.patch("sys.stdout", new_callable=StringIO)
@mock.patch("sys.stderr", new_callable=StringIO)
def test_create_test_db(mock_stderr, mock_stdout, runtime):
    creation = DatabaseCreation(connection)
    with _patch_test_db_creation(_execute_raise_database_already_exists):
        with mock.patch("builtins.input", return_value="no"):
            with pytest.raises(SystemExit):
                creation._create_test_db(verbosity=0, autoclobber=False, keepdb=False)
        creation._create_test_db(verbosity=0, autoclobber=False, keepdb=True)

    with _patch_test_db_creation(_execute_raise_permission_denied):
        with mock.patch.object(DatabaseCreation, "_database_exists", return_value=False):
            with pytest.raises(SystemExit):
                creation._create_test_db(verbosity=0, autoclobber=False, keepdb=False)
            with pytest.raises(SystemExit):
                creation._create_test_db(verbosity=0, autoclobber=False, keepdb=True)

    with _patch_test_db_creation(_execute_raise_permission_denied):
        with mock.patch.object(DatabaseCreation, "_database_exists", return_value=True):
            creation._create_test_db(verbosity=0, autoclobber=False, keepdb=True)
