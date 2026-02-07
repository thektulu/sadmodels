from sadmodels.extracted.django.db.backends.postgresql.operations import (
    DatabaseOperations as DjangoPostgreSQLOperations,
)


class DatabaseOperations(DjangoPostgreSQLOperations):
    compiler_module = "sadmodels.db.backends.sqlalchemy.compiler"

