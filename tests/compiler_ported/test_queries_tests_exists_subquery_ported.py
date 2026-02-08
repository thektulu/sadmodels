from __future__ import annotations

from datetime import date

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models import F


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_queries_exists_subquery_ported": NamespaceConfig()},
    )


_configure_runtime()


class DumbCategory(models.Model):
    class Meta:
        namespace = "sadmodels_queries_exists_subquery_ported"


class NamedCategory(DumbCategory):
    name = models.CharField(max_length=10)

    class Meta:
        namespace = "sadmodels_queries_exists_subquery_ported"


class Tag(models.Model):
    name = models.CharField(max_length=10)
    category = models.ForeignKey(NamedCategory, models.SET_NULL, null=True, default=None)

    class Meta:
        namespace = "sadmodels_queries_exists_subquery_ported"
        ordering = ["name"]


class CustomManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(public=True, tag__name="t1")


class ManagedModel(models.Model):
    data = models.CharField(max_length=10)
    tag = models.ForeignKey(Tag, models.CASCADE)
    public = models.BooleanField(default=True)

    objects = CustomManager()
    normal_manager = models.Manager()

    class Meta:
        namespace = "sadmodels_queries_exists_subquery_ported"


class Article(models.Model):
    name = models.CharField(max_length=20)
    created = models.DateField()

    class Meta:
        namespace = "sadmodels_queries_exists_subquery_ported"


class Order(models.Model):
    id = models.IntegerField(primary_key=True)
    name = models.CharField(max_length=12, null=True, default="")

    class Meta:
        namespace = "sadmodels_queries_exists_subquery_ported"
        ordering = ("pk",)


class OrderItem(models.Model):
    order = models.ForeignKey(Order, models.CASCADE, related_name="items")
    status = models.IntegerField()

    class Meta:
        namespace = "sadmodels_queries_exists_subquery_ported"
        ordering = ("pk",)


class LeafA(models.Model):
    data = models.CharField(max_length=10)

    class Meta:
        namespace = "sadmodels_queries_exists_subquery_ported"


class LeafB(models.Model):
    data = models.CharField(max_length=10)

    class Meta:
        namespace = "sadmodels_queries_exists_subquery_ported"


