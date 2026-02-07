from __future__ import annotations

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.db import connection, models


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_queries_reverse_fk_ported": NamespaceConfig()},
    )


_configure_runtime()


class SimpleCategory(models.Model):
    name = models.CharField(max_length=25)

    class Meta:
        namespace = "sadmodels_queries_reverse_fk_ported"


class CategoryItem(models.Model):
    category = models.ForeignKey(SimpleCategory, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_reverse_fk_ported"


class NonIntegerPK(models.Model):
    code = models.CharField(max_length=32, primary_key=True)

    class Meta:
        namespace = "sadmodels_queries_reverse_fk_ported"


class ExtraInfo(models.Model):
    info = models.CharField(max_length=100)
    non_integer = models.ForeignKey(NonIntegerPK, models.SET_NULL, null=True)

    class Meta:
        namespace = "sadmodels_queries_reverse_fk_ported"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(SimpleCategory)
        schema_editor.create_model(CategoryItem)
        schema_editor.create_model(NonIntegerPK)
        schema_editor.create_model(ExtraInfo)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(ExtraInfo)
        schema_editor.delete_model(NonIntegerPK)
        schema_editor.delete_model(CategoryItem)
        schema_editor.delete_model(SimpleCategory)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(ExtraInfo._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(NonIntegerPK._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(CategoryItem._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(SimpleCategory._meta.db_table)}")


def test_order_by_reverse_fk():
    c1 = SimpleCategory.objects.create(name="category1")
    c2 = SimpleCategory.objects.create(name="category2")
    CategoryItem.objects.create(category=c1)
    CategoryItem.objects.create(category=c2)
    CategoryItem.objects.create(category=c1)

    with pytest.raises(
        UnsupportedTranslation, match="Unknown order_by column 'categoryitem'"
    ):
        list(SimpleCategory.objects.order_by("categoryitem", "pk"))


def test_filter_reverse_non_integer_pk():
    obj = NonIntegerPK.objects.create(code="obj-1")
    extra_obj = ExtraInfo.objects.create(info="extra", non_integer=obj)
    assert NonIntegerPK.objects.filter(extrainfo=extra_obj).get() == obj
