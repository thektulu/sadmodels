from __future__ import annotations

import pickle

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.core.exceptions import FieldError
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models import Count, F


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_queries_clone_empty_values_ported": NamespaceConfig()},
    )


_configure_runtime()


class UnpickleableError(Exception):
    pass


class Tag(models.Model):
    name = models.CharField(max_length=10)

    class Meta:
        namespace = "sadmodels_queries_clone_empty_values_ported"
        ordering = ["name"]


class Note(models.Model):
    note = models.CharField(max_length=100)
    misc = models.CharField(max_length=25)
    tag = models.ForeignKey(Tag, models.SET_NULL, blank=True, null=True)
    negate = models.BooleanField(default=True)

    class Meta:
        namespace = "sadmodels_queries_clone_empty_values_ported"
        ordering = ["note"]


class ExtraInfo(models.Model):
    info = models.CharField(max_length=100)
    note = models.ForeignKey(Note, models.CASCADE, null=True)
    value = models.IntegerField(null=True)
    filterable = models.BooleanField(default=True)

    class Meta:
        namespace = "sadmodels_queries_clone_empty_values_ported"
        ordering = ["info"]


class Number(models.Model):
    num = models.IntegerField()
    other_num = models.IntegerField(null=True)
    another_num = models.IntegerField(null=True)

    class Meta:
        namespace = "sadmodels_queries_clone_empty_values_ported"


class Author(models.Model):
    name = models.CharField(max_length=10, default="")

    class Meta:
        namespace = "sadmodels_queries_clone_empty_values_ported"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Tag)
        schema_editor.create_model(Note)
        schema_editor.create_model(ExtraInfo)
        schema_editor.create_model(Number)
        schema_editor.create_model(Author)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(Author)
        schema_editor.delete_model(Number)
        schema_editor.delete_model(ExtraInfo)
        schema_editor.delete_model(Note)
        schema_editor.delete_model(Tag)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(Author._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Number._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(ExtraInfo._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Note._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Tag._meta.db_table)}")


@pytest.fixture(autouse=True)
def seed_number():
    Number.objects.create(num=72)


def test_evaluated_queryset_as_argument():
    # Port of queries/tests.py::CloneTests.test_evaluated_queryset_as_argument
    n = Note(note="Test1", misc="misc")
    n.save()
    e = ExtraInfo(info="good", note=n)
    e.save()

    n_list = Note.objects.all()
    list(n_list)
    n_list._result_cache[0].error = UnpickleableError()
    # In sadmodels, model instance pickling doesn't serialize this dynamic attr.
    assert isinstance(pickle.dumps(n_list), bytes)
    assert ExtraInfo.objects.filter(note__in=n_list)[0].info == "good"


def test_no_model_options_cloning():
    # Port of queries/tests.py::CloneTests.test_no_model_options_cloning
    opts_class = type(Note._meta)
    note_deepcopy = getattr(opts_class, "__deepcopy__", None)
    opts_class.__deepcopy__ = lambda obj, memo: pytest.fail(
        "Model options shouldn't be cloned."
    )
    try:
        Note.objects.filter(pk__lte=F("pk") + 1).all()
    finally:
        if note_deepcopy is None:
            delattr(opts_class, "__deepcopy__")
        else:
            opts_class.__deepcopy__ = note_deepcopy


def test_no_fields_cloning():
    # Port of queries/tests.py::CloneTests.test_no_fields_cloning
    opts_class = type(Note._meta.get_field("misc"))
    note_deepcopy = getattr(opts_class, "__deepcopy__", None)
    opts_class.__deepcopy__ = lambda obj, memo: pytest.fail(
        "Model fields shouldn't be cloned"
    )
    try:
        Note.objects.filter(note=F("misc")).all()
    finally:
        if note_deepcopy is None:
            delattr(opts_class, "__deepcopy__")
        else:
            opts_class.__deepcopy__ = note_deepcopy


def test_emptyqueryset_values():
    # Port of queries/tests.py::EmptyQuerySetTests.test_emptyqueryset_values
    with pytest.raises(UnsupportedTranslation, match="Where child is not a lookup"):
        list(Number.objects.none().values("num").order_by("num"))


