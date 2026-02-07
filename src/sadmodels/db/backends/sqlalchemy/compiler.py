from __future__ import annotations

from typing import Any

from sqlalchemy import (
    and_,
    column,
    delete,
    func,
    insert,
    literal,
    not_,
    or_,
    select,
    table,
    update,
)
from sqlalchemy.dialects import postgresql as sa_postgresql
from sqlalchemy.dialects import sqlite as sa_sqlite
from sqlalchemy.sql import visitors

from sadmodels.extracted.django.core.exceptions import FieldError, FullResultSet
from sadmodels.extracted.django.db.models.constants import LOOKUP_SEP
from sadmodels.extracted.django.db.models.expressions import Col, Star, Value
from sadmodels.extracted.django.db.models.aggregates import Count
from sadmodels.extracted.django.db.models.lookups import Lookup
from sadmodels.extracted.django.db.models.sql.compiler import (
    SQLAggregateCompiler,
    SQLCompiler as ExtractedSQLCompiler,
    SQLDeleteCompiler as ExtractedSQLDeleteCompiler,
    SQLInsertCompiler as ExtractedSQLInsertCompiler,
    SQLUpdateCompiler as ExtractedSQLUpdateCompiler,
)
from sadmodels.extracted.django.db.models.sql.where import AND, OR, WhereNode
from sadmodels.sa import SAExpression, SAD_FIELD_REF_ANNOTATION


class _UnsupportedTranslation(NotImplementedError):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(f"SQLAlchemy compiler hard-cut: {reason}")


def _dialect_for(connection):
    if connection.vendor == "sqlite":
        return sa_sqlite.dialect(paramstyle="qmark")
    if connection.vendor == "postgresql":
        return sa_postgresql.dialect(paramstyle="pyformat")
    raise _UnsupportedTranslation(f"Unsupported vendor {connection.vendor!r}.")


def _compiled_sql_and_params(stmt, connection):
    compiled = stmt.compile(
        dialect=_dialect_for(connection),
        compile_kwargs={"render_postcompile": True},
    )
    sql = str(compiled)
    params = compiled.params
    if getattr(compiled, "positional", False):
        positiontup = getattr(compiled, "positiontup", None) or tuple(params.keys())
        return sql, tuple(params[name] for name in positiontup)
    return sql, params


def _model_table(model):
    opts = model._meta
    columns = [column(field.column) for field in opts.concrete_fields]
    return table(opts.db_table, *columns)


def _count_active_tables(query) -> int:
    query.get_initial_alias()
    return query.count_active_tables()


def _column_for_lookup(lhs, sa_table):
    if not isinstance(lhs, Col):
        raise _UnsupportedTranslation("Lookup lhs is not a concrete column.")
    column_name = lhs.target.column
    if column_name not in sa_table.c:
        raise _UnsupportedTranslation(f"Unknown column {column_name!r}.")
    return sa_table.c[column_name]


def _value_for_lookup(rhs):
    if isinstance(rhs, SAExpression):
        return rhs
    if isinstance(rhs, Value):
        return rhs.value
    if hasattr(rhs, "as_sql"):
        raise _UnsupportedTranslation("Expression rhs in lookup is not supported.")
    return rhs


def _translate_lookup(lookup, sa_table, query):
    if not isinstance(lookup, Lookup):
        raise _UnsupportedTranslation("Where child is not a lookup.")
    column = _column_for_lookup(lookup.lhs, sa_table)
    name = lookup.lookup_name
    rhs = _value_for_lookup(lookup.rhs)
    if isinstance(rhs, SAExpression):
        rhs = _resolve_sa_expression(rhs, query, sa_table)

    if name == "exact":
        return column.is_(None) if rhs is None else column == rhs
    if name == "in":
        if not isinstance(rhs, (list, tuple, set)):
            raise _UnsupportedTranslation("IN lookup rhs must be a sequence.")
        return column.in_(list(rhs))
    if name == "gt":
        return column > rhs
    if name == "gte":
        return column >= rhs
    if name == "lt":
        return column < rhs
    if name == "lte":
        return column <= rhs
    if name == "isnull":
        return column.is_(None) if rhs else column.is_not(None)
    if name == "contains":
        return column.like(f"%{rhs}%")
    if name == "startswith":
        return column.like(f"{rhs}%")
    if name == "endswith":
        return column.like(f"%{rhs}")
    raise _UnsupportedTranslation(f"Lookup {name!r} is not supported.")


def _translate_where(node, sa_table, query):
    if node is None:
        return None
    if isinstance(node, WhereNode):
        if node.connector not in {AND, OR}:
            raise _UnsupportedTranslation(
                f"Connector {node.connector!r} is not supported."
            )
        translated_children = [
            _translate_where(child, sa_table, query) for child in node.children
        ]
        translated_children = [child for child in translated_children if child is not None]
        if not translated_children:
            return None
        expr = and_(*translated_children) if node.connector == AND else or_(*translated_children)
        return not_(expr) if node.negated else expr
    return _translate_lookup(node, sa_table, query)


