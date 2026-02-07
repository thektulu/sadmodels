from __future__ import annotations

import importlib.util
import os
from datetime import date, datetime
from urllib.parse import urlparse

import pytest
from sqlalchemy import func

from sadmodels import NamespaceConfig, SA, configure
from sadmodels.extracted.django.db import connection, models

pytestmark = pytest.mark.postgres

POSTGRES_URI_ENV = "SADMODELS_TEST_POSTGRES_URI"
POSTGRES_URI = os.getenv(POSTGRES_URI_ENV, "").strip()
_PG_MODEL = None
_PG_LOG_MODEL = None
_PG_UPSERT_MODEL = None
_PG_FEATURE_MODEL = None
_PG_REL_MODELS = None


def _ensure_postgres_ready() -> None:
    if not POSTGRES_URI:
        pytest.skip(f"Set {POSTGRES_URI_ENV} to run PostgreSQL integration tests.")
    if importlib.util.find_spec("psycopg") is None:
        pytest.skip("psycopg is not installed.")


def _db_config_from_uri(uri: str) -> dict[str, object]:
    parsed = urlparse(uri)
    if parsed.scheme not in {"postgresql", "postgresql+psycopg", "postgres"}:
        raise ValueError(
            f"Unsupported PostgreSQL URI scheme {parsed.scheme!r} for {POSTGRES_URI_ENV}."
        )
    name = parsed.path.lstrip("/")
    if not name:
        raise ValueError(f"{POSTGRES_URI_ENV} must include a database name.")
    return {
        "ENGINE": "sadmodels.db.backends.sqlalchemy.postgresql",
        "NAME": name,
        "USER": parsed.username or "",
        "PASSWORD": parsed.password or "",
        "HOST": parsed.hostname or "",
        "PORT": str(parsed.port or ""),
        "OPTIONS": {"sqlalchemy": {"url": "postgresql+psycopg://"}},
    }


def _configure_runtime() -> None:
    _ensure_postgres_ready()
    configure(
        databases={"default": _db_config_from_uri(POSTGRES_URI)},
        namespaces={"sadmodels_pg_tests": NamespaceConfig()},
    )


def _get_pg_model():
    global _PG_MODEL
    if _PG_MODEL is not None:
        return _PG_MODEL

    class PGItem(models.Model):
        name = models.CharField(max_length=120)
        quantity = models.IntegerField(default=0)

        class Meta:
            namespace = "sadmodels_pg_tests"

    _PG_MODEL = PGItem
    return _PG_MODEL


def _get_pg_log_model():
    global _PG_LOG_MODEL
    if _PG_LOG_MODEL is not None:
        return _PG_LOG_MODEL
    pg_item = _get_pg_model()

    class PGItemLog(models.Model):
        item = models.ForeignKey(pg_item, on_delete=models.CASCADE)
        tag = models.CharField(max_length=40)

        class Meta:
            namespace = "sadmodels_pg_tests"

    _PG_LOG_MODEL = PGItemLog
    return _PG_LOG_MODEL


def _get_pg_upsert_model():
    global _PG_UPSERT_MODEL
    if _PG_UPSERT_MODEL is not None:
        return _PG_UPSERT_MODEL

    class PGUpsertItem(models.Model):
        code = models.CharField(max_length=40, unique=True)
        quantity = models.IntegerField(db_default=models.Value(7))
        note = models.CharField(max_length=40, db_default=models.Value("seed"))

        class Meta:
            namespace = "sadmodels_pg_tests"

    _PG_UPSERT_MODEL = PGUpsertItem
    return _PG_UPSERT_MODEL


def _get_pg_feature_model():
    global _PG_FEATURE_MODEL
    if _PG_FEATURE_MODEL is not None:
        return _PG_FEATURE_MODEL

    class PGFeatureItem(models.Model):
        name = models.CharField(max_length=80)
        enabled = models.BooleanField(default=False)
        occurred_on = models.DateField()
        occurred_time = models.TimeField()
        payload = models.JSONField(default=dict)

        class Meta:
            namespace = "sadmodels_pg_tests"

    _PG_FEATURE_MODEL = PGFeatureItem
    return _PG_FEATURE_MODEL