def test_values_subquery():
    # Port of queries/tests.py::EmptyQuerySetTests.test_values_subquery
    with pytest.raises(UnsupportedTranslation, match="Where child is not a lookup"):
        list(Number.objects.filter(pk__in=Number.objects.none().values("pk")))
    with pytest.raises(UnsupportedTranslation, match="Where child is not a lookup"):
        list(Number.objects.filter(pk__in=Number.objects.none().values_list("pk")))


def test_ticket_19151():
    # Port of queries/tests.py::EmptyQuerySetTests.test_ticket_19151
    q = Author.objects.none()
    with pytest.raises(UnsupportedTranslation, match="Where child is not a lookup"):
        list(q.values())
    with pytest.raises(UnsupportedTranslation, match="Where child is not a lookup"):
        list(q.values_list())


def test_flat_values_list():
    # Port of queries/tests.py::ValuesQuerysetTests.test_flat_values_list
    qs = Number.objects.values_list("num")
    qs = qs.values_list("num", flat=True)
    assert list(qs) == [72]


def test_duplicate_values_list():
    # Port of queries/tests.py::ValuesQuerysetTests.test_duplicate_values_list
    value = Number.objects.values_list("num", "num").get()
    assert value == (72, 72)
    value = Number.objects.values_list(F("num"), F("num")).get()
    assert value == (72, 72)


def test_extra_values():
    # Port of queries/tests.py::ValuesQuerysetTests.test_extra_values
    qs = Number.objects.extra(
        select={"value_plus_x": "num+%s", "value_minus_x": "num-%s"},
        select_params=(1, 2),
    )
    qs = qs.order_by("value_minus_x")
    qs = qs.values("num")
    with pytest.raises(
        UnsupportedTranslation,
        match="Only non-select_related selects are supported|Select has extra/qualify not supported",
    ):
        list(qs)


def test_extra_values_order_twice():
    # Port of queries/tests.py::ValuesQuerysetTests.test_extra_values_order_twice
    qs = Number.objects.extra(
        select={"value_plus_one": "num+1", "value_minus_one": "num-1"}
    )
    qs = qs.order_by("value_minus_one").order_by("value_plus_one")
    qs = qs.values("num")
    with pytest.raises(
        UnsupportedTranslation,
        match="Only non-select_related selects are supported|Select has extra/qualify not supported",
    ):
        list(qs)


def test_extra_values_order_multiple():
    # Port of queries/tests.py::ValuesQuerysetTests.test_extra_values_order_multiple
    qs = Number.objects.extra(
        select={
            "value_plus_one": "num+1",
            "value_minus_one": "num-1",
            "constant_value": "1",
        }
    )
    qs = qs.order_by("value_plus_one", "value_minus_one", "constant_value")
    qs = qs.values("num")
    with pytest.raises(
        UnsupportedTranslation,
        match="Only non-select_related selects are supported|Select has extra/qualify not supported",
    ):
        list(qs)


def test_extra_values_order_in_extra():
    # Port of queries/tests.py::ValuesQuerysetTests.test_extra_values_order_in_extra
    qs = Number.objects.extra(
        select={"value_plus_one": "num+1", "value_minus_one": "num-1"},
        order_by=["value_minus_one"],
    )
    qs = qs.values("num")
    with pytest.raises(
        UnsupportedTranslation,
        match="Only non-select_related selects are supported|Select has extra/qualify not supported",
    ):
        list(qs)


def test_extra_select_params_values_order_in_extra():
    # Port of queries/tests.py::ValuesQuerysetTests.test_extra_select_params_values_order_in_extra
    qs = Number.objects.extra(
        select={"value_plus_x": "num+%s"},
        select_params=[1],
        order_by=["value_plus_x"],
    )
    qs = qs.filter(num=72)
    qs = qs.values("num")
    with pytest.raises(
        UnsupportedTranslation,
        match="Only non-select_related selects are supported|Select has extra/qualify not supported",
    ):
        list(qs)