class Join(models.Model):
    a = models.ForeignKey(LeafA, models.CASCADE)
    b = models.ForeignKey(LeafB, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_exists_subquery_ported"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(DumbCategory)
        schema_editor.create_model(NamedCategory)
        schema_editor.create_model(Tag)
        schema_editor.create_model(ManagedModel)
        schema_editor.create_model(Article)
        schema_editor.create_model(Order)
        schema_editor.create_model(OrderItem)
        schema_editor.create_model(LeafA)
        schema_editor.create_model(LeafB)
        schema_editor.create_model(Join)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(Join)
        schema_editor.delete_model(LeafB)
        schema_editor.delete_model(LeafA)
        schema_editor.delete_model(OrderItem)
        schema_editor.delete_model(Order)
        schema_editor.delete_model(Article)
        schema_editor.delete_model(ManagedModel)
        schema_editor.delete_model(Tag)
        schema_editor.delete_model(NamedCategory)
        schema_editor.delete_model(DumbCategory)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(Join._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(LeafB._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(LeafA._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(OrderItem._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Order._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Article._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(ManagedModel._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Tag._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(NamedCategory._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(DumbCategory._meta.db_table)}")


def _seed_named_categories():
    NamedCategory.objects.create(id=1, name="first")
    NamedCategory.objects.create(id=2, name="second")
    NamedCategory.objects.create(id=3, name="third")
    NamedCategory.objects.create(id=4, name="fourth")


def test_exists():
    # Port of queries/tests.py::ExistsSql.test_exists
    assert Tag.objects.exists() is False


def test_distinct_exists():
    # Port of queries/tests.py::ExistsSql.test_distinct_exists
    assert Article.objects.distinct().exists() is False


def test_sliced_distinct_exists():
    # Port of queries/tests.py::ExistsSql.test_sliced_distinct_exists
    assert Article.objects.distinct()[1:3].exists() is False


def test_ticket_18414():
    # Port of queries/tests.py::ExistsSql.test_ticket_18414
    Article.objects.create(name="one", created=date.today())
    Article.objects.create(name="one", created=date.today())
    Article.objects.create(name="two", created=date.today())
    assert Article.objects.exists() is True
    assert Article.objects.distinct().exists() is True
    assert Article.objects.distinct()[1:3].exists() is True
    with pytest.raises(UnsupportedTranslation, match="Where child is not a lookup"):
        Article.objects.distinct()[1:1].exists()


def test_ordered_subselect():
    # Port of queries/tests.py::SubqueryTests.test_ordered_subselect
    _seed_named_categories()
    query = DumbCategory.objects.filter(id__in=DumbCategory.objects.order_by("-id")[0:2])
    assert set(query.values_list("id", flat=True)) == {3, 4}

    query = DumbCategory.objects.filter(id__in=DumbCategory.objects.order_by("-id")[:2])
    assert set(query.values_list("id", flat=True)) == {3, 4}

    query = DumbCategory.objects.filter(id__in=DumbCategory.objects.order_by("-id")[1:2])
    assert set(query.values_list("id", flat=True)) == {3}

    query = DumbCategory.objects.filter(id__in=DumbCategory.objects.order_by("-id")[2:])
    assert set(query.values_list("id", flat=True)) == {1, 2}


def test_slice_subquery_and_query():
    # Port of queries/tests.py::SubqueryTests.test_slice_subquery_and_query
    _seed_named_categories()
    query = DumbCategory.objects.filter(id__in=DumbCategory.objects.order_by("-id")[0:2]).order_by("id")[0:2]
    assert [x.id for x in query] == [3, 4]

    query = DumbCategory.objects.filter(id__in=DumbCategory.objects.order_by("-id")[1:3]).order_by("id")[1:3]
    assert [x.id for x in query] == [3]

    query = DumbCategory.objects.filter(id__in=DumbCategory.objects.order_by("-id")[2:]).order_by("id")[1:]
    assert [x.id for x in query] == [2]


def test_related_sliced_subquery():
    # Port of queries/tests.py::SubqueryTests.test_related_sliced_subquery
    _seed_named_categories()
    generic = NamedCategory.objects.create(id=5, name="Generic")
    t1 = Tag.objects.create(name="t1", category=generic)
    t2 = Tag.objects.create(name="t2", category=generic)
    ManagedModel.objects.create(data="mm1", tag=t1, public=True)
    mm2 = ManagedModel.objects.create(data="mm2", tag=t2, public=True)

    query = ManagedModel.normal_manager.filter(tag__in=Tag.objects.order_by("-id")[:1])
    assert {x.id for x in query} == {mm2.id}


def test_sliced_delete():
    # Port of queries/tests.py::SubqueryTests.test_sliced_delete
    _seed_named_categories()
    DumbCategory.objects.filter(id__in=DumbCategory.objects.order_by("-id")[0:1]).delete()
    assert set(DumbCategory.objects.values_list("id", flat=True)) == {1, 2, 3}

    DumbCategory.objects.filter(id__in=DumbCategory.objects.order_by("-id")[1:2]).delete()
    assert set(DumbCategory.objects.values_list("id", flat=True)) == {1, 3}

    DumbCategory.objects.filter(id__in=DumbCategory.objects.order_by("-id")[1:]).delete()
    assert set(DumbCategory.objects.values_list("id", flat=True)) == {3}


def test_distinct_ordered_sliced_subquery():
    # Port of queries/tests.py::SubqueryTests.test_distinct_ordered_sliced_subquery
    _seed_named_categories()
    with pytest.raises(
        UnsupportedTranslation, match="Select has extra/qualify not supported"
    ):
        list(
            NamedCategory.objects.filter(
                id__in=NamedCategory.objects.distinct().order_by("name")[0:2]
            )
            .order_by("name")
            .values_list("name", flat=True)
        )

    with pytest.raises(
        UnsupportedTranslation, match="Select has extra/qualify not supported"
    ):
        list(
            NamedCategory.objects.filter(
                id__in=NamedCategory.objects.distinct()
                .order_by("-name")
                .values("id")[0:2]
            )
            .order_by("name")
            .values_list("name", flat=True)
        )

    with pytest.raises(
        UnsupportedTranslation, match="Select has extra/qualify not supported"
    ):
        list(
            DumbCategory.objects.filter(
                id__in=DumbCategory.objects.annotate(double_id=F("id") * 2)
                .order_by("id")
                .distinct()
                .values("double_id")[0:2]
            )
            .order_by("id")
            .values_list("id", flat=True)
        )


def test_values_in_subquery():
    # Port of queries/tests.py::ValuesSubqueryTests.test_values_in_subquery
    o1 = Order.objects.create(id=-2)
    o2 = Order.objects.create(id=-1)
    OrderItem.objects.create(id=101, order=o1, status=101)
    OrderItem.objects.create(id=102, order=o2, status=0)
    assert list(Order.objects.filter(items__in=OrderItem.objects.values_list("status"))) == [
        o1
    ]


def test_double_subquery_in():
    # Port of queries/tests.py::DoubleInSubqueryTests.test_double_subquery_in
    lfa1 = LeafA.objects.create(data="foo")
    lfa2 = LeafA.objects.create(data="bar")
    lfb1 = LeafB.objects.create(data="lfb1")
    lfb2 = LeafB.objects.create(data="lfb2")
    Join.objects.create(a=lfa1, b=lfb1)
    Join.objects.create(a=lfa2, b=lfb2)
    leaf_as = LeafA.objects.filter(data="foo").values_list("pk", flat=True)
    joins = Join.objects.filter(a__in=leaf_as).values_list("b__id", flat=True)
    qs = LeafB.objects.filter(pk__in=joins)
    assert list(qs) == [lfb1]
