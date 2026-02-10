from __future__ import annotations

from typing import Any

from sqlalchemy import column, table

from sadmodels.extracted.django.db.models.expressions import Expression

SAD_FIELD_REF_ANNOTATION = "sadmodels_field_ref"


class SAExpression(Expression):
    """
    Wrapper for a SQLAlchemy Core expression to be consumed by the
    sadmodels SQLAlchemy compiler.
    """

    def __init__(self, expression: Any, output_field=None):
        self.sa_expression = expression
        super().__init__(output_field=output_field)

    def as_sql(self, compiler, connection):
        raise NotImplementedError(
            "SA(...) expressions are supported only by sadmodels SQLAlchemy backends."
        )


def SA(expression: Any, *, output_field=None) -> SAExpression:
    return SAExpression(expression, output_field=output_field)


class SAJoinColumnExpression(Expression):
    """
    Reference to a column exposed by a QuerySet-level SQLAlchemy subjoin alias.
    Resolved by the SQLAlchemy compiler from the joined alias table map.
    """

    def __init__(self, alias: str, column_name: str, *, output_field=None):
        self.sa_join_alias = alias
        self.sa_join_column = column_name
        super().__init__(output_field=output_field)

    def as_sql(self, compiler, connection):
        raise NotImplementedError(
            "SAJoinColumn is supported only by sadmodels SQLAlchemy backends."
        )


class SAFieldRef:
    """
    Deferred model-field reference that SQLAlchemy functions can consume.
    Actual table alias resolution happens in the SQLAlchemy compiler.
    """

    def __init__(self, model, field_name: str):
        self.model = model
        self.field_name = field_name

    def __clause_element__(self):
        token = column(f"__sadref__{self.model._meta.model_name}__{self.field_name}")
        return token._annotate(
            {SAD_FIELD_REF_ANNOTATION: (self.model, self.field_name)}
        )

    def __repr__(self):
        return f"SAFieldRef(model={self.model.__qualname__}, field={self.field_name!r})"


class ModelSAAccessor:
    def __init__(self, model):
        self.model = model

    def table(self, *, alias: str | None = None):
        columns = [column(field.column) for field in self.model._meta.concrete_fields]
        tbl = table(self.model._meta.db_table, *columns)
        return tbl.alias(alias) if alias else tbl

    @property
    def t(self):
        return self.table()

    def field(self, field_name: str) -> SAFieldRef:
        return self._field_ref(field_name)

    def __getitem__(self, field_name: str) -> SAFieldRef:
        if not isinstance(field_name, str):
            raise TypeError("Model.sa[...] expects a field name string.")
        return self._field_ref(field_name)

    def _field_ref(self, field_name: str) -> SAFieldRef:
        try:
            self.model._meta.get_field(field_name)
        except Exception as exc:
            raise AttributeError(
                f"{self.model.__qualname__}.sa has no field {field_name!r}."
            ) from exc
        return SAFieldRef(self.model, field_name)

    def __getattr__(self, field_name: str) -> SAFieldRef:
        return self._field_ref(field_name)
