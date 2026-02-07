from sadmodels.extracted.django.db.backends.sqlite3.operations import (
    DatabaseOperations as DjangoSQLiteOperations,
)


class DatabaseOperations(DjangoSQLiteOperations):
    compiler_module = "sadmodels.db.backends.sqlalchemy.compiler"