def _get_pg_rel_models():
    global _PG_REL_MODELS
    if _PG_REL_MODELS is not None:
        return _PG_REL_MODELS

    class PGAuthor(models.Model):
        name = models.CharField(max_length=80)

        class Meta:
            namespace = "sadmodels_pg_tests"

    class PGAuthorProfile(models.Model):
        author = models.OneToOneField(
            PGAuthor, on_delete=models.CASCADE, related_name="profile"
        )
        city = models.CharField(max_length=80)

        class Meta:
            namespace = "sadmodels_pg_tests"

    class PGTag(models.Model):
        name = models.CharField(max_length=80)

        class Meta:
            namespace = "sadmodels_pg_tests"

    class PGBook(models.Model):
        title = models.CharField(max_length=120)
        author = models.ForeignKey(PGAuthor, on_delete=models.CASCADE, related_name="books")
        tags = models.ManyToManyField(PGTag, through="PGBookTag", related_name="books")

        class Meta:
            namespace = "sadmodels_pg_tests"

    class PGBookTag(models.Model):
        book = models.ForeignKey(PGBook, on_delete=models.CASCADE)
        tag = models.ForeignKey(PGTag, on_delete=models.CASCADE)

        class Meta:
            namespace = "sadmodels_pg_tests"

    _PG_REL_MODELS = (PGAuthor, PGAuthorProfile, PGTag, PGBook, PGBookTag)
    return _PG_REL_MODELS


@pytest.fixture(scope="module", autouse=True)
def runtime():
    _configure_runtime()


@pytest.fixture(scope="module", autouse=True)
def schema(runtime):
    model_cls = _get_pg_model()
    log_model = _get_pg_log_model()
    upsert_model = _get_pg_upsert_model()
    feature_model = _get_pg_feature_model()
    rel_models = _get_pg_rel_models()
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(model_cls)
        schema_editor.create_model(log_model)
        schema_editor.create_model(upsert_model)
        schema_editor.create_model(feature_model)
        for model in rel_models:
            schema_editor.create_model(model)
    yield
    with connection.schema_editor() as schema_editor:
        for model in reversed(rel_models):
            schema_editor.delete_model(model)
        schema_editor.delete_model(feature_model)
        schema_editor.delete_model(upsert_model)
        schema_editor.delete_model(log_model)
        schema_editor.delete_model(model_cls)


