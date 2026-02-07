from __future__ import annotations

from datetime import datetime

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.core.exceptions import FieldError
from sadmodels.extracted.django.db import DEFAULT_DB_ALIAS, connection, models
from sadmodels.extracted.django.db.models import BooleanField, CharField, F, Q
from sadmodels.extracted.django.db.models.expressions import (
    Col,
    Exists,
    ExpressionWrapper,
    Func,
    RawSQL,
    Value,
)
from sadmodels.extracted.django.db.models.fields.related_lookups import RelatedIsNull
from sadmodels.extracted.django.db.models.functions import Lower
from sadmodels.extracted.django.db.models.lookups import Exact, GreaterThan, IsNull, LessThan
from sadmodels.extracted.django.db.models.sql.constants import SINGLE
from sadmodels.extracted.django.db.models.sql.query import (
    AND,
    OR,
    JoinPromoter,
    Query,
    get_field_names_from_opts,
)


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_queries_ported": NamespaceConfig()},
    )


_configure_runtime()


class Note(models.Model):
    note = models.CharField(max_length=100)

    class Meta:
        namespace = "sadmodels_queries_ported"


class ExtraInfo(models.Model):
    info = models.CharField(max_length=100)
    note = models.ForeignKey(Note, models.CASCADE, null=True)

    class Meta:
        namespace = "sadmodels_queries_ported"