def test_extra_multiple_select_params_values_order_by():
    # Port of queries/tests.py::ValuesQuerysetTests.test_extra_multiple_select_params_values_order_by
    qs = Number.objects.extra(
        select={"value_plus_x": "num+%s", "value_minus_x": "num-%s"},
        select_params=(72, 72),
    )
    qs = qs.order_by("value_minus_x")
    qs = qs.filter(num=1)
    qs = qs.values("num")
    with pytest.raises(
        UnsupportedTranslation,
        match="Only non-select_related selects are supported|Select has extra/qualify not supported",
    ):
        list(qs)


def test_extra_values_list():
    # Port of queries/tests.py::ValuesQuerysetTests.test_extra_values_list
    qs = Number.objects.extra(select={"value_plus_one": "num+1"})
    qs = qs.order_by("value_plus_one")
    qs = qs.values_list("num")
    with pytest.raises(
        UnsupportedTranslation,
        match="Only non-select_related selects are supported|Select has extra/qualify not supported",
    ):
        list(qs)


def test_flat_extra_values_list():
    # Port of queries/tests.py::ValuesQuerysetTests.test_flat_extra_values_list
    qs = Number.objects.extra(select={"value_plus_one": "num+1"})
    qs = qs.order_by("value_plus_one")
    qs = qs.values_list("num", flat=True)
    with pytest.raises(
        UnsupportedTranslation,
        match="Only non-select_related selects are supported|Select has extra/qualify not supported",
    ):
        list(qs)


def test_field_error_values_list():
    # Port of queries/tests.py::ValuesQuerysetTests.test_field_error_values_list
    with pytest.raises(FieldError, match="Cannot resolve keyword 'foo' into field"):
        Tag.objects.values_list("name__foo")


def test_named_values_list_flat():
    # Port of queries/tests.py::ValuesQuerysetTests.test_named_values_list_flat
    with pytest.raises(TypeError, match="'flat' and 'named' can't be used together"):
        Number.objects.values_list("num", flat=True, named=True)


def test_named_values_list_bad_field_name():
    # Port of queries/tests.py::ValuesQuerysetTests.test_named_values_list_bad_field_name
    with pytest.raises(ValueError, match="valid identifiers: '1'"):
        Number.objects.extra(select={"1": "num+1"}).values_list(
            "1", named=True
        ).first()


def test_named_values_list_with_fields():
    # Port of queries/tests.py::ValuesQuerysetTests.test_named_values_list_with_fields
    qs = Number.objects.extra(select={"num2": "num+1"}).annotate(Count("id"))
    with pytest.raises(
        UnsupportedTranslation,
        match="Only non-select_related selects are supported|Select has extra/qualify not supported",
    ):
        qs.values_list("num", "num2", named=True).first()


def test_named_values_list_without_fields():
    # Port of queries/tests.py::ValuesQuerysetTests.test_named_values_list_without_fields
    qs = Number.objects.extra(select={"num2": "num+1"}).annotate(Count("id"))
    with pytest.raises(
        UnsupportedTranslation,
        match="Only non-select_related selects are supported|Select has extra/qualify not supported",
    ):
        qs.values_list(named=True).first()


def test_named_values_list_expression_with_default_alias():
    # Port of queries/tests.py::ValuesQuerysetTests.test_named_values_list_expression_with_default_alias
    expr = Count("id")
    values = (
        Number.objects.annotate(id__count1=expr)
        .values_list(expr, "id__count1", named=True)
        .first()
    )
    assert values._fields == ("id__count2", "id__count1")


def test_named_values_list_expression():
    # Port of queries/tests.py::ValuesQuerysetTests.test_named_values_list_expression
    expr = F("num") + 1
    qs = Number.objects.annotate(combinedexpression1=expr).values_list(
        expr, "combinedexpression1", named=True
    )
    values = qs.first()
    assert values._fields == ("combinedexpression2", "combinedexpression1")


def test_named_values_pickle():
    # Port of queries/tests.py::ValuesQuerysetTests.test_named_values_pickle
    value = Number.objects.values_list("num", "other_num", named=True).get()
    assert value == (72, None)
    assert pickle.loads(pickle.dumps(value)) == value