@pytest.fixture(autouse=True)
def clean_table(runtime):
    pg_item = _get_pg_model()
    pg_item_log = _get_pg_log_model()
    pg_upsert = _get_pg_upsert_model()
    pg_feature = _get_pg_feature_model()
    pg_author, pg_profile, pg_tag, pg_book, pg_booktag = _get_pg_rel_models()
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(pg_booktag._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(pg_book._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(pg_tag._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(pg_profile._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(pg_author._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(pg_item_log._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(pg_upsert._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(pg_feature._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(pg_item._meta.db_table)}")


def test_sqlalchemy_postgres_backend_crud_roundtrip():
    pg_item = _get_pg_model()
    alpha = pg_item.objects.create(name="alpha", quantity=3)
    beta = pg_item.objects.create(name="beta", quantity=8)

    assert pg_item.objects.count() == 2
    assert pg_item.objects.get(pk=alpha.pk).name == "alpha"

    pg_item.objects.filter(pk=beta.pk).update(quantity=9)
    values = list(pg_item.objects.order_by("-quantity").values_list("name", flat=True))
    assert values == ["beta", "alpha"]


@pytest.mark.postgres
def test_sqlalchemy_postgres_sa_annotate_and_update():
    pg_item = _get_pg_model()
    alpha = pg_item.objects.create(name="Alpha", quantity=1)

    lowered = list(
        pg_item.objects.annotate(
            lower_name=SA(
                func.lower(pg_item.sa.name), output_field=models.CharField(max_length=120)
            )
        )
        .order_by("id")
        .values_list("lower_name", flat=True)
    )
    assert lowered == ["alpha"]

    pg_item.objects.filter(pk=alpha.pk).update(name=SA(func.upper(pg_item.sa.name)))
    assert pg_item.objects.get(pk=alpha.pk).name == "ALPHA"


@pytest.mark.postgres
def test_sqlalchemy_postgres_compiler_module_is_active():
    compiler_cls = connection.ops.compiler("SQLCompiler")
    assert compiler_cls.__module__ == "sadmodels.db.backends.sqlalchemy.compiler"


@pytest.mark.postgres
def test_sqlalchemy_postgres_lookup_extensions():
    pg_item = _get_pg_model()
    pg_item.objects.create(name="Alpha", quantity=1)
    pg_item.objects.create(name="beta", quantity=3)
    pg_item.objects.create(name="aLpHaX", quantity=5)
    pg_item.objects.create(name="gamma", quantity=8)

    assert list(
        pg_item.objects.filter(name__iexact="alpha")
        .order_by("id")
        .values_list("name", flat=True)
    ) == ["Alpha"]
    assert list(
        pg_item.objects.filter(name__icontains="LPH")
        .order_by("id")
        .values_list("name", flat=True)
    ) == ["Alpha", "aLpHaX"]
    assert list(
        pg_item.objects.filter(quantity__range=(2, 5))
        .order_by("id")
        .values_list("name", flat=True)
    ) == ["beta", "aLpHaX"]
    assert list(
        pg_item.objects.filter(name__regex=r"^A.*a$")
        .order_by("id")
        .values_list("name", flat=True)
    ) == ["Alpha"]
    assert list(
        pg_item.objects.filter(name__iregex=r"^a.*x$")
        .order_by("id")
        .values_list("name", flat=True)
    ) == ["aLpHaX"]


@pytest.mark.postgres
def test_sqlalchemy_postgres_f_and_combined_expressions():
    pg_item = _get_pg_model()
    pg_item.objects.create(name="Alpha", quantity=3)
    pg_item.objects.create(name="Beta", quantity=8)

    computed = list(
        pg_item.objects.order_by("id")
        .annotate(
            plus_two=models.F("quantity") + 2,
            wrapped=models.ExpressionWrapper(
                models.F("quantity") * 2, output_field=models.IntegerField()
            ),
        )
        .values_list("plus_two", "wrapped")
    )
    assert computed == [(5, 6), (10, 16)]

    item = pg_item.objects.create(name="Counter", quantity=6)
    pg_item.objects.filter(pk=item.pk).update(quantity=models.F("quantity") + 4)
    pg_item.objects.filter(pk=item.pk).update(quantity=models.F("quantity").bitand(7))
    assert pg_item.objects.get(pk=item.pk).quantity == 2


@pytest.mark.postgres
def test_sqlalchemy_postgres_case_when_for_annotation_and_update():
    pg_item = _get_pg_model()
    pg_item.objects.create(name="low", quantity=2)
    pg_item.objects.create(name="mid", quantity=6)
    pg_item.objects.create(name="high", quantity=10)

    buckets = list(
        pg_item.objects.order_by("id")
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

    pg_item.objects.update(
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
    quantities = list(pg_item.objects.order_by("id").values_list("quantity", flat=True))
    assert quantities == [102, 16, 10]


@pytest.mark.postgres
def test_sqlalchemy_postgres_func_allowlist_annotations():
    pg_item = _get_pg_model()
    pg_item.objects.create(name="Alpha", quantity=12)
    pg_item.objects.create(name="BETA", quantity=7)

    rows = list(
        pg_item.objects.order_by("id")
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


@pytest.mark.postgres
def test_sqlalchemy_postgres_aggregate_family_including_stddev_variance():
    pg_item = _get_pg_model()
    pg_item.objects.create(name="a", quantity=1)
    pg_item.objects.create(name="a", quantity=1)
    pg_item.objects.create(name="b", quantity=3)
    pg_item.objects.create(name="b", quantity=5)

    rows = list(
        pg_item.objects.values("name")
        .annotate(
            total=models.Sum("quantity"),
            avg=models.Avg("quantity"),
            min=models.Min("quantity"),
            max=models.Max("quantity"),
            stddev=models.StdDev("quantity"),
            variance=models.Variance("quantity"),
            count_all=models.Count("quantity"),
            count_distinct=models.Count("quantity", distinct=True),
            count_filtered=models.Count(
                "quantity", filter=models.Q(quantity__gte=3)
            ),
        )
        .order_by("name")
    )

    assert rows[0]["name"] == "a"
    assert rows[0]["total"] == 2
    assert float(rows[0]["avg"]) == pytest.approx(1.0)
    assert rows[0]["min"] == 1
    assert rows[0]["max"] == 1
    assert float(rows[0]["stddev"]) == pytest.approx(0.0)
    assert float(rows[0]["variance"]) == pytest.approx(0.0)
    assert rows[0]["count_all"] == 2
    assert rows[0]["count_distinct"] == 1
    assert rows[0]["count_filtered"] == 0

    assert rows[1]["name"] == "b"
    assert rows[1]["total"] == 8
    assert float(rows[1]["avg"]) == pytest.approx(4.0)
    assert rows[1]["min"] == 3
    assert rows[1]["max"] == 5
    assert float(rows[1]["stddev"]) == pytest.approx(1.0)
    assert float(rows[1]["variance"]) == pytest.approx(1.0)
    assert rows[1]["count_all"] == 2
    assert rows[1]["count_distinct"] == 2
    assert rows[1]["count_filtered"] == 2


@pytest.mark.postgres
def test_sqlalchemy_postgres_group_by_planner_and_annotation_only_ordering():
    pg_item = _get_pg_model()
    pg_item.objects.create(name="a", quantity=1)
    pg_item.objects.create(name="a", quantity=2)
    pg_item.objects.create(name="b", quantity=3)
    pg_item.objects.create(name="b", quantity=5)

    grouped = list(
        pg_item.objects.values("name")
        .annotate(total=models.Sum("quantity"))
        .order_by("name")
    )
    assert grouped == [{"name": "a", "total": 3}, {"name": "b", "total": 8}]

    annotation_only = list(
        pg_item.objects.annotate(total=models.Sum("quantity"))
        .values_list("total", flat=True)
        .order_by("total")
    )
    assert annotation_only == [1, 2, 3, 5]


@pytest.mark.postgres
def test_sqlalchemy_postgres_having_filters_and_mixed_where_having():
    pg_item = _get_pg_model()
    pg_item.objects.create(name="a", quantity=1)
    pg_item.objects.create(name="a", quantity=2)
    pg_item.objects.create(name="b", quantity=3)
    pg_item.objects.create(name="b", quantity=5)
    pg_item.objects.create(name="c", quantity=4)

    having_only = list(
        pg_item.objects.values("name")
        .annotate(total=models.Sum("quantity"))
        .filter(total__gt=4)
        .order_by("name")
    )
    assert having_only == [{"name": "b", "total": 8}]

    mixed = list(
        pg_item.objects.filter(name__startswith="a")
        .values("name")
        .annotate(total=models.Sum("quantity"))
        .filter(total__gt=2)
        .order_by("name")
    )
    assert mixed == [{"name": "a", "total": 3}]


@pytest.mark.postgres
def test_sqlalchemy_postgres_joins_fk_o2o_reverse_fk_and_m2m():
    pg_author, pg_profile, pg_tag, pg_book, pg_booktag = _get_pg_rel_models()
    alice = pg_author.objects.create(name="Alice")
    bob = pg_author.objects.create(name="Bob")
    pg_profile.objects.create(author=alice, city="Warsaw")
    pg_profile.objects.create(author=bob, city="Berlin")

    b1 = pg_book.objects.create(title="B1", author=alice)
    b2 = pg_book.objects.create(title="B2", author=bob)
    orm = pg_tag.objects.create(name="orm")
    py = pg_tag.objects.create(name="python")
    pg_booktag.objects.create(book=b1, tag=orm)
    pg_booktag.objects.create(book=b1, tag=py)
    pg_booktag.objects.create(book=b2, tag=orm)

    assert list(
        pg_book.objects.filter(author__name="Alice")
        .order_by("title")
        .values_list("title", flat=True)
    ) == ["B1"]
    assert list(
        pg_author.objects.filter(books__title="B2")
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["Bob"]
    assert list(
        pg_author.objects.filter(profile__city="Warsaw")
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["Alice"]
    assert list(
        pg_book.objects.filter(tags__name="orm")
        .order_by("title")
        .values_list("title", flat=True)
    ) == ["B1", "B2"]
    assert list(
        pg_tag.objects.filter(books__title="B1")
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["orm", "python"]


@pytest.mark.postgres
def test_sqlalchemy_postgres_subquery_exists_outerref_and_in_lookup():
    pg_item = _get_pg_model()
    pg_item_log = _get_pg_log_model()
    alpha = pg_item.objects.create(name="alpha", quantity=1)
    beta = pg_item.objects.create(name="beta", quantity=10)
    gamma = pg_item.objects.create(name="gamma", quantity=0)
    pg_item_log.objects.create(item=alpha, tag="hot")
    pg_item_log.objects.create(item=alpha, tag="warm")
    pg_item_log.objects.create(item=beta, tag="hot")

    first_tag = pg_item_log.objects.filter(item=models.OuterRef("pk")).order_by("id")
    rows = list(
        pg_item.objects.annotate(
            first_tag=models.Subquery(first_tag.values("tag")[:1])
        )
        .order_by("id")
        .values_list("name", "first_tag")
    )
    assert rows == [("alpha", "hot"), ("beta", "hot"), ("gamma", None)]

    latest_log_id = pg_item_log.objects.filter(item=models.OuterRef("pk")).order_by("-id")
    below_latest = list(
        pg_item.objects.filter(quantity__lt=models.Subquery(latest_log_id.values("id")[:1]))
        .order_by("name")
        .values_list("name", flat=True)
    )
    assert below_latest == ["alpha"]

    has_hot_log = list(
        pg_item.objects.filter(
            models.Exists(
                pg_item_log.objects.filter(
                    item=models.OuterRef("pk"),
                    tag__icontains="hot",
                )
            )
        )
        .order_by("name")
        .values_list("name", flat=True)
    )
    assert has_hot_log == ["alpha", "beta"]

    hot_item_ids = pg_item_log.objects.filter(tag__startswith="hot").values("item_id")
    assert list(
        pg_item.objects.filter(pk__in=models.Subquery(hot_item_ids))
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["alpha", "beta"]


@pytest.mark.postgres
def test_sqlalchemy_postgres_compound_queries_union_intersection_difference():
    pg_item = _get_pg_model()
    pg_item.objects.create(name="alpha", quantity=1)
    pg_item.objects.create(name="beta", quantity=3)
    pg_item.objects.create(name="gamma", quantity=5)
    pg_item.objects.create(name="delta", quantity=7)

    low = pg_item.objects.filter(quantity__lte=3).values_list("name", flat=True)
    high = pg_item.objects.filter(quantity__gte=7).values_list("name", flat=True)
    assert list(low.union(high).order_by("name")) == ["alpha", "beta", "delta"]

    with_a = pg_item.objects.filter(name__contains="a").values_list("name", flat=True)
    at_least_five = pg_item.objects.filter(quantity__gte=5).values_list("name", flat=True)
    assert list(with_a.intersection(at_least_five).order_by("name")) == ["delta", "gamma"]

    all_names = pg_item.objects.values_list("name", flat=True)
    assert list(all_names.difference(at_least_five).order_by("name")) == ["alpha", "beta"]


@pytest.mark.postgres
def test_sqlalchemy_postgres_insert_defaults_expressions_and_conflict_modes():
    pg_upsert = _get_pg_upsert_model()
    pg_upsert.objects.bulk_create(
        [
            pg_upsert(code="base"),
            pg_upsert(
                code="expr",
                quantity=models.Value(13),
                note=models.functions.Upper(models.Value("mix")),
            ),
        ]
    )
    assert list(
        pg_upsert.objects.order_by("code").values_list("code", "quantity", "note")
    ) == [("base", 7, "seed"), ("expr", 13, "MIX")]

    pg_upsert.objects.bulk_create(
        [pg_upsert(code="base", quantity=99, note="ignored")],
        ignore_conflicts=True,
    )
    assert pg_upsert.objects.get(code="base").quantity == 7
    assert pg_upsert.objects.count() == 2

    pg_upsert.objects.bulk_create(
        [pg_upsert(code="base", quantity=21, note="updated")],
        update_conflicts=True,
        update_fields=["quantity", "note"],
        unique_fields=["code"],
    )
    assert pg_upsert.objects.get(code="base").quantity == 21
    assert pg_upsert.objects.get(code="base").note == "updated"


@pytest.mark.postgres
def test_sqlalchemy_postgres_boolean_xor_datetime_and_json_paths():
    pg_feature = _get_pg_feature_model()
    pg_feature.objects.create(
        name="alpha",
        enabled=True,
        occurred_on=date(2024, 1, 2),
        occurred_time=datetime(2024, 1, 2, 8, 15, 5).time(),
        payload={"kind": "alpha", "count": 2, "nested": {"flag": "yes"}},
    )
    pg_feature.objects.create(
        name="beta",
        enabled=False,
        occurred_on=date(2024, 2, 3),
        occurred_time=datetime(2024, 2, 3, 9, 10, 0).time(),
        payload={"kind": "beta", "count": 1, "nested": {"flag": "no"}},
    )
    pg_feature.objects.create(
        name="gamma",
        enabled=True,
        occurred_on=date(2023, 12, 30),
        occurred_time=datetime(2023, 12, 30, 22, 0, 0).time(),
        payload={"kind": "g", "count": 5, "nested": {"flag": "yes"}},
    )

    xor_names = list(
        pg_feature.objects.filter(
            models.Q(enabled=True) ^ models.Q(name__startswith="a")
        )
        .order_by("name")
        .values_list("name", flat=True)
    )
    assert xor_names == ["gamma"]

    rows = list(
        pg_feature.objects.annotate(
            year=models.functions.ExtractYear("occurred_on"),
            month=models.functions.ExtractMonth("occurred_on"),
            day=models.functions.ExtractDay("occurred_on"),
            hour=models.functions.ExtractHour("occurred_time"),
            month_start=models.functions.TruncMonth("occurred_on"),
        )
        .order_by("name")
        .values_list("name", "year", "month", "day", "hour", "month_start")
    )
    assert rows[0][1:4] == (2024, 1, 2)
    assert rows[0][4] == 8
    assert rows[0][5] == date(2024, 1, 1)
    assert rows[1][1:4] == (2024, 2, 3)
    assert rows[2][1:4] == (2023, 12, 30)

    assert list(
        pg_feature.objects.filter(occurred_on__year=2024)
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["alpha", "beta"]
    assert list(
        pg_feature.objects.filter(occurred_time__hour=8)
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["alpha"]

    assert list(
        pg_feature.objects.filter(payload__kind__icontains="AL")
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["alpha"]
    assert list(
        pg_feature.objects.filter(payload__count__gte=2)
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["alpha", "gamma"]
    assert list(
        pg_feature.objects.filter(payload__has_key="kind")
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["alpha", "beta", "gamma"]
    assert list(
        pg_feature.objects.filter(payload__has_keys=["kind", "count"])
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["alpha", "beta", "gamma"]
    assert list(
        pg_feature.objects.filter(payload__has_any_keys=["missing", "nested"])
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["alpha", "beta", "gamma"]
    assert list(
        pg_feature.objects.filter(payload__contains={"kind": "alpha"})
        .order_by("name")
        .values_list("name", flat=True)
    ) == ["alpha"]


@pytest.mark.postgres
def test_sqlalchemy_postgres_case_order_by_annotation():
    pg_feature = _get_pg_feature_model()
    pg_feature.objects.create(
        name="low",
        enabled=False,
        occurred_on=date(2024, 1, 1),
        occurred_time=datetime(2024, 1, 1, 0, 0, 0).time(),
        payload={"kind": "x", "count": 1},
    )
    pg_feature.objects.create(
        name="high",
        enabled=True,
        occurred_on=date(2024, 1, 1),
        occurred_time=datetime(2024, 1, 1, 0, 0, 1).time(),
        payload={"kind": "x", "count": 9},
    )
    ranked = list(
        pg_feature.objects.annotate(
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