def _translate_order_by(query, sa_table):
    order_by = []
    if not query.order_by:
        return order_by
    for token in query.order_by:
        if not isinstance(token, str):
            raise _UnsupportedTranslation("Non-string order_by entries are not supported.")
        if token == "?":
            raise _UnsupportedTranslation("Random ordering is not supported.")
        descending = token.startswith("-")
        field_name = token[1:] if descending else token
        if not query.standard_ordering:
            descending = not descending
        if field_name == "pk":
            field_name = query.model._meta.pk.column
        if LOOKUP_SEP in field_name:
            raise _UnsupportedTranslation("Joined/transformed order_by is not supported.")
        if field_name not in sa_table.c:
            raise _UnsupportedTranslation(f"Unknown order_by column {field_name!r}.")
        expr = sa_table.c[field_name].desc() if descending else sa_table.c[field_name].asc()
        order_by.append(expr)
    return order_by


def _translate_select_expression(expr, sa_table, query):
    if isinstance(expr, SAExpression):
        return _resolve_sa_expression(expr, query, sa_table)
    if isinstance(expr, Col):
        return sa_table.c[expr.target.column]
    if isinstance(expr, Value):
        return literal(expr.value)
    if isinstance(expr, Count):
        if expr.filter is not None or expr.default is not None or expr.order_by is not None:
            raise _UnsupportedTranslation("Filtered/default/order_by Count() is not supported.")
        source_expr = expr.get_source_expressions()[0]
        if isinstance(source_expr, Star):
            return func.count()
        if isinstance(source_expr, Col):
            target_col = sa_table.c[source_expr.target.column]
            return func.count(target_col.distinct()) if expr.distinct else func.count(target_col)
        raise _UnsupportedTranslation("Count() source expression is not supported.")
    raise _UnsupportedTranslation("Non-column select expression.")


def _resolve_field(model, field_name):
    try:
        return model._meta.get_field(field_name)
    except Exception:
        for field in model._meta.concrete_fields:
            if field.attname == field_name:
                return field
        raise _UnsupportedTranslation(
            f"Model {model.__qualname__!r} has no field {field_name!r} for SA ref."
        )


def _replace_sa_field_refs(sa_expr, query, sa_table):
    def replacer(element):
        annotations = getattr(element, "_annotations", None) or {}
        ref = annotations.get(SAD_FIELD_REF_ANNOTATION)
        if ref is None:
            return None
        model, field_name = ref
        if model is not query.model:
            raise _UnsupportedTranslation(
                "Cross-model SA refs require join translation and are not supported yet."
            )
        field = _resolve_field(model, field_name)
        if field.column not in sa_table.c:
            raise _UnsupportedTranslation(
                f"Resolved SA ref column {field.column!r} not present in query table."
            )
        return sa_table.c[field.column]

    return visitors.replacement_traverse(sa_expr, {}, replacer)


def _resolve_sa_expression(expr, query, sa_table):
    if not isinstance(expr, SAExpression):
        raise _UnsupportedTranslation("Expected SAExpression payload.")
    payload = expr.sa_expression
    if not hasattr(payload, "_compiler_dispatch"):
        raise _UnsupportedTranslation(
            "SA(...) must wrap a SQLAlchemy Core clause/expression object."
        )
    return _replace_sa_field_refs(payload, query, sa_table)


class SQLCompiler(ExtractedSQLCompiler):
    """
    SQLAlchemy-Core compilation path for simple single-table SELECT queries.
    Falls back to extracted compiler for unsupported shapes.
    """

    def _is_translatable(self):
        if self.query.combinator:
            return False
        if self.query.extra_select or self.query.extra:
            return False
        if self.query.select_related:
            return False
        if self.query.select_for_update:
            return False
        if _count_active_tables(self.query) != 1:
            return False
        if self.query.distinct_fields:
            return False
        return True

    def compile(self, node):
        if isinstance(node, SAExpression):
            if self.query.model is None:
                raise _UnsupportedTranslation(
                    "SA(...) is not supported for model-less queries."
                )
            sa_table = _model_table(self.query.model)
            sa_expr = _resolve_sa_expression(node, self.query, sa_table)
            return _compiled_sql_and_params(sa_expr, self.connection)
        return super().compile(node)

    def as_sql(self, with_limits=True, with_col_aliases=False):
        if not self._is_translatable():
            raise _UnsupportedTranslation(
                "Only single-table, non-combined, non-select_related selects are supported."
            )

        extra_select, _order_by, group_by = self.pre_sql_setup(
            with_col_aliases=with_col_aliases
        )
        if extra_select or group_by or self.having or self.qualify:
            raise _UnsupportedTranslation(
                "Select has grouping/extra/having/qualify not supported by SA compiler."
            )

        sa_table = _model_table(self.query.model)
        select_cols = []
        for expr, _, alias in self.select:
            col_expr = _translate_select_expression(expr, sa_table, self.query)
            if alias:
                col_expr = col_expr.label(alias)
            select_cols.append(col_expr)

        stmt = select(*select_cols).select_from(sa_table)

        where_expr = _translate_where(self.where, sa_table, self.query)
        if where_expr is not None:
            stmt = stmt.where(where_expr)

        if self.query.distinct:
            stmt = stmt.distinct()

        for order_expr in _translate_order_by(self.query, sa_table):
            stmt = stmt.order_by(order_expr)

        if with_limits and self.query.is_sliced:
            if self.query.high_mark is not None:
                stmt = stmt.limit(self.query.high_mark - self.query.low_mark)
            if self.query.low_mark:
                stmt = stmt.offset(self.query.low_mark)

        return _compiled_sql_and_params(stmt, self.connection)


