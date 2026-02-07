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


@pytest.fixture(scope="module", autouse=True)
def runtime():
    _configure_runtime()


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(SAItem)
        schema_editor.create_model(SAItemLog)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(SAItemLog)
        schema_editor.delete_model(SAItem)


@pytest.fixture(autouse=True)
def clean_table():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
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


def test_sqlalchemy_compiler_hard_fails_on_join_shape():
    alpha = SAItem.objects.create(name="alpha", quantity=1)
    SAItemLog.objects.create(item=alpha, tag="x")

    with pytest.raises(NotImplementedError, match="hard-cut"):
        list(SAItemLog.objects.filter(item__name="alpha").values_list("tag", flat=True))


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


def test_rawsql_is_forbidden_in_sqlalchemy_compiler():
    SAItem.objects.create(name="alpha", quantity=1)
    with pytest.raises(NotImplementedError, match="RawSQL is forbidden"):
        list(SAItem.objects.annotate(raw=RawSQL("1", ())).values_list("raw", flat=True))
