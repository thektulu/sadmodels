from __future__ import annotations

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.db import connection, models


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_queries_isnull_paths_ported": NamespaceConfig()},
    )


_configure_runtime()


class SimpleCategory(models.Model):
    name = models.CharField(max_length=25)

    class Meta:
        namespace = "sadmodels_queries_isnull_paths_ported"


class SpecialCategory(SimpleCategory):
    special_name = models.CharField(max_length=35)

    class Meta:
        namespace = "sadmodels_queries_isnull_paths_ported"


class CategoryItem(models.Model):
    category = models.ForeignKey(SimpleCategory, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_isnull_paths_ported"


class OneToOneCategory(models.Model):
    new_name = models.CharField(max_length=15)
    category = models.OneToOneField(SimpleCategory, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_isnull_paths_ported"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(SimpleCategory)
        schema_editor.create_model(SpecialCategory)
        schema_editor.create_model(CategoryItem)
        schema_editor.create_model(OneToOneCategory)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(OneToOneCategory)
        schema_editor.delete_model(CategoryItem)
        schema_editor.delete_model(SpecialCategory)
        schema_editor.delete_model(SimpleCategory)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(OneToOneCategory._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(CategoryItem._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(SpecialCategory._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(SimpleCategory._meta.db_table)}")


def test_ticket15316_filter_false():
    c1 = SimpleCategory.objects.create(name="category1")
    c2 = SpecialCategory.objects.create(name="named category1", special_name="special1")
    c3 = SpecialCategory.objects.create(name="named category2", special_name="special2")
    CategoryItem.objects.create(category=c1)
    ci2 = CategoryItem.objects.create(category=c2)
    ci3 = CategoryItem.objects.create(category=c3)

    qs = CategoryItem.objects.filter(category__specialcategory__isnull=False)
    assert qs.count() == 2
    assert set(qs.values_list("id", flat=True)) == {ci2.id, ci3.id}


def test_ticket15316_exclude_false():
    c1 = SimpleCategory.objects.create(name="category1")
    c2 = SpecialCategory.objects.create(name="named category1", special_name="special1")
    c3 = SpecialCategory.objects.create(name="named category2", special_name="special2")
    ci1 = CategoryItem.objects.create(category=c1)
    CategoryItem.objects.create(category=c2)
    CategoryItem.objects.create(category=c3)

    qs = CategoryItem.objects.exclude(category__specialcategory__isnull=False)
    assert qs.count() == 1
    assert list(qs) == [ci1]


def test_ticket15316_filter_true():
    c1 = SimpleCategory.objects.create(name="category1")
    c2 = SpecialCategory.objects.create(name="named category1", special_name="special1")
    c3 = SpecialCategory.objects.create(name="named category2", special_name="special2")
    ci1 = CategoryItem.objects.create(category=c1)
    CategoryItem.objects.create(category=c2)
    CategoryItem.objects.create(category=c3)

    qs = CategoryItem.objects.filter(category__specialcategory__isnull=True)
    assert qs.count() == 1
    assert list(qs) == [ci1]


def test_ticket15316_exclude_true():
    c1 = SimpleCategory.objects.create(name="category1")
    c2 = SpecialCategory.objects.create(name="named category1", special_name="special1")
    c3 = SpecialCategory.objects.create(name="named category2", special_name="special2")
    CategoryItem.objects.create(category=c1)
    ci2 = CategoryItem.objects.create(category=c2)
    ci3 = CategoryItem.objects.create(category=c3)

    qs = CategoryItem.objects.exclude(category__specialcategory__isnull=True)
    assert qs.count() == 2
    assert set(qs.values_list("id", flat=True)) == {ci2.id, ci3.id}


def test_ticket15316_one2one_filter_false():
    c = SimpleCategory.objects.create(name="cat")
    c0 = SimpleCategory.objects.create(name="cat0")
    c1 = SimpleCategory.objects.create(name="category1")
    OneToOneCategory.objects.create(category=c1, new_name="new1")
    OneToOneCategory.objects.create(category=c0, new_name="new2")
    CategoryItem.objects.create(category=c)
    ci2 = CategoryItem.objects.create(category=c0)
    ci3 = CategoryItem.objects.create(category=c1)

    qs = CategoryItem.objects.filter(category__onetoonecategory__isnull=False).order_by(
        "pk"
    )
    assert qs.count() == 2
    assert list(qs) == [ci2, ci3]


def test_ticket15316_one2one_exclude_false():
    c = SimpleCategory.objects.create(name="cat")
    c0 = SimpleCategory.objects.create(name="cat0")
    c1 = SimpleCategory.objects.create(name="category1")
    OneToOneCategory.objects.create(category=c1, new_name="new1")
    OneToOneCategory.objects.create(category=c0, new_name="new2")
    ci1 = CategoryItem.objects.create(category=c)
    CategoryItem.objects.create(category=c0)
    CategoryItem.objects.create(category=c1)

    qs = CategoryItem.objects.exclude(category__onetoonecategory__isnull=False)
    assert qs.count() == 1
    assert list(qs) == [ci1]


def test_ticket15316_one2one_filter_true():
    c = SimpleCategory.objects.create(name="cat")
    c0 = SimpleCategory.objects.create(name="cat0")
    c1 = SimpleCategory.objects.create(name="category1")
    OneToOneCategory.objects.create(category=c1, new_name="new1")
    OneToOneCategory.objects.create(category=c0, new_name="new2")
    ci1 = CategoryItem.objects.create(category=c)
    CategoryItem.objects.create(category=c0)
    CategoryItem.objects.create(category=c1)

    qs = CategoryItem.objects.filter(category__onetoonecategory__isnull=True)
    assert qs.count() == 1
    assert list(qs) == [ci1]


def test_ticket15316_one2one_exclude_true():
    c = SimpleCategory.objects.create(name="cat")
    c0 = SimpleCategory.objects.create(name="cat0")
    c1 = SimpleCategory.objects.create(name="category1")
    OneToOneCategory.objects.create(category=c1, new_name="new1")
    OneToOneCategory.objects.create(category=c0, new_name="new2")
    CategoryItem.objects.create(category=c)
    ci2 = CategoryItem.objects.create(category=c0)
    ci3 = CategoryItem.objects.create(category=c1)

    qs = CategoryItem.objects.exclude(category__onetoonecategory__isnull=True).order_by(
        "pk"
    )
    assert qs.count() == 2
    assert list(qs) == [ci2, ci3]
