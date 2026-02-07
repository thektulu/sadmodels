from __future__ import annotations

from typing import Any

from sqlalchemy import column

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

    def __getattr__(self, field_name: str) -> SAFieldRef:
        try:
            self.model._meta.get_field(field_name)
        except Exception as exc:
            raise AttributeError(
                f"{self.model.__qualname__}.sa has no field {field_name!r}."
            ) from exc
        return SAFieldRef(self.model, field_name)

