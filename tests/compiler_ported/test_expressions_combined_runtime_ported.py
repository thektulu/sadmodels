from __future__ import annotations

import datetime
import re

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.core.exceptions import FieldError
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models import F


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_expressions_combined_runtime_ported": NamespaceConfig()},
    )


_configure_runtime()


class Experiment(models.Model):
    name = models.CharField(max_length=24)
    assigned = models.DateField()

    class Meta:
        namespace = "sadmodels_expressions_combined_runtime_ported"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Experiment)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(Experiment)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(Experiment._meta.db_table)}")


def test_mixed_char_date_with_annotate():
    # Port of expressions/tests.py::CombinedExpressionTests.test_mixed_char_date_with_annotate
    Experiment.objects.create(name="exp", assigned=datetime.date(2010, 6, 25))
    queryset = Experiment.objects.annotate(nonsense=F("name") + F("assigned"))
    msg = (
        "Cannot infer type of '+' expression involving these types: CharField, "
        "DateField. You must set output_field."
    )
    with pytest.raises(FieldError, match=re.escape(msg)):
        list(queryset)