class SQLInsertCompiler(ExtractedSQLInsertCompiler):
    def _can_translate(self):
        return (
            self.query.fields
            and not self.query.on_conflict
            and not self.query.update_fields
            and not self.query.unique_fields
        )

    def as_sql(self):
        if not self._can_translate():
            raise _UnsupportedTranslation(
                "Insert supports only plain fields without conflict/update clauses."
            )

        sa_table = _model_table(self.query.model)
        fields = list(self.query.fields)
        rows = []
        for obj in self.query.objs:
            row = {}
            for field in fields:
                value = self.pre_save_val(field, obj)
                value = self.prepare_value(field, value)
                if hasattr(value, "as_sql"):
                    raise _UnsupportedTranslation(
                        "Insert expressions/default expressions not supported."
                    )
                row[field.column] = value
            rows.append(row)

        stmt = insert(sa_table)
        stmt = stmt.values(rows[0] if len(rows) == 1 else rows)

        if self.returning_fields:
            returning_cols = [sa_table.c[f.column] for f in self.returning_fields]
            stmt = stmt.returning(*returning_cols)
            self.returning_params = ()

        sql, params = _compiled_sql_and_params(stmt, self.connection)
        return [(sql, params)]


class SQLDeleteCompiler(ExtractedSQLDeleteCompiler):
    def as_sql(self):
        if _count_active_tables(self.query) != 1:
            raise _UnsupportedTranslation("Delete supports only single-table queries.")
        sa_table = _model_table(self.query.model)
        stmt = delete(sa_table)
        where_expr = _translate_where(self.query.where, sa_table, self.query)
        if where_expr is not None:
            stmt = stmt.where(where_expr)
        return _compiled_sql_and_params(stmt, self.connection)


class SQLUpdateCompiler(ExtractedSQLUpdateCompiler):
    def as_sql(self):
        self.pre_sql_setup()

        if not self.query.values:
            return "", ()
        if self.query.related_updates:
            raise _UnsupportedTranslation("Related model updates are not supported.")
        if _count_active_tables(self.query) != 1:
            raise _UnsupportedTranslation("Update supports only single-table queries.")

        sa_table = _model_table(self.query.model)
        assignments = {}
        for field, model, val in self.query.values:
            if model is not self.query.model._meta.concrete_model:
                raise _UnsupportedTranslation("Related model updates are not supported.")
            if hasattr(val, "resolve_expression"):
                val = val.resolve_expression(
                    self.query, allow_joins=False, for_save=True
                )
                if val.contains_aggregate:
                    raise FieldError(
                        f"Aggregate functions are not allowed in this query ({field.name}={val!r})."
                    )
                if val.contains_over_clause:
                    raise FieldError(
                        f"Window expressions are not allowed in this query ({field.name}={val!r})."
                    )
            elif hasattr(val, "prepare_database_save"):
                if field.remote_field:
                    val = val.prepare_database_save(field)
                else:
                    raise TypeError(
                        "Tried to update field %s with a model instance, %r. "
                        "Use a value compatible with %s."
                        % (field, val, field.__class__.__name__)
                    )

            val = field.get_db_prep_save(val, connection=self.connection)
            if isinstance(val, SAExpression):
                assignments[field.column] = _resolve_sa_expression(
                    val, self.query, sa_table
                )
                continue
            if hasattr(val, "as_sql"):
                raise _UnsupportedTranslation("Expression updates are not supported.")
            assignments[field.column] = val

        stmt = update(sa_table).values(**assignments)
        where_expr = _translate_where(self.query.where, sa_table, self.query)
        if where_expr is not None:
            stmt = stmt.where(where_expr)

        if self.returning_fields:
            returning_cols = [sa_table.c[f.column] for f in self.returning_fields]
            stmt = stmt.returning(*returning_cols)
            self.returning_params = ()

        return _compiled_sql_and_params(stmt, self.connection)


__all__ = [
    "SQLCompiler",
    "SQLInsertCompiler",
    "SQLDeleteCompiler",
    "SQLUpdateCompiler",
    "SQLAggregateCompiler",
]
