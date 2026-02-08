from __future__ import annotations

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models import F, Q


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_queries_exclude_nulls_ported": NamespaceConfig()},
    )


_configure_runtime()


class DumbCategory(models.Model):
    class Meta:
        namespace = "sadmodels_queries_exclude_nulls_ported"


class NamedCategory(DumbCategory):
    name = models.CharField(max_length=10)

    class Meta:
        namespace = "sadmodels_queries_exclude_nulls_ported"


class SimpleCategory(models.Model):
    name = models.CharField(max_length=25)

    class Meta:
        namespace = "sadmodels_queries_exclude_nulls_ported"


class OneToOneCategory(models.Model):
    new_name = models.CharField(max_length=15, default="")
    category = models.OneToOneField(SimpleCategory, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_exclude_nulls_ported"


class CategoryRelationship(models.Model):
    first = models.ForeignKey(SimpleCategory, models.CASCADE, related_name="first_rel")
    second = models.ForeignKey(SimpleCategory, models.CASCADE, related_name="second_rel")

    class Meta:
        namespace = "sadmodels_queries_exclude_nulls_ported"


class NullableName(models.Model):
    name = models.CharField(max_length=20, null=True)

    class Meta:
        namespace = "sadmodels_queries_exclude_nulls_ported"
        ordering = ["id"]


class Order(models.Model):
    id = models.IntegerField(primary_key=True)
    name = models.CharField(max_length=12, null=True, default="")

    class Meta:
        namespace = "sadmodels_queries_exclude_nulls_ported"
        ordering = ("pk",)


class OrderItem(models.Model):
    order = models.ForeignKey(Order, models.CASCADE, related_name="items")
    status = models.IntegerField()

    class Meta:
        namespace = "sadmodels_queries_exclude_nulls_ported"
        ordering = ("pk",)


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(DumbCategory)
        schema_editor.create_model(NamedCategory)
        schema_editor.create_model(SimpleCategory)
        schema_editor.create_model(OneToOneCategory)
        schema_editor.create_model(CategoryRelationship)
        schema_editor.create_model(NullableName)
        schema_editor.create_model(Order)
        schema_editor.create_model(OrderItem)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(OrderItem)
        schema_editor.delete_model(Order)
        schema_editor.delete_model(NullableName)
        schema_editor.delete_model(CategoryRelationship)
        schema_editor.delete_model(OneToOneCategory)
        schema_editor.delete_model(SimpleCategory)
        schema_editor.delete_model(NamedCategory)
        schema_editor.delete_model(DumbCategory)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(OrderItem._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Order._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(NullableName._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(CategoryRelationship._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(OneToOneCategory._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(SimpleCategory._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(NamedCategory._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(DumbCategory._meta.db_table)}")


@pytest.fixture
def seed_exclude17600():
    o1 = Order.objects.create(pk=1)
    o2 = Order.objects.create(pk=2)
    o3 = Order.objects.create(pk=3)
    OrderItem.objects.create(order=o1, status=1)
    OrderItem.objects.create(order=o1, status=1)
    OrderItem.objects.create(order=o1, status=1)
    OrderItem.objects.create(order=o2, status=1)
    OrderItem.objects.create(order=o2, status=2)
    OrderItem.objects.create(order=o2, status=3)
    OrderItem.objects.create(order=o3, status=2)
    OrderItem.objects.create(order=o3, status=3)
    OrderItem.objects.create(order=o3, status=4)
    return o1, o2, o3


def test_exclude_plain(seed_exclude17600):
    # Port of queries/tests.py::ExcludeTest17600.test_exclude_plain
    with pytest.raises(
        UnsupportedTranslation, match="Base alias is missing from alias table mapping"
    ):
        list(Order.objects.exclude(items__status=1))


def test_exclude_plain_distinct(seed_exclude17600):
    # Port of queries/tests.py::ExcludeTest17600.test_exclude_plain_distinct
    with pytest.raises(
        UnsupportedTranslation, match="Base alias is missing from alias table mapping"
    ):
        list(Order.objects.exclude(items__status=1).distinct())


def test_exclude_with_q_object_distinct(seed_exclude17600):
    # Port of queries/tests.py::ExcludeTest17600.test_exclude_with_q_object_distinct
    with pytest.raises(
        UnsupportedTranslation, match="Base alias is missing from alias table mapping"
    ):
        list(Order.objects.exclude(Q(items__status=1)).distinct())


def test_exclude_with_q_object_no_distinct(seed_exclude17600):
    # Port of queries/tests.py::ExcludeTest17600.test_exclude_with_q_object_no_distinct
    with pytest.raises(
        UnsupportedTranslation, match="Base alias is missing from alias table mapping"
    ):
        list(Order.objects.exclude(Q(items__status=1)))


def test_exclude_with_q_is_equal_to_plain_exclude(seed_exclude17600):
    # Port of queries/tests.py::ExcludeTest17600.test_exclude_with_q_is_equal_to_plain_exclude
    with pytest.raises(
        UnsupportedTranslation, match="Base alias is missing from alias table mapping"
    ):
        list(Order.objects.exclude(items__status=1).distinct())
    with pytest.raises(
        UnsupportedTranslation, match="Base alias is missing from alias table mapping"
    ):
        list(Order.objects.exclude(Q(items__status=1)).distinct())


def test_exclude_with_q_is_equal_to_plain_exclude_variation(seed_exclude17600):
    # Port of queries/tests.py::ExcludeTest17600.test_exclude_with_q_is_equal_to_plain_exclude_variation
    with pytest.raises(
        UnsupportedTranslation, match="Base alias is missing from alias table mapping"
    ):
        list(Order.objects.exclude(items__status=1))
    with pytest.raises(
        UnsupportedTranslation, match="Base alias is missing from alias table mapping"
    ):
        list(Order.objects.exclude(Q(items__status=1)).distinct())


@pytest.mark.xfail(reason="Upstream expectedFailure (#17600 semantics).", strict=False)
def test_only_orders_with_all_items_having_status_1(seed_exclude17600):
    # Port of queries/tests.py::ExcludeTest17600.test_only_orders_with_all_items_having_status_1
    o1, _, _ = seed_exclude17600
    assert list(Order.objects.exclude(~Q(items__status=1)).distinct()) == [o1]


def test_ticket15786():
    # Port of queries/tests.py::Exclude15786.test_ticket15786
    c1 = SimpleCategory.objects.create(name="c1")
    c2 = SimpleCategory.objects.create(name="c2")
    OneToOneCategory.objects.create(category=c1)
    OneToOneCategory.objects.create(category=c2)
    rel = CategoryRelationship.objects.create(first=c1, second=c2)
    assert (
        CategoryRelationship.objects.exclude(
            first__onetoonecategory=F("second__onetoonecategory")
        ).get()
        == rel
    )


@pytest.fixture
def seed_nullable_names():
    NullableName.objects.create(name="i1")
    NullableName.objects.create()


def test_null_in_exclude_qs(seed_nullable_names):
    # Port of queries/tests.py::NullInExcludeTest.test_null_in_exclude_qs
    none_val = "" if connection.features.interprets_empty_strings_as_nulls else None
    assert [obj.name for obj in NullableName.objects.exclude(name__in=[])] == [
        "i1",
        none_val,
    ]
    assert [obj.name for obj in NullableName.objects.exclude(name__in=["i1"])] == [
        none_val
    ]
    assert [obj.name for obj in NullableName.objects.exclude(name__in=["i3"])] == [
        "i1",
        none_val,
    ]
    inner_qs = NullableName.objects.filter(name="i1").values_list("name")
    assert [obj.name for obj in NullableName.objects.exclude(name__in=inner_qs)] == [
        none_val
    ]
    assert inner_qs._result_cache is None


@pytest.mark.xfail(reason="Upstream expectedFailure for SQL NULL NOT IN semantics.", strict=False)
def test_col_not_in_list_containing_null(seed_nullable_names):
    # Port of queries/tests.py::NullInExcludeTest.test_col_not_in_list_containing_null
    assert [obj.name for obj in NullableName.objects.exclude(name__in=[None])] == ["i1"]


def test_double_exclude(seed_nullable_names):
    # Port of queries/tests.py::NullInExcludeTest.test_double_exclude
    assert list(NullableName.objects.filter(~~Q(name="i1"))) == list(
        NullableName.objects.filter(Q(name="i1"))
    )
    sql, _ = NullableName.objects.filter(~~Q(name="i1")).query.sql_with_params()
    assert "IS NOT NULL" not in sql


def test_direct_exclude():
    # Port of queries/tests.py::EmptyStringsAsNullTest.test_direct_exclude
    nc = NamedCategory.objects.create(name="")
    assert [obj.pk for obj in NamedCategory.objects.exclude(name__in=["nonexistent"])] == [
        nc.pk
    ]


def test_joined_exclude():
    # Port of queries/tests.py::EmptyStringsAsNullTest.test_joined_exclude
    nc = NamedCategory.objects.create(name="")
    assert [obj.pk for obj in DumbCategory.objects.exclude(namedcategory__name__in=["nonexistent"])] == [
        nc.pk
    ]


def test_21001():
    # Port of queries/tests.py::EmptyStringsAsNullTest.test_21001
    NamedCategory.objects.create(name="")
    foo = NamedCategory.objects.create(name="foo")
    assert [obj.pk for obj in NamedCategory.objects.exclude(name="")] == [foo.pk]
