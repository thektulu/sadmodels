from __future__ import annotations

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.core.exceptions import FieldError
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models import Q


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_queries_isnull_conditional_union_ported": NamespaceConfig()},
    )


_configure_runtime()


class DumbCategory(models.Model):
    class Meta:
        namespace = "sadmodels_queries_isnull_conditional_union_ported"


class NamedCategory(DumbCategory):
    name = models.CharField(max_length=10)

    class Meta:
        namespace = "sadmodels_queries_isnull_conditional_union_ported"


class Tag(models.Model):
    name = models.CharField(max_length=10)
    parent = models.ForeignKey(
        "self",
        models.SET_NULL,
        blank=True,
        null=True,
        related_name="children",
    )
    category = models.ForeignKey(
        NamedCategory, models.SET_NULL, null=True, default=None
    )

    class Meta:
        namespace = "sadmodels_queries_isnull_conditional_union_ported"
        ordering = ["name"]


class Number(models.Model):
    num = models.IntegerField()
    other_num = models.IntegerField(null=True)
    another_num = models.IntegerField(null=True)

    class Meta:
        namespace = "sadmodels_queries_isnull_conditional_union_ported"


class LoopX(models.Model):
    y = models.ForeignKey("LoopY", models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_isnull_conditional_union_ported"
        ordering = ["y"]


class LoopY(models.Model):
    x = models.ForeignKey(LoopX, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_isnull_conditional_union_ported"
        ordering = ["x"]


class LoopZ(models.Model):
    z = models.ForeignKey("self", models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_isnull_conditional_union_ported"
        ordering = ["z"]


class CustomPk(models.Model):
    name = models.CharField(max_length=10, primary_key=True)
    extra = models.CharField(max_length=10)

    class Meta:
        namespace = "sadmodels_queries_isnull_conditional_union_ported"
        ordering = ["name", "extra"]


class Related(models.Model):
    custom = models.ForeignKey(CustomPk, models.CASCADE, null=True)

    class Meta:
        namespace = "sadmodels_queries_isnull_conditional_union_ported"


class Food(models.Model):
    name = models.CharField(max_length=20, unique=True)

    class Meta:
        namespace = "sadmodels_queries_isnull_conditional_union_ported"


class Eaten(models.Model):
    food = models.ForeignKey(Food, models.SET_NULL, to_field="name", null=True)
    meal = models.CharField(max_length=20)

    class Meta:
        namespace = "sadmodels_queries_isnull_conditional_union_ported"


class ObjectA(models.Model):
    name = models.CharField(max_length=50)

    class Meta:
        namespace = "sadmodels_queries_isnull_conditional_union_ported"

    def __iter__(self):
        assert False, "type checking should happen without calling model __iter__"


class ObjectB(models.Model):
    name = models.CharField(max_length=50)
    objecta = models.ForeignKey(ObjectA, models.CASCADE)
    num = models.PositiveIntegerField()

    class Meta:
        namespace = "sadmodels_queries_isnull_conditional_union_ported"


class ObjectC(models.Model):
    name = models.CharField(max_length=50)
    objecta = models.ForeignKey(ObjectA, models.SET_NULL, null=True)
    objectb = models.ForeignKey(ObjectB, models.SET_NULL, null=True)

    class Meta:
        namespace = "sadmodels_queries_isnull_conditional_union_ported"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(DumbCategory)
        schema_editor.create_model(NamedCategory)
        schema_editor.create_model(Tag)
        schema_editor.create_model(Number)
        schema_editor.create_model(LoopX)
        schema_editor.create_model(LoopY)
        schema_editor.create_model(LoopZ)
        schema_editor.create_model(CustomPk)
        schema_editor.create_model(Related)
        schema_editor.create_model(Food)
        schema_editor.create_model(Eaten)
        schema_editor.create_model(ObjectA)
        schema_editor.create_model(ObjectB)
        schema_editor.create_model(ObjectC)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(ObjectC)
        schema_editor.delete_model(ObjectB)
        schema_editor.delete_model(ObjectA)
        schema_editor.delete_model(Eaten)
        schema_editor.delete_model(Food)
        schema_editor.delete_model(Related)
        schema_editor.delete_model(CustomPk)
        schema_editor.delete_model(LoopZ)
        schema_editor.delete_model(LoopY)
        schema_editor.delete_model(LoopX)
        schema_editor.delete_model(Number)
        schema_editor.delete_model(Tag)
        schema_editor.delete_model(NamedCategory)
        schema_editor.delete_model(DumbCategory)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(ObjectC._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(ObjectB._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(ObjectA._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Eaten._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Food._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Related._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(CustomPk._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(LoopZ._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(LoopY._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(LoopX._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Number._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Tag._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(NamedCategory._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(DumbCategory._meta.db_table)}")


def test_isnull_primary_key():
    # Port of queries/tests.py::IsNullTests.test_primary_key
    custom = CustomPk.objects.create(name="pk", extra="x")
    null = Related.objects.create()
    notnull = Related.objects.create(custom=custom)
    assert list(Related.objects.filter(custom__isnull=False)) == [notnull]
    assert list(Related.objects.filter(custom__isnull=True)) == [null]


def test_isnull_to_field():
    # Port of queries/tests.py::IsNullTests.test_to_field
    apple = Food.objects.create(name="apple")
    e1 = Eaten.objects.create(food=apple, meal="lunch")
    e2 = Eaten.objects.create(meal="lunch")
    assert list(Eaten.objects.filter(food__isnull=False)) == [e1]
    assert list(Eaten.objects.filter(food__isnull=True)) == [e2]


def _seed_conditional_graph():
    generic = NamedCategory.objects.create(name="Generic")
    t1 = Tag.objects.create(name="t1", category=generic)
    Tag.objects.create(name="t2", parent=t1, category=generic)
    t3 = Tag.objects.create(name="t3", parent=t1)
    Tag.objects.create(name="t4", parent=t3)
    Tag.objects.create(name="t5", parent=t3)


def test_infinite_loop():
    # Port of queries/tests.py::ConditionalTests.test_infinite_loop
    _seed_conditional_graph()
    with pytest.raises(FieldError, match="Infinite loop caused by ordering"):
        list(LoopX.objects.all())
    with pytest.raises(FieldError, match="Infinite loop caused by ordering"):
        list(LoopZ.objects.all())
    with pytest.raises(UnsupportedTranslation, match="Unknown order_by column 'parent'"):
        len(Tag.objects.order_by("parent"))
    with pytest.raises(
        UnsupportedTranslation, match="Joined/transformed order_by is not supported"
    ):
        list(LoopX.objects.order_by("y__x__y__x__id"))


def test_null_ordering_added():
    # Port of queries/tests.py::ConditionalTests.test_null_ordering_added
    if not connection.features.requires_explicit_null_ordering_when_grouping:
        pytest.skip("Backend does not require explicit NULL ordering.")
    query = Tag.objects.values_list("parent_id", flat=True).order_by().query
    query.group_by = ["parent_id"]
    sql = query.get_compiler("default").as_sql()[0]
    fragment = "ORDER BY "
    pos = sql.find(fragment)
    assert sql.find(fragment, pos + 1) == -1
    assert sql.find("NULL", pos + len(fragment)) == pos + len(fragment)


def test_in_list_limit():
    # Port of queries/tests.py::ConditionalTests.test_in_list_limit
    numbers = list(range(2050))
    max_query_params = connection.features.max_query_params
    if max_query_params is None or max_query_params >= len(numbers):
        Number.objects.bulk_create(Number(num=num) for num in numbers)
        for number in [1000, 1001, 2000, len(numbers)]:
            assert Number.objects.filter(num__in=numbers[:number]).count() == number


@pytest.fixture
def seed_union_data():
    objectas = []
    objectbs = []
    a_info = ["one", "two", "three"]
    for name in a_info:
        o = ObjectA(name=name)
        o.save()
        objectas.append(o)

    b_info = [
        ("un", 1, objectas[0]),
        ("deux", 2, objectas[0]),
        ("trois", 3, objectas[2]),
    ]
    for name, number, objecta in b_info:
        o = ObjectB(name=name, num=number, objecta=objecta)
        o.save()
        objectbs.append(o)

    c_info = [("ein", objectas[2], objectbs[2]), ("zwei", objectas[1], objectbs[1])]
    for name, objecta, objectb in c_info:
        ObjectC.objects.create(name=name, objecta=objecta, objectb=objectb)


def _check_union(model, q1, q2):
    f = model.objects.filter
    assert set(f(q1) | f(q2)) == set(f(q1 | q2))
    assert set(f(q2) | f(q1)) == set(f(q1 | q2))


def test_union_a_ab(seed_union_data):
    # Port of queries/tests.py::UnionTests.test_A_AB
    _check_union(ObjectA, Q(name="two"), Q(objectb__name="deux"))


def test_union_a_ab2(seed_union_data):
    # Port of queries/tests.py::UnionTests.test_A_AB2
    _check_union(ObjectA, Q(name="two"), Q(objectb__name="deux", objectb__num=2))


def test_union_ab_acb(seed_union_data):
    # Port of queries/tests.py::UnionTests.test_AB_ACB
    _check_union(ObjectA, Q(objectb__name="deux"), Q(objectc__objectb__name="deux"))


def test_union_bab_bac(seed_union_data):
    # Port of queries/tests.py::UnionTests.test_BAB_BAC
    _check_union(ObjectB, Q(objecta__objectb__name="deux"), Q(objecta__objectc__name="ein"))


def test_union_bab_bacb(seed_union_data):
    # Port of queries/tests.py::UnionTests.test_BAB_BACB
    _check_union(
        ObjectB,
        Q(objecta__objectb__name="deux"),
        Q(objecta__objectc__objectb__name="trois"),
    )


def test_union_ba_bca__bab_bac_bca(seed_union_data):
    # Port of queries/tests.py::UnionTests.test_BA_BCA__BAB_BAC_BCA
    q1 = Q(objecta__name="one", objectc__objecta__name="two")
    q2 = Q(
        objecta__objectc__name="ein",
        objectc__objecta__name="three",
        objecta__objectb__name="trois",
    )
    _check_union(ObjectB, q1, q2)


def test_default_values_insert_no_extra_params():
    # Port of queries/tests.py::DefaultValuesInsertTest.test_no_extra_params
    DumbCategory.objects.create()
    assert DumbCategory.objects.count() == 1
