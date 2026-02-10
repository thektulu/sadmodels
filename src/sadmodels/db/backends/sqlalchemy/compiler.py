from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

from sqlalchemy import (
    and_,
    case as sa_case,
    cast as sa_cast,
    column,
    delete,
    except_ as sa_except,
    func,
    intersect as sa_intersect,
    insert,
    literal,
    literal_column,
    not_,
    or_,
    select,
    table,
    types as sa_types,
    union as sa_union,
    union_all as sa_union_all,
    update,
)
from sqlalchemy.dialects import postgresql as sa_postgresql
from sqlalchemy.dialects import sqlite as sa_sqlite
from sqlalchemy.dialects.postgresql import insert as sa_postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sa_sqlite_insert
from sqlalchemy.sql import visitors
from sqlalchemy.sql.selectable import SelectBase

from sadmodels.extracted.django.core.exceptions import FieldError, FullResultSet
from sadmodels.extracted.django.db.models.constants import OnConflict
from sadmodels.extracted.django.db.models.constants import LOOKUP_SEP
from sadmodels.extracted.django.db.models.aggregates import (
    Aggregate,
    Avg,
    Count,
    Max,
    Min,
    StdDev,
    Sum,
    Variance,
)
from sadmodels.extracted.django.db.models.expressions import (
    Case,
    Col,
    Combinable,
    CombinedExpression,
    DatabaseDefault,
    Exists,
    ExpressionWrapper,
    F,
    Func,
    NegatedExpression,
    OuterRef,
    RawSQL,
    ResolvedOuterRef,
    Star,
    Subquery,
    Value,
    When,
)
from sadmodels.extracted.django.db.models.lookups import Lookup
from sadmodels.extracted.django.db.models.sql.constants import INNER, LOUTER
from sadmodels.extracted.django.db.models.functions import (
    Cast,
    Concat,
    ConcatPair,
    Coalesce,
    Extract,
    Length,
    Lower,
    Now,
    Substr,
    Trunc,
    TruncDate,
    TruncTime,
    Upper,
)
from sadmodels.extracted.django.db.models.functions.datetime import TruncBase
from sadmodels.extracted.django.db.models.fields.json import KeyTextTransform, KeyTransform
from sadmodels.extracted.django.db.models.sql.query import Query
from sadmodels.extracted.django.db.models.sql.compiler import (
    SQLAggregateCompiler,
    SQLCompiler as ExtractedSQLCompiler,
    SQLDeleteCompiler as ExtractedSQLDeleteCompiler,
    SQLInsertCompiler as ExtractedSQLInsertCompiler,
    SQLUpdateCompiler as ExtractedSQLUpdateCompiler,
)
from sadmodels.extracted.django.db.models.sql.datastructures import Join
from sadmodels.extracted.django.db.models.sql.where import AND, OR, XOR, WhereNode
from sadmodels.sa import (
    SAExpression,
    SAJoinColumnExpression,
    SAD_FIELD_REF_ANNOTATION,
)
from .errors import (
    UnsupportedTranslation as _UnsupportedTranslation,
    unsupported_backend_capability as _unsupported_backend_capability,
    unsupported_expression as _unsupported_expression,
    unsupported_query_shape as _unsupported_query_shape,
)


def _dialect_for(connection):
    if connection.vendor == "sqlite":
        return sa_sqlite.dialect(paramstyle="qmark")
    if connection.vendor == "postgresql":
        return sa_postgresql.dialect(paramstyle="pyformat")
    raise _unsupported_backend_capability(f"Unsupported vendor {connection.vendor!r}.")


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


def _base_alias(query) -> str:
    query.get_initial_alias()
    return query.base_table


def _single_alias_tables(query):
    base_alias = _base_alias(query)
    base_clause = query.alias_map.get(base_alias)
    table_name = (
        base_clause.table_name if base_clause is not None else query.model._meta.db_table
    )
    base_table = table(
        table_name,
        *(column(field.column) for field in query.model._meta.concrete_fields),
    )
    if base_alias != table_name:
        base_table = base_table.alias(base_alias)
    return {base_alias: base_table}, base_alias


def _collect_cols_from_expression(expr, out):
    if expr is None:
        return
    if isinstance(expr, Query):
        # Correlated subqueries may reference outer query aliases/columns.
        for col in expr.get_external_cols():
            if isinstance(col, Col):
                out[col.alias].add(col.target.column)
        return
    if isinstance(expr, SAJoinColumnExpression):
        out[expr.sa_join_alias].add(expr.sa_join_column)
        return
    if isinstance(expr, Col):
        out[expr.alias].add(expr.target.column)
        return
    if isinstance(expr, Lookup):
        _collect_cols_from_expression(expr.lhs, out)
        _collect_cols_from_expression(expr.rhs, out)
        return
    if isinstance(expr, WhereNode):
        for child in expr.children:
            _collect_cols_from_expression(child, out)
        return
    if isinstance(expr, (list, tuple, set)):
        for item in expr:
            _collect_cols_from_expression(item, out)
        return
    if hasattr(expr, "get_source_expressions"):
        for source in expr.get_source_expressions():
            _collect_cols_from_expression(source, out)