class Author(models.Model):
    name = models.CharField(max_length=10)
    num = models.IntegerField(unique=True)
    extra = models.ForeignKey(ExtraInfo, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_ported"


class Item(models.Model):
    name = models.CharField(max_length=10)
    created = models.DateField()
    modified = models.DateField(blank=True, null=True)
    creator = models.ForeignKey(Author, models.CASCADE)
    note = models.ForeignKey(Note, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_ported"


class Ranking(models.Model):
    rank = models.IntegerField()
    author = models.ForeignKey(Author, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_ported"
        ordering = ("author__extra__note", "author__name", "rank")


class ObjectA(models.Model):
    name = models.CharField(max_length=50)

    class Meta:
        namespace = "sadmodels_queries_ported"


class ObjectB(models.Model):
    name = models.CharField(max_length=50)
    objecta = models.ForeignKey(ObjectA, models.CASCADE)
    num = models.PositiveIntegerField()

    class Meta:
        namespace = "sadmodels_queries_ported"


class ObjectC(models.Model):
    name = models.CharField(max_length=50)
    objecta = models.ForeignKey(ObjectA, models.SET_NULL, null=True)
    objectb = models.ForeignKey(ObjectB, models.SET_NULL, null=True)

    class Meta:
        namespace = "sadmodels_queries_ported"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Note)
        schema_editor.create_model(ExtraInfo)
        schema_editor.create_model(Author)
        schema_editor.create_model(ObjectA)
        schema_editor.create_model(ObjectB)
        schema_editor.create_model(ObjectC)
        schema_editor.create_model(Ranking)
        schema_editor.create_model(Item)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(Item)
        schema_editor.delete_model(Ranking)
        schema_editor.delete_model(ObjectC)
        schema_editor.delete_model(ObjectB)
        schema_editor.delete_model(ObjectA)
        schema_editor.delete_model(Author)
        schema_editor.delete_model(ExtraInfo)
        schema_editor.delete_model(Note)


@pytest.fixture(autouse=True)
def clean_table():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(Item._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Ranking._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(ObjectC._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(ObjectB._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(ObjectA._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Author._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(ExtraInfo._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Note._meta.db_table)}")


def test_simple_query():
    query = Query(Author)
    where = query.build_where(Q(num__gt=2))
    lookup = where.children[0]
    assert isinstance(lookup, GreaterThan)
    assert lookup.rhs == 2
    assert lookup.lhs.target == Author._meta.get_field("num")


def test_non_alias_cols_query():
    query = Query(Author, alias_cols=False)
    where = query.build_where(Q(num__gt=2, name__isnull=False) | Q(num__lt=F("id")))

    name_isnull_lookup, num_gt_lookup = where.children[0].children
    assert isinstance(num_gt_lookup, GreaterThan)
    assert isinstance(num_gt_lookup.lhs, Col)
    assert num_gt_lookup.lhs.alias is None
    assert isinstance(name_isnull_lookup, IsNull)
    assert isinstance(name_isnull_lookup.lhs, Col)
    assert name_isnull_lookup.lhs.alias is None

    num_lt_lookup = where.children[1]
    assert isinstance(num_lt_lookup, LessThan)
    assert isinstance(num_lt_lookup.rhs, Col)
    assert num_lt_lookup.rhs.alias is None
    assert isinstance(num_lt_lookup.lhs, Col)
    assert num_lt_lookup.lhs.alias is None


def test_complex_query():
    query = Query(Author)
    where = query.build_where(Q(num__gt=2) | Q(num__lt=0))
    assert where.connector == OR

    lookup = where.children[0]
    assert isinstance(lookup, GreaterThan)
    assert lookup.rhs == 2
    assert lookup.lhs.target == Author._meta.get_field("num")

    lookup = where.children[1]
    assert isinstance(lookup, LessThan)
    assert lookup.rhs == 0
    assert lookup.lhs.target == Author._meta.get_field("num")


def test_multiple_fields():
    query = Query(Item, alias_cols=False)
    where = query.build_where(Q(modified__gt=F("created")))
    lookup = where.children[0]
    assert isinstance(lookup, GreaterThan)
    assert isinstance(lookup.rhs, Col)
    assert lookup.rhs.alias is None
    assert isinstance(lookup.lhs, Col)
    assert lookup.lhs.alias is None
    assert lookup.rhs.target == Item._meta.get_field("created")
    assert lookup.lhs.target == Item._meta.get_field("modified")


def test_transform():
    query = Query(Author, alias_cols=False)
    CharField.register_lookup(Lower)
    try:
        where = query.build_where(~Q(name__lower="foo"))
    finally:
        CharField._unregister_lookup(Lower)
    lookup = where.children[0]
    assert isinstance(lookup, Exact)
    assert isinstance(lookup.lhs, Lower)
    assert isinstance(lookup.lhs.lhs, Col)
    assert lookup.lhs.lhs.alias is None
    assert lookup.lhs.lhs.target == Author._meta.get_field("name")


def test_negated_nullable():
    query = Query(Item)
    where = query.build_where(~Q(modified__lt=datetime(2017, 1, 1)))
    assert where.negated
    lookup = where.children[0]
    assert isinstance(lookup, LessThan)
    assert lookup.lhs.target == Item._meta.get_field("modified")
    lookup = where.children[1]
    assert isinstance(lookup, IsNull)
    assert lookup.lhs.target == Item._meta.get_field("modified")


def test_foreign_key():
    query = Query(Item)
    with pytest.raises(
        FieldError, match="Joined field references are not permitted in this query"
    ):
        query.build_where(Q(creator__num__gt=2))


def test_foreign_key_f():
    query = Query(Ranking)
    with pytest.raises(FieldError):
        query.build_where(Q(rank__gt=F("author__num")))


def test_foreign_key_exclusive():
    query = Query(ObjectC, alias_cols=False)
    where = query.build_where(Q(objecta=None) | Q(objectb=None))
    a_isnull = where.children[0]
    assert isinstance(a_isnull, RelatedIsNull)
    assert isinstance(a_isnull.lhs, Col)
    assert a_isnull.lhs.alias is None
    assert a_isnull.lhs.target == ObjectC._meta.get_field("objecta")
    b_isnull = where.children[1]
    assert isinstance(b_isnull, RelatedIsNull)
    assert isinstance(b_isnull.lhs, Col)
    assert b_isnull.lhs.alias is None
    assert b_isnull.lhs.target == ObjectC._meta.get_field("objectb")


def test_clone_select_related():
    query = Query(Item)
    query.add_select_related(["creator"])
    clone = query.clone()
    clone.add_select_related(["note", "creator__extra"])
    assert query.select_related == {"creator": {}}


def test_iterable_lookup_value():
    query = Query(Item)
    where = query.build_where(Q(name=["a", "b"]))
    name_exact = where.children[0]
    assert isinstance(name_exact, Exact)
    assert name_exact.rhs == "['a', 'b']"


def test_filter_conditional():
    query = Query(Item)
    where = query.build_where(Func(output_field=BooleanField()))
    exact = where.children[0]
    assert isinstance(exact, Exact)
    assert isinstance(exact.lhs, Func)
    assert exact.rhs is True


def test_filter_conditional_join():
    query = Query(Item)
    filter_expr = Func("note__note", output_field=BooleanField())
    with pytest.raises(
        FieldError, match="Joined field references are not permitted in this query"
    ):
        query.build_where(filter_expr)


def test_filter_non_conditional():
    query = Query(Item)
    with pytest.raises(TypeError, match="Cannot filter against a non-conditional expression."):
        query.build_where(Func(output_field=CharField()))


def test_rawsql_annotation_hard_cut():
    query = Query(None)
    sql = "%s = 1"
    if not connection.features.supports_boolean_expr_in_select_clause:
        sql = f"CASE WHEN {sql} THEN 1 ELSE 0 END"
    query.add_annotation(RawSQL(sql, (1,), BooleanField()), "_check")
    with pytest.raises(
        UnsupportedTranslation,
        match="Query has no active table aliases",
    ):
        query.get_compiler(using=DEFAULT_DB_ALIAS).execute_sql(SINGLE)


def test_subquery_annotation_hard_cut():
    query = Query(None)
    query.add_annotation(Exists(Item.objects.all()), "_check")
    with pytest.raises(
        UnsupportedTranslation,
        match="Query has no active table aliases",
    ):
        query.get_compiler(using=DEFAULT_DB_ALIAS).execute_sql(SINGLE)


@pytest.mark.skipif(
    not connection.features.supports_boolean_expr_in_select_clause,
    reason="Backend lacks boolean expressions in SELECT clause.",
)
def test_q_annotation_hard_cut():
    query = Query(None)
    check = ExpressionWrapper(
        Q(RawSQL("%s = 1", (1,), BooleanField())) | Q(Exists(Item.objects.all())),
        BooleanField(),
    )
    query.add_annotation(check, "_check")
    with pytest.raises(
        UnsupportedTranslation,
        match="Query has no active table aliases",
    ):
        query.get_compiler(using=DEFAULT_DB_ALIAS).execute_sql(SINGLE)


def test_names_to_path_field():
    query = Query(None)
    query.add_annotation(Value(True), "value")
    path, final_field, targets, names = query.names_to_path(["value"], opts=None)
    assert path == []
    assert isinstance(final_field, BooleanField)
    assert len(targets) == 1
    assert isinstance(targets[0], BooleanField)
    assert names == []


def test_names_to_path_field_error():
    query = Query(None)
    with pytest.raises(FieldError, match="Cannot resolve keyword 'nonexistent' into field."):
        query.names_to_path(["nonexistent"], opts=None)


def test_get_field_names_from_opts():
    assert get_field_names_from_opts(None) == set()


def test_join_promoter_repr():
    assert (
        repr(JoinPromoter(AND, 3, True))
        == "JoinPromoter(connector='AND', num_children=3, negated=True)"
    )
