from datetime import date, datetime

import pytest
from sqlalchemy import func

from sadmodels import NamespaceConfig, SA, configure
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models.expressions import RawSQL


def _configure_runtime():
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_sqlalchemy_tests": NamespaceConfig()},
    )


_configure_runtime()


class SAItem(models.Model):
    name = models.CharField(max_length=120)
    quantity = models.IntegerField(default=0)

    class Meta:
        namespace = "sadmodels_sqlalchemy_tests"


class SAItemLog(models.Model):
    item = models.ForeignKey(SAItem, on_delete=models.CASCADE)
    tag = models.CharField(max_length=40)

    class Meta:
        namespace = "sadmodels_sqlalchemy_tests"


class SAAuthor(models.Model):
    name = models.CharField(max_length=80)

    class Meta:
        namespace = "sadmodels_sqlalchemy_tests"


class SAAuthorProfile(models.Model):
    author = models.OneToOneField(
        SAAuthor, on_delete=models.CASCADE, related_name="profile"
    )
    city = models.CharField(max_length=80)

    class Meta:
        namespace = "sadmodels_sqlalchemy_tests"


class SATag(models.Model):
    name = models.CharField(max_length=80)

    class Meta:
        namespace = "sadmodels_sqlalchemy_tests"


class SABook(models.Model):
    title = models.CharField(max_length=120)
    author = models.ForeignKey(SAAuthor, on_delete=models.CASCADE, related_name="books")
    tags = models.ManyToManyField(SATag, through="SABookTag", related_name="books")

    class Meta:
        namespace = "sadmodels_sqlalchemy_tests"


class SABookTag(models.Model):
    book = models.ForeignKey(SABook, on_delete=models.CASCADE)
    tag = models.ForeignKey(SATag, on_delete=models.CASCADE)

    class Meta:
        namespace = "sadmodels_sqlalchemy_tests"


class SAUpsertItem(models.Model):
    code = models.CharField(max_length=40, unique=True)
    quantity = models.IntegerField(db_default=models.Value(7))
    note = models.CharField(max_length=40, db_default=models.Value("seed"))

    class Meta:
        namespace = "sadmodels_sqlalchemy_tests"


class SAFeatureItem(models.Model):
    name = models.CharField(max_length=80)
    enabled = models.BooleanField(default=False)
    occurred_on = models.DateField()
    occurred_time = models.TimeField()
    payload = models.JSONField(default=dict)

    class Meta:
        namespace = "sadmodels_sqlalchemy_tests"


@pytest.fixture(scope="module", autouse=True)
def runtime():
    _configure_runtime()


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(SAItem)
        schema_editor.create_model(SAItemLog)
        schema_editor.create_model(SAAuthor)
        schema_editor.create_model(SAAuthorProfile)
        schema_editor.create_model(SATag)
        schema_editor.create_model(SABook)
        schema_editor.create_model(SABookTag)
        schema_editor.create_model(SAUpsertItem)
        schema_editor.create_model(SAFeatureItem)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(SAFeatureItem)
        schema_editor.delete_model(SAUpsertItem)
        schema_editor.delete_model(SABookTag)
        schema_editor.delete_model(SABook)
        schema_editor.delete_model(SATag)
        schema_editor.delete_model(SAAuthorProfile)
        schema_editor.delete_model(SAAuthor)
        schema_editor.delete_model(SAItemLog)
        schema_editor.delete_model(SAItem)