def _build_from_clause(query, select, where, having, group_by):
    used_aliases = [
        alias for alias in query.alias_map if query.alias_refcount.get(alias, 0) > 0
    ]
    if not used_aliases:
        raise _unsupported_query_shape("Query has no active table aliases.")

    base_alias = _base_alias(query)
    alias_columns = defaultdict(set)

    # Keep all base model columns available for base-field order_by/F refs.
    for field in query.model._meta.concrete_fields:
        alias_columns[base_alias].add(field.column)

    for alias in used_aliases:
        clause = query.alias_map[alias]
        if isinstance(clause, Join):
            parent = clause.parent_alias
            for lhs, rhs in clause.join_cols:
                alias_columns[parent].add(lhs)
                alias_columns[alias].add(rhs)

    for expr, _, _alias in select:
        _collect_cols_from_expression(expr, alias_columns)
    _collect_cols_from_expression(where, alias_columns)
    _collect_cols_from_expression(having, alias_columns)
    for group_item in group_by or []:
        if not isinstance(group_item, tuple):
            _collect_cols_from_expression(group_item, alias_columns)

    alias_tables = {}
    for alias in used_aliases:
        clause = query.alias_map[alias]
        col_names = sorted(alias_columns.get(alias, set()))
        base_table = table(clause.table_name, *(column(name) for name in col_names))
        alias_tables[alias] = (
            base_table if alias == clause.table_name else base_table.alias(alias)
        )

    if base_alias not in alias_tables:
        raise _unsupported_query_shape("Base alias is missing from alias table mapping.")
    from_clause = alias_tables[base_alias]

    for alias in used_aliases:
        if alias == base_alias:
            continue
        clause = query.alias_map[alias]
        if not isinstance(clause, Join):
            raise _unsupported_query_shape(
                f"Alias {alias!r} uses unsupported from-clause type {type(clause).__name__!r}."
            )
        if clause.parent_alias not in alias_tables:
            raise _unsupported_query_shape(
                f"Join parent alias {clause.parent_alias!r} was not resolved."
            )
        if clause.filtered_relation is not None:
            raise _unsupported_query_shape("Filtered relation joins are not supported.")
        extra_cond = clause.join_field.get_extra_restriction(
            clause.table_alias, clause.parent_alias
        )
        if extra_cond is not None:
            raise _unsupported_query_shape("Join extra restrictions are not supported.")

        on_conditions = [
            alias_tables[clause.parent_alias].c[lhs] == alias_tables[alias].c[rhs]
            for lhs, rhs in clause.join_cols
        ]
        if not on_conditions:
            raise _unsupported_query_shape("Join has no ON conditions.")
        on_expr = and_(*on_conditions)

        if clause.join_type == INNER:
            from_clause = from_clause.join(alias_tables[alias], on_expr)
        elif clause.join_type == LOUTER:
            from_clause = from_clause.outerjoin(alias_tables[alias], on_expr)
        else:
            raise _unsupported_query_shape(
                f"Unsupported join type {clause.join_type!r} on alias {alias!r}."
            )

    sad_subjoins = getattr(query, "_sad_subjoins", ())
    for spec in sad_subjoins:
        alias = spec["alias"]
        if alias in alias_tables:
            raise _unsupported_query_shape(
                f"Subjoin alias {alias!r} conflicts with an existing alias."
            )
        selectable = spec["selectable"]
        left_alias = spec.get("left_alias") or base_alias
        how = spec.get("how", "inner")
        on_map = spec["on"]
        if left_alias not in alias_tables:
            raise _unsupported_query_shape(
                f"Subjoin left alias {left_alias!r} was not resolved."
            )

        if isinstance(selectable, SelectBase):
            joined = selectable.subquery(alias)
        elif (
            hasattr(selectable, "c")
            and getattr(selectable, "name", None) == alias
        ):
            joined = selectable
        elif hasattr(selectable, "alias"):
            joined = selectable.alias(alias)
        else:
            raise _unsupported_query_shape(
                f"Subjoin selectable for alias {alias!r} is not a SQLAlchemy selectable."
            )

        required_cols = set(on_map.values())
        required_cols.update(alias_columns.get(alias, set()))
        for col_name in required_cols:
            if col_name not in joined.c:
                raise _unsupported_query_shape(
                    f"Subjoin alias {alias!r} has no column {col_name!r}."
                )

        on_conditions = []
        for left_col, right_col in on_map.items():
            left_table = alias_tables[left_alias]
            if left_col not in left_table.c:
                raise _unsupported_query_shape(
                    f"Subjoin left alias {left_alias!r} has no column {left_col!r}."
                )
            on_conditions.append(left_table.c[left_col] == joined.c[right_col])
        on_expr = and_(*on_conditions)
        if how == "inner":
            from_clause = from_clause.join(joined, on_expr)
        elif how == "left":
            from_clause = from_clause.outerjoin(joined, on_expr)
        else:
            raise _unsupported_query_shape(
                f"Subjoin alias {alias!r} uses unsupported join mode {how!r}."
            )
        alias_tables[alias] = joined

    return from_clause, alias_tables, base_alias


def _column_for_lookup(lhs, alias_tables, base_alias, outer_alias_tables=None):
    if not isinstance(lhs, Col):
        raise _unsupported_expression("Lookup lhs is not a concrete column.")
    alias = lhs.alias or base_alias
    if alias in alias_tables:
        table_expr = alias_tables[alias]
    elif outer_alias_tables and alias in outer_alias_tables:
        table_expr = outer_alias_tables[alias]
    else:
        raise _unsupported_query_shape(f"Unknown table alias {alias!r}.")
    column_name = lhs.target.column
    if column_name not in table_expr.c:
        raise _unsupported_query_shape(
            f"Unknown column {column_name!r} on alias {alias!r}."
        )
    return table_expr.c[column_name]


