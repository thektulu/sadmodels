from __future__ import annotations

from sadmodels import NamespaceConfig, configure
from sadmodels.sa import SAFieldRef
from sadmodels.extracted.django.db import models


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_sa_accessor_tests": NamespaceConfig()},
    )


_configure_runtime()


class WeirdNames(models.Model):
    t = models.IntegerField()
    table = models.IntegerField()
    name = models.CharField(max_length=64)

    class Meta:
        namespace = "sadmodels_sa_accessor_tests"


def test_reserved_helpers_still_available():
    # Reserved helper names expose table helpers.
    assert "id" in WeirdNames.sa.t.c
    assert "id" in WeirdNames.sa.table().c


def test_collision_safe_field_refs_for_reserved_field_names():
    assert isinstance(WeirdNames.sa["t"], SAFieldRef)
    assert isinstance(WeirdNames.sa["table"], SAFieldRef)
    assert WeirdNames.sa["t"].field_name == "t"
    assert WeirdNames.sa["table"].field_name == "table"


def test_named_field_helper_matches_attribute_access():
    assert repr(WeirdNames.sa.field("name")) == repr(WeirdNames.sa.name)