@pytest.fixture(autouse=True)
def clean_table():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(SAFeatureItem._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(SAUpsertItem._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(SABookTag._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(SABook._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(SATag._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(SAAuthorProfile._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(SAAuthor._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(SAItemLog._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(SAItem._meta.db_table)}")


def test_sqlalchemy_backend_crud_roundtrip():
    alpha = SAItem.objects.create(name="alpha", quantity=3)
    beta = SAItem.objects.create(name="beta", quantity=8)

    assert SAItem.objects.count() == 2
    assert SAItem.objects.get(pk=alpha.pk).name == "alpha"

    SAItem.objects.filter(pk=beta.pk).update(quantity=9)
    values = list(SAItem.objects.order_by("-quantity").values_list("name", flat=True))
    assert values == ["beta", "alpha"]


def test_sqlalchemy_compiler_module_is_active():
    compiler_cls = connection.ops.compiler("SQLCompiler")
    assert compiler_cls.__module__ == "sadmodels.db.backends.sqlalchemy.compiler"


def test_sa_annotate_with_model_field_ref():
    SAItem.objects.create(name="Alpha", quantity=3)
    SAItem.objects.create(name="Beta", quantity=8)

    lowered = list(
        SAItem.objects.order_by("id")
        .annotate(
            lower_name=SA(
                func.lower(SAItem.sa.name), output_field=models.CharField(max_length=120)
            )
        )
        .values_list("lower_name", flat=True)
    )
    assert lowered == ["alpha", "beta"]


def test_sa_update_with_model_field_ref():
    item = SAItem.objects.create(name="Alpha", quantity=1)
    SAItem.objects.filter(pk=item.pk).update(name=SA(func.upper(SAItem.sa.name)))
    assert SAItem.objects.get(pk=item.pk).name == "ALPHA"


def test_sa_cross_model_ref_hard_fails():
    SAItem.objects.create(name="Alpha", quantity=1)
    with pytest.raises(NotImplementedError, match="Cross-model SA refs"):
        SAItem.objects.update(name=SA(func.lower(SAItemLog.sa.tag)))


def test_sqlalchemy_compiler_joins_fk_o2o_reverse_fk_and_m2m():
    alice = SAAuthor.objects.create(name="Alice")
    bob = SAAuthor.objects.create(name="Bob")
    SAAuthorProfile.objects.create(author=alice, city="Warsaw")
    SAAuthorProfile.objects.create(author=bob, city="Berlin")

    b1 = SABook.objects.create(title="B1", author=alice)
    b2 = SABook.objects.create(title="B2", author=bob)
    orm = SATag.objects.create(name="orm")
    py = SATag.objects.create(name="python")
    SABookTag.objects.create(book=b1, tag=orm)
    SABookTag.objects.create(book=b1, tag=py)
    SABookTag.objects.create(book=b2, tag=orm)

    assert list(
        SABook.objects.filter(author__name="Alice")
        .order_by("title")
        .values_list("title", flat=True)
    ) == ["B1"]
    assert list(
        SAAuthor.objects.filter(books__title="B2")
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["Bob"]
    assert list(
        SAAuthor.objects.filter(profile__city="Warsaw")
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["Alice"]
    assert list(
        SABook.objects.filter(tags__name="orm")
        .order_by("title")
        .values_list("title", flat=True)
    ) == ["B1", "B2"]
    assert list(
        SATag.objects.filter(books__title="B1")
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["orm", "python"]


def test_lookup_extensions_and_exclude_paths():
    SAItem.objects.create(name="Alpha", quantity=1)
    SAItem.objects.create(name="beta", quantity=3)
    SAItem.objects.create(name="aLpHaX", quantity=5)
    SAItem.objects.create(name="gamma", quantity=8)

    assert list(
        SAItem.objects.filter(name__iexact="alpha")
        .order_by("id")
        .values_list("name", flat=True)
    ) == ["Alpha"]
    assert list(
        SAItem.objects.filter(name__icontains="LPH")
        .order_by("id")
        .values_list("name", flat=True)
    ) == ["Alpha", "aLpHaX"]
    assert list(
        SAItem.objects.filter(name__istartswith="a")
        .order_by("id")
        .values_list("name", flat=True)
    ) == ["Alpha", "aLpHaX"]
    assert list(
        SAItem.objects.filter(name__iendswith="X")
        .order_by("id")
        .values_list("name", flat=True)
    ) == ["aLpHaX"]
    assert list(
        SAItem.objects.filter(quantity__range=(2, 5))
        .order_by("id")
        .values_list("name", flat=True)
    ) == ["beta", "aLpHaX"]
    assert list(
        SAItem.objects.filter(name__regex=r"^A.*a$")
        .order_by("id")
        .values_list("name", flat=True)
    ) == ["Alpha"]
    assert list(
        SAItem.objects.filter(name__iregex=r"^a.*x$")
        .order_by("id")
        .values_list("name", flat=True)
    ) == ["aLpHaX"]
    assert list(
        SAItem.objects.exclude(
            models.Q(name__istartswith="a") | models.Q(quantity__range=(1, 3))
        )
        .order_by("id")
        .values_list("name", flat=True)
    ) == ["gamma"]


def test_f_and_combined_expressions_for_select_and_update():
    SAItem.objects.create(name="Alpha", quantity=3)
    SAItem.objects.create(name="Beta", quantity=8)

    computed = list(
        SAItem.objects.order_by("id")
        .annotate(
            plus_two=models.F("quantity") + 2,
            wrapped=models.ExpressionWrapper(
                models.F("quantity") * 2, output_field=models.IntegerField()
            ),
        )
        .values_list("plus_two", "wrapped")
    )
    assert computed == [(5, 6), (10, 16)]

    item = SAItem.objects.create(name="Counter", quantity=6)
    SAItem.objects.filter(pk=item.pk).update(quantity=models.F("quantity") + 4)
    SAItem.objects.filter(pk=item.pk).update(quantity=models.F("quantity").bitand(7))
    assert SAItem.objects.get(pk=item.pk).quantity == 2


def test_case_when_for_annotation_and_update():
    SAItem.objects.create(name="low", quantity=2)
    SAItem.objects.create(name="mid", quantity=6)
    SAItem.objects.create(name="high", quantity=10)

    buckets = list(
        SAItem.objects.order_by("id")
        .annotate(
            bucket=models.Case(
                models.When(quantity__gte=8, then=models.Value("high")),
                models.When(
                    models.Q(quantity__gte=4) & models.Q(quantity__lt=8),
                    then=models.Value("mid"),
                ),
                default=models.Value("low"),
                output_field=models.CharField(max_length=8),
            )
        )
        .values_list("bucket", flat=True)
    )
    assert buckets == ["low", "mid", "high"]

    SAItem.objects.update(
        quantity=models.Case(
            models.When(quantity__lt=5, then=models.F("quantity") + 100),
            models.When(
                models.Q(quantity__gte=5) & models.Q(quantity__lt=9),
                then=models.F("quantity") + 10,
            ),
            default=models.F("quantity"),
            output_field=models.IntegerField(),
        )
    )
    quantities = list(SAItem.objects.order_by("id").values_list("quantity", flat=True))
    assert quantities == [102, 16, 10]


def test_func_allowlist_annotations():
    SAItem.objects.create(name="Alpha", quantity=12)
    SAItem.objects.create(name="BETA", quantity=7)

    rows = list(
        SAItem.objects.order_by("id")
        .annotate(
            lower_name=models.functions.Lower("name"),
            upper_name=models.functions.Upper("name"),
            name_len=models.functions.Length("name"),
            fallback=models.functions.Coalesce(models.Value(None), models.F("name")),
            quantity_text=models.functions.Cast(
                "quantity", output_field=models.CharField(max_length=16)
            ),
        )
        .values_list(
            "lower_name",
            "upper_name",
            "name_len",
            "fallback",
            "quantity_text",
        )
    )
    assert rows == [
        ("alpha", "ALPHA", 5, "Alpha", "12"),
        ("beta", "BETA", 4, "BETA", "7"),
    ]


def test_unsupported_func_hard_fails():
    SAItem.objects.create(name="Alpha", quantity=1)
    with pytest.raises(NotImplementedError, match="Unsupported Func"):
        list(
            SAItem.objects.annotate(v=models.functions.Trim("name")).values_list(
                "v", flat=True
            )
        )


def test_aggregate_family_with_count_distinct_and_filter():
    SAItem.objects.create(name="a", quantity=1)
    SAItem.objects.create(name="a", quantity=1)
    SAItem.objects.create(name="b", quantity=3)
    SAItem.objects.create(name="b", quantity=5)

    rows = list(
        SAItem.objects.values("name")
        .annotate(
            total=models.Sum("quantity"),
            avg=models.Avg("quantity"),
            min=models.Min("quantity"),
            max=models.Max("quantity"),
            count_all=models.Count("quantity"),
            count_distinct=models.Count("quantity", distinct=True),
            count_filtered=models.Count(
                "quantity", filter=models.Q(quantity__gte=3)
            ),
        )
        .order_by("name")
    )
    assert rows == [
        {
            "name": "a",
            "total": 2,
            "avg": 1.0,
            "min": 1,
            "max": 1,
            "count_all": 2,
            "count_distinct": 1,
            "count_filtered": 0,
        },
        {
            "name": "b",
            "total": 8,
            "avg": 4.0,
            "min": 3,
            "max": 5,
            "count_all": 2,
            "count_distinct": 2,
            "count_filtered": 2,
        },
    ]


def test_group_by_planner_values_annotate_and_annotation_only_aggregate_ordering():
    SAItem.objects.create(name="a", quantity=1)
    SAItem.objects.create(name="a", quantity=2)
    SAItem.objects.create(name="b", quantity=3)
    SAItem.objects.create(name="b", quantity=5)

    grouped = list(
        SAItem.objects.values("name")
        .annotate(total=models.Sum("quantity"))
        .order_by("name")
    )
    assert grouped == [{"name": "a", "total": 3}, {"name": "b", "total": 8}]

    annotation_only = list(
        SAItem.objects.annotate(total=models.Sum("quantity"))
        .values_list("total", flat=True)
        .order_by("total")
    )
    assert annotation_only == [1, 2, 3, 5]


def test_having_filters_and_mixed_where_having():
    SAItem.objects.create(name="a", quantity=1)
    SAItem.objects.create(name="a", quantity=2)
    SAItem.objects.create(name="b", quantity=3)
    SAItem.objects.create(name="b", quantity=5)
    SAItem.objects.create(name="c", quantity=4)

    having_only = list(
        SAItem.objects.values("name")
        .annotate(total=models.Sum("quantity"))
        .filter(total__gt=4)
        .order_by("name")
    )
    assert having_only == [{"name": "b", "total": 8}]

    mixed = list(
        SAItem.objects.filter(name__startswith="a")
        .values("name")
        .annotate(total=models.Sum("quantity"))
        .filter(total__gt=2)
        .order_by("name")
    )
    assert mixed == [{"name": "a", "total": 3}]


def test_stddev_variance_are_backend_capability_fail_on_sqlite():
    SAItem.objects.create(name="a", quantity=1)
    SAItem.objects.create(name="a", quantity=3)
    with pytest.raises(NotImplementedError, match="StdDev aggregate is not supported"):
        list(
            SAItem.objects.values("name")
            .annotate(std=models.StdDev("quantity"))
            .values_list("std", flat=True)
        )
    with pytest.raises(NotImplementedError, match="Variance aggregate is not supported"):
        list(
            SAItem.objects.values("name")
            .annotate(var=models.Variance("quantity"))
            .values_list("var", flat=True)
        )


def test_rawsql_is_forbidden_in_sqlalchemy_compiler():
    SAItem.objects.create(name="alpha", quantity=1)
    with pytest.raises(NotImplementedError, match="RawSQL is forbidden"):
        list(SAItem.objects.annotate(raw=RawSQL("1", ())).values_list("raw", flat=True))


def test_error_taxonomy_categories():
    SAItem.objects.create(name="a", quantity=1)
    with pytest.raises(
        NotImplementedError,
        match=r"\[unsupported expression type\].*RawSQL is forbidden",
    ):
        list(SAItem.objects.annotate(raw=RawSQL("1", ())).values_list("raw", flat=True))

    author = SAAuthor.objects.create(name="Alice")
    SABook.objects.create(title="B1", author=author)
    with pytest.raises(
        NotImplementedError,
        match=r"\[unsupported query shape\].*non-select_related selects are supported",
    ):
        list(SABook.objects.select_related("author"))

    with pytest.raises(
        NotImplementedError,
        match=r"\[unsupported backend capability\].*StdDev aggregate is not supported",
    ):
        list(
            SAItem.objects.values("name")
            .annotate(std=models.StdDev("quantity"))
            .values_list("std", flat=True)
        )


def test_subquery_exists_outerref_and_in_lookup():
    alpha = SAItem.objects.create(name="alpha", quantity=1)
    beta = SAItem.objects.create(name="beta", quantity=10)
    gamma = SAItem.objects.create(name="gamma", quantity=0)
    SAItemLog.objects.create(item=alpha, tag="hot")
    SAItemLog.objects.create(item=alpha, tag="warm")
    SAItemLog.objects.create(item=beta, tag="hot")

    first_tag = SAItemLog.objects.filter(item=models.OuterRef("pk")).order_by("id")
    rows = list(
        SAItem.objects.annotate(
            first_tag=models.Subquery(first_tag.values("tag")[:1])
        )
        .order_by("id")
        .values_list("name", "first_tag")
    )
    assert rows == [("alpha", "hot"), ("beta", "hot"), ("gamma", None)]

    latest_log_id = SAItemLog.objects.filter(item=models.OuterRef("pk")).order_by("-id")
    below_latest = list(
        SAItem.objects.filter(quantity__lt=models.Subquery(latest_log_id.values("id")[:1]))
        .order_by("name")
        .values_list("name", flat=True)
    )
    assert below_latest == ["alpha"]

    has_hot_log = list(
        SAItem.objects.filter(
            models.Exists(
                SAItemLog.objects.filter(
                    item=models.OuterRef("pk"),
                    tag__icontains="hot",
                )
            )
        )
        .order_by("name")
        .values_list("name", flat=True)
    )
    assert has_hot_log == ["alpha", "beta"]

    hot_item_ids = SAItemLog.objects.filter(tag__startswith="hot").values("item_id")
    assert list(
        SAItem.objects.filter(pk__in=models.Subquery(hot_item_ids))
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["alpha", "beta"]


def test_compound_queries_union_intersection_difference():
    SAItem.objects.create(name="alpha", quantity=1)
    SAItem.objects.create(name="beta", quantity=3)
    SAItem.objects.create(name="gamma", quantity=5)
    SAItem.objects.create(name="delta", quantity=7)

    low = SAItem.objects.filter(quantity__lte=3).values_list("name", flat=True)
    high = SAItem.objects.filter(quantity__gte=7).values_list("name", flat=True)
    assert list(low.union(high).order_by("name")) == ["alpha", "beta", "delta"]

    with_a = SAItem.objects.filter(name__contains="a").values_list("name", flat=True)
    at_least_five = SAItem.objects.filter(quantity__gte=5).values_list("name", flat=True)
    assert list(with_a.intersection(at_least_five).order_by("name")) == ["delta", "gamma"]

    all_names = SAItem.objects.values_list("name", flat=True)
    assert list(all_names.difference(at_least_five).order_by("name")) == ["alpha", "beta"]


def test_insert_defaults_expressions_and_conflict_modes():
    SAUpsertItem.objects.bulk_create(
        [
            SAUpsertItem(code="base"),
            SAUpsertItem(
                code="expr",
                quantity=models.Value(13),
                note=models.functions.Upper(models.Value("mix")),
            ),
        ]
    )
    assert list(
        SAUpsertItem.objects.order_by("code").values_list("code", "quantity", "note")
    ) == [("base", 7, "seed"), ("expr", 13, "MIX")]

    SAUpsertItem.objects.bulk_create(
        [SAUpsertItem(code="base", quantity=99, note="ignored")],
        ignore_conflicts=True,
    )
    assert SAUpsertItem.objects.get(code="base").quantity == 7
    assert SAUpsertItem.objects.count() == 2

    SAUpsertItem.objects.bulk_create(
        [SAUpsertItem(code="base", quantity=21, note="updated")],
        update_conflicts=True,
        update_fields=["quantity", "note"],
        unique_fields=["code"],
    )
    assert SAUpsertItem.objects.get(code="base").quantity == 21
    assert SAUpsertItem.objects.get(code="base").note == "updated"


def test_boolean_xor_datetime_and_json_paths_on_sqlite():
    SAFeatureItem.objects.create(
        name="alpha",
        enabled=True,
        occurred_on=date(2024, 1, 2),
        occurred_time=datetime(2024, 1, 2, 8, 15, 5).time(),
        payload={"kind": "alpha", "count": 2, "nested": {"flag": "yes"}},
    )
    SAFeatureItem.objects.create(
        name="beta",
        enabled=False,
        occurred_on=date(2024, 2, 3),
        occurred_time=datetime(2024, 2, 3, 9, 10, 0).time(),
        payload={"kind": "beta", "count": 1, "nested": {"flag": "no"}},
    )
    SAFeatureItem.objects.create(
        name="gamma",
        enabled=True,
        occurred_on=date(2023, 12, 30),
        occurred_time=datetime(2023, 12, 30, 22, 0, 0).time(),
        payload={"kind": "g", "count": 5, "nested": {"flag": "yes"}},
    )

    xor_names = list(
        SAFeatureItem.objects.filter(
            models.Q(enabled=True) ^ models.Q(name__startswith="a")
        )
        .order_by("name")
        .values_list("name", flat=True)
    )
    assert xor_names == ["gamma"]

    dt_rows = list(
        SAFeatureItem.objects.annotate(
            year=models.functions.ExtractYear("occurred_on"),
            month=models.functions.ExtractMonth("occurred_on"),
            day=models.functions.ExtractDay("occurred_on"),
            hour=models.functions.ExtractHour("occurred_time"),
            month_start=models.functions.TruncMonth("occurred_on"),
        )
        .order_by("name")
        .values_list("name", "year", "month", "day", "hour", "month_start")
    )
    assert dt_rows[0][1:4] == (2024, 1, 2)
    assert dt_rows[0][4] == 8
    assert dt_rows[0][5] == date(2024, 1, 1)
    assert dt_rows[1][1:4] == (2024, 2, 3)
    assert dt_rows[2][1:4] == (2023, 12, 30)

    assert list(
        SAFeatureItem.objects.filter(occurred_on__year=2024)
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["alpha", "beta"]
    assert list(
        SAFeatureItem.objects.filter(occurred_time__hour=8)
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["alpha"]

    assert list(
        SAFeatureItem.objects.filter(payload__kind__icontains="AL")
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["alpha"]
    assert list(
        SAFeatureItem.objects.filter(payload__count__gte=2)
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["alpha", "gamma"]
    assert list(
        SAFeatureItem.objects.filter(payload__has_key="kind")
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["alpha", "beta", "gamma"]
    assert list(
        SAFeatureItem.objects.filter(payload__has_keys=["kind", "count"])
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["alpha", "beta", "gamma"]
    assert list(
        SAFeatureItem.objects.filter(payload__has_any_keys=["missing", "nested"])
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["alpha", "beta", "gamma"]

    with pytest.raises(NotImplementedError, match="JSON contains lookup is not supported"):
        list(SAFeatureItem.objects.filter(payload__contains={"kind": "alpha"}))


def test_case_order_by_annotation():
    SAFeatureItem.objects.create(
        name="low",
        enabled=False,
        occurred_on=date(2024, 1, 1),
        occurred_time=datetime(2024, 1, 1, 0, 0, 0).time(),
        payload={"kind": "x", "count": 1},
    )
    SAFeatureItem.objects.create(
        name="high",
        enabled=True,
        occurred_on=date(2024, 1, 1),
        occurred_time=datetime(2024, 1, 1, 0, 0, 1).time(),
        payload={"kind": "x", "count": 9},
    )
    ranked = list(
        SAFeatureItem.objects.annotate(
            rank=models.Case(
                models.When(enabled=True, then=models.Value(1)),
                default=models.Value(2),
                output_field=models.IntegerField(),
            )
        )
        .order_by("rank", "name")
        .values_list("name", flat=True)
    )
    assert ranked == ["high", "low"]
