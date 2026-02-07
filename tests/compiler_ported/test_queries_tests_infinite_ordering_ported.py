from __future__ import annotations

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.core.exceptions import FieldError
from sadmodels.extracted.django.db import models


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_queries_infinite_ordering_ported": NamespaceConfig()},
    )


_configure_runtime()


class LoopX(models.Model):
    y = models.ForeignKey("LoopY", models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_infinite_ordering_ported"
        ordering = ["y"]


class LoopY(models.Model):
    x = models.ForeignKey(LoopX, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_infinite_ordering_ported"
        ordering = ["x"]


class LoopZ(models.Model):
    z = models.ForeignKey("self", models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_infinite_ordering_ported"
        ordering = ["z"]


def test_infinite_loop_caused_by_ordering_detected():
    with pytest.raises(FieldError, match="Infinite loop caused by ordering."):
        list(LoopX.objects.all())
    with pytest.raises(FieldError, match="Infinite loop caused by ordering."):
        list(LoopZ.objects.all())