def _lookup_lhs_expression(
    lhs, alias_tables, base_alias, query, connection, outer_alias_tables=None
):
    if isinstance(lhs, Query):
        return _translate_subquery_expression(
            lhs,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
            scalar=True,
        )
    if isinstance(lhs, Col):
        return _column_for_lookup(
            lhs, alias_tables, base_alias, outer_alias_tables=outer_alias_tables
        )
    if hasattr(lhs, "resolve_expression"):
        return _translate_expression(
            lhs,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
    raise _unsupported_expression(
        f"Lookup lhs type {lhs.__class__.__name__!r} is not supported."
    )


def _is_sa_clause_element(value) -> bool:
    return hasattr(value, "_compiler_dispatch")


def _is_json_field(output_field) -> bool:
    if output_field is None:
        return False
    get_internal_type = getattr(output_field, "get_internal_type", None)
    if get_internal_type is None:
        return False
    return get_internal_type() == "JSONField"


def _is_json_lookup_lhs(lookup) -> bool:
    lhs_field = getattr(getattr(lookup, "lhs", None), "output_field", None)
    return _is_json_field(lhs_field)


def _json_path_from_key_transform(expr):
    if not isinstance(expr, KeyTransform):
        return expr, [], False
    keys = []
    current = expr
    text_mode = isinstance(expr, KeyTextTransform)
    while isinstance(current, KeyTransform):
        keys.insert(0, current.key_name)
        current = current.lhs
    return current, keys, text_mode


def _format_sqlite_json_path(keys):
    path = "$"
    for key in keys:
        if str(key).isdigit():
            path += f"[{key}]"
        else:
            path += f".{json.dumps(str(key))}"
    return path


def _json_has_key_sqlite(lhs_expr, key):
    path = _format_sqlite_json_path([str(key)])
    return func.json_type(lhs_expr, path).is_not(None)


def _translate_xor(translated_children):
    if len(translated_children) == 1:
        return translated_children[0]
    lhs = or_(*translated_children)
    parity = None
    for child in translated_children:
        bit = sa_case((child, 1), else_=0)
        parity = bit if parity is None else parity + bit
    if len(translated_children) > 2:
        parity = parity % 2
    return and_(lhs, parity == 1)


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


def _resolve_column_for_ref(model, field_name, alias_tables, base_alias):
    if field_name == "pk":
        field_name = model._meta.pk.name
    if LOOKUP_SEP in field_name:
        raise _UnsupportedTranslation(
            "Joined/transformed field refs are not supported in this compiler stage."
        )
    field = _resolve_field(model, field_name)
    if base_alias not in alias_tables:
        raise _UnsupportedTranslation(f"Unknown base alias {base_alias!r}.")
    base_table = alias_tables[base_alias]
    if field.column not in base_table.c:
        raise _UnsupportedTranslation(
            f"Resolved SA ref column {field.column!r} not present in query table."
        )
    return base_table.c[field.column]


def _translate_count_expression(
    expr, alias_tables, base_alias, query, connection, outer_alias_tables=None
):
    if expr.default is not None or expr.order_by is not None:
        raise _UnsupportedTranslation("Count() default/order_by is not supported.")
    source_expr = expr.source_expressions[0]
    if isinstance(source_expr, Star):
        if expr.distinct:
            raise _UnsupportedTranslation("COUNT(DISTINCT *) is not supported.")
        if expr.filter is not None:
            raise _UnsupportedTranslation("COUNT(*) with filter is not supported.")
        return func.count()
    target_expr = _translate_expression(
        source_expr,
        alias_tables,
        base_alias,
        query,
        connection,
        outer_alias_tables=outer_alias_tables,
    )
    if expr.filter is not None:
        condition = _translate_when_condition(
            expr.filter.condition,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
        target_expr = sa_case((condition, target_expr), else_=None)
    if expr.distinct:
        target_expr = target_expr.distinct()
    return func.count(target_expr)


def _aggregate_function_call(name: str, arg):
    return getattr(func, name)(arg)


def _translate_aggregate_expression(
    expr, alias_tables, base_alias, query, connection, outer_alias_tables=None
):
    if isinstance(expr, Count):
        return _translate_count_expression(
            expr,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
    if expr.default is not None:
        raise _UnsupportedTranslation(
            f"{expr.__class__.__name__} default is not supported in SA compiler stage."
        )
    if expr.order_by is not None:
        raise _UnsupportedTranslation(
            f"{expr.__class__.__name__} order_by is not supported in SA compiler stage."
        )
    if len(expr.source_expressions) != 1:
        raise _UnsupportedTranslation(
            f"{expr.__class__.__name__} with multiple source expressions is unsupported."
        )

    source_expr = expr.source_expressions[0]
    target_expr = _translate_expression(
        source_expr,
        alias_tables,
        base_alias,
        query,
        connection,
        outer_alias_tables=outer_alias_tables,
    )

    if expr.filter is not None:
        condition = _translate_when_condition(
            expr.filter.condition,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
        target_expr = sa_case((condition, target_expr), else_=None)
    if expr.distinct:
        target_expr = target_expr.distinct()

    if isinstance(expr, Sum):
        return _aggregate_function_call("sum", target_expr)
    if isinstance(expr, Avg):
        return _aggregate_function_call("avg", target_expr)
    if isinstance(expr, Min):
        return _aggregate_function_call("min", target_expr)
    if isinstance(expr, Max):
        return _aggregate_function_call("max", target_expr)
    if isinstance(expr, StdDev):
        if connection.vendor == "sqlite":
            raise _UnsupportedTranslation(
                "StdDev aggregate is not supported on SQLite in SA compiler stage."
            )
        return _aggregate_function_call(expr.function.lower(), target_expr)
    if isinstance(expr, Variance):
        if connection.vendor == "sqlite":
            raise _UnsupportedTranslation(
                "Variance aggregate is not supported on SQLite in SA compiler stage."
            )
        return _aggregate_function_call(expr.function.lower(), target_expr)

    raise _UnsupportedTranslation(
        f"Aggregate {expr.__class__.__name__!r} is not supported in SA compiler stage."
    )


def _translate_combined_expression(
    expr, alias_tables, base_alias, query, connection, outer_alias_tables=None
):
    lhs = _translate_expression(
        expr.lhs,
        alias_tables,
        base_alias,
        query,
        connection,
        outer_alias_tables=outer_alias_tables,
    )
    rhs = _translate_expression(
        expr.rhs,
        alias_tables,
        base_alias,
        query,
        connection,
        outer_alias_tables=outer_alias_tables,
    )

    connector = expr.connector
    if connector == Combinable.ADD:
        return lhs + rhs
    if connector == Combinable.SUB:
        return lhs - rhs
    if connector == Combinable.MUL:
        return lhs * rhs
    if connector == Combinable.DIV:
        return lhs / rhs
    if connector == Combinable.MOD:
        return lhs % rhs
    if connector == Combinable.POW:
        return func.power(lhs, rhs)
    if connector == Combinable.BITAND:
        return lhs.op("&")(rhs)
    if connector == Combinable.BITOR:
        return lhs.op("|")(rhs)
    if connector == Combinable.BITLEFTSHIFT:
        return lhs.op("<<")(rhs)
    if connector == Combinable.BITRIGHTSHIFT:
        return lhs.op(">>")(rhs)
    if connector == Combinable.BITXOR:
        if connection.vendor == "sqlite":
            # Django SQLite backend registers BITXOR() user function.
            return func.BITXOR(lhs, rhs)
        return lhs.op("#")(rhs)
    raise _UnsupportedTranslation(
        f"CombinedExpression connector {connector!r} is not supported."
    )


def _translate_when_condition(
    condition, alias_tables, base_alias, query, connection, outer_alias_tables=None
):
    if isinstance(condition, WhereNode):
        translated = _translate_where(
            condition,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
        if translated is None:
            raise _UnsupportedTranslation("When() condition resolved to empty predicate.")
        return translated
    if isinstance(condition, Lookup):
        return _translate_lookup(
            condition,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
    if hasattr(condition, "resolve_expression"):
        return _translate_expression(
            condition,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
    raise _UnsupportedTranslation(
        f"When() condition type {condition.__class__.__name__!r} is not supported."
    )


def _translate_case_expression(
    expr, alias_tables, base_alias, query, connection, outer_alias_tables=None
):
    when_pairs = []
    for when in expr.cases:
        if not isinstance(when, When):
            raise _UnsupportedTranslation("Case() contains a non-When case entry.")
        cond_expr = _translate_when_condition(
            when.condition,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
        result_expr = _translate_expression(
            when.result,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
        when_pairs.append((cond_expr, result_expr))
    default_expr = _translate_expression(
        expr.default,
        alias_tables,
        base_alias,
        query,
        connection,
        outer_alias_tables=outer_alias_tables,
    )
    if not when_pairs:
        return default_expr
    return sa_case(*when_pairs, else_=default_expr)


def _sqlalchemy_type_for_output_field(output_field):
    internal_type = output_field.get_internal_type()

    if internal_type in {
        "CharField",
        "TextField",
        "SlugField",
        "EmailField",
        "URLField",
        "FileField",
        "FilePathField",
    }:
        max_length = getattr(output_field, "max_length", None)
        return sa_types.String(length=max_length) if max_length else sa_types.String()
    if internal_type in {"IntegerField", "AutoField"}:
        return sa_types.Integer()
    if internal_type == "BigIntegerField":
        return sa_types.BigInteger()
    if internal_type == "SmallIntegerField":
        return sa_types.SmallInteger()
    if internal_type in {"FloatField"}:
        return sa_types.Float()
    if internal_type in {"DecimalField"}:
        precision = getattr(output_field, "max_digits", None)
        scale = getattr(output_field, "decimal_places", None)
        return sa_types.Numeric(precision=precision, scale=scale)
    if internal_type in {"BooleanField"}:
        return sa_types.Boolean()
    if internal_type in {"DateField"}:
        return sa_types.Date()
    if internal_type in {"DateTimeField"}:
        return sa_types.DateTime()
    if internal_type in {"TimeField"}:
        return sa_types.Time()
    if internal_type in {"JSONField"}:
        return sa_types.JSON()

    return None


def _sqlalchemy_type_for_cast(cast_expr):
    output_field = cast_expr.output_field
    sa_type = _sqlalchemy_type_for_output_field(output_field)
    if sa_type is not None:
        return sa_type
    raise _UnsupportedTranslation(
        f"Cast() to output field {output_field.get_internal_type()!r} is not supported."
    )


def _translate_extract_expression(
    expr, alias_tables, base_alias, query, connection, outer_alias_tables=None
):
    lhs = _translate_expression(
        expr.lhs,
        alias_tables,
        base_alias,
        query,
        connection,
        outer_alias_tables=outer_alias_tables,
    )
    part = expr.lookup_name
    if part in {"year", "month", "day", "week", "hour", "minute", "second"}:
        return func.extract(part, lhs)
    if part == "week_day":
        # Django week_day is Sunday=1..Saturday=7.
        return func.extract("dow", lhs) + 1
    if part == "iso_week_day":
        if connection.vendor == "postgresql":
            return func.extract("isodow", lhs)
        dow = func.extract("dow", lhs)
        return sa_case((dow == 0, 7), else_=dow)
    if part == "quarter":
        return sa_cast(((func.extract("month", lhs) - 1) / 3) + 1, sa_types.Integer())
    if part == "iso_year":
        if connection.vendor == "postgresql":
            return func.extract("isoyear", lhs)
        raise _unsupported_backend_capability(
            "iso_year extract is unsupported on SQLite in SA compiler stage."
        )
    raise _unsupported_expression(f"Extract lookup {part!r} is not supported.")


def _translate_trunc_expression(
    expr, alias_tables, base_alias, query, connection, outer_alias_tables=None
):
    lhs = _translate_expression(
        expr.lhs,
        alias_tables,
        base_alias,
        query,
        connection,
        outer_alias_tables=outer_alias_tables,
    )
    kind = expr.kind
    if kind == "date":
        return func.date(lhs)
    if kind == "time":
        return func.time(lhs)
    if kind in {"year", "quarter", "month", "week", "day", "hour", "minute", "second"}:
        if connection.vendor == "postgresql":
            return func.date_trunc(kind, lhs)
        if connection.vendor == "sqlite":
            output_field = getattr(expr, "output_field", None)
            output_type = (
                output_field.get_internal_type()
                if output_field is not None and hasattr(output_field, "get_internal_type")
                else None
            )
            pattern_by_kind = {
                "year": "%Y-01-01 00:00:00",
                "month": "%Y-%m-01 00:00:00",
                "day": "%Y-%m-%d 00:00:00",
                "hour": "%Y-%m-%d %H:00:00",
                "minute": "%Y-%m-%d %H:%M:00",
                "second": "%Y-%m-%d %H:%M:%S",
            }
            if output_type == "DateField":
                pattern_by_kind = {
                    "year": "%Y-01-01",
                    "month": "%Y-%m-01",
                    "day": "%Y-%m-%d",
                }
            if kind in pattern_by_kind:
                return func.strftime(pattern_by_kind[kind], lhs)
        raise _unsupported_backend_capability(
            f"Trunc kind {kind!r} is unsupported for backend {connection.vendor!r}."
        )
    raise _unsupported_expression(f"Trunc kind {kind!r} is not supported.")


def _translate_now_expression(connection):
    if connection.vendor == "postgresql":
        return func.statement_timestamp()
    if connection.vendor == "sqlite":
        return func.current_timestamp()
    raise _unsupported_backend_capability(
        f"Now() is unsupported for backend {connection.vendor!r}."
    )


def _translate_key_transform_expression(
    expr, alias_tables, base_alias, query, connection, outer_alias_tables=None
):
    base_expr, keys, text_mode = _json_path_from_key_transform(expr)
    lhs = _translate_expression(
        base_expr,
        alias_tables,
        base_alias,
        query,
        connection,
        outer_alias_tables=outer_alias_tables,
    )
    if connection.vendor == "postgresql":
        current = lhs
        for index, key in enumerate(keys):
            is_last = index == len(keys) - 1
            op = "->>" if is_last and text_mode else "->"
            token = int(key) if str(key).isdigit() else str(key)
            current = current.op(op)(token)
        return current
    if connection.vendor == "sqlite":
        return func.json_extract(lhs, _format_sqlite_json_path(keys))
    raise _unsupported_backend_capability(
        f"JSON key transforms are unsupported for backend {connection.vendor!r}."
    )


def _translate_allowed_func_expression(
    expr, alias_tables, base_alias, query, connection, outer_alias_tables=None
):
    if isinstance(expr, Extract):
        return _translate_extract_expression(
            expr,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
    if isinstance(expr, (TruncBase, Trunc, TruncDate, TruncTime)):
        return _translate_trunc_expression(
            expr,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
    if isinstance(expr, Now):
        return _translate_now_expression(connection)

    args = [
        _translate_expression(
            arg,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
        for arg in expr.source_expressions
    ]
    if isinstance(expr, Lower):
        if len(args) != 1:
            raise _UnsupportedTranslation("Lower() expects one argument.")
        return func.lower(args[0])
    if isinstance(expr, Upper):
        if len(args) != 1:
            raise _UnsupportedTranslation("Upper() expects one argument.")
        return func.upper(args[0])
    if isinstance(expr, Length):
        if len(args) != 1:
            raise _UnsupportedTranslation("Length() expects one argument.")
        return func.length(args[0])
    if isinstance(expr, Coalesce):
        if len(args) < 2:
            raise _UnsupportedTranslation("Coalesce() expects at least two arguments.")
        return func.coalesce(*args)
    if isinstance(expr, Cast):
        if len(args) != 1:
            raise _UnsupportedTranslation("Cast() expects one source expression.")
        return sa_cast(args[0], _sqlalchemy_type_for_cast(expr))
    if isinstance(expr, ConcatPair):
        if len(args) != 2:
            raise _UnsupportedTranslation("ConcatPair() expects two arguments.")
        lhs = sa_cast(func.coalesce(args[0], literal("")), sa_types.Text())
        rhs = sa_cast(func.coalesce(args[1], literal("")), sa_types.Text())
        return lhs.op("||")(rhs)
    if isinstance(expr, Concat):
        if len(args) != 1:
            raise _UnsupportedTranslation("Concat() expects one paired expression.")
        return args[0]
    if isinstance(expr, Substr):
        if len(args) not in {2, 3}:
            raise _UnsupportedTranslation("Substr() expects two or three arguments.")
        return func.substr(*args)
    raise _UnsupportedTranslation(
        "Unsupported Func "
        f"{expr.__class__.__name__!r}; allowed: Lower, Upper, Length, Coalesce, Cast, "
        "Concat, ConcatPair, Substr, Extract*, Trunc*, Now."
    )


def _translate_subquery_expression(
    expr,
    alias_tables,
    base_alias,
    query,
    connection,
    outer_alias_tables=None,
    *,
    scalar: bool,
):
    inner_query = expr.query if isinstance(expr, (Subquery, Exists)) else expr
    if not isinstance(inner_query, Query):
        raise _UnsupportedTranslation(
            f"Unsupported subquery expression payload {inner_query.__class__.__name__!r}."
        )
    compiler = inner_query.get_compiler(connection=connection)
    if not hasattr(compiler, "_as_sqlalchemy_statement"):
        raise _UnsupportedTranslation(
            "Subquery uses an unsupported compiler implementation."
        )

    upstream_aliases = {}
    if outer_alias_tables:
        upstream_aliases.update(outer_alias_tables)
    upstream_aliases.update(alias_tables)
    stmt = compiler._as_sqlalchemy_statement(
        outer_alias_tables=upstream_aliases,
        with_limits=True,
        with_col_aliases=False,
    )
    if isinstance(expr, Exists):
        return stmt.exists()
    if scalar:
        selected = list(stmt.selected_columns)
        if len(selected) != 1:
            raise _UnsupportedTranslation(
                "Scalar subquery must select exactly one column."
            )
        return stmt.scalar_subquery()
    return stmt


def _translate_expression(
    expr, alias_tables, base_alias, query, connection, outer_alias_tables=None
):
    if isinstance(expr, Query):
        return _translate_subquery_expression(
            expr,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
            scalar=True,
        )
    if isinstance(expr, Subquery):
        return _translate_subquery_expression(
            expr,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
            scalar=True,
        )
    if isinstance(expr, Exists):
        return _translate_subquery_expression(
            expr,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
            scalar=False,
        )
    if isinstance(expr, (OuterRef, ResolvedOuterRef)):
        raise _UnsupportedTranslation(
            "Unresolved OuterRef reached SQLAlchemy translation stage."
        )
    if isinstance(expr, SAExpression):
        return _resolve_sa_expression(expr, query, alias_tables, base_alias)
    if isinstance(expr, SAJoinColumnExpression):
        alias = expr.sa_join_alias
        if alias in alias_tables:
            table_expr = alias_tables[alias]
        elif outer_alias_tables and alias in outer_alias_tables:
            table_expr = outer_alias_tables[alias]
        else:
            raise _UnsupportedTranslation(f"Unknown subjoin alias {alias!r}.")
        column_name = expr.sa_join_column
        if column_name not in table_expr.c:
            raise _UnsupportedTranslation(
                f"Unknown subjoin column {column_name!r} on alias {alias!r}."
            )
        return table_expr.c[column_name]
    if isinstance(expr, RawSQL):
        raise _UnsupportedTranslation(
            "RawSQL is forbidden in SQLAlchemy compiler; use SA(...)."
        )
    if isinstance(expr, KeyTransform):
        return _translate_key_transform_expression(
            expr,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
    if isinstance(expr, Col):
        return _column_for_lookup(
            expr, alias_tables, base_alias, outer_alias_tables=outer_alias_tables
        )
    if isinstance(expr, F):
        return _resolve_column_for_ref(query.model, expr.name, alias_tables, base_alias)
    if isinstance(expr, Value):
        value = expr.value
        output_field = getattr(expr, "_output_field_or_none", None)
        if output_field is not None and hasattr(output_field, "get_db_prep_value"):
            value = output_field.get_db_prep_value(value, connection)
        sa_type = (
            _sqlalchemy_type_for_output_field(output_field)
            if output_field is not None
            else None
        )
        if sa_type is not None:
            return literal(value, type_=sa_type)
        return literal(value)
    if isinstance(expr, NegatedExpression):
        inner_expr = _translate_expression(
            expr.expression,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
        return not_(inner_expr)
    if isinstance(expr, ExpressionWrapper):
        wrapped = _translate_expression(
            expr.expression,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
        output_field = getattr(expr, "_output_field_or_none", None)
        if output_field is not None:
            sa_type = _sqlalchemy_type_for_output_field(output_field)
            if sa_type is not None:
                return sa_cast(wrapped, sa_type)
        return wrapped
    if isinstance(expr, CombinedExpression):
        return _translate_combined_expression(
            expr,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
    if isinstance(expr, Aggregate):
        return _translate_aggregate_expression(
            expr,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
    if isinstance(expr, Case):
        return _translate_case_expression(
            expr,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
    if isinstance(expr, When):
        raise _UnsupportedTranslation("Standalone When() is not supported; use inside Case().")
    if isinstance(expr, Func):
        return _translate_allowed_func_expression(
            expr,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
    raise _UnsupportedTranslation(
        f"Unsupported expression type {expr.__class__.__name__!r}."
    )


def _translate_bound_value(
    value, alias_tables, base_alias, query, connection, outer_alias_tables=None
):
    if hasattr(value, "resolve_expression"):
        return _translate_expression(
            value,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
    if isinstance(value, Value):
        return value.value
    return value


def _translate_lookup_rhs(
    rhs, alias_tables, base_alias, query, connection, outer_alias_tables=None
):
    if isinstance(rhs, Value):
        return rhs.value
    if hasattr(rhs, "resolve_expression"):
        return _translate_expression(
            rhs,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
    return rhs


def _literal_text_rhs(rhs, lookup_name):
    if _is_sa_clause_element(rhs):
        raise _UnsupportedTranslation(
            f"{lookup_name} lookup with expression rhs is not supported."
        )
    if rhs is None:
        raise _UnsupportedTranslation(f"{lookup_name} lookup rhs cannot be None.")
    return str(rhs)


def _text_rhs(rhs, lookup_name):
    if rhs is None:
        raise _UnsupportedTranslation(f"{lookup_name} lookup rhs cannot be None.")
    if _is_sa_clause_element(rhs):
        return sa_cast(rhs, sa_types.Text())
    return str(rhs)


def _concat_text(parts):
    expr = None
    for part in parts:
        item = sa_cast(part, sa_types.Text()) if _is_sa_clause_element(part) else literal(str(part))
        expr = item if expr is None else expr.op("||")(item)
    return expr


def _translate_lookup(
    lookup, alias_tables, base_alias, query, connection, outer_alias_tables=None
):
    if not isinstance(lookup, Lookup):
        raise _UnsupportedTranslation("Where child is not a lookup.")
    lhs_expr = _lookup_lhs_expression(
        lookup.lhs,
        alias_tables,
        base_alias,
        query,
        connection,
        outer_alias_tables=outer_alias_tables,
    )
    name = lookup.lookup_name
    rhs = _translate_lookup_rhs(
        lookup.rhs,
        alias_tables,
        base_alias,
        query,
        connection,
        outer_alias_tables=outer_alias_tables,
    )
    if (
        isinstance(lookup.lhs, KeyTransform)
        and connection.vendor == "postgresql"
        and name in {"gt", "gte", "lt", "lte"}
    ):
        lhs_expr = sa_cast(lhs_expr, sa_types.Numeric())

    if name == "exact":
        if rhs is None:
            return lhs_expr.is_(None)
        if isinstance(rhs, bool):
            return lhs_expr.is_(rhs)
        return lhs_expr == rhs
    if name == "in":
        if isinstance(lookup.rhs, (Query, Subquery)):
            subquery_stmt = _translate_subquery_expression(
                lookup.rhs,
                alias_tables,
                base_alias,
                query,
                connection,
                outer_alias_tables=outer_alias_tables,
                scalar=False,
            )
            return lhs_expr.in_(subquery_stmt)
        if _is_sa_clause_element(rhs):
            return lhs_expr.in_(rhs)
        if not isinstance(rhs, (list, tuple, set)):
            raise _UnsupportedTranslation("IN lookup rhs must be a sequence.")
        values = [
            _translate_bound_value(
                value,
                alias_tables,
                base_alias,
                query,
                connection,
                outer_alias_tables=outer_alias_tables,
            )
            for value in rhs
        ]
        return lhs_expr.in_(list(values))
    if name == "gt":
        return lhs_expr > rhs
    if name == "gte":
        return lhs_expr >= rhs
    if name == "lt":
        return lhs_expr < rhs
    if name == "lte":
        return lhs_expr <= rhs
    if name == "isnull":
        return lhs_expr.is_(None) if rhs else lhs_expr.is_not(None)
    if name == "contains":
        if _is_json_lookup_lhs(lookup):
            if connection.vendor == "postgresql":
                return lhs_expr.op("@>")(
                    sa_cast(literal(json.dumps(rhs)), sa_postgresql.JSONB())
                )
            raise _unsupported_backend_capability(
                "JSON contains lookup is not supported on this backend."
            )
        rhs = _text_rhs(rhs, name)
        if _is_sa_clause_element(rhs):
            return lhs_expr.like(_concat_text(["%", rhs, "%"]))
        return lhs_expr.like(f"%{rhs}%")
    if name == "icontains":
        rhs = _text_rhs(rhs, name)
        if _is_sa_clause_element(rhs):
            return func.lower(lhs_expr).like(func.lower(_concat_text(["%", rhs, "%"])))
        return func.lower(lhs_expr).like(f"%{rhs.lower()}%")
    if name == "startswith":
        rhs = _text_rhs(rhs, name)
        if _is_sa_clause_element(rhs):
            return lhs_expr.like(_concat_text([rhs, "%"]))
        return lhs_expr.like(f"{rhs}%")
    if name == "istartswith":
        rhs = _text_rhs(rhs, name)
        if _is_sa_clause_element(rhs):
            return func.lower(lhs_expr).like(func.lower(_concat_text([rhs, "%"])))
        return func.lower(lhs_expr).like(f"{rhs.lower()}%")
    if name == "endswith":
        rhs = _text_rhs(rhs, name)
        if _is_sa_clause_element(rhs):
            return lhs_expr.like(_concat_text(["%", rhs]))
        return lhs_expr.like(f"%{rhs}")
    if name == "iendswith":
        rhs = _text_rhs(rhs, name)
        if _is_sa_clause_element(rhs):
            return func.lower(lhs_expr).like(func.lower(_concat_text(["%", rhs])))
        return func.lower(lhs_expr).like(f"%{rhs.lower()}")
    if name == "iexact":
        rhs = _text_rhs(rhs, name)
        if _is_sa_clause_element(rhs):
            return func.lower(lhs_expr) == func.lower(rhs)
        return func.lower(lhs_expr) == rhs.lower()
    if name == "range":
        if not isinstance(rhs, (list, tuple)) or len(rhs) != 2:
            raise _UnsupportedTranslation("Range lookup rhs must be a 2-item sequence.")
        start = _translate_bound_value(
            rhs[0],
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
        end = _translate_bound_value(
            rhs[1],
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
        return lhs_expr.between(start, end)
    if name == "contained_by":
        if _is_json_lookup_lhs(lookup):
            if connection.vendor == "postgresql":
                return lhs_expr.op("<@")(
                    sa_cast(literal(json.dumps(rhs)), sa_postgresql.JSONB())
                )
            raise _unsupported_backend_capability(
                "JSON contained_by lookup is not supported on this backend."
            )
        raise _unsupported_expression("contained_by lookup is only supported for JSONField.")
    if name == "has_key":
        key = str(rhs)
        if connection.vendor == "postgresql":
            return lhs_expr.op("?")(key)
        if connection.vendor == "sqlite":
            return _json_has_key_sqlite(lhs_expr, key)
        raise _unsupported_backend_capability(
            "JSON has_key lookup is not supported on this backend."
        )
    if name == "has_keys":
        if not isinstance(rhs, (list, tuple, set)):
            raise _UnsupportedTranslation("has_keys lookup rhs must be a sequence.")
        keys = [str(item) for item in rhs]
        if connection.vendor == "postgresql":
            rhs_expr = sa_cast(literal(keys), sa_postgresql.ARRAY(sa_types.Text()))
            return lhs_expr.op("?&")(rhs_expr)
        if connection.vendor == "sqlite":
            if not keys:
                return literal(True)
            return and_(*(_json_has_key_sqlite(lhs_expr, key) for key in keys))
        raise _unsupported_backend_capability(
            "JSON has_keys lookup is not supported on this backend."
        )
    if name == "has_any_keys":
        if not isinstance(rhs, (list, tuple, set)):
            raise _UnsupportedTranslation("has_any_keys lookup rhs must be a sequence.")
        keys = [str(item) for item in rhs]
        if connection.vendor == "postgresql":
            rhs_expr = sa_cast(literal(keys), sa_postgresql.ARRAY(sa_types.Text()))
            return lhs_expr.op("?|")(rhs_expr)
        if connection.vendor == "sqlite":
            if not keys:
                return literal(False)
            return or_(*(_json_has_key_sqlite(lhs_expr, key) for key in keys))
        raise _unsupported_backend_capability(
            "JSON has_any_keys lookup is not supported on this backend."
        )
    if name == "regex":
        if connection.vendor == "postgresql":
            return lhs_expr.op("~")(rhs)
        if connection.vendor == "sqlite":
            return lhs_expr.op("REGEXP")(rhs)
        raise _UnsupportedTranslation("Regex lookup is unsupported for this backend.")
    if name == "iregex":
        if connection.vendor == "postgresql":
            return lhs_expr.op("~*")(rhs)
        if connection.vendor == "sqlite":
            rhs = _literal_text_rhs(rhs, name)
            return lhs_expr.op("REGEXP")(f"(?i){rhs}")
        raise _UnsupportedTranslation("IRegex lookup is unsupported for this backend.")
    raise _UnsupportedTranslation(f"Lookup {name!r} is not supported.")


def _translate_where(
    node, alias_tables, base_alias, query, connection, outer_alias_tables=None
):
    if node is None:
        return None
    if isinstance(node, WhereNode):
        if node.connector not in {AND, OR, XOR}:
            raise _UnsupportedTranslation(
                f"Connector {node.connector!r} is not supported."
            )
        translated_children = [
            _translate_where(
                child,
                alias_tables,
                base_alias,
                query,
                connection,
                outer_alias_tables=outer_alias_tables,
            )
            for child in node.children
        ]
        translated_children = [child for child in translated_children if child is not None]
        if not translated_children:
            return None
        if node.connector == AND:
            expr = and_(*translated_children)
        elif node.connector == OR:
            expr = or_(*translated_children)
        else:
            expr = _translate_xor(translated_children)
        return not_(expr) if node.negated else expr
    return _translate_lookup(
        node,
        alias_tables,
        base_alias,
        query,
        connection,
        outer_alias_tables=outer_alias_tables,
    )


def _translate_order_by(
    query,
    alias_tables,
    base_alias,
    select_aliases,
    connection,
    outer_alias_tables=None,
):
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
        base_table = alias_tables.get(base_alias)
        if base_table is not None and field_name in base_table.c:
            base_expr = base_table.c[field_name]
        elif field_name in select_aliases:
            base_expr = select_aliases[field_name]
        elif field_name in query.annotations:
            base_expr = _translate_expression(
                query.annotations[field_name],
                alias_tables,
                base_alias,
                query,
                connection,
                outer_alias_tables=outer_alias_tables,
            )
        else:
            raise _UnsupportedTranslation(f"Unknown order_by column {field_name!r}.")
        expr = base_expr.desc() if descending else base_expr.asc()
        order_by.append(expr)
    return order_by


def _translate_compound_order_by(query, selected_columns):
    order_by = []
    if not query.order_by:
        return order_by
    for token in query.order_by:
        if not isinstance(token, str):
            raise _UnsupportedTranslation(
                "Non-string order_by entries are not supported in compound queries."
            )
        if token == "?":
            raise _UnsupportedTranslation(
                "Random ordering is not supported in compound queries."
            )
        descending = token.startswith("-")
        field_name = token[1:] if descending else token
        if not query.standard_ordering:
            descending = not descending
        if field_name == "pk" and query.model is not None:
            field_name = query.model._meta.pk.column
        if LOOKUP_SEP in field_name:
            raise _UnsupportedTranslation(
                "Joined/transformed order_by is not supported in compound queries."
            )
        if field_name not in selected_columns:
            raise _UnsupportedTranslation(
                f"Unknown compound order_by column {field_name!r}."
            )
        expr = selected_columns[field_name]
        order_by.append(expr.desc() if descending else expr.asc())
    return order_by


def _translate_select_expression(
    expr, alias_tables, base_alias, query, connection, outer_alias_tables=None
):
    return _translate_expression(
        expr,
        alias_tables,
        base_alias,
        query,
        connection,
        outer_alias_tables=outer_alias_tables,
    )


def _translate_group_by_entry(
    entry, alias_tables, base_alias, query, connection, outer_alias_tables=None
):
    if isinstance(entry, tuple):
        sql, params = entry
        if params:
            raise _UnsupportedTranslation(
                "GROUP BY entries with parameters are not supported."
            )
        return literal_column(sql)
    if hasattr(entry, "resolve_expression"):
        return _translate_expression(
            entry,
            alias_tables,
            base_alias,
            query,
            connection,
            outer_alias_tables=outer_alias_tables,
        )
    if isinstance(entry, str):
        return literal_column(entry)
    raise _UnsupportedTranslation(
        f"Unsupported GROUP BY entry type {entry.__class__.__name__!r}."
    )


def _replace_sa_field_refs(sa_expr, query, alias_tables, base_alias):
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
        return _resolve_column_for_ref(model, field_name, alias_tables, base_alias)

    return visitors.replacement_traverse(sa_expr, {}, replacer)


def _resolve_sa_expression(expr, query, alias_tables, base_alias):
    if not isinstance(expr, SAExpression):
        raise _UnsupportedTranslation("Expected SAExpression payload.")
    payload = expr.sa_expression
    if not hasattr(payload, "_compiler_dispatch"):
        raise _UnsupportedTranslation(
            "SA(...) must wrap a SQLAlchemy Core clause/expression object."
        )
    return _replace_sa_field_refs(payload, query, alias_tables, base_alias)


def _sa_insert_for_vendor(connection, sa_table):
    if connection.vendor == "sqlite":
        return sa_sqlite_insert(sa_table)
    if connection.vendor == "postgresql":
        return sa_postgresql_insert(sa_table)
    return insert(sa_table)


def _translate_insert_value(
    value, alias_tables, base_alias, query, connection
):
    if isinstance(value, DatabaseDefault):
        if connection.features.supports_default_keyword_in_insert:
            return literal_column("DEFAULT")
        return _translate_expression(
            value.expression,
            alias_tables,
            base_alias,
            query,
            connection,
        )
    if hasattr(value, "resolve_expression"):
        return _translate_expression(value, alias_tables, base_alias, query, connection)
    return value


class SQLCompiler(ExtractedSQLCompiler):
    """
    SQLAlchemy-Core compilation path for joined/non-joined SELECT queries.
    Hard-fails for unsupported shapes.
    """

    def _is_translatable(self):
        if self.query.extra_select or self.query.extra:
            return False
        if self.query.select_related:
            return False
        if self.query.select_for_update:
            return False
        if self.query.distinct_fields:
            return False
        return True

    def compile(self, node):
        if isinstance(node, (Query, Subquery, Exists, SAJoinColumnExpression)):
            # pre_sql_setup() compiles select entries for bookkeeping. For
            # query expressions we compile them later through SQLAlchemy AST.
            return "NULL", []
        if isinstance(node, SAExpression):
            if self.query.model is None:
                raise _UnsupportedTranslation(
                    "SA(...) is not supported for model-less queries."
                )
            alias_tables, base_alias = _single_alias_tables(self.query)
            sa_expr = _resolve_sa_expression(
                node, self.query, alias_tables, base_alias
            )
            return _compiled_sql_and_params(sa_expr, self.connection)
        return super().compile(node)

    def _build_combinator_statement(self, with_limits, outer_alias_tables):
        parts = []
        for combined_query in self.query.combined_queries:
            compiler = combined_query.get_compiler(
                self.using,
                self.connection,
                self.elide_empty,
            )
            if not hasattr(compiler, "_as_sqlalchemy_statement"):
                raise _UnsupportedTranslation(
                    "Compound query part uses unsupported compiler implementation."
                )
            parts.append(
                compiler._as_sqlalchemy_statement(
                    with_limits=True,
                    with_col_aliases=True,
                    outer_alias_tables=outer_alias_tables,
                )
            )
        if not parts:
            raise _UnsupportedTranslation("Compound query has no parts.")

        if self.query.combinator == "union":
            stmt = (
                sa_union_all(*parts)
                if self.query.combinator_all
                else sa_union(*parts)
            )
        elif self.query.combinator == "intersection":
            stmt = sa_intersect(*parts)
        elif self.query.combinator == "difference":
            stmt = sa_except(*parts)
        else:
            raise _UnsupportedTranslation(
                f"Unsupported compound combinator {self.query.combinator!r}."
            )

        selected_columns = {
            col.key: col for col in stmt.selected_columns if getattr(col, "key", None)
        }
        for order_expr in _translate_compound_order_by(self.query, selected_columns):
            stmt = stmt.order_by(order_expr)
        if with_limits and self.query.is_sliced:
            if self.query.high_mark is not None:
                stmt = stmt.limit(self.query.high_mark - self.query.low_mark)
            if self.query.low_mark:
                stmt = stmt.offset(self.query.low_mark)
        return stmt

    def _build_select_statement(
        self, with_limits, with_col_aliases, outer_alias_tables
    ):
        extra_select, _order_by, group_by = self.pre_sql_setup(
            with_col_aliases=with_col_aliases or bool(self.query.combinator)
        )
        if extra_select or self.qualify:
            raise _UnsupportedTranslation(
                "Select has extra/qualify not supported by SA compiler."
            )

        if self.query.combinator:
            return self._build_combinator_statement(
                with_limits=with_limits,
                outer_alias_tables=outer_alias_tables,
            )

        if not self._is_translatable():
            raise _UnsupportedTranslation(
                "Only non-select_related selects are supported."
            )

        from_clause, alias_tables, base_alias = _build_from_clause(
            self.query, self.select, self.where, self.having, group_by
        )
        select_cols = []
        select_aliases = {}
        for expr, _, alias in self.select:
            col_expr = _translate_select_expression(
                expr,
                alias_tables,
                base_alias,
                self.query,
                self.connection,
                outer_alias_tables=outer_alias_tables,
            )
            if alias:
                col_expr = col_expr.label(alias)
                select_aliases[alias] = col_expr
            select_cols.append(col_expr)

        stmt = select(*select_cols).select_from(from_clause)

        where_expr = _translate_where(
            self.where,
            alias_tables,
            base_alias,
            self.query,
            self.connection,
            outer_alias_tables=outer_alias_tables,
        )
        if where_expr is not None:
            stmt = stmt.where(where_expr)
        having_expr = _translate_where(
            self.having,
            alias_tables,
            base_alias,
            self.query,
            self.connection,
            outer_alias_tables=outer_alias_tables,
        )
        if having_expr is not None:
            stmt = stmt.having(having_expr)

        if group_by:
            group_exprs = [
                _translate_group_by_entry(
                    group_item,
                    alias_tables,
                    base_alias,
                    self.query,
                    self.connection,
                    outer_alias_tables=outer_alias_tables,
                )
                for group_item in group_by
            ]
            stmt = stmt.group_by(*group_exprs)

        if self.query.distinct:
            stmt = stmt.distinct()

        for order_expr in _translate_order_by(
            self.query,
            alias_tables,
            base_alias,
            select_aliases,
            self.connection,
            outer_alias_tables=outer_alias_tables,
        ):
            stmt = stmt.order_by(order_expr)

        if with_limits and self.query.is_sliced:
            if self.query.high_mark is not None:
                stmt = stmt.limit(self.query.high_mark - self.query.low_mark)
            if self.query.low_mark:
                stmt = stmt.offset(self.query.low_mark)

        return stmt

    def _as_sqlalchemy_statement(
        self, with_limits=True, with_col_aliases=False, outer_alias_tables=None
    ):
        return self._build_select_statement(
            with_limits=with_limits,
            with_col_aliases=with_col_aliases,
            outer_alias_tables=outer_alias_tables,
        )

    def as_sql(self, with_limits=True, with_col_aliases=False):
        stmt = self._as_sqlalchemy_statement(
            with_limits=with_limits,
            with_col_aliases=with_col_aliases,
            outer_alias_tables=None,
        )
        return _compiled_sql_and_params(stmt, self.connection)


class SQLInsertCompiler(ExtractedSQLInsertCompiler):
    def _prepare_insert_values(self):
        fields = list(self.query.fields)
        if fields:
            value_cols = []
            supports_default_keyword_in_bulk_insert = (
                self.connection.features.supports_default_keyword_in_bulk_insert
            )
            for field in list(fields):
                field_values = []
                for obj in self.query.objs:
                    value = self.pre_save_val(field, obj)
                    if not isinstance(value, DatabaseDefault):
                        value = self.prepare_value(field, value)
                    field_values.append(value)

                if not field.has_db_default():
                    value_cols.append(field_values)
                    continue

                if len(fields) > 1 and all(
                    isinstance(value, DatabaseDefault) for value in field_values
                ):
                    fields.remove(field)
                    continue

                if supports_default_keyword_in_bulk_insert:
                    value_cols.append(field_values)
                    continue

                prepared_db_default = self.prepare_value(field, field.db_default)
                value_cols.append(
                    [
                        prepared_db_default
                        if isinstance(value, DatabaseDefault)
                        else value
                        for value in field_values
                    ]
                )

            value_rows = list(zip(*value_cols))
            return fields, value_rows

        # Model only has generated/default columns; emit default-value inserts.
        return [], [tuple() for _ in self.query.objs]

    def _apply_on_conflict(self, stmt):
        on_conflict = self.query.on_conflict
        if on_conflict is None:
            return stmt
        if on_conflict == OnConflict.IGNORE:
            if not hasattr(stmt, "on_conflict_do_nothing"):
                raise _UnsupportedTranslation(
                    "Conflict ignore is unsupported for this SQLAlchemy backend."
                )
            return stmt.on_conflict_do_nothing()
        if on_conflict == OnConflict.UPDATE:
            if not hasattr(stmt, "on_conflict_do_update"):
                raise _UnsupportedTranslation(
                    "Conflict update is unsupported for this SQLAlchemy backend."
                )
            if not self.query.unique_fields:
                raise _UnsupportedTranslation(
                    "Conflict update requires unique_fields."
                )
            if not self.query.update_fields:
                raise _UnsupportedTranslation(
                    "Conflict update requires update_fields."
                )
            unique_cols = [field.column for field in self.query.unique_fields]
            update_cols = [field.column for field in self.query.update_fields]
            return stmt.on_conflict_do_update(
                index_elements=unique_cols,
                set_={col: stmt.excluded[col] for col in update_cols},
            )
        raise _UnsupportedTranslation(
            f"Unsupported on_conflict mode {on_conflict!r}."
        )

    def _compile_insert_statement(self, stmt):
        if self.returning_fields:
            returning_cols = [stmt.table.c[f.column] for f in self.returning_fields]
            stmt = stmt.returning(*returning_cols)
            self.returning_params = ()
        return _compiled_sql_and_params(stmt, self.connection)

    def as_sql(self):
        sa_table = _model_table(self.query.model)
        alias_tables, base_alias = _single_alias_tables(self.query)
        fields, value_rows = self._prepare_insert_values()
        base_stmt = self._apply_on_conflict(_sa_insert_for_vendor(self.connection, sa_table))

        row_dicts = []
        for row in value_rows:
            if not fields:
                row_dicts.append({})
                continue
            row_dict = {}
            for field, value in zip(fields, row):
                row_dict[field.column] = _translate_insert_value(
                    value,
                    alias_tables,
                    base_alias,
                    self.query,
                    self.connection,
                )
            row_dicts.append(row_dict)

        if not row_dicts:
            return []
        if len(row_dicts) == 1:
            stmt = base_stmt.values(row_dicts[0])
            sql, params = self._compile_insert_statement(stmt)
            return [(sql, params)]
        if row_dicts and all(row_dicts):
            stmt = base_stmt.values(row_dicts)
            sql, params = self._compile_insert_statement(stmt)
            return [(sql, params)]

        if self.returning_fields:
            raise _UnsupportedTranslation(
                "Returning with per-row default-only inserts is not supported."
            )
        compiled = []
        for row_dict in row_dicts:
            stmt = base_stmt.values(row_dict)
            compiled.append(_compiled_sql_and_params(stmt, self.connection))
        return compiled


class SQLDeleteCompiler(ExtractedSQLDeleteCompiler):
    def as_sql(self):
        if _count_active_tables(self.query) != 1:
            raise _UnsupportedTranslation("Delete supports only single-table queries.")
        sa_table = _model_table(self.query.model)
        base_alias = _base_alias(self.query)
        alias_tables = {base_alias: sa_table}
        stmt = delete(sa_table)
        where_expr = _translate_where(
            self.query.where,
            alias_tables,
            base_alias,
            self.query,
            self.connection,
        )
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
        base_alias = _base_alias(self.query)
        alias_tables = {base_alias: sa_table}
        assignments = {}
        integer_field_types = {
            "AutoField",
            "BigAutoField",
            "SmallAutoField",
            "IntegerField",
            "BigIntegerField",
            "SmallIntegerField",
            "PositiveIntegerField",
            "PositiveBigIntegerField",
            "PositiveSmallIntegerField",
        }
        for field, model, val in self.query.values:
            if model not in (None, self.query.model._meta.concrete_model):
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
            if hasattr(val, "resolve_expression"):
                translated = _translate_expression(
                    val,
                    alias_tables,
                    base_alias,
                    self.query,
                    self.connection,
                )
                if field.get_internal_type() in integer_field_types:
                    translated = sa_cast(translated, sa_types.BigInteger())
                assignments[field.column] = translated
            else:
                assignments[field.column] = val

        stmt = update(sa_table).values(**assignments)
        where_expr = _translate_where(
            self.query.where,
            alias_tables,
            base_alias,
            self.query,
            self.connection,
        )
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
