import pytest
from sqlalchemy import func

from sadmodels import NamespaceConfig, SA, configure
from sadmodels.extracted.django.db import connection, models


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
