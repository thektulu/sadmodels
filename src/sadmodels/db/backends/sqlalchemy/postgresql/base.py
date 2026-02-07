from __future__ import annotations

from sadmodels.extracted.django.core.exceptions import ImproperlyConfigured
from sadmodels.extracted.django.utils.asyncio import async_unsafe
from sadmodels.extracted.django.utils.functional import cached_property
from sadmodels.extracted.django.db.backends.postgresql.base import (
    DatabaseWrapper as DjangoPostgreSQLDatabaseWrapper,
    is_psycopg3,
)

from .._common import create_sqlalchemy_engine, unwrap_dbapi_connection
from .operations import DatabaseOperations

if not is_psycopg3:
    import psycopg2.extras


class DatabaseWrapper(DjangoPostgreSQLDatabaseWrapper):
    """
    PostgreSQL backend using SQLAlchemy Core for engine/pooling while keeping
    the existing Django ORM/query/migration stack.
    """

    display_name = "PostgreSQL (SQLAlchemy)"
    ops_class = DatabaseOperations

    @property
    def pool(self):
        # psycopg_pool and SQLAlchemy pooling are mutually exclusive here.
        return None

    def close_pool(self):
        return None

    def _default_sqlalchemy_url(self) -> str:
        driver = "psycopg" if is_psycopg3 else "psycopg2"
        return f"postgresql+{driver}://"

    def get_connection_params(self):
        if self.settings_dict["OPTIONS"].get("pool"):
            raise ImproperlyConfigured(
                "DATABASES['...']['OPTIONS']['pool'] is not supported in the SQLAlchemy backend."
            )
        conn_params = super().get_connection_params()
        # Reserved for SQLAlchemy engine configuration.
        conn_params.pop("sqlalchemy", None)
        return conn_params

    @async_unsafe
    def get_new_connection(self, conn_params):
        self._sa_engine = create_sqlalchemy_engine(
            settings_dict=self.settings_dict,
            default_url=self._default_sqlalchemy_url(),
            creator=lambda: self.Database.connect(**conn_params),
        )
        connection = self._sa_engine.raw_connection()
        dbapi_connection = unwrap_dbapi_connection(connection)

        if not is_psycopg3:
            # Match upstream backend behavior for JSONB decode flow.
            psycopg2.extras.register_default_jsonb(
                conn_or_curs=dbapi_connection, loads=lambda x: x
            )

        return connection

    def _set_autocommit(self, autocommit):
        dbapi_connection = unwrap_dbapi_connection(self.connection)
        with self.wrap_database_errors:
            dbapi_connection.autocommit = autocommit

    def _configure_timezone(self, connection):
        dbapi_connection = unwrap_dbapi_connection(connection)
        conn_timezone_name = dbapi_connection.info.parameter_status("TimeZone")
        timezone_name = self.timezone_name
        if timezone_name and conn_timezone_name != timezone_name:
            with dbapi_connection.cursor() as cursor:
                cursor.execute(self.ops.set_time_zone_sql(), [timezone_name])
            return True
        return False

    @cached_property
    def pg_version(self):
        with self.temporary_connection():
            dbapi_connection = unwrap_dbapi_connection(self.connection)
            return dbapi_connection.info.server_version

    @async_unsafe
    def close(self):
        super().close()
        if self.connection is None and hasattr(self, "_sa_engine"):
            self._sa_engine.dispose()
            del self._sa_engine
