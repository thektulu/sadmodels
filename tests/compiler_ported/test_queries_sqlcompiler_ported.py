from __future__ import annotations

from unittest import mock

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.db import DEFAULT_DB_ALIAS, DatabaseError, connection, models
from sadmodels.extracted.django.db.models.sql import Query
from sadmodels.extracted.django.db.models.sql.compiler import SQLCompiler


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_sqlcompiler_ported": NamespaceConfig()},
    )


_configure_runtime()


class Item(models.Model):
    name = models.CharField(max_length=50)

    class Meta:
        namespace = "sadmodels_sqlcompiler_ported"


def test_repr():
    query = Query(Item)
    compiler = query.get_compiler(DEFAULT_DB_ALIAS, connection)
    assert (
        repr(compiler)
        == f"<SQLCompiler model=Item connection="
        f"<DatabaseWrapper vendor={connection.vendor!r} alias='default'> "
        f"using='default'>"
    )


def test_execute_sql_suppresses_cursor_closing_failure_on_exception():
    query = Query(Item)
    compiler = SQLCompiler(query, connection, None)
    cursor = mock.MagicMock()

    execute_err = DatabaseError("execute failed")
    cursor.execute.side_effect = execute_err
    cursor.close.side_effect = DatabaseError("close failed")

    with mock.patch.object(connection, "cursor", return_value=cursor):
        try:
            compiler.execute_sql("SELECT 1", [])
            assert False, "Expected DatabaseError"
        except DatabaseError as exc:
            assert exc is execute_err
            assert exc.__cause__ is None
            assert exc.__suppress_context__ is True
