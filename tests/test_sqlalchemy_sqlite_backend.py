import pytest

from sadmodels import NamespaceConfig, configure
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


@pytest.fixture(scope="module", autouse=True)
def runtime():
    _configure_runtime()


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(SAItem)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(SAItem)


@pytest.fixture(autouse=True)
def clean_table():
    SAItem.objects.all().delete()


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
