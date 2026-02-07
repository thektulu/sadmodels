from __future__ import annotations

from sadmodels.extracted.django.utils.asyncio import async_unsafe
from sadmodels.extracted.django.db.backends.sqlite3._functions import register as register_functions
from sadmodels.extracted.django.db.backends.sqlite3.base import (
    DatabaseWrapper as DjangoSQLiteDatabaseWrapper,
    SQLiteCursorWrapper,
)

from .._common import create_sqlalchemy_engine, unwrap_dbapi_connection
from .operations import DatabaseOperations


class DatabaseWrapper(DjangoSQLiteDatabaseWrapper):
    """
    SQLite backend using SQLAlchemy Core for engine/pooling while keeping the
    existing Django ORM/query/migration stack.
    """

    display_name = "SQLite (SQLAlchemy)"
    ops_class = DatabaseOperations

    def get_connection_params(self):
        conn_params = super().get_connection_params()
        # Reserved for SQLAlchemy engine configuration.
        conn_params.pop("sqlalchemy", None)
        return conn_params

    @async_unsafe
    def get_new_connection(self, conn_params):
        self._sa_engine = create_sqlalchemy_engine(
            settings_dict=self.settings_dict,
            default_url="sqlite://",
            creator=lambda: self.Database.connect(**conn_params),
        )
        connection = self._sa_engine.raw_connection()
        dbapi_connection = unwrap_dbapi_connection(connection)

        register_functions(dbapi_connection)
        dbapi_connection.execute("PRAGMA foreign_keys = ON")
        dbapi_connection.execute("PRAGMA legacy_alter_table = OFF")
        for init_command in self.init_commands:
            if init_command := init_command.strip():
                dbapi_connection.execute(init_command)

        return connection

    def create_cursor(self, name=None):
        dbapi_connection = unwrap_dbapi_connection(self.connection)
        return dbapi_connection.cursor(factory=SQLiteCursorWrapper)

    def _set_autocommit(self, autocommit):
        level = None if autocommit else ""
        dbapi_connection = unwrap_dbapi_connection(self.connection)
        with self.wrap_database_errors:
            dbapi_connection.isolation_level = level

    @async_unsafe
    def close(self):
        in_memory = self.is_in_memory_db()
        super().close()
        if not in_memory and self.connection is None and hasattr(self, "_sa_engine"):
            self._sa_engine.dispose()
            del self._sa_engine
